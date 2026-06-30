from __future__ import annotations

from frappe.model.document import Document


class GrowOpsSettings(Document):
	def validate(self) -> None:
		if not self.reserve_sales_order_demand_on:
			self.reserve_sales_order_demand_on = "Submitted"
		if self.ready_stock_entry_type not in {"", None, "Material Receipt"}:
			self.ready_stock_entry_type = "Material Receipt"
		if not self.ready_stock_entry_type:
			self.ready_stock_entry_type = "Material Receipt"

		if self.auto_submit_ready_stock_entry and not self.auto_create_ready_stock_entry:
			self.auto_create_ready_stock_entry = 1
