# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from datetime import timedelta

from odoo import fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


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
