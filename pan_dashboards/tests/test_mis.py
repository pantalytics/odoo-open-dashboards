# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import json
from pathlib import Path

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import Form, TransactionCase, new_test_user, tagged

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
        """Both shipped instances compute for the company in front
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

    def pay(self, invoice, amount):
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=invoice.ids
        ).create({"amount": amount})._create_payments()
        self.env.flush_all()

    def test_cash_and_receivables_figures(self):
        """A registered payment sits on Outstanding Receipts until the bank
        statement is matched: the receivable goes down, money in transit
        goes up, and the net position does not move."""
        instance = self.instance("mis_instance_cash")
        today = fields.Date.context_today(self.env.user)
        invoice = self._create_invoice_one_line(
            price_unit=1000, tax_ids=[], invoice_date=today, post=True
        )
        self.env.flush_all()

        def this_month():
            return {
                name: cols["This month"] for name, cols in self.values(instance).items()
            }

        before = this_month()
        self.assertEqual(before["receivable"], 1000)
        self.pay(invoice, 250)
        after = this_month()
        self.assertEqual(after["receivable"], 750)
        self.assertEqual(after["in_transit"], 250)
        self.assertEqual(after["cash"], before["cash"])
        self.assertEqual(after["position"], before["position"])
        self.assertEqual(
            after["position"],
            after["cash"]
            + after["in_transit"]
            + 750
            - after["payable"]
            - after["credit_card"],
        )

    def test_shipped_reports_follow_the_company(self):
        """Every company finds the reports, with its own figures."""
        other = self.setup_other_company()["company"]
        self.user.company_ids += other
        shipped = [f"{MODULE}.mis_instance_pl", f"{MODULE}.mis_instance_cash"]
        for company in (self.env.company, other):
            env = self.env(
                context=dict(self.env.context, allowed_company_ids=company.ids)
            )
            for xml_id in shipped:
                instance = self.env.ref(xml_id).with_env(env)
                self.assertTrue(
                    env["mis.report.instance"].search([("id", "=", instance.id)])
                )
                self.assertEqual(instance.query_company_ids, company)

    def test_branch(self):
        """A branch has its own figures on the accounts of the company above it,
        which counts it too when both are on. Also for who works for the branch only."""
        main = self.env.company
        branch = self.env["res.company"].create(
            {"name": "Branch", "parent_id": main.id, "currency_id": main.currency_id.id}
        )
        self.cr.precommit.run()  # Odoo gives the branch its accounts
        self.user.company_ids += branch
        today = fields.Date.context_today(self.env.user)
        for company, amount in ((main, 1000), (branch, 300)):
            Move = self.env["account.move"].with_company(company)
            Move.create(
                {
                    "move_type": "out_invoice",
                    "partner_id": self.partner_a.id,
                    "invoice_date": today,
                    "invoice_line_ids": [
                        Command.create({"name": "x", "price_unit": amount})
                    ],
                }
            ).action_post()
        self.env.flush_all()
        shipped = self.env.ref(f"{MODULE}.mis_instance_pl")

        def revenue(user, *companies):
            instance = shipped.with_user(user).with_context(
                allowed_company_ids=[company.id for company in companies]
            )
            instance.invalidate_recordset()
            return self.values(instance)["revenue"]["This month"]

        self.assertEqual(revenue(self.user, main), 1000)
        self.assertEqual(revenue(self.user, main, branch), 1300)
        self.assertEqual(revenue(self.user, branch, main), 300)
        own = new_test_user(
            self.env,
            "branch_manager",
            groups="account.group_account_manager",
            company_id=branch.id,
            company_ids=[Command.set(branch.ids)],
        )
        self.assertEqual(revenue(own, branch), 300)

    def test_settings_without_a_company(self):
        """Who works for several companies can save the settings as they are."""
        self.user.group_ids += self.env.ref("base.group_multi_company")
        shipped = self.env.ref(f"{MODULE}.mis_instance_pl").with_user(self.user)
        with Form(shipped, view="mis_builder.mis_report_instance_view_form") as form:
            form.name = "Ours"
        self.assertEqual(shipped.name, "Ours")
        self.assertFalse(shipped.company_id)

    def test_credit_card_is_not_in_transit(self):
        """A credit card may book a payment on its own account at once: that is a
        debt, and the net position takes it off once."""
        card = self.env["account.journal"].create(
            {"name": "Card", "type": "credit", "code": "PCARD"}
        )
        self.assertEqual(card.default_account_id.account_type, "liability_credit_card")
        line = card.outbound_payment_method_line_ids[:1]
        line.payment_account_id = card.default_account_id
        self.assertFalse(card.default_account_id.pan_in_transit)
        bill = self._create_invoice_one_line(
            move_type="in_invoice",
            price_unit=250,
            tax_ids=[],
            invoice_date=fields.Date.context_today(self.env.user),
            post=True,
        )
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=bill.ids
        ).create(
            {"journal_id": card.id, "payment_method_line_id": line.id}
        )._create_payments()
        self.env.flush_all()
        figures = self.values(self.instance("mis_instance_cash"))
        self.assertEqual(figures["credit_card"]["This month"], 250)
        self.assertEqual(figures["position"]["This month"], -250)

    def test_in_transit_accounts(self):
        """The company's two outstanding accounts, and not every current
        asset or the bank itself."""
        Account = self.env["account.account"]
        transit = Account.search([("pan_in_transit", "=", True)])
        company = self.env.company
        chart = self.env["account.chart.template"].with_company(company)
        for ref in (
            "account_journal_payment_debit_account_id",
            "account_journal_payment_credit_account_id",
        ):
            account = chart.ref(ref)
            self.assertIn(account, transit, ref)
            self.assertTrue(account.pan_in_transit)
        bank = self.company_data["default_journal_bank"].default_account_id
        self.assertNotIn(bank, transit)
        self.assertFalse(bank.pan_in_transit)
        self.assertIn(bank, Account.search([("pan_in_transit", "=", False)]))
        others = Account.search(
            [("account_type", "=", "asset_current"), ("id", "not in", transit.ids)]
        )
        self.assertTrue(others, "a current asset that is not in transit")

    def test_cash_card_keeps_a_payment(self):
        """The dashboard's cash card counts payments in transit too, so cash
        plus receivables does not drop when a payment is registered."""
        data = json.loads(
            (
                Path(__file__).parent.parent
                / "data/dashboards/receivables_dashboard.json"
            ).read_text()
        )
        cash = next(p for p in data["pivots"].values() if p["name"] == "Cash and bank")
        company = [("company_id", "=", self.env.company.id)]

        def total():
            Line = self.env["account.move.line"]
            [(money,)] = Line._read_group(cash["domain"] + company, [], ["balance:sum"])
            receivable = self.env["pan.dashboards.receivable"].search(company)
            return (money or 0) + sum(receivable.mapped("amount_residual"))

        today = fields.Date.context_today(self.env.user)
        invoice = self._create_invoice_one_line(
            price_unit=1000, tax_ids=[], invoice_date=today, post=True
        )
        self.env.flush_all()
        before = total()
        self.pay(invoice, 250)
        self.env.invalidate_all()
        self.assertEqual(total(), before)
