from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, flt, getdate, now_datetime, nowdate

from frappe_growops.utils import (
	compute_trays_required,
	get_item_tray_defaults,
	get_growops_settings,
	is_nursery_vertical,
	normalize_grow_task_type,
	validate_linked_company,
	validate_warehouse_company,
)


class GrowBatch(Document):
	def validate(self) -> None:
		settings = get_growops_settings()
		self.vertical = self.vertical or settings.default_vertical
		if not self.status:
			self.status = "Planned"

		if not self.is_new():
			self.prevent_manual_stage_history_updates()

		if not self.production_unit:
			frappe.throw(_("Production Unit is required for every batch."))

		validate_linked_company(self.company, "Grow Plan", self.grow_plan, "Grow Plan")
		validate_linked_company(self.company, "Production Site", self.production_site, "Production Site")
		validate_linked_company(self.company, "Production Unit", self.production_unit, "Production Unit")
		validate_linked_company(self.company, "Commodity", self.commodity, "Commodity")
		validate_linked_company(self.company, "Variant", self.variant, "Variant")
		validate_linked_company(
			self.company, "Cycle Template", self.cycle_template, "Cycle Template"
		)
		validate_warehouse_company(self.company, self.warehouse)

		if not self.item_code and self.variant:
			self.item_code = frappe.db.get_value("Variant", self.variant, "item_code") or frappe.db.get_value(
				"Cycle Template", self.cycle_template, "output_item"
			)

		if self.actual_sown_qty and self.ready_qty and self.ready_qty > self.actual_sown_qty:
			frappe.throw("Ready Qty cannot exceed Actual Sown Qty.")

		if self.actual_sown_qty and self.loss_qty and self.loss_qty > self.actual_sown_qty:
			frappe.throw("Loss Qty cannot exceed Actual Sown Qty.")

		self.sync_plan_item_context()
		self.normalize_batch_tasks()

		if self.cycle_template and not self.stage_logs:
			self.initialize_cycle_from_template()

		if is_nursery_vertical(self.vertical):
			validate_warehouse_company(self.company, self.tray_source_warehouse, "Tray Source Warehouse")
			self.apply_tray_plan_defaults()
		else:
			self.clear_tray_fields()
		self.sync_stock_entry_status(settings)

		if not self.current_stage and self.stage_logs:
			current_stage = next(
				(
					row
					for row in sorted(self.stage_logs, key=lambda item: item.stage_sequence or 0)
					if row.status in {"In Progress", "Pending"}
				),
				None,
			)
			if current_stage:
				self.current_stage = current_stage.stage_name
				self.current_stage_sequence = current_stage.stage_sequence

	def clear_tray_fields(self) -> None:
		self.tray_item = None
		self.tray_cell_count = 0
		self.tray_qty_reserved = 0
		self.tray_source_warehouse = None
		self.tray_status = None
		self.tray_hold_days = 0
		self.tray_release_stage = None
		self.expected_tray_release_date = None
		self.actual_tray_release_date = None

	def prevent_manual_stage_history_updates(self) -> None:
		if getattr(self.flags, "allow_stage_history_edit", False):
			return

		previous = self.get_doc_before_save()
		if not previous:
			return

		if self._stage_history_snapshot(self.stage_logs) != self._stage_history_snapshot(previous.stage_logs):
			frappe.throw(
				_("Stage history is system-managed. Use Start Work or Complete Current Step to move the batch forward.")
			)

	def _stage_history_snapshot(self, rows) -> list[tuple]:
		return [
			(
				row.name or "",
				row.stage_name or "",
				row.stage_sequence or 0,
				row.duration_days or 0,
				row.expected_start_date or "",
				row.expected_end_date or "",
				row.actual_start_date or "",
				row.actual_end_date or "",
				row.status or "",
				row.expected_loss_pct or 0,
				row.is_ready_stage or 0,
				row.notes or "",
			)
			for row in rows or []
		]

	def normalize_batch_tasks(self) -> None:
		for row in self.batch_tasks or []:
			row.task_type = normalize_grow_task_type(row.task_type)

	def sync_plan_item_context(self) -> None:
		if not self.grow_plan_line:
			return

		plan_item = (
			frappe.db.get_value(
				"Grow Plan Line",
				self.grow_plan_line,
				["item_reference", "planned_qty", "uom", "production_unit", "parent"],
				as_dict=True,
			)
			or frappe._dict()
		)
		if plan_item.item_reference:
			self.plan_item_reference = plan_item.item_reference
		if not self.planned_qty and plan_item.planned_qty:
			self.planned_qty = plan_item.planned_qty
		if not self.uom and plan_item.uom:
			self.uom = plan_item.uom
		if not self.production_unit and plan_item.production_unit:
			self.production_unit = plan_item.production_unit
		if not self.vertical and plan_item.parent:
			self.vertical = frappe.db.get_value("Grow Plan", plan_item.parent, "vertical")

	def initialize_cycle_from_template(self) -> None:
		template = frappe.get_doc("Cycle Template", self.cycle_template)
		stages = sorted(template.stages, key=lambda row: row.stage_sequence or 0)
		start_immediately = self.status == "Active"

		self.stage_logs = []
		self.batch_tasks = []

		start_date = getdate(self.sowing_date)
		offset = 0
		first_stage_name = None

		for index, stage in enumerate(stages):
			stage_start = add_days(start_date, offset)
			stage_end = add_days(stage_start, max((stage.duration_days or 1) - 1, 0))

			status = "In Progress" if index == 0 and start_immediately else "Pending"
			actual_start = start_date if index == 0 and start_immediately else None
			if index == 0:
				first_stage_name = stage.stage_name
				self.current_stage = stage.stage_name
				self.current_stage_sequence = stage.stage_sequence

			self.append(
				"stage_logs",
				{
					"stage_name": stage.stage_name,
					"stage_sequence": stage.stage_sequence,
					"duration_days": stage.duration_days,
					"expected_start_date": stage_start,
					"expected_end_date": stage_end,
					"actual_start_date": actual_start,
					"status": status,
					"expected_loss_pct": stage.expected_loss_pct,
					"is_ready_stage": stage.is_ready_stage,
				},
			)
			offset += stage.duration_days or 0

		if not self.expected_ready_date and self.stage_logs:
			self.expected_ready_date = self.stage_logs[-1].expected_end_date

		if first_stage_name and start_immediately:
			self.append_tasks_for_stage(first_stage_name, start_date, template=template)

	def append_tasks_for_stage(self, stage_name: str, stage_start_date, template=None) -> None:
		template = template or frappe.get_doc("Cycle Template", self.cycle_template)
		existing = {(row.stage_name, row.task_name) for row in self.batch_tasks}

		for task in template.tasks:
			if task.stage_name != stage_name:
				continue
			if (task.stage_name, task.task_name) in existing:
				continue

			self.append(
				"batch_tasks",
				{
					"stage_name": task.stage_name,
					"task_name": task.task_name,
					"task_type": normalize_grow_task_type(task.task_type),
					"role": task.role,
					"due_offset_days": task.due_offset_days,
					"due_date": add_days(stage_start_date, task.due_offset_days or 0),
					"status": "Pending",
					"is_mandatory": task.is_mandatory,
				},
			)

	def apply_tray_plan_defaults(self) -> None:
		if not is_nursery_vertical(self.vertical):
			self.clear_tray_fields()
			return

		template_details = (
			frappe.db.get_value(
				"Cycle Template",
				self.cycle_template,
				["tray_item", "tray_hold_days", "tray_release_stage"],
				as_dict=True,
			)
			or frappe._dict()
		)

		if not self.tray_item:
			self.tray_item = template_details.tray_item
		if not self.tray_hold_days:
			self.tray_hold_days = template_details.tray_hold_days or 0
		if not self.tray_release_stage:
			self.tray_release_stage = template_details.tray_release_stage
		if not self.tray_source_warehouse:
			self.tray_source_warehouse = frappe.db.get_value(
				"Production Site",
				self.production_site,
				"tray_store_warehouse",
			) or frappe.db.get_value("Production Site", self.production_site, "default_warehouse")

		tray_defaults = get_item_tray_defaults(self.tray_item)
		if self.tray_item and not tray_defaults.get("is_nursery_tray"):
			frappe.throw(_("Tray Item must be marked as a nursery tray in Item master."))

		if tray_defaults.get("tray_cell_count"):
			self.tray_cell_count = tray_defaults.tray_cell_count

		if self.tray_cell_count and not self.tray_qty_reserved:
			base_qty = self.actual_sown_qty or self.planned_qty
			self.tray_qty_reserved = compute_trays_required(base_qty, self.tray_cell_count)

		if self.tray_item and not self.tray_status:
			self.tray_status = "In Use" if self.status in {"Active", "Ready for Receipt"} else "Reserved"

		if self.tray_item:
			self.expected_tray_release_date = self._compute_expected_tray_release_date()

		if self.actual_tray_release_date:
			self.tray_status = "Released"
		elif self.status == "Cancelled":
			self.tray_status = "Cancelled"

	def _compute_expected_tray_release_date(self):
		if not self.sowing_date:
			return self.expected_tray_release_date

		start_date = getdate(self.sowing_date)
		if self.tray_release_stage:
			stage = next((row for row in self.stage_logs if row.stage_name == self.tray_release_stage), None)
			if stage and stage.expected_end_date:
				return getdate(stage.expected_end_date)

		hold_days = self.tray_hold_days or 0
		return add_days(start_date, hold_days)

	def ensure_stage_tasks_complete(self, stage_name: str) -> None:
		incomplete = [
			row.task_name
			for row in self.batch_tasks
			if row.stage_name == stage_name and row.is_mandatory and row.status != "Completed"
		]
		if incomplete:
			frappe.throw(
				_("Complete all mandatory tasks for stage {0} before moving ahead. Pending: {1}").format(
					frappe.bold(stage_name), ", ".join(incomplete)
				)
			)

	def get_task_row(self, task_row_name: str):
		return next((row for row in self.batch_tasks if row.name == task_row_name), None)

	def update_task_status(
		self,
		task_row_name: str,
		status: str,
		notes: str | None = None,
		completed_by: str | None = None,
	) -> None:
		task_row = self.get_task_row(task_row_name)
		if not task_row:
			frappe.throw(_("Grow Batch Task row {0} was not found in this batch.").format(task_row_name))

		task_row.status = status
		if notes is not None:
			task_row.notes = notes
		if status == "Completed":
			task_row.completed_on = now_datetime()
			task_row.completed_by = completed_by or frappe.session.user
		elif status != "Completed":
			task_row.completed_on = None
			task_row.completed_by = None

	def maybe_release_trays(self, stage_name: str | None = None, final_release: bool = False) -> None:
		if not self.tray_item or self.actual_tray_release_date:
			return
		if final_release or (self.tray_release_stage and self.tray_release_stage == stage_name):
			self.actual_tray_release_date = getdate(now_datetime())
			self.tray_status = "Released"

	@frappe.whitelist()
	def get_dashboard_data(self) -> dict:
		self.reload()
		self.sync_plan_item_context()
		stages = sorted(self.stage_logs or [], key=lambda row: row.stage_sequence or 0)
		tasks = list(self.batch_tasks or [])
		today = getdate(nowdate())

		total_stages = len(stages)
		completed_stages = len([row for row in stages if row.status == "Completed"])
		active_stage = next((row for row in stages if row.status == "In Progress"), None)
		current_stage_index = next(
			(index + 1 for index, row in enumerate(stages) if row.status == "In Progress"),
			completed_stages or (1 if stages else 0),
		)

		total_duration_days = sum(max(flt(row.duration_days or 1), 1) for row in stages) or 1
		elapsed_duration_days = 0.0
		for row in stages:
			duration = max(flt(row.duration_days or 1), 1)
			if row.status == "Completed":
				elapsed_duration_days += duration
				continue
			if row.status == "In Progress":
				start_date = getdate(row.actual_start_date or row.expected_start_date or today)
				elapsed_days = max((today - start_date).days + 1, 0)
				elapsed_duration_days += min(duration, elapsed_days)
				break
			break

		execution_progress_pct = min(round((elapsed_duration_days / total_duration_days) * 100, 1), 100)
		base_qty = flt(self.actual_sown_qty or self.planned_qty)
		ready_progress_pct = round((flt(self.ready_qty) / base_qty) * 100, 1) if base_qty else 0
		loss_progress_pct = round((flt(self.loss_qty) / base_qty) * 100, 1) if base_qty else 0

		open_tasks = [row for row in tasks if row.status not in {"Completed", "Skipped"}]
		overdue_tasks = [
			row for row in open_tasks if row.due_date and getdate(row.due_date) < today and row.status != "Completed"
		]
		next_task = min(
			(row for row in open_tasks if row.due_date),
			key=lambda row: getdate(row.due_date),
			default=None,
		)

		days_to_ready = (getdate(self.expected_ready_date) - today).days if self.expected_ready_date else None
		days_to_tray_release = (
			(getdate(self.expected_tray_release_date) - today).days if self.expected_tray_release_date else None
		)

		stage_rows = []
		for index, row in enumerate(stages, start=1):
			stage_rows.append(
				{
					"stage_name": row.stage_name,
					"stage_sequence": row.stage_sequence,
					"status": row.status,
					"duration_days": row.duration_days,
					"expected_start_date": row.expected_start_date,
					"expected_end_date": row.expected_end_date,
					"actual_start_date": row.actual_start_date,
					"actual_end_date": row.actual_end_date,
					"is_ready_stage": row.is_ready_stage,
					"is_current": row.status == "In Progress",
					"is_completed": row.status == "Completed",
					"index": index,
				}
			)

		task_rows = [
			{
				"name": row.name,
				"task_name": row.task_name,
				"stage_name": row.stage_name,
				"status": row.status,
				"due_date": row.due_date,
				"is_mandatory": row.is_mandatory,
				"assigned_to": row.assigned_to,
			}
			for row in sorted(tasks, key=lambda item: (item.due_date or "9999-12-31", item.stage_name or "", item.idx or 0))
		]

		return {
			"summary": {
				"status": self.status,
				"current_stage": self.current_stage,
				"current_stage_index": current_stage_index,
				"total_stages": total_stages,
				"completed_stages": completed_stages,
				"execution_progress_pct": execution_progress_pct,
				"ready_progress_pct": ready_progress_pct,
				"loss_progress_pct": loss_progress_pct,
				"planned_qty": self.planned_qty,
				"actual_sown_qty": self.actual_sown_qty,
				"ready_qty": self.ready_qty,
				"loss_qty": self.loss_qty,
				"uom": self.uom,
				"plan_item_reference": self.plan_item_reference,
				"grow_plan": self.grow_plan,
				"tray_status": self.tray_status,
				"tray_qty_reserved": self.tray_qty_reserved,
				"stock_entry_status": self.stock_entry_status,
				"overdue_tasks": len(overdue_tasks),
				"open_tasks": len(open_tasks),
				"days_to_ready": days_to_ready,
				"days_to_tray_release": days_to_tray_release,
				"next_task_name": next_task.task_name if next_task else None,
				"next_task_due_date": next_task.due_date if next_task else None,
				"visual_stage": min(max(round((current_stage_index / total_stages) * 4) if total_stages else 0, 0), 4),
				"active_stage_name": active_stage.stage_name if active_stage else None,
			},
			"stages": stage_rows,
			"tasks": task_rows[:8],
		}

	@frappe.whitelist()
	def start_batch(self) -> str:
		self.reload()

		if self.status not in {"Planned"}:
			frappe.throw(_("Only planned batches can be started."))

		stage_logs = sorted(self.stage_logs, key=lambda row: row.stage_sequence or 0)
		first_stage = next((row for row in stage_logs if row.status == "Pending"), None)
		if not first_stage:
			frappe.throw(_("No pending stage was found for this batch."))

		first_stage.status = "In Progress"
		first_stage.actual_start_date = getdate(now_datetime())
		self.current_stage = first_stage.stage_name
		self.current_stage_sequence = first_stage.stage_sequence
		self.status = "Active"
		if not self.actual_sown_qty:
			self.actual_sown_qty = self.planned_qty
		self.append_tasks_for_stage(first_stage.stage_name, first_stage.actual_start_date)
		if self.tray_item and not self.actual_tray_release_date:
			self.tray_status = "In Use"

		self.flags.allow_stage_history_edit = True
		self.save()
		return self.name

	@frappe.whitelist()
	def move_to_next_stage(self) -> str:
		self.reload()
		settings = get_growops_settings()

		stage_logs = sorted(self.stage_logs, key=lambda row: row.stage_sequence or 0)
		current = next((row for row in stage_logs if row.status == "In Progress"), None)
		if not current:
			frappe.throw("No active stage was found for this batch.")

		self.ensure_stage_tasks_complete(current.stage_name)

		current.status = "Completed"
		current.actual_end_date = getdate(now_datetime())
		self.maybe_release_trays(current.stage_name)

		next_stage = next(
			(row for row in stage_logs if (row.stage_sequence or 0) > (current.stage_sequence or 0)),
			None,
		)

		if next_stage:
			next_stage.status = "In Progress"
			next_stage.actual_start_date = getdate(now_datetime())
			self.current_stage = next_stage.stage_name
			self.current_stage_sequence = next_stage.stage_sequence
			self.status = "Active"
			self.append_tasks_for_stage(next_stage.stage_name, next_stage.actual_start_date)
		else:
			if not self.ready_qty:
				self.ready_qty = max(flt(self.actual_sown_qty) - flt(self.loss_qty), 0)
			self.current_stage = current.stage_name
			self.current_stage_sequence = current.stage_sequence
			self.maybe_release_trays(final_release=True)
			if settings.enable_stock_integration:
				self.status = "Ready for Receipt"
				if settings.auto_create_ready_stock_entry:
					self.create_ready_stock_entry(
						submit=bool(settings.auto_submit_ready_stock_entry),
						save_batch=False,
						from_workflow=True,
					)
			else:
				self.status = "Closed"

		if self.tray_item and not self.actual_tray_release_date and self.status == "Active":
			self.tray_status = "In Use"

		self.flags.allow_stage_history_edit = True
		self.save()
		return self.name

	def _get_ready_stock_qty(self, settings: frappe._dict) -> float:
		ready_qty = flt(self.ready_qty)
		if ready_qty <= 0 and settings.require_ready_qty_before_stock_entry:
			frappe.throw(_("Ready Qty is required before creating the stock receipt."))
		if ready_qty <= 0:
			ready_qty = max(flt(self.actual_sown_qty) - flt(self.loss_qty), 0)
		if ready_qty <= 0:
			frappe.throw(_("A positive ready quantity is required before creating the stock receipt."))
		return ready_qty

	def _get_ready_warehouse(self) -> str:
		ready_warehouse = frappe.db.get_value("Production Site", self.production_site, "ready_warehouse")
		if not ready_warehouse:
			frappe.throw(_("Ready Warehouse is required in Production Site before posting stock."))
		return ready_warehouse

	def sync_stock_entry_status(self, settings: frappe._dict | None = None) -> None:
		settings = settings or get_growops_settings()
		if not settings.enable_stock_integration:
			self.stock_entry_status = "Not Required"
			return

		if not self.stock_entry:
			self.stock_entry_status = "Not Created"
			return

		docstatus = frappe.db.get_value("Stock Entry", self.stock_entry, "docstatus")
		if docstatus is None:
			self.stock_entry_status = "Missing"
			return
		if docstatus == 0:
			self.stock_entry_status = "Draft"
			return
		if docstatus == 2:
			self.stock_entry_status = "Cancelled"
			if self.status in {"Stocked", "Closed"}:
				self.status = "Ready for Receipt"
			return

		self.stock_entry_status = "Submitted"
		if settings.close_batch_after_stock_receipt:
			self.status = "Closed"
		elif self.status in {"Ready for Receipt", "Planned", "Active"}:
			self.status = "Stocked"

	@frappe.whitelist()
	def create_ready_stock_entry(
		self, submit: bool | None = None, save_batch: bool = True, from_workflow: bool = False
	) -> str:
		settings = get_growops_settings()
		if not settings.enable_stock_integration:
			frappe.throw(_("Stock integration is disabled in GrowOps Settings."))
		if not self.item_code:
			frappe.throw(_("ERPNext Item is required before posting ready stock."))
		if self.status not in {"Ready for Receipt", "Stocked", "Closed"} and not from_workflow:
			frappe.throw(_("Stock receipt can only be created after the batch is ready."))

		if self.stock_entry and frappe.db.exists("Stock Entry", self.stock_entry):
			stock_entry = frappe.get_doc("Stock Entry", self.stock_entry)
		else:
			qty = self._get_ready_stock_qty(settings)
			target_warehouse = self._get_ready_warehouse()
			stock_entry = frappe.get_doc(
				{
					"doctype": "Stock Entry",
					"company": self.company,
					"stock_entry_type": settings.ready_stock_entry_type or "Material Receipt",
					"to_warehouse": target_warehouse,
					"posting_date": nowdate(),
					"remarks": f"Ready stock receipt for Grow Batch {self.name}",
					"items": [
						{
							"item_code": self.item_code,
							"qty": qty,
							"uom": self.uom,
							"t_warehouse": target_warehouse,
							"basic_rate": 0,
							"allow_zero_valuation_rate": 1,
						}
					],
				}
			)
			stock_entry.insert(ignore_permissions=True)
			self.stock_entry = stock_entry.name

		if submit is None:
			submit = bool(settings.auto_submit_ready_stock_entry)
		if submit and stock_entry.docstatus == 0:
			stock_entry.submit()

		self.sync_stock_entry_status(settings)
		if save_batch:
			self.save()
		return stock_entry.name

	@frappe.whitelist()
	def close_batch(self) -> str:
		settings = get_growops_settings()
		self.reload()
		self.sync_stock_entry_status(settings)
		if settings.require_stock_receipt_before_batch_close and settings.enable_stock_integration:
			if self.stock_entry_status != "Submitted":
				frappe.throw(_("Submit the ready stock entry before closing this batch."))

		self.status = "Closed"
		self.save()
		return self.name


def sync_batches_for_stock_entry(doc, method=None) -> None:
	batch_names = frappe.get_all("Grow Batch", filters={"stock_entry": doc.name}, pluck="name")
	for batch_name in batch_names:
		batch = frappe.get_doc("Grow Batch", batch_name)
		batch.sync_stock_entry_status()
		batch.save(ignore_permissions=True)

		if batch.grow_plan:
			plan = frappe.get_doc("Grow Plan", batch.grow_plan)
			site_defaults = plan._get_site_defaults()
			plan._prepare_plan_rows(site_defaults)
			plan._refresh_planned_materials()
			plan.refresh_execution_metrics(site_defaults=site_defaults, settings=get_growops_settings())
			plan.flags.ignore_validate_update_after_submit = True
			plan.save(ignore_permissions=True)
