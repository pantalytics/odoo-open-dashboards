# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api

# The files of data/dashboards as 19.0.1.4.0 and 19.0.1.4.1 shipped them (sha256):
# sales, receivables, crm, helpdesk, helpdesk_sla.
SHIPPED = {
    "ae7ecb309c32c2f66ab34c5c0a924c54876fa80ffbe78300bf4116704105b791",
    "f48719bda54dad848143f490df31fafd5e689aead71b84ffa4e1b41feee377b3",
    "78459f1f13c1ec36ae443a38e884fa39a77f136540aba363b5c5fe9aef12c219",
    "b67923cb036504aa41ec876ed927a35c336f6033b6bc28436e287937789c40ac",
    "82069feefeb17d82a60f4517483c2839512a19a61a0e3a17a1004bf339e0ce8c",
}


def migrate(cr, version):
    """Titles that stand once, columns that say what is in them and cards that open
    their records, for a dashboard nobody changed. And the part for
    contracts: Odoo installs a new module by itself with an install, not an update."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["spreadsheet.dashboard"]._pan_update_untouched(SHIPPED)
    glue = env["ir.module.module"].search([("name", "=", "pan_dashboards_contract")])
    if glue.state == "uninstalled" and all(
        needed.state in ("installed", "to upgrade") for needed in glue.dependencies_id
    ):
        glue.button_install()
