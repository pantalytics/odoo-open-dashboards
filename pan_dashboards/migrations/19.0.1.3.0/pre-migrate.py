# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def migrate(cr, version):
    """Receivables and DSO are queries now, that know the day of the reader."""
    for table in ("pan_dashboards_receivable", "pan_dashboards_dso"):
        cr.execute(f"DROP VIEW IF EXISTS {table}")
