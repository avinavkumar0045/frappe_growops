from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = get_columns()
	data = get_data(filters)
	chart = get_chart_data(data)
	report_summary = get_report_summary(data)
	return columns, data, None, chart, report_summary


def get_columns():
	return [
		{"fieldname": "name", "label": _("Grow Batch"), "fieldtype": "Link", "options": "Grow Batch", "width": 140},
		{"fieldname": "status", "label": _("Batch State"), "fieldtype": "Data", "width": 130},
		{"fieldname": "current_stage", "label": _("Current Stage"), "fieldtype": "Data", "width": 130},
		{"fieldname": "grow_plan", "label": _("Grow Plan"), "fieldtype": "Link", "options": "Grow Plan", "width": 140},
		{"fieldname": "vertical", "label": _("Vertical"), "fieldtype": "Data", "width": 130},
		{
			"fieldname": "production_site",
			"label": _("Production Site"),
			"fieldtype": "Link",
			"options": "Production Site",
			"width": 220,
		},
		{
			"fieldname": "production_unit",
			"label": _("Production Unit"),
			"fieldtype": "Link",
			"options": "Production Unit",
			"width": 220,
		},
		{"fieldname": "sowing_date", "label": _("Start Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "expected_ready_date", "label": _("Expected Completion"), "fieldtype": "Date", "width": 120},
		{"fieldname": "planned_qty", "label": _("Planned Qty"), "fieldtype": "Float", "width": 100},
		{"fieldname": "ready_qty", "label": _("Ready Qty"), "fieldtype": "Float", "width": 100},
		{"fieldname": "loss_qty", "label": _("Loss Qty"), "fieldtype": "Float", "width": 100},
		{"fieldname": "is_delayed", "label": _("Delayed"), "fieldtype": "Data", "width": 80},
	]


def get_data(filters):
	query_filters = {"company": filters.company}
	for key in ("vertical", "production_site", "production_unit", "status"):
		if filters.get(key):
			query_filters[key] = filters.get(key)

	data = frappe.get_all(
		"Grow Batch",
		filters=query_filters,
		fields=[
			"name",
			"status",
			"current_stage",
			"grow_plan",
			"vertical",
			"production_site",
			"production_unit",
			"sowing_date",
			"expected_ready_date",
			"planned_qty",
			"ready_qty",
			"loss_qty",
		],
		order_by="sowing_date desc, modified desc",
	)

	today = getdate(nowdate())
	closed_like_statuses = {"Ready for Receipt", "Stocked", "Closed", "Cancelled"}
	for row in data:
		row.is_delayed = (
			"Yes"
			if row.expected_ready_date and getdate(row.expected_ready_date) < today and row.status not in closed_like_statuses
			else "No"
		)
	return data


def get_chart_data(data):
	if not data:
		return None

	status_counts = {}
	for row in data:
		status_counts[row.status] = status_counts.get(row.status, 0) + 1

	labels = list(status_counts.keys())
	values = [status_counts[label] for label in labels]
	return {
		"data": {"labels": labels, "datasets": [{"name": _("Batches"), "values": values}]},
		"type": "bar",
		"colors": ["#16A34A"],
	}


def get_report_summary(data):
	if not data:
		return None

	active = len([row for row in data if row.status == "Active"])
	ready = len([row for row in data if row.status in {"Ready for Receipt", "Stocked", "Closed"}])
	delayed = len([row for row in data if row.is_delayed == "Yes"])
	total_ready_qty = sum(flt(row.ready_qty) for row in data)
	return [
		{"value": len(data), "indicator": "Blue", "label": _("Batches"), "datatype": "Int"},
		{"value": active, "indicator": "Orange" if active else "Blue", "label": _("Active"), "datatype": "Int"},
		{"value": ready, "indicator": "Green" if ready else "Blue", "label": _("Ready / Closed"), "datatype": "Int"},
		{
			"value": delayed,
			"indicator": "Red" if delayed else "Green",
			"label": _("Delayed"),
			"datatype": "Int",
		},
		{"value": total_ready_qty, "indicator": "Green", "label": _("Ready Qty"), "datatype": "Float"},
	]
