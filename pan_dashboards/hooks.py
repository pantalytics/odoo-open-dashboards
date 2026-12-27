# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from .models.spreadsheet_dashboard import CREATED_PARAM, FAILED_PARAM, HIDDEN_PARAM


def post_init_hook(env):
    """Make the dashboards of the apps that are installed now. An app
    installed later gets its dashboard when the registry reloads
    (`spreadsheet.dashboard._register_hook`)."""
    env["spreadsheet.dashboard"]._pan_create_dashboards()


def uninstall_hook(env):
    """Forget which dashboards were made, so installing again makes all of them, also
    those of a part that loads after this module (pan_dashboards_contract)."""
    keys = [CREATED_PARAM, FAILED_PARAM, HIDDEN_PARAM]
    env["ir.config_parameter"].sudo().search([("key", "in", keys)]).unlink()
