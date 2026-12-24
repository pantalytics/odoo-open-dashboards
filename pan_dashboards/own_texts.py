# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Our Dutch must not go out over a name somebody gave."""

import polib

from odoo.tools import file_path

LANG = "nl_NL"


def keep(env):
    """Give a dashboard or report its own name as Dutch when that is not the one
    that was shipped and has no Dutch yet. What has none after this gets ours."""
    if not env["res.lang"]._get_code(LANG):
        return
    env.flush_all()
    for entry in polib.pofile(file_path("pan_dashboards/i18n/nl.po")):
        for place, _line in entry.occurrences:
            if place.startswith("model:") and not place.startswith("model:ir."):
                _keep(env, entry.msgid, *place.split(":", 2)[1:])
    env.invalidate_all()


def _keep(env, shipped, where, xml_id):
    record = env.ref(xml_id, raise_if_not_found=False)
    name = where.split(",")[1]
    if not record or record.with_context(lang="en_US")[name] in (False, shipped):
        return
    # Written past the ORM: with the same text it sees nothing to write.
    env.cr.execute(
        f'UPDATE "{record._table}" SET "{name}" = '
        f"""jsonb_build_object('{LANG}', "{name}"->'en_US') || "{name}" """
        f'WHERE id = %s AND "{name}" IS NOT NULL',
        [record.id],
    )
