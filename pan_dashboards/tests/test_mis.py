# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import TransactionCase, tagged

MODULE = "pan_dashboards"


@tagged("post_install", "-at_install")
class TestShippedReports(TransactionCase):
    def test_templates_ship(self):
        pl = self.env.ref(f"{MODULE}.mis_report_pl")
        cash = self.env.ref(f"{MODULE}.mis_report_cash")
        self.assertEqual(pl.name, "Management P&L (monthly)")
        self.assertEqual(cash.name, "Cash and receivables")
        for report in pl | cash:
            for kpi in report.kpi_ids:
                self.assertNotRegex(
                    kpi.expression, r"\[\d", f"{kpi.name} reads account codes"
                )
        self.assertEqual(len(self.env.ref(f"{MODULE}.mis_instance_pl").period_ids), 13)

    def test_compute_on_demo_data(self):
        """Both shipped instances compute for the company they were made for
        (the demo company in a demo database), without an error cell."""
        for xml_id in ("mis_instance_pl", "mis_instance_cash"):
            with self.subTest(report=xml_id):
                instance = self.env.ref(f"{MODULE}.{xml_id}")
                result = instance.compute()
                self.assertTrue(result["body"])
                for row in instance._compute_matrix().iter_rows():
                    for cell in row.iter_cells():
                        if cell is not None:
                            self.assertFalse(
                                str(cell.val_rendered).startswith("#"),
                                f"{row.kpi.name}: {cell.val_rendered}",
                            )


@tagged("post_install", "-at_install")
class TestManagementReports(AccountTestInvoicingCommon):
    def instance(self, xml_id):
        """The shipped instance, copied onto this test's company."""
        shipped = self.env.ref(f"{MODULE}.{xml_id}").sudo()
        return shipped.copy({"company_id": self.env.company.id}).sudo(False)

    def values(self, instance):
        """{kpi name: {column label: value}} of a computed instance."""
        matrix = instance._compute_matrix()
        labels = [col.label for col in matrix.iter_cols()]
        return {
            row.kpi.name: dict(
                zip(labels, [cell.val if cell else None for cell in row.iter_cells()])
            )
            for row in matrix.iter_rows()
            if not row.account_id
        }

    def test_pl_figures(self):
        instance = self.instance("mis_instance_pl")
        today = fields.Date.context_today(self.env.user)
        self._create_invoice_one_line(
            price_unit=1000, tax_ids=[], invoice_date=today, post=True
        )
        self._create_invoice_one_line(
            move_type="in_invoice",
            price_unit=400,
            tax_ids=[],
            invoice_date=today,
            account_id=self.company_data["default_account_expense"].id,
            post=True,
        )
        self.env.flush_all()
        month = self.values(instance)
        this = {name: cols["This month"] for name, cols in month.items()}
        self.assertEqual(this["revenue"], 1000)
        self.assertEqual(this["opex"], 400)
        self.assertEqual(this["gross"], 1000)
        self.assertEqual(this["ebitda"], 600)
        self.assertEqual(this["net"], 600)
        self.assertAlmostEqual(this["net_margin"], 0.6)
        self.assertEqual(month["revenue"]["Last 12 months"], 1000)

    def test_cash_and_receivables_figures(self):
        instance = self.instance("mis_instance_cash")
        today = fields.Date.context_today(self.env.user)
        invoice = self._create_invoice_one_line(
            price_unit=1000, tax_ids=[], invoice_date=today, post=True
        )
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=invoice.ids
        ).create({"amount": 250})._create_payments()
        self.env.flush_all()
        this = {
            name: cols["This month"] for name, cols in self.values(instance).items()
        }
        self.assertEqual(this["receivable"], 750)
        self.assertEqual(
            this["position"], this["cash"] + 750 - this["payable"] - this["credit_card"]
        )
