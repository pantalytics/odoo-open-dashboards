# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Money in transit: the Outstanding Receipts and Outstanding Payments
accounts.

Odoo books a registered payment on one of these, not on the bank account,
until it is matched with a bank statement line. Between the two the
receivable has gone down and the bank has not gone up, so a cash position
without them drops on the day a customer pays. They are `asset_current`,
the same type as many other accounts, so they are found by what points at
them: the company's two outstanding accounts from the chart template, and
the account of every payment method line on a journal.
"""

from odoo import api, fields, models

OUTSTANDING_REFS = (
    "account_journal_payment_debit_account_id",
    "account_journal_payment_credit_account_id",
)
# What a bank, cash or credit card journal books its statements on.
OWN_ACCOUNTS = ("asset_cash", "liability_credit_card")


class AccountAccount(models.Model):
    _inherit = "account.account"

    pan_in_transit = fields.Boolean(
        string="Payments in transit",
        compute="_compute_pan_in_transit",
        search="_search_pan_in_transit",
        help="Registered payments wait on this account until they are matched "
        "with the bank statement.",
    )

    @api.model
    def _pan_in_transit_ids(self):
        ids = set()
        data = (
            self.env["ir.model.data"]
            .sudo()
            .search(
                [
                    ("module", "=", "account"),
                    ("model", "=", "account.account"),
                    "|",
                    ("name", "=like", f"%\\_{OUTSTANDING_REFS[0]}"),
                    ("name", "=like", f"%\\_{OUTSTANDING_REFS[1]}"),
                ]
            )
        )
        ids.update(data.mapped("res_id"))
        lines = (
            self.env["account.payment.method.line"]
            .sudo()
            .search([("payment_account_id", "!=", False)])
        )
        ids.update(lines.payment_account_id.ids)
        # A payment method line may point at the account of its own journal: that
        # money is in the bank already, or a credit card debt.
        return (
            self.sudo()
            .with_context(active_test=False)
            .browse(ids)
            .exists()
            .filtered(lambda a: a.account_type not in OWN_ACCOUNTS)
            .ids
        )

    def _compute_pan_in_transit(self):
        ids = set(self._pan_in_transit_ids())
        for account in self:
            account.pan_in_transit = account.id in ids

    def _search_pan_in_transit(self, operator, value):
        if operator not in ("in", "not in"):
            return NotImplemented
        ids = self._pan_in_transit_ids()
        positive = (True in value) == (operator == "in")
        return [("id", "in" if positive else "not in", ids)]
