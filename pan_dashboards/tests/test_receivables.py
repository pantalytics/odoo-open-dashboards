# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from datetime import date, timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged
from odoo.tools import SQL


@tagged("post_install", "-at_install")
class TestReceivables(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env.user)
        cls.customer = cls.env["res.partner"].create(
            {"name": "Customer with a contact", "is_company": True}
        )
        cls.contact = cls.env["res.partner"].create(
            {"name": "Their buyer", "parent_id": cls.customer.id}
        )

    def invoice(
        self,
        amount,
        days_late,
        partner=None,
        move_type="out_invoice",
        invoice_days_ago=None,
    ):
        due = self.today - timedelta(days=days_late)
        return self._create_invoice_one_line(
            move_type=move_type,
            price_unit=amount,
            tax_ids=[],
            partner_id=(partner or self.contact).id,
            invoice_date=self.today
            - timedelta(
                days=invoice_days_ago
                if invoice_days_ago is not None
                else max(days_late, 0) + 10
            ),
            invoice_date_due=due,
            invoice_payment_term_id=False,
            post=True,
        )

    def rows(self, move):
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env["pan.dashboards.receivable"].search([("move_id", "=", move.id)])

    def test_age_buckets(self):
        cases = [
            (-5, "not_due", 0),
            (0, "not_due", 0),
            (1, "1_30", 1),
            (30, "1_30", 30),
            (45, "31_60", 45),
            (61, "61_90", 61),
            (120, "over_90", 120),
        ]
        for days_late, bucket, shown in cases:
            with self.subTest(days_late=days_late):
                row = self.rows(self.invoice(100, days_late))
                self.assertEqual(len(row), 1)
                self.assertEqual(row.age_bucket, bucket)
                self.assertEqual(row.days_overdue, shown)
                self.assertEqual(row.amount_residual, 100)
                self.assertEqual(row.amount_overdue, 100 if bucket != "not_due" else 0)
                self.assertEqual(row.date_due, self.today - timedelta(days=days_late))

    def test_ages_from_young_to_old(self):
        for days_late in (120, 61, 45, 1, -5):
            self.invoice(100, days_late)
        self.env.flush_all()
        Receivable = self.env["pan.dashboards.receivable"]
        domain = [("company_id", "=", self.env.company.id)]
        ages = ["not_due", "1_30", "31_60", "61_90", "over_90"]
        for order, wanted in (
            ("", ages),
            ("age_bucket", ages),
            ("age_bucket desc", ages[::-1]),
        ):
            with self.subTest(order=order):
                rows = Receivable.formatted_read_group(
                    domain, ["age_bucket"], ["__count"], order=order
                )
                self.assertEqual([r["age_bucket"] for r in rows], wanted)
        both = Receivable._read_group(domain, ["partner_id", "age_bucket"], ["__count"])
        self.assertEqual([age for _partner, age, _count in both], ages)
        sets = Receivable.formatted_read_grouping_sets(
            domain, [[], ["age_bucket"], ["partner_id", "age_bucket"]], ["__count"]
        )
        self.assertEqual([r["age_bucket"] for r in sets[1]], ages)

    def test_customer_is_the_company(self):
        """A debtor is the company, not the contact the invoice went to."""
        self.assertEqual(self.rows(self.invoice(100, 10)).partner_id, self.customer)

    def test_paid_leaves(self):
        move = self.invoice(300, 40)
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=move.ids
        ).create({"amount": 100})._create_payments()
        self.assertEqual(self.rows(move).amount_residual, 200)
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=move.ids
        ).create({})._create_payments()
        self.assertFalse(self.rows(move))

    def without_entry(self):
        """As with the apps that match payments on the bank statement (OCA's
        account_payment_batch_oca): a payment has no entry of its own when its
        method has no outstanding account, and those of a new journal have none."""
        self.journal = self.env["account.journal"].create(
            {"name": "Second bank", "type": "bank", "code": "BNK9"}
        )
        Move = type(self.env["account.move"])
        patcher = patch.object(
            Move, "_get_invoice_in_payment_state", lambda move: "in_payment"
        )
        self.startPatcher(patcher)

    def pay(self, moves, amount=None, **vals):
        wizard = self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=moves.ids
        )
        payment = wizard.create({"journal_id": self.journal.id, **vals})
        if amount:
            payment.amount = amount
        payment = payment._create_payments()
        self.assertFalse(payment.move_id)
        return payment

    def bank(self, moves, amount):
        """A line of the statement, matched with the invoices."""
        line = self.env["account.bank.statement.line"].create(
            {
                "journal_id": self.journal.id,
                "payment_ref": "In",
                "amount": amount,
            }
        )
        _liquidity, suspense, _other = line._seek_for_lines()
        receivable = moves.line_ids.filtered(
            lambda item: item.account_id.account_type == "asset_receivable"
        )
        suspense.account_id = receivable.account_id
        (suspense + receivable).reconcile()

    def entry(self, moves, *amounts, journal=None):
        """An entry that pays the invoices, each its amount."""
        items = moves.line_ids.filtered(
            lambda item: item.account_id.account_type == "asset_receivable"
        )
        journal = journal or self.journal
        other = (
            journal.default_account_id or self.company_data["default_account_assets"]
        )
        entry = self.env["account.move"].create(
            {
                "journal_id": journal.id,
                "date": self.today,
                "line_ids": [
                    Command.create({"account_id": account.id, "balance": balance})
                    for account, balance in [
                        (other, sum(amounts)),
                        *((items.account_id, -amount) for amount in amounts),
                    ]
                ],
            }
        )
        entry.action_post()
        paid = entry.line_ids.filtered(lambda item: item.account_id == items.account_id)
        for item, line in zip(items.sorted("id"), paid.sorted("id"), strict=True):
            (item + line).reconcile()

    def left(self, *moves):
        return [sum(self.rows(move).mapped("amount_residual")) for move in moves]

    def dso(self):
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env["pan.dashboards.dso"].search(
            [("company_id", "=", self.env.company.id)]
        )

    def test_paid_without_an_entry_leaves(self):
        self.without_entry()
        move, other = self.invoice(300, 40), self.invoice(50, 40)
        payment = self.pay(move)
        self.assertEqual(move.payment_state, "in_payment")
        self.assertEqual(move.amount_residual, 300)
        self.assertEqual(self.left(move, other), [0, 50])
        self.assertEqual(self.dso().open_receivable, 50)
        # Sent back by the bank: it is owed again.
        payment.action_reject()
        self.assertEqual(self.left(move), [300])

    def test_paid_in_part_without_an_entry(self):
        self.without_entry()
        move = self.invoice(300, 40)
        self.pay(move, 100)
        self.assertEqual(self.left(move), [200])
        self.assertEqual(self.rows(move).amount_overdue, 200)
        # The bank line takes the place of the payment: not counted twice.
        self.bank(move, 100)
        self.assertEqual(move.amount_residual, 200)
        self.assertEqual(self.left(move), [200])
        self.pay(move, 200)
        self.assertEqual(self.left(move), [0])

    def test_paid_in_part_and_less_came_in(self):
        self.without_entry()
        move = self.invoice(300, 40)
        self.pay(move, 100)
        self.bank(move, 95)
        self.assertEqual(self.left(move), [200])

    def test_the_bank_line_has_an_entry_of_its_own(self):
        """OCA's account_reconcile_oca, with a bank journal that keeps its suspense
        accounts, matches an entry in the bank journal and not the line itself."""
        self.without_entry()
        move = self.invoice(300, 40)
        self.pay(move, 100)
        self.entry(move, 100)
        self.assertEqual(move.amount_residual, 200)
        self.assertEqual(self.left(move), [200])
        old, new = self.invoice(300, 40), self.invoice(500, 10)
        self.pay(old + new, 350, group_payment=True)
        self.assertEqual(self.left(old, new), [0, 450])
        self.entry(old + new, 300, 50)
        self.assertEqual(self.left(old, new), [0, 450])

    def test_one_bank_line_for_more(self):
        self.without_entry()
        old, new = self.invoice(300, 40), self.invoice(500, 10)
        self.pay(old + new, 350, group_payment=True)
        self.bank(old + new, 350)
        self.assertEqual(old.amount_residual + new.amount_residual, 450)
        self.assertEqual(self.left(old, new), [0, 450])

    def test_what_is_not_the_payment_counts_beside_it(self):
        """A credit note and a miscellaneous entry matched with the invoice are not
        the money of the payment: both come off, each once."""
        self.without_entry()
        move, other = self.invoice(300, 40), self.invoice(300, 40)
        self.pay(move, 100)
        self.pay(other, 100)
        back = self.invoice(50, 5, move_type="out_refund")
        items = (move + back).line_ids.filtered(
            lambda item: item.account_id.account_type == "asset_receivable"
        )
        items.reconcile()
        self.assertEqual(self.left(move, back), [150, 0])
        self.entry(other, 50, journal=self.company_data["default_journal_misc"])
        self.assertEqual(self.left(other), [150])

    def copies(self, record, count, **values):
        """Thousands of the same record, by SQL. `values` may use the number `n`."""
        table = SQL.identifier(record._table)
        changed = SQL(", ").join(
            SQL("%s, %s", SQL("%s::text", name), SQL(value))
            for name, value in {"id": "100000000 + n", **values}.items()
        )
        self.env.cr.execute(
            SQL(
                """INSERT INTO %(table)s
                SELECT (jsonb_populate_record(old, jsonb_build_object(%(changed)s))).*
                FROM %(table)s old, generate_series(1, %(count)s) n
                WHERE old.id = %(id)s""",
                table=table,
                changed=changed,
                count=count,
                id=record.id,
            )
        )
        self.env.cr.execute(SQL("ANALYZE %s", table))

    def work(self, node):
        """The rows this step of a plan and those below it went through."""
        rows = node["Actual Rows"] + sum(
            value for key, value in node.items() if key.startswith("Rows Removed")
        )
        below = sum(map(self.work, node.get("Plans", [])))
        return rows * node["Actual Loops"] + below

    def test_the_currencies_are_read_apart_from_the_items(self):
        """With 50,000 open items PostgreSQL held each of them against every currency
        there is, 6,300,000 pairs. It expects 200 items there, so a small database
        does not show it: what is checked is that they are never joined."""
        self.invoice(300, 40)
        for name in ("receivable", "payable", "dso"):
            query = self.env[f"pan.dashboards.{name}"]._table_query
            self.env.cr.execute(SQL("EXPLAIN (FORMAT JSON) %s", query))
            [[plan]] = self.env.cr.fetchone()
            found, steps = [], [(plan["Plan"], None)]
            while steps:
                node, cte = steps.pop()
                cte = node.get("Subplan Name") or cte
                if node.get("Relation Name") == "res_currency":
                    found.append(cte)
                steps += [(below, cte) for below in node.get("Plans", [])]
            with self.subTest(name):
                self.assertEqual(set(found), {"CTE currency"})

    def test_thousands_of_payments(self):
        """The work grows with the invoices and the payments, not with the one times
        the other: 2,000 of each are 4,000,000 pairs."""
        self.without_entry()
        move, count = self.invoice(300, 40), 2000
        payment = self.pay(move, 100)
        item = move.line_ids.filtered(lambda line: line.date_maturity)
        self.env.flush_all()
        moved = "100000000 + n"
        self.copies(move, count, name="'COPY/' || n")
        self.copies(item, count, move_id=moved)
        self.copies(payment, count, name="'COPY/' || n")
        self.env.cr.execute(
            """INSERT INTO account_move__account_payment (invoice_id, payment_id)
            SELECT 100000000 + n, 100000000 + n FROM generate_series(1, %s) n""",
            [count],
        )
        self.env.cr.execute("ANALYZE account_move__account_payment")
        self.assertEqual(self.dso().open_receivable, 200 * (count + 1))
        query = self.env["pan.dashboards.receivable"]._table_query

        # Also without hash joins: PostgreSQL leaves them out when it expects a few
        # rows, and it cannot know better in a query like this one.
        self.env.cr.execute("SET LOCAL enable_mergejoin = off")
        for off in ("enable_material", "enable_hashjoin"):
            with self.subTest(off):
                self.env.cr.execute(SQL("SET LOCAL %s = off", SQL.identifier(off)))
                self.env.cr.execute(SQL("EXPLAIN (ANALYZE, FORMAT JSON) %s", query))
                [[plan]] = self.env.cr.fetchone()
                self.env.cr.execute(SQL("SET LOCAL %s = on", SQL.identifier(off)))
                self.assertLess(self.work(plan["Plan"]), count * count / 5)
        self.env.cr.execute("SET LOCAL enable_mergejoin = on")

    def test_one_payment_without_an_entry_for_more(self):
        self.without_entry()
        old, new = self.invoice(100, 40), self.invoice(200, 10)
        back = self.invoice(30, 5, move_type="out_refund")
        self.assertEqual(self.left(old, new, back), [100, 200, -30])
        payment = self.pay(old + new, 150, group_payment=True)
        self.assertEqual(self.left(old, new), [0, 150])
        payment.action_reject()
        self.pay(old + new + back, group_payment=True)
        self.assertEqual(self.left(old, new, back), [0, 0, 0])

    def test_refund_paid_without_an_entry(self):
        self.without_entry()
        back = self.invoice(80, 5, move_type="out_refund")
        self.pay(back, 30)
        self.assertEqual(self.left(back), [-50])

    def test_paid_without_an_entry_in_another_currency(self):
        self.without_entry()
        currency = self.setup_other_currency(
            "EUR", rates=[("2016-01-01", 2.0), (self.today - timedelta(days=5), 4.0)]
        )
        move = self.invoice(300, 40)
        move.button_draft()
        move.currency_id = currency
        move.invoice_line_ids.price_unit = 300
        move.action_post()
        self.assertEqual(self.left(move), [150])
        self.pay(move, 100)  # euro, at another rate than the invoice
        self.assertEqual(self.left(move), [100])
        self.pay(move, 200)
        self.assertEqual(self.left(move), [0])

    @freeze_time("2026-06-10 13:00:00")
    def test_the_day_is_that_of_the_reader(self):
        """It is June 11 in Auckland, and June 10 in Brussels."""
        self.today = date(2026, 6, 10)
        move = self.invoice(100, 0, invoice_days_ago=89)
        for tz, late, sold in (
            ("Europe/Brussels", 0, 100),
            ("Pacific/Auckland", 1, 0),
        ):
            with self.subTest(tz):
                self.env.flush_all()
                self.env.invalidate_all()
                Receivable = self.env["pan.dashboards.receivable"].with_context(tz=tz)
                row = Receivable.search([("move_id", "=", move.id)])
                self.assertEqual(row.days_overdue, late)
                self.assertEqual(row.age_bucket, "1_30" if late else "not_due")
                dso = self.env["pan.dashboards.dso"].with_context(tz=tz)
                dso = dso.search([("company_id", "=", self.env.company.id)])
                self.assertEqual(dso.invoiced_last_90_days, sold)

    def test_credit_note_lowers_the_total(self):
        self.invoice(500, 10)
        self.invoice(200, -30, move_type="out_refund")
        self.env.flush_all()
        total = self.env["pan.dashboards.receivable"]._read_group(
            [("company_id", "=", self.env.company.id)], [], ["amount_residual:sum"]
        )[0][0]
        self.assertEqual(total, 300)

    def test_dso(self):
        """Open receivable over what was invoiced in the last 90 days, times 90."""
        self.invoice(900, -20, invoice_days_ago=10)
        self.invoice(300, 100, invoice_days_ago=130)  # open, but outside the 90 days
        self.env.flush_all()
        dso = self.env["pan.dashboards.dso"].search(
            [("company_id", "=", self.env.company.id)]
        )
        self.assertEqual(dso.open_receivable, 1200)
        self.assertEqual(dso.invoiced_last_90_days, 900)
        self.assertEqual(dso.dso_days, 120)

    def test_other_company_hidden(self):
        """The views follow the companies a user may see."""
        self.invoice(100, 10)
        other = self.env["res.company"].create({"name": "Elsewhere"})
        self.env.flush_all()
        rows = (
            self.env["pan.dashboards.receivable"]
            .with_company(other)
            .with_context(allowed_company_ids=[other.id])
            .search([])
        )
        self.assertFalse(rows.filtered(lambda r: r.company_id == self.env.company))
