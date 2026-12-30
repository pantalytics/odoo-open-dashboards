# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api

# The files as 19.0.1.0.0 to 19.0.1.2.1 shipped them (sha256).
SHIPPED = {
    "1adc84f2bd69734da143fb09fa8e9108f1e811ae4eb757643c89f6fef940c54e",
    "785e2503e7bcfec31bb9af68cab868ee32ab17eed2ef16d4ca2c057c51ff51dc",
    "a523cb0ca194675f97fdabc6f0236b16184172d8aea238ceafd4d5546e8d1753",
    "4321b52c144d02cc03fe81a63f99ac8e3c3a6f82af7991f9f8ad301ef72e661f",
    "3420e1fa5f42fc5b5dd0c1c770a57a21d4a98ef4fcb9d26e62274b58c9c08ee6",
}


def migrate(cr, version):
    """The new layout for dashboards nobody changed."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["spreadsheet.dashboard"]._pan_update_untouched(SHIPPED)
