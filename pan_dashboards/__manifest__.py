# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Dashboards Pro",
    "summary": "Management dashboards for Odoo Community: sales, cash and receivables, pipeline and helpdesk as editable spreadsheets, and a monthly management P&L",
    "version": "19.0.1.4.1",
    "category": "Productivity/Dashboard",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-dashboards",
    "description": """
<h3>Open source and community</h3>
<p>Open Dashboards is open source (LGPL-3). Discuss, report issues and contribute on GitHub:</p>
<ul>
<li><a href="https://github.com/pantalytics/odoo-open-dashboards" target="_blank">Repository</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-dashboards/issues" target="_blank">Issues</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-dashboards/discussions" target="_blank">Discussions</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-dashboards/pulls" target="_blank">Pull requests</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-dashboards/blob/19.0/CONTRIBUTING.md" target="_blank">CONTRIBUTING.md</a></li>
</ul>
""",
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
    "installable": True,
    "application": True,
}
