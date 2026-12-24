# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api
from odoo.addons.pan_dashboards import own_texts

# The files as 19.0.1.3.0 shipped them (sha256).
SHIPPED = {
    "5d451547431be5da8065ce0184464da55b5bc16e0747b9a13efb9d373f1aaf21",
    "b928f7cf4efc3cf14222b46026557e9d5b21e05cc586ba0e9a074b5042413662",
    "5ece8a6ecee4b60cd3f609411e23645d60b574a614bb5d62fbff55c228258c24",
    "7b4dece7854af6d0e71eed30e42837d50766c7f21a8e5f0044a688f0ab4a85e2",
    "bccd445fe13cf3621a4f11f4d8549354b65b7a06c05b36ce9a03a0fc334ad7d8",
}


def migrate(cr, version):
    """Texts Odoo can translate, for dashboards nobody changed. The Dutch itself comes
    in after this, for names that have none."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    own_texts.keep(env)
    env["spreadsheet.dashboard"]._pan_update_untouched(SHIPPED)
