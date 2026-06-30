from __future__ import annotations

import frappe
from frappe.model.document import Document

from frappe_growops.utils import (
	get_growops_settings,
	is_nursery_vertical,
	normalize_text,
	validate_warehouse_company,
)


class ProductionSite(Document):
	def validate(self) -> None:
		self.vertical = self.vertical or get_growops_settings().default_vertical
		self.site_name = normalize_text(self.site_name)
		self.location = normalize_text(self.location)
		self.description = normalize_text(self.description)

		if not self.site_name:
			frappe.throw("Site Name is required.")

		validate_warehouse_company(self.company, self.default_warehouse, "Default Warehouse")
		validate_warehouse_company(self.company, self.wip_warehouse, "WIP Warehouse")
		validate_warehouse_company(self.company, self.ready_warehouse, "Ready Warehouse")

		if not is_nursery_vertical(self.vertical):
			self.tray_store_warehouse = None
			self.tray_cleaning_warehouse = None
			return

		validate_warehouse_company(self.company, self.tray_store_warehouse, "Tray Store Warehouse")
		validate_warehouse_company(self.company, self.tray_cleaning_warehouse, "Tray Cleaning Warehouse")
