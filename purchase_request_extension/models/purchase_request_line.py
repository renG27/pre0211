# -*- coding: utf-8 -*-
from odoo import api, fields, models

class PurchaseRequestLine(models.Model):
    _inherit = "purchase.request.line"

    # Add the new field here
    qty_not_purchased = fields.Float(
        string="Qty Not in RFQ/PO",
        compute="_compute_qty_not_purchased",
        store=True, # Optional: for better performance and filtering
        digits="Product Unit of Measure",
    )

    # 1. OVERRIDE purchase_state field to add 'partially'
    # We must redefine it to add our new selection
    purchase_state = fields.Selection(
        string="Purchase Status",
        compute="_compute_purchase_state",
        selection=[
            ('draft', 'Draft'),
            ('sent', 'Sent'),
            ('to approve', 'To Approve'),
            ('partially', 'Partially Ordered'), # <-- OUR NEW STATE
            ('purchase', 'Purchase Order'), # This is 'Locked'
            ('done', 'Done'),
            ('cancel', 'Cancel'),
        ],
        # We can also make it stored for better performance
        # store=True, # Uncomment if you want to store it
    )

    @api.depends("product_qty", "purchased_qty")
    def _compute_qty_not_purchased(self):
        """Calculates the quantity that has not yet been ordered."""
        for line in self:
            line.qty_not_purchased = line.product_qty - line.purchased_qty

    # 1. Override the purchase_lines field to make it computed
    purchase_lines = fields.Many2many(
        comodel_name="purchase.order.line",
        string="Purchase Order Lines",
        compute="_compute_purchase_lines",
        readonly=True,
    )

    @api.depends("purchase_request_allocation_ids.purchase_line_id")
    def _compute_purchase_lines(self):
        """
        This new compute method populates the 'purchase_lines' field
        by gathering the PO lines from the allocation records.
        """
        for rec in self:
            rec.purchase_lines = rec.purchase_request_allocation_ids.mapped(
                "purchase_line_id"
            )

    @api.depends("purchase_request_allocation_ids.requested_product_uom_qty",
                 "purchase_request_allocation_ids.purchase_line_id.state")
    def _compute_purchased_qty(self):
        """
        Calculates the purchased quantity by summing the quantities from
        the allocation records.
        """
        for line in self:
            purchased_qty = 0.0
            for allocation in line.purchase_request_allocation_ids:
                if allocation.purchase_line_id.state != 'cancel':
                    purchased_qty += allocation.requested_product_uom_qty
            line.purchased_qty = purchased_qty

    # 2. UPDATE dependencies for _compute_purchase_state
    @api.depends("product_qty", # <-- ADDED
                 "purchased_qty", # <-- ADDED
                 "purchase_request_allocation_ids.purchase_line_id.state",
                 "purchase_request_allocation_ids.purchase_line_id.order_id.state")
    def _compute_purchase_state(self):
        """
        Calculates the purchase status based on the state of the PO lines
        found through the allocation records AND the quantities.
        """
        # Get the set of parent PRs we need to check at the end
        parent_requests = self.mapped('request_id')

        for rec in self:
            temp_purchase_state = 'draft' # Default to draft
            
            # 3. UPDATE logic to check quantities first
            if rec.purchased_qty == 0:
                temp_purchase_state = 'draft'
            elif rec.purchased_qty < rec.product_qty:
                # We have ordered *some*, but not all.
                temp_purchase_state = 'partially'
            elif rec.purchased_qty >= rec.product_qty:
                # We have ordered *at least* the full quantity.
                # Now we can use the old logic to set the final state.
                purchase_lines = rec.purchase_request_allocation_ids.mapped(
                    "purchase_line_id"
                )
                if purchase_lines:
                    if all(po_line.state == "done" for po_line in purchase_lines):
                        temp_purchase_state = "done"
                    elif all(po_line.state == "cancel" for po_line in purchase_lines):
                        # This shouldn't happen if _compute_purchased_qty is correct,
                        # but we keep it for safety.
                        temp_purchase_state = "cancel"
                    elif any(po_line.state == "purchase" for po_line in purchase_lines):
                        temp_purchase_state = "purchase" # 'Locked'
                    elif any(po_line.state == "to approve" for po_line in purchase_lines):
                        temp_purchase_state = "to approve"
                    elif any(po_line.state == "sent" for po_line in purchase_lines):
                        temp_purchase_state = "sent"
                    elif all(
                        po_line.state in ("draft", "cancel") for po_line in purchase_lines
                    ):
                        temp_purchase_state = "draft"
            
            rec.purchase_state = temp_purchase_state

        # =================================================================
        # START: New logic to check and set parent PR to 'Done'
        # =================================================================
        for pr in parent_requests:
            # If the PR is already done, rejected, or still in draft, skip it
            if pr.state in ('done', 'reject', 'draft'):
                continue
            
            # Check if all lines are now 'done' or 'cancel'
            if all(
                line.purchase_state in ("done", "cancel") 
                for line in pr.line_ids
            ):
                # If yes, write the 'done' state to the parent PR
                pr.write({'state': 'done'})
        # =================================================================
        # END: New logic
        # =================================================================