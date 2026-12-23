# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""An uploaded Excel file, checked and made readable for the spreadsheet engine."""

import io
import zipfile

from lxml import etree

from odoo import api, models
from odoo.exceptions import UserError

INLINE = b"inlineStr"


def _texts_as_values(sheet):
    """Excel keeps texts in a list of their own, other programs may write them in
    the cell. The engine leaves those cells empty, so they become the value."""
    root = etree.fromstring(sheet, etree.XMLParser(resolve_entities=False))
    for cell in root.iterfind(".//{*}c[@t='inlineStr']"):
        texts = [
            t.text or ""
            for t in cell.iterfind(".//{*}t")
            if etree.QName(t.getparent()).localname != "rPh"
        ]
        for child in cell.findall("{*}is") + cell.findall("{*}v"):
            cell.remove(child)
        cell.set("t", "str")
        value = etree.SubElement(cell, etree.QName(etree.QName(cell).namespace, "v"))
        value.text = "".join(texts)
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True)


def _readable(content):
    """The Excel file, changed where the engine cannot read it. Raises when it is
    not an Excel file, or not a whole one."""
    with zipfile.ZipFile(io.BytesIO(content)) as book:
        parts = {name: book.read(name) for name in book.namelist()}
    parts["xl/workbook.xml"].decode()
    sheets = [
        name
        for name, part in parts.items()
        if name.startswith("xl/worksheets/") and INLINE in part
    ]
    if not sheets:
        return content
    for name in sheets:
        parts[name] = _texts_as_values(parts[name])
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as book:
        for name, part in parts.items():
            book.writestr(name, part)
    return out.getvalue()


class SpreadsheetSpreadsheet(models.Model):
    _inherit = "spreadsheet.spreadsheet"

    @api.model
    def create_document_from_attachment(self, attachment_ids):
        for attachment in self.env["ir.attachment"].browse(attachment_ids):
            content = attachment.raw or b""
            try:
                readable = _readable(content)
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
