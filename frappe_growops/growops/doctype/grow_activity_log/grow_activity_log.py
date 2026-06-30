from __future__ import annotations

import frappe
from frappe.model.document import Document

from frappe_growops.utils import normalize_text, validate_linked_company


class GrowActivityLog(Document):
	def validate(self) -> None:
		self.remarks = normalize_text(self.remarks)
		self.stage_name = normalize_text(self.stage_name)
		validate_linked_company(self.company, "Production Site", self.production_site, "Production Site")
		validate_linked_company(self.company, "Production Unit", self.production_unit, "Production Unit")
		validate_linked_company(self.company, "Grow Batch", self.grow_batch, "Grow Batch")

		if not self.performed_by and frappe.session.user != "Guest":
			self.performed_by = frappe.session.user

		if self.linked_batch_task:
			task_context = frappe.db.get_value(
				"Grow Batch Task",
				self.linked_batch_task,
				["parent", "stage_name"],
				as_dict=True,
			)
			if not task_context:
				frappe.throw("Linked Batch Task Row was not found.")
			if self.grow_batch and task_context.parent != self.grow_batch:
				frappe.throw("Linked Batch Task Row does not belong to the selected Grow Batch.")
			if not self.grow_batch:
				self.grow_batch = task_context.parent
			if not self.stage_name:
				self.stage_name = task_context.stage_name

		if self.grow_batch:
			batch = frappe.db.get_value(
				"Grow Batch",
				self.grow_batch,
				["production_site", "production_unit", "current_stage", "company"],
				as_dict=True,
			)
			if batch:
				if batch.company and self.company and batch.company != self.company:
					frappe.throw("Grow Batch belongs to another company.")
				if batch.production_site and self.production_site and batch.production_site != self.production_site:
					frappe.throw("Production Site does not match the selected batch.")
				if batch.production_unit and self.production_unit and batch.production_unit != self.production_unit:
					frappe.throw("Production Unit does not match the selected batch.")
				if not self.production_site:
					self.production_site = batch.production_site
				if not self.production_unit:
					self.production_unit = batch.production_unit
				if not self.stage_name:
					self.stage_name = batch.current_stage
