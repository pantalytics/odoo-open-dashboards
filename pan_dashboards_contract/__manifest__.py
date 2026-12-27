# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Dashboards Pro: Contracts",
    "summary": "The recurring revenue of OCA contracts, for the Contracts dashboard",
    "version": "19.0.1.0.0",
    "category": "Productivity/Dashboard",
    "author": "Pantalytics",
    "website": "https://github.com/pantalytics/odoo-open-dashboards",
    "license": "LGPL-3",
    "depends": ["pan_dashboards", "contract"],
    "data": [
        "security/ir.model.access.csv",
        "security/ir_rule.xml",
        "views/recurring_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
