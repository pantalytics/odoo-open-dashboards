# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def migrate(cr, version):
    """From here on an upgrade leaves these as somebody made them."""
    cr.execute(
        """
        UPDATE ir_model_data SET noupdate = true
         WHERE module = 'pan_dashboards'
           AND name IN ('dashboard_group_management',
                        'pan_dashboards_receivable_action',
                        'pan_dashboards_receivable_menu')
        """
    )
