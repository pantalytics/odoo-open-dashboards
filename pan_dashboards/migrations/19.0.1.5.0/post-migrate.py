# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api

# receivables_dashboard.json as 19.0.1.4.0 and 19.0.1.4.1 shipped it (sha256).
SHIPPED = {"f48719bda54dad848143f490df31fafd5e689aead71b84ffa4e1b41feee377b3"}


def migrate(cr, version):
    """Cards that open their records, for a dashboard nobody changed. And the part for
    contracts: Odoo installs a new module by itself with an install, not an update."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["spreadsheet.dashboard"]._pan_update_untouched(SHIPPED)
    glue = env["ir.module.module"].search([("name", "=", "pan_dashboards_contract")])
    if glue.state == "uninstalled" and all(
        needed.state in ("installed", "to upgrade") for needed in glue.dependencies_id
    ):
        glue.button_install()
