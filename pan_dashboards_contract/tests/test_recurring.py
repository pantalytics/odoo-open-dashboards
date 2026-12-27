# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The recurring revenue, against contracts counted by hand."""

from datetime import date

from freezegun import freeze_time

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

NOW = "2027-03-31 10:00:00"


@tagged("post_install", "-at_install")
@freeze_time(NOW)
class TestRecurring(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Recurring"})
        cls.env.user.company_ids += cls.company
        cls.env = cls.env(
            context={**cls.env.context, "allowed_company_ids": cls.company.ids}
        )
        cls.parent = cls.env["res.partner"].create(
            {"name": "Customer", "is_company": True}
        )
        cls.partner = cls.env["res.partner"].create(
            {"name": "Buyer", "parent_id": cls.parent.id}
        )
        cls.product = cls.env["product.product"].create(
            {"name": "Service", "type": "service", "taxes_id": False}
        )

    def contract(self, start, end=False, price=100, rule="monthly", every=1, **vals):
        contract = self.env["contract.contract"].create(
            {
                "name": "Contract",
                "partner_id": self.partner.id,
                "company_id": self.company.id,
                "contract_type": "sale",
                "line_recurrence": True,
                "contract_line_ids": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "name": "Service",
                            "quantity": 1,
                            "price_unit": price,
                            "recurring_rule_type": rule,
                            "recurring_interval": every,
                            "date_start": start,
                            "date_end": end,
                            "recurring_next_date": date(2027, 4, 15),
                        }
                    )
                ],
                **vals,
            }
        )
        return contract

    def rows(self, contract=None):
        self.env.flush_all()
        self.env.invalidate_all()
        domain = [("company_id", "=", self.company.id)]
        if contract:
            domain.append(("contract_id", "=", contract.id))
        return self.env["pan.dashboards.recurring"].search(domain)

    def test_moments(self):
        """Today and the ends of the eleven months before, while the line runs."""
        rows = self.rows(self.contract(date(2026, 1, 31)))
        months = [
            date(2026, 4, 30), date(2026, 5, 31), date(2026, 6, 30),
            date(2026, 7, 31), date(2026, 8, 31), date(2026, 9, 30),
            date(2026, 10, 31), date(2026, 11, 30), date(2026, 12, 31),
            date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31),
        ]  # fmt: skip
        self.assertEqual(sorted(rows.mapped("date")), months)
        self.assertEqual(rows.filtered("is_now").date, date(2027, 3, 31))
        self.assertEqual(set(rows.mapped("amount")), {100})
        self.assertEqual(rows.partner_id, self.parent)

    def test_first_and_last_day_count(self):
        """A line runs on the day it starts and on the day it ends."""
        rows = self.rows(self.contract(date(2026, 11, 30), date(2027, 1, 31)))
        self.assertEqual(
            sorted(rows.mapped("date")),
            [date(2026, 11, 30), date(2026, 12, 31), date(2027, 1, 31)],
        )
        rows = self.rows(self.contract(date(2026, 12, 1), date(2027, 1, 30)))
        self.assertEqual(rows.mapped("date"), [date(2026, 12, 31)])

    def test_per_month(self):
        """A year and a quarter come back to a month."""
        for price, rule, every, amount in (
            (1200, "yearly", 1, 100),
            (300, "monthly", 3, 100),
            (50, "monthly", 1, 50),
        ):
            with self.subTest(rule=rule, every=every):
                contract = self.contract(
                    date(2027, 3, 1), price=price, rule=rule, every=every
                )
                self.assertAlmostEqual(self.rows(contract).amount, amount, places=2)

    def test_what_is_no_revenue(self):
        """Not started yet, over, cancelled, archived, and what we buy."""
        cancelled = self.contract(date(2027, 1, 1))
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE contract_line SET is_canceled = TRUE WHERE id = %s",
            cancelled.contract_line_ids.ids,
        )
        archived = self.contract(date(2027, 1, 1))
        archived.contract_line_ids.active = False
        for contract in (
            cancelled,
            archived,
            self.contract(date(2027, 4, 1)),
            self.contract(date(2025, 1, 1), date(2026, 4, 29)),
            self.contract(date(2027, 1, 1), contract_type="purchase"),
        ):
            self.assertFalse(self.rows(contract))

    def test_ending(self):
        for end, ending in (
            (date(2027, 3, 31), True),
            (date(2027, 4, 30), True),
            (date(2027, 5, 1), False),
            (False, False),
        ):
            with self.subTest(end=end):
                rows = self.rows(self.contract(date(2027, 1, 1), end))
                self.assertEqual(len(rows), 3)
                self.assertEqual(any(rows.mapped("is_ending")), ending)
                self.assertEqual(
                    rows.filtered("is_ending"),
                    rows.filtered("is_ending").filtered("is_now"),
                )

    def test_renewed_does_not_end(self):
        Line = self.env["contract.line"]
        if "is_auto_renew" not in Line._fields:
            self.skipTest("contract_line_successor is not installed")
        contract = self.contract(date(2027, 1, 1), date(2027, 4, 10))
        self.assertTrue(any(self.rows(contract).mapped("is_ending")))
        self.env.cr.execute(
            "UPDATE contract_line SET is_auto_renew = TRUE WHERE id = %s",
            contract.contract_line_ids.ids,
        )
        self.assertFalse(any(self.rows(contract).mapped("is_ending")))

    def test_invoice_late(self):
        """Also of a line that ended: that is still to invoice, but no revenue."""
        contract = self.contract(date(2027, 1, 1), date(2027, 3, 20))
        self.assertFalse(any(self.rows(contract).mapped("is_late")))
        for day, late in ((date(2027, 3, 31), False), (date(2027, 3, 30), True)):
            contract.contract_line_ids.recurring_next_date = day
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE contract_line SET recurring_next_date = %s WHERE id = %s",
                [day, contract.contract_line_ids.id],
            )
            now = self.rows(contract).filtered("is_now")
            self.assertEqual(now.mapped("is_late"), [True] if late else [])
            self.assertFalse(any(now.mapped("is_running")))
            self.assertFalse(sum(now.mapped("amount")))

    def test_who_reads_it(self):
        self.contract(date(2027, 1, 1))
        self.env.flush_all()
        plain = new_test_user(self.env, "pan_rec_plain", groups="base.group_user")
        Model = self.env["pan.dashboards.recurring"]
        with self.assertRaises(AccessError):
            Model.with_user(plain).search([])
        other = self.env["res.company"].create({"name": "Another"})
        keeper = new_test_user(
            self.env,
            "pan_rec_keeper",
            groups="account.group_account_invoice",
            company_id=self.company.id,
            company_ids=[Command.set([self.company.id, other.id])],
        )
        mine = Model.with_user(keeper)
        for company, count in ((self.company, 3), (other, 0)):
            found = mine.with_context(allowed_company_ids=company.ids).search([])
            self.assertEqual(len(found), count)
