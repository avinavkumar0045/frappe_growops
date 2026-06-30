from __future__ import annotations

import frappe

FIELD_MAPPINGS = {
	"Commodity": {
		"crop_name": "commodity_name",
		"crop_category": "commodity_category",
	},
	"Variant": {
		"crop": "commodity",
		"variety_name": "variant_name",
		"default_nursery_cycle_template": "default_cycle_template",
	},
	"Production Unit": {
		"nursery_site": "production_site",
		"zone_name": "unit_name",
		"zone_type": "unit_type",
	},
	"Cycle Template": {
		"crop": "commodity",
		"variety": "variant",
	},
	"Grow Plan": {
		"nursery_site": "production_site",
	},
	"Grow Plan Line": {
		"crop": "commodity",
		"variety": "variant",
		"nursery_zone": "production_unit",
		"nursery_batch": "grow_batch",
	},
	"Grow Batch": {
		"sowing_plan": "grow_plan",
		"sowing_plan_item": "grow_plan_line",
		"crop": "commodity",
		"variety": "variant",
		"nursery_site": "production_site",
		"nursery_zone": "production_unit",
	},
	"Grow Activity Log": {
		"nursery_site": "production_site",
		"nursery_zone": "production_unit",
		"nursery_batch": "grow_batch",
	},
}

VERTICAL_DEFAULT_DOCTYPES = (
	"Production Site",
	"Production Unit",
	"Cycle Template",
	"Grow Plan",
	"Grow Batch",
)


def execute() -> None:
	for doctype, mappings in FIELD_MAPPINGS.items():
		for source_field, target_field in mappings.items():
			_copy_field_data(doctype, source_field, target_field)

	for doctype in VERTICAL_DEFAULT_DOCTYPES:
		if frappe.db.exists("DocType", doctype) and frappe.db.has_column(doctype, "vertical"):
			frappe.db.sql(
				f"""
				UPDATE `tab{doctype}`
				SET `vertical` = 'Nursery'
				WHERE COALESCE(`vertical`, '') = ''
				"""
			)


def _copy_field_data(doctype: str, source_field: str, target_field: str) -> None:
	if not frappe.db.exists("DocType", doctype):
		return

	table_name = f"tab{doctype}"
	if not frappe.db.has_column(doctype, source_field) or not frappe.db.has_column(doctype, target_field):
		return

	frappe.db.sql(
		f"""
		UPDATE `{table_name}`
		SET `{target_field}` = `{source_field}`
		WHERE `{source_field}` IS NOT NULL
		"""
	)
