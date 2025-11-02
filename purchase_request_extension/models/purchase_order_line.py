# -*- coding: utf-8 -*-
from odoo import api, fields, models

class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    # Override the field to make it computed
    purchase_request_lines = fields.Many2many(
        comodel_name="purchase.request.line",
        string="Purchase Request Lines",
        compute="_compute_purchase_request_lines",
    )

    @api.depends("purchase_request_allocation_ids.purchase_request_line_id")
    def _compute_purchase_request_lines(self):
        """
        This method populates the field by gathering the PR lines
        from the allocation records, which makes the tags in the view
        clickable again.
        """
        for line in self:
            line.purchase_request_lines = line.purchase_request_allocation_ids.mapped(
                "purchase_request_line_id"
            )