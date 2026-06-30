from __future__ import annotations

import frappe
from frappe.model.document import Document

from frappe_growops.utils import normalize_text, validate_linked_company


class Variant(Document):
	def validate(self) -> None:
		self.variant_name = normalize_text(self.variant_name)
		self.description = normalize_text(self.description)

		if not self.variant_name:
			frappe.throw("Variant Name is required.")

		validate_linked_company(self.company, "Commodity", self.commodity, "Commodity")
		validate_linked_company(
			self.company, "Cycle Template", self.default_cycle_template, "Default Cycle Template"
		)

		crop_from_variant = frappe.db.get_value("Commodity", self.commodity, "name")
		if self.commodity and not crop_from_variant:
			frappe.throw(f"Commodity {self.commodity} was not found.")
