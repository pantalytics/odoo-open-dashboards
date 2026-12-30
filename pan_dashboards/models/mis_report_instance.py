# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""A MIS report without a company is that of the company in front, so one report
serves every company. Branches count with the company they are of."""

from odoo import api, models
from odoo.addons.mis_builder.models.aep import AccountingExpressionProcessor

done_parsing = AccountingExpressionProcessor.done_parsing


def done_parsing_with_parents(self):
    """The accounts of a branch are those of the company above it, where mis_builder
    does not look: the report of a branch is empty. As superuser, since who works
    for the branch may not work for that company; the entries are read as the user."""
    companies, model = self.companies, self._account_model
    self.companies, self._account_model = companies.sudo().parent_ids, model.sudo()
    try:
        return done_parsing(self)
    finally:
        self.companies, self._account_model = companies, model


AccountingExpressionProcessor.done_parsing = done_parsing_with_parents


class MisReportInstance(models.Model):
    _inherit = "mis.report.instance"

    @api.depends("multi_company", "company_id", "company_ids")
    @api.depends_context("allowed_company_ids")
    def _compute_query_company_ids(self):
        """In front of its branches a company has those that are on in it too."""
        res = super()._compute_query_company_ids()
        for instance in self.filtered(lambda i: not (i.multi_company or i.company_id)):
            own = self.env.company
            instance.query_company_ids = own | self.env.companies.filtered(
                lambda company: own in company.sudo().parent_ids
            )
        return res

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """mis_builder asks for a company as soon as somebody saves the settings."""
        arch, view = super()._get_view(view_id, view_type, **options)
        for field in arch.xpath("//field[@name='company_id'][@required]"):
            del field.attrib["required"]
        return arch, view
