from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime, nowdate

from frappe_growops.utils import normalize_text

OPEN_TASK_STATUSES = {"Pending", "In Progress"}
ACTIVE_BATCH_STATUSES = {"Planned", "Active", "Ready for Receipt", "Stocked"}


def _get_batch_filters(
	company: str,
	production_site: str | None = None,
	production_unit: str | None = None,
	vertical: str | None = None,
) -> dict:
	filters: dict[str, object] = {"company": company}
	if production_site:
		filters["production_site"] = production_site
	if production_unit:
		filters["production_unit"] = production_unit
	if vertical:
		filters["vertical"] = vertical
	return filters


@frappe.whitelist()
def get_today_work(
	company: str,
	production_site: str | None = None,
	production_unit: str | None = None,
	vertical: str | None = None,
	include_future: int | str = 0,
) -> dict:
	if not company:
		frappe.throw(_("Company is required."))

	today = getdate(nowdate())
	include_future = cint(include_future)
	batch_filters = _get_batch_filters(company, production_site, production_unit, vertical)
	batch_filters["status"] = ["in", list(ACTIVE_BATCH_STATUSES)]

	batches = frappe.get_all(
		"Grow Batch",
		filters=batch_filters,
		fields=[
			"name",
			"status",
			"current_stage",
			"production_site",
			"production_unit",
			"commodity",
			"variant",
			"item_code",
			"uom",
			"planned_qty",
			"actual_sown_qty",
			"ready_qty",
			"loss_qty",
			"expected_ready_date",
			"stock_entry_status",
			"tray_status",
		],
		order_by="expected_ready_date asc, modified asc",
	)
	batch_map = {row.name: row for row in batches}

	if not batch_map:
		return {"summary": {"open_tasks": 0, "overdue_tasks": 0, "at_risk_batches": 0}, "tasks": [], "at_risk_batches": []}

	task_rows = frappe.get_all(
		"Grow Batch Task",
		filters={
			"parenttype": "Grow Batch",
			"parent": ["in", list(batch_map)],
			"status": ["in", list(OPEN_TASK_STATUSES)],
		},
		fields=[
			"name",
			"parent as grow_batch",
			"stage_name",
			"task_name",
			"task_type",
			"role",
			"assigned_to",
			"due_date",
			"status",
			"is_mandatory",
		],
		order_by="due_date asc, idx asc",
	)

	tasks = []
	overdue_batches = set()
	for row in task_rows:
		if not include_future and row.due_date and getdate(row.due_date) > today:
			continue
		is_overdue = bool(row.due_date and getdate(row.due_date) < today)
		if is_overdue:
			overdue_batches.add(row.grow_batch)
		batch = batch_map.get(row.grow_batch)
		if not batch:
			continue
		tasks.append(
			{
				"name": row.name,
				"grow_batch": row.grow_batch,
				"batch_status": batch.status,
				"production_site": batch.production_site,
				"production_unit": batch.production_unit,
				"commodity": batch.commodity,
				"variant": batch.variant,
				"stage_name": row.stage_name,
				"task_name": row.task_name,
				"task_type": row.task_type,
				"role": row.role,
				"assigned_to": row.assigned_to,
				"due_date": row.due_date,
				"status": row.status,
				"is_mandatory": row.is_mandatory,
				"is_overdue": is_overdue,
			}
		)

	at_risk_batches = []
	for batch in batches:
		flags = []
		if batch.name in overdue_batches:
			flags.append("overdue_task")
		if batch.expected_ready_date and getdate(batch.expected_ready_date) < today and batch.status not in {"Closed", "Cancelled"}:
			flags.append("delayed_output")
		if batch.status == "Ready for Receipt" and batch.stock_entry_status not in {"Submitted", "Draft"}:
			flags.append("inventory_pending")
		if not flags:
			continue
		at_risk_batches.append(
			{
				"name": batch.name,
				"status": batch.status,
				"current_stage": batch.current_stage,
				"production_site": batch.production_site,
				"production_unit": batch.production_unit,
				"commodity": batch.commodity,
				"variant": batch.variant,
				"expected_ready_date": batch.expected_ready_date,
				"ready_qty": batch.ready_qty,
				"loss_qty": batch.loss_qty,
				"uom": batch.uom,
				"risk_flags": flags,
			}
		)

	return {
		"summary": {
			"open_tasks": len(tasks),
			"overdue_tasks": len([row for row in tasks if row["is_overdue"]]),
			"at_risk_batches": len(at_risk_batches),
		},
		"tasks": tasks,
		"at_risk_batches": at_risk_batches,
	}


@frappe.whitelist()
def mark_batch_task(
	task_row_name: str,
	status: str = "Completed",
	notes: str | None = None,
	activity_type: str | None = None,
	activity_status: str | None = None,
	qty_observed: float | int | None = None,
	duration_minutes: int | None = None,
) -> dict:
	if not task_row_name:
		frappe.throw(_("Task row is required."))
	if status not in {"Pending", "In Progress", "Completed", "Skipped"}:
		frappe.throw(_("Unsupported task status {0}.").format(status))

	task_context = frappe.db.get_value(
		"Grow Batch Task",
		task_row_name,
		["parent", "task_name", "stage_name", "task_type"],
		as_dict=True,
	)
	if not task_context:
		frappe.throw(_("Grow Batch Task row was not found."))

	batch = frappe.get_doc("Grow Batch", task_context.parent)
	batch.update_task_status(
		task_row_name=task_row_name,
		status=status,
		notes=normalize_text(notes),
		completed_by=frappe.session.user,
	)
	batch.save()

	log_name = None
	if activity_type or notes or qty_observed or duration_minutes:
		log_name = _create_activity_log(
			batch=batch,
			stage_name=task_context.stage_name,
			activity_type=activity_type or task_context.task_type or "General Update",
			activity_status=activity_status or ("Completed" if status == "Completed" else "Partially Completed"),
			qty_observed=qty_observed,
			duration_minutes=duration_minutes,
			remarks=notes or task_context.task_name,
			linked_batch_task=task_row_name,
		)

	return {"grow_batch": batch.name, "task_row": task_row_name, "status": status, "activity_log": log_name}


@frappe.whitelist()
def record_batch_outcome(
	grow_batch: str,
	actual_sown_qty: float | int | None = None,
	ready_qty: float | int | None = None,
	loss_qty: float | int | None = None,
	remarks: str | None = None,
	activity_type: str | None = None,
) -> dict:
	if not grow_batch:
		frappe.throw(_("Grow Batch is required."))

	batch = frappe.get_doc("Grow Batch", grow_batch)
	if actual_sown_qty is not None:
		batch.actual_sown_qty = flt(actual_sown_qty)
	if ready_qty is not None:
		batch.ready_qty = flt(ready_qty)
	if loss_qty is not None:
		batch.loss_qty = flt(loss_qty)
	if remarks:
		batch.notes = normalize_text("\n".join(filter(None, [batch.notes, remarks])))
	batch.save()

	log_name = None
	if any(value is not None for value in (actual_sown_qty, ready_qty, loss_qty)) or remarks:
		inferred_type = activity_type or "General Update"
		qty_observed = None
		if ready_qty is not None and loss_qty is None:
			inferred_type = activity_type or "Output Update"
			qty_observed = ready_qty
		elif loss_qty is not None and ready_qty is None:
			inferred_type = activity_type or "Loss Update"
			qty_observed = loss_qty
		log_name = _create_activity_log(
			batch=batch,
			stage_name=batch.current_stage,
			activity_type=inferred_type,
			activity_status="Completed",
			qty_observed=qty_observed,
			remarks=remarks,
		)

	return {
		"grow_batch": batch.name,
		"status": batch.status,
		"actual_sown_qty": batch.actual_sown_qty,
		"ready_qty": batch.ready_qty,
		"loss_qty": batch.loss_qty,
		"activity_log": log_name,
	}


def _create_activity_log(
	batch,
	stage_name: str | None,
	activity_type: str,
	activity_status: str,
	qty_observed: float | int | None = None,
	duration_minutes: int | None = None,
	remarks: str | None = None,
	linked_batch_task: str | None = None,
) -> str:
	log = frappe.get_doc(
		{
			"doctype": "Grow Activity Log",
			"company": batch.company,
			"activity_date": nowdate(),
			"production_site": batch.production_site,
			"production_unit": batch.production_unit,
			"grow_batch": batch.name,
			"stage_name": stage_name,
			"activity_type": activity_type,
			"activity_status": activity_status,
			"performed_by": frappe.session.user if frappe.session.user != "Guest" else None,
			"duration_minutes": duration_minutes,
			"qty_observed": qty_observed,
			"linked_batch_task": linked_batch_task,
			"remarks": normalize_text(remarks),
		}
	)
	log.insert()
	return log.name
