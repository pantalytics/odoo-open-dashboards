# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    def action_pan_refresh_dashboards(self):
        result = self.env["spreadsheet.dashboard"].pan_refresh_dashboards()
        if result["problems"]:
            message = self.env._(
                "Some dashboards could not be made:\n%s", "\n".join(result["problems"])
            )
            kind = "warning"
        elif result["made"]:
            message = self.env._("Dashboards added: %s.", ", ".join(result["made"]))
            kind = "success"
        else:
            message = self.env._("Every installed app already has its dashboard.")
            kind = "info"
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": self.env._("Management dashboards"),
                "message": message,
                "type": kind,
                "sticky": False,
            },
        }
