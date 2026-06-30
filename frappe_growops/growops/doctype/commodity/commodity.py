from __future__ import annotations

import frappe
from frappe.model.document import Document

from frappe_growops.utils import normalize_text


class Commodity(Document):
	def validate(self) -> None:
		self.commodity_name = normalize_text(self.commodity_name)
		self.commodity_category = normalize_text(self.commodity_category)

		if not self.commodity_name:
			frappe.throw("Commodity Name is required.")
