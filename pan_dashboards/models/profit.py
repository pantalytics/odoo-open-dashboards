# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Income and expenses as people say them, both without a minus.

A journal item holds income as a minus, and a spreadsheet cannot turn one series of
a chart around. One row per posted journal item on an income or expense account.
"""

from odoo import fields, models
from odoo.tools import SQL


class PanDashboardsProfit(models.Model):
    _name = "pan.dashboards.profit"
    _description = "Income and expenses"
    _auto = False
    _depends = {
        "account.move.line": [
            "account_id",
            "balance",
            "date",
            "move_id",
            "parent_state",
            "partner_id",
        ],
        "account.account": ["account_type"],
    }
    _order = "date desc, id desc"
    _rec_name = "move_id"

    date = fields.Date(readonly=True)
    move_id = fields.Many2one("account.move", string="Journal Entry", readonly=True)
    account_id = fields.Many2one("account.account", string="Account", readonly=True)
    partner_id = fields.Many2one("res.partner", string="Partner", readonly=True)
    company_id = fields.Many2one("res.company", readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    kind = fields.Selection(
        [("income", "Income"), ("expense", "Expenses")], readonly=True
    )
    amount = fields.Monetary(readonly=True, aggregator="sum")
    result = fields.Monetary(
        readonly=True, help="Income, and expenses with a minus: adds up to the result."
    )

    @property
    def _table_query(self):
        return SQL(
            """
            SELECT line.id,
                   line.date,
                   line.move_id,
                   line.account_id,
                   line.partner_id,
                   line.company_id,
                   CASE WHEN account.account_type IN ('income', 'income_other')
                        THEN 'income' ELSE 'expense' END AS kind,
                   CASE WHEN account.account_type IN ('income', 'income_other')
                        THEN -line.balance ELSE line.balance END AS amount,
                   -line.balance AS result
            FROM account_move_line line
            JOIN account_account account ON account.id = line.account_id
            WHERE line.parent_state = 'posted'
              AND account.account_type IN (
                  'income', 'income_other', 'expense', 'expense_other',
                  'expense_depreciation', 'expense_direct_cost'
              )
            """
        )
