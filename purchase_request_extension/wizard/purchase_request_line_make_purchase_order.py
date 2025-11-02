# -*- coding: utf-8 -*-
from odoo import _, api, models
from collections import defaultdict

class PurchaseRequestLineMakePurchaseOrder(models.TransientModel):
    _inherit = "purchase.request.line.make.purchase.order"

    # --- HELPER METHODS FROM THE ORIGINAL OCA MODULE ---
    @api.model
    def _get_purchase_line_onchange_fields(self):
        return ["product_uom", "price_unit", "name", "taxes_id"]

    @api.model
    def _execute_purchase_line_onchange(self, vals):
        cls = self.env["purchase.order.line"]
        onchanges_dict = {
            "onchange_product_id": self._get_purchase_line_onchange_fields()
        }
        for onchange_method, field_list in onchanges_dict.items():
            if any(f not in vals for f in field_list):
                cache_obj = cls.new(vals)
                getattr(cache_obj, onchange_method)()
                for field in field_list:
                    if field not in vals and cache_obj[field]:
                        vals[field] = cache_obj._fields[field].convert_to_write(
                            cache_obj[field], cache_obj
                        )

    # --- OUR CUSTOM METHODS ---

    @api.model
    def _prepare_item(self, line):
        res = super()._prepare_item(line)
        remaining_qty = line.product_qty - line.purchased_qty
        res["product_qty"] = remaining_qty if remaining_qty > 0 else 0
        return res

    def make_purchase_order(self):
        # 1. Group the wizard lines by product
        grouped_items = defaultdict(list)
        for item in self.item_ids:
            if item.product_qty > 0:
                grouped_items[item.product_id].append(item)

        all_lines = self.item_ids.mapped('line_id')
        self._check_valid_request_line(all_lines.ids)

        # =================================================================
        # START: Logic to combine Source Document names
        # =================================================================
        source_docs = []
        for line in all_lines:
            # Use the PR's 'Source Document' (origin) if it exists,
            # otherwise, fall back to its 'Request Reference' (name).
            source_docs.append(line.request_id.origin or line.request_id.name)
        # Join the unique, sorted names into a single string
        origin_string = ", ".join(sorted(list(set(source_docs))))
        # =================================================================
        # END: Logic to combine Source Document names
        # =================================================================

        # 2. Create the parent Purchase Order
        po_data = self._prepare_purchase_order(
            all_lines[0].request_id.picking_type_id,
            all_lines[0].request_id.group_id,
            all_lines[0].company_id,
            origin_string,
        )
        purchase_order = self.env["purchase.order"].create(po_data)
        purchase_order.onchange_partner_id()

        # 3. Create aggregated PO Lines and specific Allocations
        for product, items in grouped_items.items():
            
            total_qty_in_po_uom = sum(
                item.product_uom_id._compute_quantity(
                    item.product_qty, product.uom_po_id or product.uom_id
                ) for item in items
            )

            min_qty = items[0].line_id._get_supplier_min_qty(
                product, purchase_order.partner_id
            )
            final_qty = max(total_qty_in_po_uom, min_qty)
            
            po_line_vals = {
                "name": product.name,
                "order_id": purchase_order.id,
                "product_id": product.id,
                "product_uom": product.uom_po_id.id or product.uom_id.id,
                "product_qty": final_qty,
                "price_unit": 0.0,
                "date_planned": min(item.line_id.date_required for item in items),
            }
            self._execute_purchase_line_onchange(po_line_vals)
            new_po_line = self.env["purchase.order.line"].create(po_line_vals)

            # 4. Create an allocation for EACH wizard line
            for item in items:
                self.env["purchase.request.allocation"].create({
                    "purchase_request_line_id": item.line_id.id,
                    "purchase_line_id": new_po_line.id,
                    "requested_product_uom_qty": item.product_qty,
                })
        # =================================================================
        # START: New logic to update PR state to 'In Progress'
        # =================================================================
        # Get all the unique Purchase Requests this wizard is processing
        all_requests = all_lines.mapped('request_id')
        
        # Find just the requests that are still in the 'approved' state
        requests_to_update = all_requests.filtered(
            lambda r: r.state == 'approved'
        )
        
        # Set their state to 'in_progress'
        if requests_to_update:
            requests_to_update.write({'state': 'in_progress'})
        # =================================================================
        # END: New logic
        # =================================================================

        return {
            "domain": [("id", "=", purchase_order.id)],
            "name": _("Purchase Order"),
            "view_mode": "form",
            "res_model": "purchase.order",
            "res_id": purchase_order.id,
            "type": "ir.actions.act_window",
        }