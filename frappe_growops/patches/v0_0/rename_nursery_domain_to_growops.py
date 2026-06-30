from __future__ import annotations

import frappe
from frappe.model.rename_doc import rename_doc

DOCTYPE_RENAMES = (
	("Crop", "Commodity"),
	("Variety", "Variant"),
	("Nursery Site", "Production Site"),
	("Nursery Zone", "Production Unit"),
	("Nursery Cycle Template", "Cycle Template"),
	("Nursery Cycle Stage", "Cycle Stage"),
	("Nursery Cycle Task", "Cycle Task"),
	("Nursery Cycle Input", "Cycle Input"),
	("Sowing Plan", "Grow Plan"),
	("Sowing Plan Item", "Grow Plan Line"),
	("Sowing Plan Sales Order", "Grow Plan Demand"),
	("Sowing Plan Item Reference", "Grow Plan Allocation"),
	("Sowing Plan Material", "Grow Plan Input"),
	("Sowing Plan Material Request", "Grow Plan Material Request"),
	("Nursery Batch", "Grow Batch"),
	("Nursery Batch Stage Log", "Grow Batch Stage Log"),
	("Nursery Batch Task", "Grow Batch Task"),
	("Nursery Daily Activity Log", "Grow Activity Log"),
	("Nursery Settings", "GrowOps Settings"),
)


def execute() -> None:
	previous_flag = getattr(frappe.flags, "ignore_route_conflict_validation", False)
	frappe.flags.ignore_route_conflict_validation = True
	try:
		for old_name, new_name in DOCTYPE_RENAMES:
			if not frappe.db.exists("DocType", old_name) or frappe.db.exists("DocType", new_name):
				continue
			rename_doc("DocType", old_name, new_name, force=True, show_alert=False)
	finally:
		frappe.flags.ignore_route_conflict_validation = previous_flag
