# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import polib

from odoo.tests import TransactionCase, tagged
from odoo.tools import file_path
from odoo.tools.translate import TranslationModuleReader

MODULE = "pan_dashboards_contract"


@tagged("post_install", "-at_install")
class TestDutch(TransactionCase):
    def test_every_string_of_ours_has_dutch(self):
        dutch = {e.msgid: e for e in polib.pofile(file_path(f"{MODULE}/i18n/nl.po"))}
        terms = [r[4] for r in TranslationModuleReader(self.env.cr, modules=[MODULE])]
        self.assertTrue(terms)
        missing = {t for t in terms if t not in dutch or not dutch[t].msgstr}
        self.assertFalse(missing)
