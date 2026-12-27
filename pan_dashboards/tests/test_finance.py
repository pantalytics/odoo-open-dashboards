# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The models behind the Finance dashboard, against what was booked."""

from datetime import timedelta

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged


@tagged("post_install", "-at_install")
class TestFinance(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env.user)

    def move(self, move_type, amount, due=0, post=True):
        return self._create_invoice_one_line(
            move_type=move_type,
            price_unit=amount,
            tax_ids=[],
            partner_id=self.partner_a.id,
            invoice_date=self.today - timedelta(days=200),
            invoice_date_due=self.today + timedelta(days=due),
            invoice_payment_term_id=False,
            post=post,
        )

    def rows(self, model, move=None):
        self.env.flush_all()
        self.env.invalidate_all()
        domain = [("move_id", "=", move.id)] if move else []
        return self.env[model].search(
            domain + [("company_id", "=", self.env.company.id)]
        )

    def test_bill_by_due_date(self):
        for days, due in (
            (-1, "late"),
            (0, "week"),
            (7, "week"),
            (8, "month"),
            (30, "month"),
            (31, "later"),
        ):
            with self.subTest(days=days):
                row = self.rows(
                    "pan.dashboards.payable", self.move("in_invoice", 100, days)
                )
                self.assertEqual((len(row), row.due), (1, due))
                self.assertEqual(row.amount_residual, 100)
                self.assertEqual(row.amount_overdue, 100 if due == "late" else 0)
                self.assertEqual(row.partner_id, self.partner_a)
        groups = self.env["pan.dashboards.payable"].formatted_read_group(
            [("company_id", "=", self.env.company.id)], ["due"], ["__count"]
        )
        self.assertEqual(
            [(g["due"], g["__count"]) for g in groups],
            [("late", 1), ("week", 2), ("month", 2), ("later", 1)],
        )

    def test_not_a_bill_to_pay(self):
        """A draft, a customer invoice, a paid bill; a refund takes off."""
        for move in (
            self.move("in_invoice", 100, post=False),
            self.move("out_invoice", 100),
        ):
            self.assertFalse(self.rows("pan.dashboards.payable", move))
        refund = self.move("in_refund", 40)
        self.assertEqual(
            self.rows("pan.dashboards.payable", refund).amount_residual, -40
        )
        bill = self.move("in_invoice", 300)
        for amount, left in ((100, [200]), (200, [])):
            self.env["account.payment.register"].with_context(
                active_model="account.move", active_ids=bill.ids
            ).create({"amount": amount})._create_payments()
            rows = self.rows("pan.dashboards.payable", bill)
            self.assertEqual(rows.mapped("amount_residual"), left)

    def test_income_and_expenses(self):
        """Both without a minus, and together the result."""
        for kind, move_type, amount, result in (
            ("income", "out_invoice", 500, 500),
            ("income", "out_refund", -20, -20),
            ("expense", "in_invoice", 300, -300),
            ("expense", "in_refund", -10, 10),
        ):
            with self.subTest(move_type):
                row = self.rows(
                    "pan.dashboards.profit", self.move(move_type, abs(amount))
                )
                self.assertEqual(row.kind, kind)
                self.assertEqual((row.amount, row.result), (amount, result))
        draft = self.move("out_invoice", 7, post=False)
        self.assertFalse(self.rows("pan.dashboards.profit", draft))

    def test_every_account_of_the_result(self):
        """Every type Odoo itself puts in the profit and loss, and no other."""
        Account = self.env["account.account"]
        wanted = 0
        for i, (key, _label) in enumerate(Account._fields["account_type"].selection):
            if key in ("asset_receivable", "liability_payable", "off_balance"):
                continue
            if key == "equity_unaffected":
                continue
            account = Account.create(
                {"name": key, "code": f"PAN{i}", "account_type": key}
            )
            move = self.env["account.move"].create(
                {
                    "journal_id": self.company_data["default_journal_misc"].id,
                    "line_ids": [
                        Command.create({"account_id": account.id, "debit": 10}),
                        Command.create(
                            {
                                "account_id": self.company_data[
                                    "default_account_assets"
                                ].id,
                                "credit": 10,
                            }
                        ),
                    ],
                }
            )
            move.action_post()
            in_result = account.internal_group in ("income", "expense")
            wanted += in_result
            with self.subTest(key):
                rows = self.rows("pan.dashboards.profit", move)
                self.assertEqual(len(rows), in_result)
                if in_result:
                    self.assertEqual(rows.kind, account.internal_group)
        self.assertGreaterEqual(wanted, 5)

    def test_who_reads_it(self):
        """The rights of the journal items, and the companies of the reader."""
        self.move("in_invoice", 100)
        self.move("out_invoice", 100)
        self.env.flush_all()
        other = self.env["res.company"].create({"name": "Another"})
        models = ("pan.dashboards.profit", "pan.dashboards.payable")
        plain = new_test_user(self.env, "pan_fin_plain", groups="base.group_user")
        keeper = new_test_user(
            self.env,
            "pan_fin_keeper",
            groups="account.group_account_manager",
            company_id=self.env.company.id,
            company_ids=[Command.set([self.env.company.id, other.id])],
        )
        for name in models:
            with self.subTest(name):
                with self.assertRaises(AccessError):
                    self.env[name].with_user(plain).search([])
                Model = self.env[name].with_user(keeper)
                here = Model.with_context(allowed_company_ids=self.env.company.ids)
                self.assertTrue(here.search_count([]))
                self.assertEqual(here.search([]).company_id, self.env.company)
                there = Model.with_context(allowed_company_ids=other.ids)
                self.assertFalse(there.search_count([]))
