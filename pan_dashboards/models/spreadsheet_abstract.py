# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The changes made to a spreadsheet since its content was last written.

Every change an editor makes is a row of `spreadsheet.oca.revision` at once:
it names the change before it and itself. The content and its rows together
are the spreadsheet, for editors, for readers of a dashboard and for a copy.

- A change is only taken when it follows the last one. If not, somebody else
  was first: their change is on its way, and the engine sends this one again
  after it.
- The last editor to leave sends the finished spreadsheet (SNAPSHOT). It
  becomes the content, for which the engine has a message of its own
  (SNAPSHOT_CREATED): whoever is still there goes on from it, and can no
  longer undo what was changed before it.
- The rows up to that message stay until the next one. Nobody opens the
  spreadsheet with them: they are for an editor whose connection was away,
  who asks what came after the last change it had (`pan_changes_since`).
- A row says what is in a cell, so only people who may open the spreadsheet
  get it (`security/ir_rule.xml` closes the model itself).
"""

import json

from odoo import models
from odoo.tools import SQL

CONTENT = {"spreadsheet_raw", "spreadsheet_binary_data", "spreadsheet_data"}
HISTORY = ("REVISION_UNDONE", "REVISION_REDONE")
CHANGES = ("REMOTE_REVISION", *HISTORY)
FINISHED = "SNAPSHOT_CREATED"
STEPS = (*CHANGES, FINISHED)
START = "START_REVISION"


class SpreadsheetAbstract(models.AbstractModel):
    _inherit = "spreadsheet.abstract"

    def _pan_revisions(self, *domain, limit=None):
        mine = [("model", "=", self._name), ("res_id", "in", self.ids), *domain]
        Revision = self.env["spreadsheet.oca.revision"].sudo()
        return Revision.search(mine, order="id", limit=limit)

    def _pan_base(self):
        """The change the content was written after."""
        return (self.spreadsheet_raw or {}).get("revisionId") or START

    def _pan_changes(self, since=None):
        """The rows that follow the content (or `since`), each the one before it."""
        self.ensure_one()
        self.check_access("read")
        rows = self._pan_revisions(("type", "in", STEPS))
        after = {}
        for row in rows:
            after.setdefault(row.server_revision_id, row)
        changes, at = rows.browse(), (since or self._pan_base()) if rows else None
        while at in after:
            row = after.pop(at)
            changes += row
            at = row.next_revision_id
        return changes

    def _pan_messages(self, changes=None, known=()):
        """The changes after the content, as the spreadsheet engine reads them.

        The engine stops on an undo or redo of a change it does not have, and
        then nobody can open the spreadsheet. Such a row becomes a change of
        nothing: what came after it still follows it, and may undo it in turn.
        """
        messages, known = [], set(known)
        for row in self._pan_changes() if changes is None else changes:
            message = json.loads(row.commands)
            target = message.get("undoneRevisionId") or message.get("redoneRevisionId")
            if row.type in HISTORY and target not in known:
                version = message.get("version")
                message = {
                    "type": "REMOTE_REVISION",
                    "version": version,
                    "commands": [],
                }
            message["nextRevisionId"] = row.next_revision_id
            message["serverRevisionId"] = row.server_revision_id
            known.add(row.next_revision_id)
            messages.append(message)
        return messages

    def pan_changes_since(self, revision):
        """What an editor missed who has everything up to `revision`, or False
        when the spreadsheet does not follow from that any more."""
        self.check_access("write")
        changes = self._pan_changes(since=revision)
        if not self._pan_is_last(changes[-1:].next_revision_id or revision):
            return False
        before = self._pan_revisions(("type", "in", STEPS)) - changes
        messages = self._pan_messages(changes, before.mapped("next_revision_id"))
        # So that the editor knows its own.
        for row, message in zip(changes, messages):
            message["clientId"] = row.client_id
        return messages

    def _pan_copy_changes(self, new):
        for row in self._pan_changes():
            row.copy({"model": new._name, "res_id": new.id})

    def _pan_one_at_a_time(self):
        """Of two requests that change a spreadsheet at the same moment, the
        second fails here and Odoo runs it again, after the first."""
        if self.ids:
            self.env.cr.execute(
                SQL(
                    "UPDATE %s SET write_date = write_date WHERE id IN %s",
                    SQL.identifier(self._table),
                    tuple(self.ids),
                ),
                log_exceptions=False,
            )

    def _pan_is_last(self, revision):
        """Whether nothing was changed after `revision`."""

        def change(field):
            return self._pan_revisions(
                ("type", "in", STEPS), (field, "=", revision), limit=1
            )

        return not change("server_revision_id") and bool(
            change("next_revision_id") or revision == self._pan_base()
        )

    def get_spreadsheet_data(self):
        self.check_access("read")
        return dict(super().get_spreadsheet_data(), revisions=self._pan_messages())

    def send_spreadsheet_message(self, message, access_token=None):
        self.ensure_one()
        # The same checks as spreadsheet_oca, before it writes as superuser.
        moves = str(message.get("type")).startswith("CLIENT_")
        self.check_access("read" if moves else "write")
        if not moves:
            self._pan_one_at_a_time()
            if not self._pan_is_last(message.get("serverRevisionId")):
                return False
        if message["type"] == "SNAPSHOT":
            kept = self._pan_changes().copy_data()
            self.write({"spreadsheet_raw": message["data"]})
            created = {"type": FINISHED, "version": message.get("version")}
            kept.append(
                {
                    "model": self._name,
                    "res_id": self.id,
                    "type": FINISHED,
                    "server_revision_id": message["serverRevisionId"],
                    "next_revision_id": message["nextRevisionId"],
                    "commands": json.dumps(created),
                }
            )
            self._pan_revisions().create(kept)
            created.update(
                serverRevisionId=message["serverRevisionId"],
                nextRevisionId=message["nextRevisionId"],
                id=self.id,
            )
            self._bus_send("notification", created, subchannel="spreadsheet_oca")
            return True
        return super(SpreadsheetAbstract, self.sudo()).send_spreadsheet_message(
            message, access_token
        )

    def write(self, vals):
        if not CONTENT & set(vals):
            return super().write(vals)
        # Other content: the changes were made to what is not there any more.
        self._pan_one_at_a_time()
        res = super().write(vals)
        self._pan_revisions().unlink()
        return res

    def unlink(self):
        revisions = self._pan_revisions()
        res = super().unlink()
        revisions.unlink()
        return res

    def copy(self, default=None):
        copies = super().copy(default)
        if not CONTENT & set(default or {}):
            for old, new in zip(self, copies):
                old._pan_copy_changes(new)
        return copies
