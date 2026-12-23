# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""An Excel file as another program writes it, and files that are none."""

import io
import zipfile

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
