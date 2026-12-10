# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    def action_pan_refresh_dashboards(self):
        result = self.env["spreadsheet.dashboard"].pan_refresh_dashboards()
        if result["not_made"]:
            # The detail (files, fields) is in the server log, not on screen.
            message = self.env._(
                "Not made: %s. The app installed for it is not the one this "
                "dashboard is built for.",
                ", ".join(result["not_made"]),
            )
            if result["made"]:
                message += " " + self.env._(
                    "Dashboards added: %s.", ", ".join(result["made"])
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
