# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Who may edit a dashboard, and the changes made since its content was written."""

import base64
import json
from unittest.mock import patch

import psycopg2

from odoo import SUPERUSER_ID, api
from odoo.addons.pan_dashboards.models import spreadsheet_dashboard as module
from odoo.exceptions import AccessError
from odoo.sql_db import db_connect
from odoo.tests import HttpCase, new_test_user, tagged


def message(before, after, content="typed later"):
    return {
        "type": "REMOTE_REVISION",
        "version": 1,
        "clientId": "somebody",
        "serverRevisionId": before,
        "nextRevisionId": after,
        "commands": [
            {
                "type": "UPDATE_CELL",
                "sheetId": "s1",
                "col": 1,
                "row": 0,
                "content": content,
            }
        ],
    }


@tagged("post_install", "-at_install")
class TestChanges(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env,
            "pan_manager",
            groups="base.group_user,sales_team.group_sale_manager,spreadsheet_oca.group_user,"
            "spreadsheet_dashboard.group_dashboard_manager",
        )
        cls.reader = new_test_user(
            cls.env, "pan_reader", groups="base.group_user,spreadsheet_oca.group_user"
        )
        cls.other = new_test_user(
            cls.env, "pan_other", groups="base.group_user,spreadsheet_oca.group_user"
        )
        book = {
            "version": 1,
            "revisionId": "START_REVISION",
            "sheets": [{"id": "s1", "name": "Plan", "cells": {}}],
        }
        vals = {
            "name": "Plan",
            "spreadsheet_binary_data": base64.b64encode(json.dumps(book).encode()),
        }
        cls.sheet = cls.env["spreadsheet.spreadsheet"].create(
            dict(vals, owner_id=cls.manager.id, reader_ids=cls.reader.ids)
        )
        cls.dashboard = cls.env["spreadsheet.dashboard"].create(
            dict(
                vals,
                dashboard_group_id=cls.env.ref(
                    "pan_dashboards.dashboard_group_management"
                ).id,
            )
        )
        for record in (cls.sheet, cls.dashboard):
            record.with_user(cls.manager).send_spreadsheet_message(
                message("START_REVISION", "r1")
            )

    def changes(self, record, user):
        data = record.with_user(user).get_spreadsheet_data()
        return [m["nextRevisionId"] for m in data["revisions"]]

    def test_only_who_opens_the_spreadsheet_sees_its_changes(self):
        self.assertEqual(self.changes(self.sheet, self.manager), ["r1"])
        self.assertEqual(self.changes(self.sheet, self.reader), ["r1"])
        with self.assertRaises(AccessError):
            self.sheet.with_user(self.other).get_spreadsheet_data()
        for user in (self.manager, self.reader, self.other):
            Revision = self.env["spreadsheet.oca.revision"].with_user(user)
            self.assertFalse(Revision.search([]), user.login)
            with self.assertRaises(AccessError):
                self.sheet._pan_revisions().with_user(user).read(["commands"])

    def test_a_reader_changes_nothing(self):
        for record in (self.sheet, self.dashboard):
            with self.assertRaises(AccessError):
                record.with_user(self.reader).send_spreadsheet_message(
                    message("r1", "r2")
                )
            self.assertEqual(len(record._pan_revisions()), 1)
        moved = {"type": "CLIENT_LEFT", "clientId": "x", "version": 1}
        self.assertTrue(
            self.sheet.with_user(self.reader).send_spreadsheet_message(moved)
        )
        with self.assertRaises(AccessError):
            self.sheet.with_user(self.other).send_spreadsheet_message(moved)

    def test_dashboard_readers_get_the_changes(self):
        """An editor who closed the browser saved nothing: the changes are
        there, and a reader sees them."""
        self.authenticate("pan_reader", "pan_reader")
        url = f"/spreadsheet/dashboard/data/{self.dashboard.id}"
        body = self.url_open(url).json()
        self.assertEqual([m["nextRevisionId"] for m in body["revisions"]], ["r1"])
        self.assertEqual(body["revisions"][0]["serverRevisionId"], "START_REVISION")
        self.dashboard.with_user(self.manager).spreadsheet_raw = body["snapshot"]
        self.env.flush_all()
        self.assertEqual(self.url_open(url).json()["revisions"], [])

    def test_a_copy_has_the_changes_and_unlink_takes_them(self):
        for record in (self.sheet, self.dashboard):
            copy = record.with_user(self.manager).copy()
            self.assertEqual(self.changes(copy, self.manager), ["r1"])
            self.assertEqual(self.changes(record, self.manager), ["r1"])
            revisions = copy._pan_revisions()
            copy.unlink()
            self.assertFalse(revisions.exists())
            self.assertTrue(record._pan_revisions())

    def test_two_people_at_the_same_moment(self):
        """Both typed after r1. The second is not taken, so that the engine
        sends it again after the first; it is not kept beside it."""
        for record in (self.sheet, self.dashboard):
            mine = record.with_user(self.manager)
            self.assertTrue(mine.send_spreadsheet_message(message("r1", "a2")))
            self.assertFalse(mine.send_spreadsheet_message(message("r1", "b2")))
            self.assertFalse(mine.send_spreadsheet_message(message("gone", "c2")))
            self.assertTrue(mine.send_spreadsheet_message(message("a2", "b2")))
            self.assertEqual(self.changes(record, self.manager), ["r1", "a2", "b2"])

    def test_two_requests_wait_for_each_other(self):
        """Neither sees the other's row, so the spreadsheet itself is taken."""
        dashboard = self.env.ref("pan_dashboards.dashboard_sales").id
        with (
            db_connect(self.env.cr.dbname).cursor() as one,
            db_connect(self.env.cr.dbname).cursor() as two,
        ):
            first, second = (
                api.Environment(cr, SUPERUSER_ID, {})["spreadsheet.dashboard"].browse(
                    dashboard
                )
                for cr in (one, two)
            )
            base = first._pan_base()
            self.assertTrue(first.send_spreadsheet_message(message(base, "a1")))
            two.execute("SET LOCAL lock_timeout = '300ms'")
            with self.assertRaises(psycopg2.errors.LockNotAvailable):
                second.send_spreadsheet_message(message(base, "b1"))
            two.rollback()
            one.rollback()

    def finished(self, before, after):
        book = dict(self.sheet.spreadsheet_raw, revisionId=after)
        return {
            "type": "SNAPSHOT",
            "version": 1,
            "serverRevisionId": before,
            "nextRevisionId": after,
            "data": book,
        }

    def test_the_last_to_leave_writes_the_content(self):
        for record in (self.sheet, self.dashboard):
            mine = record.with_user(self.manager)
            sent = []
            with patch.object(
                type(record), "_bus_send", lambda _self, _t, msg, **_k: sent.append(msg)
            ):
                # Somebody typed a2, which this one did not get: all stays.
                mine.send_spreadsheet_message(message("r1", "a2"))
                old = record.spreadsheet_raw
                self.assertFalse(
                    mine.send_spreadsheet_message(self.finished("r1", "s1"))
                )
                self.assertEqual(record.spreadsheet_raw, old)
                self.assertEqual(self.changes(record, self.manager), ["r1", "a2"])
                sent.clear()
                self.assertTrue(
                    mine.send_spreadsheet_message(self.finished("a2", "s2"))
                )
            self.assertEqual(
                [(m["type"], m["serverRevisionId"], m["nextRevisionId"]) for m in sent],
                [("SNAPSHOT_CREATED", "a2", "s2")],
                "who is still there goes on from it, without the old undo steps",
            )
            self.assertEqual(record.spreadsheet_raw["revisionId"], "s2")
            self.assertFalse(record._pan_changes())
            # An undo that was on its way when the rows went is not taken.
            undo = dict(message("a2", "u1"), type="REVISION_UNDONE")
            undo.update(undoneRevisionId="a2")
            self.assertFalse(mine.send_spreadsheet_message(undo))
            self.assertTrue(mine.send_spreadsheet_message(message("s2", "a3")))
            self.assertEqual(self.changes(record, self.manager), ["a3"])

    def test_only_changes_that_follow_the_content(self):
        """Rows of before this module: a finished spreadsheet kept as a
        change, and a change nobody can place."""
        for kind, before, after in (
            ("SNAPSHOT", "r1", "s1"),
            ("REMOTE_REVISION", "gone", "x"),
        ):
            self.sheet._pan_revisions()[0].copy(
                {"type": kind, "server_revision_id": before, "next_revision_id": after}
            )
        self.assertEqual(len(self.sheet._pan_revisions()), 3)
        self.assertEqual(self.changes(self.sheet, self.reader), ["r1"])
        copy = self.sheet.with_user(self.manager).copy()
        self.assertEqual(copy._pan_revisions().mapped("next_revision_id"), ["r1"])
        self.assertTrue(
            self.sheet.with_user(self.manager).send_spreadsheet_message(
                message("r1", "a2")
            )
        )

    def test_an_undo_of_a_change_that_is_gone(self):
        """The engine stops on it, and then nobody can open the spreadsheet."""
        for record in (self.sheet, self.dashboard):
            at = "r1"
            for kind, target in (
                ("undone", "gone"),  # e2: nothing to undo
                ("redone", "gone"),  # e3
                ("undone", "e2"),  # e4: undoes e2, which is there and does nothing
                ("undone", "r1"),  # e5
                ("redone", "r1"),  # e6
                ("undone", "e9"),  # e7: comes later
                (None, None),  # e8
                (None, None),  # e9
            ):
                step = message(at, f"e{int(at[1:]) + 1}")
                if kind:
                    del step["commands"]
                    step["type"] = f"REVISION_{kind.upper()}"
                    step[f"{kind}RevisionId"] = target
                self.assertTrue(
                    record.with_user(self.manager).send_spreadsheet_message(step)
                )
                at = step["nextRevisionId"]
            data = record.with_user(self.manager).get_spreadsheet_data()["revisions"]
            self.assertEqual(
                [m["nextRevisionId"] for m in data],
                ["r1", *(f"e{i}" for i in range(2, 10))],
            )
            for before, after in zip(data, data[1:]):
                self.assertEqual(after["serverRevisionId"], before["nextRevisionId"])
            kinds = {m["nextRevisionId"]: m["type"] for m in data}
            for gone in ("e2", "e3", "e7"):
                self.assertEqual(kinds[gone], "REMOTE_REVISION")
            self.assertEqual([m["commands"] for m in data[1:3]], [[], []])
            self.assertEqual(
                [kinds[k] for k in ("e4", "e5", "e6")],
                ["REVISION_UNDONE", "REVISION_UNDONE", "REVISION_REDONE"],
            )
            self.assertEqual(data[3]["undoneRevisionId"], "e2")
            if record == self.sheet:
                read = record.with_user(self.reader).get_spreadsheet_data()
                self.assertEqual(read["revisions"], data)
            else:
                self.authenticate("pan_reader", "pan_reader")
                url = f"/spreadsheet/dashboard/data/{record.id}"
                self.assertEqual(self.url_open(url).json()["revisions"], data)

    def test_an_editor_who_missed_something(self):
        """Its changes are sent again after what it gets here, so that has to
        be everything since the last thing it had, its own changes too."""
        for record in (self.sheet, self.dashboard):
            mine = record.with_user(self.manager)

            def missed(after, mine=mine):
                found = mine.pan_changes_since(after)
                return found and [(m["type"], m["nextRevisionId"]) for m in found]

            change = "REMOTE_REVISION"
            self.assertEqual(missed("r1"), [])
            self.assertEqual(missed("START_REVISION"), [(change, "r1")])
            self.assertIs(mine.pan_changes_since("gone"), False)
            self.assertTrue(mine.send_spreadsheet_message(message("r1", "a2")))
            self.assertEqual(mine.pan_changes_since("r1")[0]["clientId"], "somebody")
            # The last colleague left: a finished spreadsheet, and new changes.
            self.assertTrue(mine.send_spreadsheet_message(self.finished("a2", "s3")))
            self.assertTrue(mine.send_spreadsheet_message(message("s3", "a4")))
            self.assertEqual(self.changes(record, self.manager), ["a4"])
            self.assertEqual(
                missed("r1"),
                [(change, "a2"), ("SNAPSHOT_CREATED", "s3"), (change, "a4")],
            )
            self.assertEqual(missed("s3"), [(change, "a4")])
            # Not in a copy, and gone after the next time.
            copy = mine.copy()
            self.assertEqual(copy._pan_revisions().mapped("next_revision_id"), ["a4"])
            self.assertTrue(mine.send_spreadsheet_message(self.finished("a4", "s5")))
            self.assertIs(mine.pan_changes_since("r1"), False)
            self.assertEqual(missed("s3"), [(change, "a4"), ("SNAPSHOT_CREATED", "s5")])
            # Other content was put in: nothing follows what an editor had.
            book = dict(record.spreadsheet_raw, revisionId="other")
            record.spreadsheet_raw = book
            self.assertFalse(record._pan_revisions())
            self.assertIs(mine.pan_changes_since("a4"), False)
        with self.assertRaises(AccessError):
            self.sheet.with_user(self.reader).pan_changes_since("other")

    def test_other_content_has_no_old_changes(self):
        book = dict(self.sheet.spreadsheet_raw, revisionId="other")
        text = json.dumps(book)
        for record, vals in (
            (self.sheet, {"spreadsheet_raw": book}),
            (
                self.sheet,
                {"spreadsheet_binary_data": base64.b64encode(text.encode())},
            ),
            (self.dashboard, {"spreadsheet_data": text}),
        ):
            for user in (self.manager, self.env.user):
                mine = record.with_user(user)
                self.assertTrue(
                    mine.send_spreadsheet_message(message(mine._pan_base(), "n1"))
                    or record._pan_revisions()
                )
                mine.write(vals)
                self.assertEqual(record.spreadsheet_raw["revisionId"], "other")
                self.assertFalse(record._pan_revisions(), list(vals))

    def test_a_dashboard_from_a_spreadsheet_has_the_changes(self):
        wizard = (
            self.env["spreadsheet.to.dashboard"]
            .with_user(self.manager)
            .create(
                {
                    "spreadsheet_id": self.sheet.id,
                    "dashboard_group_id": self.dashboard.dashboard_group_id.id,
                }
            )
        )
        made = wizard.create_dashboard()["params"]["dashboard_id"]
        made = self.env["spreadsheet.dashboard"].browse(made)
        self.assertEqual(self.changes(made, self.manager), ["r1"])
        self.assertEqual(self.changes(self.sheet, self.manager), ["r1"])

    def test_a_dashboard_manager_may_edit(self):
        """Not an administrator: may not read external ids, may edit."""
        Dashboard = self.env["spreadsheet.dashboard"]
        self.assertTrue(self.dashboard.with_user(self.manager).can_edit)
        # Two external ids, one that an upgrade writes: not edited.
        self.env["ir.model.data"].create(
            [
                {
                    "module": m,
                    "name": "pan_two",
                    "model": Dashboard._name,
                    "res_id": self.dashboard.id,
                    "noupdate": m == "sale",
                }
                for m in ("sale", "account")
            ]
        )
        self.env.invalidate_all()
        self.assertFalse(self.dashboard.with_user(self.manager).can_edit)
        for value in (True, False):
            found = Dashboard.with_user(self.manager).search([("can_edit", "=", value)])
            self.assertEqual(self.dashboard in found, not value)
        arch = Dashboard.with_user(self.manager).get_view(
            self.env.ref("spreadsheet_dashboard.spreadsheet_dashboard_view_list").id
        )["arch"]
        self.assertIn('name="open_spreadsheet"', arch)
        self.assertIn('name="copy"', arch)
        arch = Dashboard.with_user(self.reader).get_view(
            self.env.ref("spreadsheet_dashboard.spreadsheet_dashboard_view_list").id
        )["arch"]
        self.assertNotIn('name="open_spreadsheet"', arch)

    def test_shared_spreadsheets_are_in_the_list(self):
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "spreadsheet_oca.spreadsheet_spreadsheet_act_window"
        )
        self.assertNotIn("search_default", str(action["context"]))

    def test_odoo_starts_with_a_dashboard_nobody_can_read(self):
        """A link typed wrong, or a pivot without its model, in a dashboard
        somebody edited."""
        sales = self.env.ref("pan_dashboards.dashboard_sales")
        crm = self.env.ref("pan_dashboards.dashboard_crm")
        real = module.models_of
        file = self.env["ir.attachment"].search(
            [
                ("res_model", "=", sales._name),
                ("res_id", "=", sales.id),
                ("res_field", "=", "spreadsheet_binary_data"),
            ]
        )
        for broken in (
            {"sheets": [{"id": "a", "cells": {"A1": "[x](odoo://view/{no json)"}}]},
            {"pivots": {"1": {"type": "ODOO"}}},
            {"sheets": None},
        ):
            # Straight in the file: only under test does Odoo refuse to save it.
            file.raw = json.dumps(broken).encode()
            self.env.invalidate_all()
            crm.is_published = True

            def crm_gone(data):
                return {f"{m}.gone" if m == "crm.lead" else m for m in real(data)}

            with (
                patch.object(module, "models_of", crm_gone),
                self.assertLogs(module.__name__, "WARNING"),
            ):
                self.env["spreadsheet.dashboard"]._register_hook()
            self.assertTrue(sales.is_published)
            self.assertFalse(crm.is_published, "the others are still looked at")
