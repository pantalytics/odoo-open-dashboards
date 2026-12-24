# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import hashlib

from odoo import api, models

OURS = "pan_dashboards,static/description/icon.png"
THEIRS = "spreadsheet_dashboard,static/description/icon.png"
# The sha256 of every icon.png we shipped, the one of now last.
PICTURES = (
    "c3ce85946db07658157e9a2b1b63cfe3052844fa4917029d2d8f2b7be63026e8",
    "83478fa5f12b6e7cc45a46e5df7d92b83bd6e773186fd248aed8405943152b54",
)


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _pan_dashboards_icon(self):
        """Our icon in the menu, if the menu is still there. Odoo keeps a copy of the
        picture, so an older one of ours is replaced too. What somebody chose or
        uploaded stays."""
        menu = self.env.ref(
            "spreadsheet_dashboard.spreadsheet_dashboard_menu_root",
            raise_if_not_found=False,
        )
        if menu and menu._pan_dashboards_picture() in ("theirs", "old"):
            menu.web_icon = OURS

    def _pan_dashboards_picture(self):
        """Whose picture the menu shows: "theirs", "old" or "ours", else False."""
        stored = base64.b64decode(self.web_icon_data or b"")
        if self.web_icon == THEIRS:
            icon = base64.b64decode(self._compute_web_icon_data(THEIRS) or b"")
            return stored in (b"", icon) and "theirs"
        if self.web_icon == OURS:
            picture = hashlib.sha256(stored).hexdigest()
            if picture in PICTURES:
                return "ours" if picture == PICTURES[-1] else "old"
        return False
