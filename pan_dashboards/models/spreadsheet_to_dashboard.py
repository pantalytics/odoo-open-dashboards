# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class SpreadsheetToDashboard(models.TransientModel):
    _inherit = "spreadsheet.to.dashboard"

    def create_dashboard(self):
        """The dashboard has the changes made since the content was written too."""
        action = super().create_dashboard()
        dashboard = self.env["spreadsheet.dashboard"].browse(
            action["params"]["dashboard_id"]
        )
        self.spreadsheet_id._pan_copy_changes(dashboard)
        return action
