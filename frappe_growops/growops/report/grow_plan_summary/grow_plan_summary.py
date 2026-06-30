from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = get_columns()
	data = get_data(filters)
	chart = get_chart_data(data)
	report_summary = get_report_summary(data)
	return columns, data, None, chart, report_summary


def get_columns():
	return [
		{"fieldname": "name", "label": _("Grow Plan"), "fieldtype": "Link", "options": "Grow Plan", "width": 140},
		{"fieldname": "status", "label": _("Plan State"), "fieldtype": "Data", "width": 140},
		{"fieldname": "vertical", "label": _("Vertical"), "fieldtype": "Data", "width": 140},
		{
			"fieldname": "production_site",
			"label": _("Production Site"),
			"fieldtype": "Link",
			"options": "Production Site",
			"width": 220,
		},
		{"fieldname": "planned_date", "label": _("Planned Start"), "fieldtype": "Date", "width": 110},
		{"fieldname": "total_planned_qty", "label": _("Planned Qty"), "fieldtype": "Float", "width": 110},
		{"fieldname": "total_linked_batches", "label": _("Batches"), "fieldtype": "Int", "width": 90},
		{"fieldname": "execution_progress_pct", "label": _("Progress %"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "material_shortage_count", "label": _("Material Issues"), "fieldtype": "Int", "width": 110},
		{"fieldname": "total_tray_shortage", "label": _("Tray Shortage"), "fieldtype": "Float", "width": 110},
		{"fieldname": "delayed_batches", "label": _("Delayed Batches"), "fieldtype": "Int", "width": 110},
	]


def get_data(filters):
	query_filters = {"company": filters.company}
	for key in ("vertical", "production_site", "status"):
		if filters.get(key):
			query_filters[key] = filters.get(key)

	if filters.get("from_date"):
		query_filters["planned_date"] = [">=", filters.from_date]
	if filters.get("to_date"):
		if query_filters.get("planned_date"):
			query_filters["planned_date"] = ["between", [filters.from_date, filters.to_date]]
		else:
			query_filters["planned_date"] = ["<=", filters.to_date]

	return frappe.get_all(
		"Grow Plan",
		filters=query_filters,
		fields=[
			"name",
			"status",
			"vertical",
			"production_site",
			"planned_date",
			"total_planned_qty",
			"total_linked_batches",
			"execution_progress_pct",
			"material_shortage_count",
			"total_tray_shortage",
			"delayed_batches",
		],
		order_by="planned_date desc, modified desc",
	)


def get_chart_data(data):
	if not data:
		return None

	status_counts = {}
	for row in data:
		status_counts[row.status] = status_counts.get(row.status, 0) + 1

	labels = list(status_counts.keys())
	values = [status_counts[label] for label in labels]
	return {
		"data": {"labels": labels, "datasets": [{"name": _("Plans"), "values": values}]},
		"type": "bar",
		"colors": ["#4F8EF7"],
	}


def get_report_summary(data):
	if not data:
		return None

	total_qty = sum(flt(row.total_planned_qty) for row in data)
	total_batches = sum(int(row.total_linked_batches or 0) for row in data)
	total_material_issues = sum(int(row.material_shortage_count or 0) for row in data)
	total_tray_shortage = sum(flt(row.total_tray_shortage) for row in data)
	return [
		{"value": len(data), "indicator": "Blue", "label": _("Plans"), "datatype": "Int"},
		{"value": total_qty, "indicator": "Green", "label": _("Planned Qty"), "datatype": "Float"},
		{"value": total_batches, "indicator": "Blue", "label": _("Linked Batches"), "datatype": "Int"},
		{
			"value": total_material_issues + total_tray_shortage,
			"indicator": "Orange" if (total_material_issues + total_tray_shortage) else "Green",
			"label": _("Open Exceptions"),
			"datatype": "Float",
		},
	]
