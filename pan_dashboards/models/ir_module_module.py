# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models

EDIT = ("arch_db", "Bewerking", {"Edit": "Bewerken"})
WINDOW = ("name", "Importeer draaipunt", "Toevoegen aan spreadsheet")
# Dutch of spreadsheet_oca that is wrong on a button and above a window: record, field,
# the word there and ours.
WRONG_DUTCH = {
    "spreadsheet_spreadsheet_form_view": EDIT,
    "spreadsheet_spreadsheet_kanban_view": EDIT,
    "spreadsheet_spreadsheet_tree_view": EDIT,
    "spreadsheet_spreadsheet_import_act_window": WINDOW,
}


class IrModuleModule(models.Model):
    _inherit = "ir.module.module"

    @api.model
    def _load_module_terms(self, modules, langs, overwrite=False):
        """Our file i18n_extra/nl.po only fills in what has no Dutch."""
        res = super()._load_module_terms(modules, langs, overwrite=overwrite)
        if "nl_NL" in langs:
            for name, (field, wrong, right) in WRONG_DUTCH.items():
                xml_id = f"spreadsheet_oca.{name}"
                record = self.env.ref(xml_id, raise_if_not_found=False)
                if record and wrong in record.with_context(lang="nl_NL")[field]:
                    record.update_field_translations(field, {"nl_NL": right})
        return res
