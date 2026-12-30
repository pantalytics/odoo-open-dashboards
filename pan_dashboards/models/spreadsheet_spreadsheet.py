# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""An uploaded Excel file, checked and made readable for the spreadsheet engine."""

import io
import re
import zipfile

from lxml import etree

from odoo import models
from odoo.exceptions import UserError

INLINE = b"inlineStr"
# What all parts of a file may be together, unpacked.
MAX_SIZE = 200 * 1024 * 1024
SIGNS = re.compile(r"[\s\d$€%.,:/+-]+")


class TooBig(Exception):
    pass


def _tag(element, name):
    return etree.QName(etree.QName(element).namespace, name)


def _parse(part):
    return etree.fromstring(part, etree.XMLParser(resolve_entities=False))


def _text(element):
    """The text of a cell or a shared string, without how to pronounce it."""
    return "".join(
        t.text or ""
        for t in element.iterfind(".//{*}t")
        if etree.QName(t.getparent()).localname != "rPh"
    )


def _is_value(text):
    """Whether the engine takes a text for a number, a date or a time: a bit more
    often than it does, which does no harm."""
    left = SIGNS.sub("", text).lower()
    return left in ("", "e", "am", "pm") and any(c.isdigit() for c in text)


def _is_other(text):
    """Whether the engine reads a text as something else."""
    text = text.strip()
    return text[:1] == "=" or text.lower() in ("true", "false") or _is_value(text)


def _formula(text):
    """A formula that gives the text, as text_result.esm.js makes it."""
    parts = []
    for part in re.findall(r'["\\]|[^"\\]{1,200}', text):
        if part in '"\\':
            parts.append(f"CHAR({ord(part)})")
        else:
            # A date or a time by the character: in an xlsx the engine writes one
            # between quotes another way.
            is_moment = _is_value(part) and re.search(r"[/:\s-]|m$", part, re.I)
            pieces = part if is_moment else [part]
            parts += [f'"{piece}"' for piece in pieces]
    return "&".join(parts)


def _texts(sheet, strings):
    """The texts in the cells of a sheet that the engine would not read as they are.

    - Excel keeps texts in a list of their own (`strings`: those of them that look
      like something else), other programs may write them in the cell. The engine
      leaves those cells empty, so they become the value.
    - A text such as 00123 or =1+1 becomes a formula that gives it. Not in a cell
      with a link: the engine would drop the link.
    """
    root = _parse(sheet)
    links = {link.get("ref") for link in root.iterfind(".//{*}hyperlink")}
    for cell in root.iterfind(".//{*}c"):
        kind = cell.get("t")
        value = cell.find("{*}v")
        if cell.find("{*}f") is not None:
            continue
        if kind == "inlineStr":
            text = _text(cell)
        elif kind == "s" and value is not None:
            text = strings.get((value.text or "").strip())
        elif kind == "str" and value is not None:
            text = value.text or ""
        else:
            continue
        if text is None:
            continue
        for child in cell.findall("{*}is") + cell.findall("{*}v"):
            cell.remove(child)
        cell.set("t", "str")
        if _is_other(text) and cell.get("r") not in links:
            etree.SubElement(cell, _tag(cell, "f")).text = _formula(text)
        etree.SubElement(cell, _tag(cell, "v")).text = text
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True)


def _readable(content):
    """The Excel file, changed where the engine does not read a text as it is.
    Raises when it is not an Excel file, not a whole one, or too big."""
    with zipfile.ZipFile(io.BytesIO(content)) as book:
        if sum(part.file_size for part in book.infolist()) > MAX_SIZE:
            raise TooBig
        parts = {name: book.read(name) for name in book.namelist()}
    parts["xl/workbook.xml"].decode()
    strings = {}
    for name, part in parts.items():
        if name.lower().endswith("sharedstrings.xml"):
            for i, element in enumerate(_parse(part).iterfind("{*}si")):
                text = _text(element)
                if _is_other(text):
                    strings[str(i)] = text
    changed = False
    for name, part in parts.items():
        if name.startswith("xl/worksheets/") and name.endswith(".xml"):
            if strings or INLINE in part or b't="str"' in part:
                parts[name] = _texts(part, strings)
                changed = True
    if not changed:
        return content
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as book:
        for name, part in parts.items():
            book.writestr(name, part)
    return out.getvalue()


class SpreadsheetSpreadsheet(models.Model):
    _inherit = "spreadsheet.spreadsheet"

    def create_document_from_attachment(self, attachment_ids):
        for attachment in self.env["ir.attachment"].browse(attachment_ids):
            content = attachment.raw or b""
            try:
                readable = _readable(content)
            except TooBig as error:
                raise UserError(
                    self.env._("%s is too big to open.", attachment.name)
                ) from error
            except (
                zipfile.BadZipFile,
                KeyError,
                ValueError,
                RuntimeError,
                NotImplementedError,
                etree.XMLSyntaxError,
            ) as error:
                raise UserError(
                    self.env._("%s is not an Excel file (.xlsx).", attachment.name)
                ) from error
            if readable != content:
                attachment.raw = readable
        return super().create_document_from_attachment(attachment_ids)
