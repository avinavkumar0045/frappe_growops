from __future__ import annotations

import frappe
from frappe.model.document import Document

from frappe_growops.utils import (
	get_growops_settings,
	normalize_text,
	validate_linked_company,
	validate_warehouse_company,
)


class ProductionUnit(Document):
	def validate(self) -> None:
		self.vertical = self.vertical or get_growops_settings().default_vertical
		self.unit_name = normalize_text(self.unit_name)
		self.unit_type = normalize_text(self.unit_type)
		self.description = normalize_text(self.description)

		if not self.unit_name:
			frappe.throw("Unit Name is required.")

		validate_linked_company(self.company, "Production Site", self.production_site, "Production Site")
		validate_warehouse_company(self.company, self.warehouse, "Unit Warehouse")
