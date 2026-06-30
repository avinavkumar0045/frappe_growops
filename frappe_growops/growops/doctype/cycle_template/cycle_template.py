from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document

from frappe_growops.utils import (
	get_growops_settings,
	get_item_tray_defaults,
	is_nursery_vertical,
	normalize_grow_task_type,
	normalize_text,
	validate_linked_company,
)


class CycleTemplate(Document):
	def validate(self) -> None:
		self.vertical = self.vertical or get_growops_settings().default_vertical
		self.template_name = normalize_text(self.template_name)
		self.description = normalize_text(self.description)
		self.tray_release_stage = normalize_text(self.tray_release_stage)

		if not self.template_name:
			frappe.throw("Template Name is required.")
		if not self.reference_output_qty:
			self.reference_output_qty = 1
		if self.reference_output_qty <= 0:
			frappe.throw("Reference Output Qty must be greater than zero.")

		validate_linked_company(self.company, "Commodity", self.commodity, "Commodity")
		validate_linked_company(self.company, "Variant", self.variant, "Variant")
		if not is_nursery_vertical(self.vertical):
			self.tray_item = None
			self.tray_hold_days = 0
			self.tray_release_stage = None
		elif self.tray_item:
			tray_defaults = get_item_tray_defaults(self.tray_item)
			if not tray_defaults.get("is_nursery_tray"):
				frappe.throw(_("Tray Item must be marked as a nursery tray in Item master."))

		stage_names = []
		stage_sequences = set()
		ready_stage_count = 0
		total_duration = 0

		if not self.stages:
			frappe.throw("At least one cycle stage is required.")

		for row in self.stages:
			row.stage_name = normalize_text(row.stage_name)
			if not row.stage_name:
				frappe.throw("Stage Name is required in Cycle Stage.")
			if row.stage_name in stage_names:
				frappe.throw(f"Duplicate stage name {row.stage_name} is not allowed.")
			if row.stage_sequence in stage_sequences:
				frappe.throw(f"Duplicate stage sequence {row.stage_sequence} is not allowed.")

			stage_names.append(row.stage_name)
			stage_sequences.add(row.stage_sequence)
			total_duration += row.duration_days or 0
			ready_stage_count += 1 if row.is_ready_stage else 0

		if ready_stage_count == 0:
			last_stage = max(self.stages, key=lambda row: row.stage_sequence or 0)
			last_stage.is_ready_stage = 1
		elif ready_stage_count > 1:
			frappe.throw("Only one stage can be marked as the ready stage.")

		for row in self.tasks:
			row.stage_name = normalize_text(row.stage_name)
			row.task_name = normalize_text(row.task_name)
			row.task_type = normalize_grow_task_type(row.task_type)
			if row.stage_name not in stage_names:
				frappe.throw(f"Task stage {row.stage_name} is not defined in the stage table.")
			if not row.task_name:
				frappe.throw("Task Name is required in Cycle Task.")

		for row in self.inputs:
			row.stage_name = normalize_text(row.stage_name)
			if row.stage_name not in stage_names:
				frappe.throw(f"Input stage {row.stage_name} is not defined in the stage table.")

		if self.tray_release_stage and self.tray_release_stage not in stage_names:
			frappe.throw(_("Tray Release Stage must match one of the configured stage names."))

		self.total_duration_days = total_duration
