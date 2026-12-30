# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""An Excel file as another program writes it, and files that are none."""

import io
import zipfile
from unittest.mock import patch

from lxml import etree

from odoo.addons.pan_dashboards.models import spreadsheet_spreadsheet
from odoo.exceptions import UserError
from odoo.service.model import call_kw
from odoo.tests import TransactionCase, tagged

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
SHEET = f"""<?xml version="1.0"?>
<worksheet xmlns="{MAIN}"><sheetData><row r="1">
<c r="A1" t="inlineStr"><is><t>b\u00fcro &amp; co</t></is></c>
<c r="B1" t="inlineStr"><is><r><t>two </t></r><r><t>parts</t></r></is></c>
<c r="C1"><v>2</v></c></row></sheetData></worksheet>"""


def book(**parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as file:
        for name, part in parts.items():
            file.writestr(name, part)
    return out.getvalue()


@tagged("post_install", "-at_install")
class TestUpload(TransactionCase):
    def upload(self, content, name="figures.xlsx"):
        attachment = self.env["ir.attachment"].create({"name": name, "raw": content})
        Spreadsheet = self.env["spreadsheet.spreadsheet"]
        # As the button Upload does.
        method = "create_document_from_attachment"
        action = call_kw(Spreadsheet, method, ["", attachment.ids], {})
        return Spreadsheet.browse(action["res_id"])

    def test_texts_in_the_cells(self):
        sheet = self.upload(
            book(**{"xl/workbook.xml": "<a/>", "xl/worksheets/sheet1.xml": SHEET})
        )
        self.assertEqual(sheet.name, "figures.xlsx")
        text = sheet.spreadsheet_raw["xl/worksheets/sheet1.xml"]
        self.assertIn('<c r="A1" t="str"><v>b\u00fcro &amp; co</v></c>', text)
        self.assertIn('<c r="B1" t="str"><v>two parts</v></c>', text)
        self.assertIn('<c r="C1"><v>2</v></c>', text)

    def test_texts_that_look_like_something_else(self):
        """00123 stays 00123: a text in the file is a text in the spreadsheet."""
        wanted = {
            "00123": '"00123"',
            "=1+1": '"=1+1"',
            "12E5": '"12E5"',
            "10-12": '"1"&"0"&"-"&"1"&"2"',
            "TRUE": '"TRUE"',
            "0612345678": '"0612345678"',
            '="a"': '"="&CHAR(34)&"a"&CHAR(34)',
            "3:30 PM": '"3"&":"&"3"&"0"&" "&"P"&"M"',
            "12 Months": None,
            "plain": None,
        }

        def escaped(text):
            return text.replace("&", "&amp;").replace('"', "&quot;")

        items = "".join(f"<si><t>{escaped(t)}</t></si>" for t in wanted)
        n = len(wanted)
        cells = "".join(
            f'<c r="A{i + 1}" t="s"><v>{i}</v></c>'
            f'<c r="B{i + 1}" t="inlineStr"><is><t>{escaped(text)}</t></is></c>'
            f'<c r="C{i + 1}" t="str"><v>{escaped(text)}</v></c>'
            for i, text in enumerate(wanted)
        )
        cells += f'<c r="D1"><v>123</v></c><c r="D2" t="str"><f>A1</f><v>{n}</v></c>'
        cells += '<c r="D3" t="s"><v>0</v></c>'
        sheet = self.upload(
            book(
                **{
                    "xl/workbook.xml": "<a/>",
                    "xl/sharedStrings.xml": f'<sst xmlns="{MAIN}">{items}</sst>',
                    "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{MAIN}"><sheetData>'
                    f'<row r="1">{cells}</row></sheetData><hyperlinks>'
                    '<hyperlink ref="D3"/></hyperlinks></worksheet>',
                }
            )
        )
        root = etree.fromstring(
            sheet.spreadsheet_raw["xl/worksheets/sheet1.xml"].encode()
        )
        found = {
            cell.get("r"): (
                cell.get("t"),
                cell.findtext("{*}f"),
                cell.findtext("{*}v"),
            )
            for cell in root.iterfind(".//{*}c")
        }
        for i, (text, formula) in enumerate(wanted.items()):
            for column in "ABC":
                with self.subTest(text, column=column):
                    cell = found[f"{column}{i + 1}"]
                    if formula is None and column == "A":
                        self.assertEqual(cell, ("s", None, str(i)))
                    else:
                        self.assertEqual(cell, ("str", formula, text))
        self.assertEqual(found["D1"], (None, None, "123"))
        self.assertEqual(found["D2"], ("str", "A1", str(n)))
        self.assertEqual(found["D3"], ("str", None, "00123"))

    def test_too_big_unpacked(self):
        content = book(**{"xl/workbook.xml": "<a/>", "xl/media/a.png": "0" * 5000})
        with (
            patch.object(spreadsheet_spreadsheet, "MAX_SIZE", 4000),
            self.assertRaisesRegex(UserError, "figures.xlsx is too big"),
        ):
            self.upload(content)
        self.assertTrue(self.upload(content))

    def test_not_an_excel_file(self):
        whole = book(**{"xl/workbook.xml": "<a/>" * 500})
        for name, content in {
            "empty.xlsx": b"",
            "text.xlsx": b"no spreadsheet",
            "half.xlsx": whole[: len(whole) // 2],
            "letter.xlsx": book(**{"word/document.xml": "<a/>"}),
        }.items():
            with self.subTest(name), self.assertRaisesRegex(UserError, name):
                self.upload(content, name)
