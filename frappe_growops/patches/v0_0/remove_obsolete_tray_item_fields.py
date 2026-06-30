from __future__ import annotations

import frappe


def execute() -> None:
	for fieldname in ("tray_turnaround_days", "tray_cleaning_days"):
		custom_field_name = f"Item-{fieldname}"
		if frappe.db.exists("Custom Field", custom_field_name):
			frappe.delete_doc("Custom Field", custom_field_name, ignore_permissions=True, force=True)
