from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

VERTICAL_OPTIONS = (
	"Nursery",
	"Tissue Culture",
	"Protected Cultivation",
	"Soilless Cultivation",
	"Aquaculture",
	"Sericulture",
	"Other",
)

GROW_TASK_TYPE_OPTIONS = {
	"",
	"General",
	"Inspection",
	"Watering",
	"Feeding",
	"Treatment",
	"Transfer",
	"Harvest",
	"Cleaning",
	"Quality Check",
	"Other",
}

LEGACY_GROW_TASK_TYPE_MAP = {
	"manual": "General",
	"application": "Treatment",
}


def validate_linked_company(company: str | None, doctype: str, docname: str | None, field_label: str) -> None:
	if not company or not docname:
		return

	linked_company = frappe.db.get_value(doctype, docname, "company")
	if linked_company and linked_company != company:
		frappe.throw(
			_("{0} {1} belongs to company {2}, not {3}.").format(
				field_label,
				frappe.bold(docname),
				frappe.bold(linked_company),
				frappe.bold(company),
			)
		)


def validate_warehouse_company(
	company: str | None, warehouse: str | None, field_label: str = "Warehouse"
) -> None:
	validate_linked_company(company, "Warehouse", warehouse, field_label)


def normalize_text(value: str | None) -> str:
	return (value or "").strip()


def normalize_grow_task_type(task_type: str | None) -> str:
	task_type = normalize_text(task_type)
	if not task_type:
		return ""

	if task_type in GROW_TASK_TYPE_OPTIONS:
		return task_type

	legacy_value = LEGACY_GROW_TASK_TYPE_MAP.get(task_type.lower())
	if legacy_value:
		return legacy_value

	return "Other"


def is_nursery_vertical(vertical: str | None) -> bool:
	return normalize_text(vertical).lower() == "nursery"


def get_growops_settings() -> frappe._dict:
	defaults = frappe._dict(
		reserve_sales_order_demand_on="Submitted",
		require_tray_availability_for_release=1,
		require_material_availability_for_release=1,
		allow_release_with_exceptions=0,
		allow_over_allocation=0,
		activate_batches_on_plan_release=0,
		close_plan_only_after_all_batches_stocked=1,
		require_production_unit_before_release=1,
		close_batch_after_stock_receipt=1,
		require_stock_receipt_before_batch_close=1,
		enable_stock_integration=1,
		ready_stock_entry_type="Material Receipt",
		auto_create_ready_stock_entry=1,
		auto_submit_ready_stock_entry=0,
		require_ready_qty_before_stock_entry=0,
		default_vertical="Nursery",
		commodity_label="Crop",
		variant_label="Variety",
		production_site_label="Nursery Site",
		production_unit_label="Nursery Zone",
		cycle_template_label="Cycle Template",
		grow_plan_label="Grow Plan",
		grow_batch_label="Grow Batch",
	)
	if not frappe.db.exists("DocType", "GrowOps Settings"):
		return defaults

	try:
		settings = frappe.get_cached_doc("GrowOps Settings").as_dict()
	except frappe.DoesNotExistError:
		return defaults

	for key, value in defaults.items():
		settings.setdefault(key, value)
	if settings.ready_stock_entry_type != "Material Receipt":
		settings.ready_stock_entry_type = "Material Receipt"
	return frappe._dict(settings)


def get_vertical_terms(vertical: str | None = None) -> frappe._dict:
	settings = get_growops_settings()
	context = frappe._dict(
		vertical=vertical or settings.default_vertical or "Nursery",
		commodity_label=settings.commodity_label or "Crop",
		variant_label=settings.variant_label or "Variety",
		production_site_label=settings.production_site_label or "Nursery Site",
		production_unit_label=settings.production_unit_label or "Nursery Zone",
		cycle_template_label=settings.cycle_template_label or "Cycle Template",
		grow_plan_label=settings.grow_plan_label or "Grow Plan",
		grow_batch_label=settings.grow_batch_label or "Grow Batch",
	)
	return context


@frappe.whitelist()
def get_ui_context(vertical: str | None = None) -> dict:
	return get_vertical_terms(vertical).copy()


def get_item_tray_defaults(item_code: str | None) -> frappe._dict:
	if not item_code:
		return frappe._dict()

	meta = frappe.get_meta("Item")
	fields = ["name"]
	for fieldname in ("is_nursery_tray", "tray_cell_count"):
		if meta.has_field(fieldname):
			fields.append(fieldname)

	values = frappe.db.get_value("Item", item_code, fields, as_dict=True) or frappe._dict()
	values.tray_cell_count = int(values.get("tray_cell_count") or 0)
	values.is_nursery_tray = int(values.get("is_nursery_tray") or 0)
	return values


def get_stock_qty(item_code: str | None, warehouse: str | None) -> float:
	if not item_code or not warehouse:
		return 0.0

	return flt(
		frappe.db.get_value(
			"Bin",
			{"item_code": item_code, "warehouse": warehouse},
			"actual_qty",
		)
		or 0
	)


def compute_trays_required(quantity: float | int | None, cell_count: int | None) -> int:
	quantity = flt(quantity)
	cell_count = int(cell_count or 0)
	if quantity <= 0 or cell_count <= 0:
		return 0
	return int(-(-quantity // cell_count))


def is_release_pending(release_date) -> bool:
	if not release_date:
		return True
	return getdate(release_date) > getdate(nowdate())


def get_link_title(doctype: str, name: str | None) -> str:
	if not name:
		return ""

	meta = frappe.get_meta(doctype)
	title_field = getattr(meta, "title_field", None) or {
		"Commodity": "commodity_name",
		"Variant": "variant_name",
		"Production Unit": "unit_name",
		"Production Site": "site_name",
		"Cycle Template": "template_name",
	}.get(doctype)
	if title_field:
		title_value = frappe.db.get_value(doctype, name, title_field)
		if title_value:
			return title_value
	return name
