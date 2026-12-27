# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Dashboards Pro",
    "summary": "Management dashboards for Odoo Community, one for each app you have, as editable spreadsheets, and a monthly management P&L",
    "version": "19.0.1.5.0",
    "category": "Productivity/Dashboard",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-dashboards",
    "license": "LGPL-3",
    "depends": [
        "account",
        "base_setup",
        "spreadsheet_dashboard_oca",
        "mis_builder",
    ],
    "data": [
        "security/ir.model.access.csv",
        "security/ir_rule.xml",
        "data/dashboard_group.xml",
        "data/mis_management_pl.xml",
        "data/mis_cash_receivables.xml",
        "views/res_config_settings_views.xml",
        "views/receivable_views.xml",
        "views/finance_views.xml",
        "views/spreadsheet_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "spreadsheet.o_spreadsheet": [
            "pan_dashboards/static/src/bundle/*.esm.js",
        ],
        "spreadsheet.assets_print": [
            "pan_dashboards/static/src/print/*.scss",
        ],
    },
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "application": True,
}
