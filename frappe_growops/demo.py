from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import add_days, nowdate


def create_demo_data(company: str | None = None) -> dict[str, str]:
	"""Create a minimal but clickable nursery setup for demos.

	The function is idempotent. Re-running it returns the same record names.
	"""

	company = company or _get_demo_company()
	warehouses = _get_company_warehouses(company)

	output_item = _ensure_item(
		"FN-DEMO-TOMATO-SEEDLING",
		"Demo Tomato Seedling",
		"Products",
		"Nos",
	)
	seed_item = _ensure_item(
		"FN-DEMO-TOMATO-SEED",
		"Demo Tomato Seed",
		"Raw Material",
		"Nos",
	)
	cocopeat_item = _ensure_item(
		"FN-DEMO-COCOPEAT",
		"Demo Cocopeat",
		"Consumable",
		"Kg",
	)
	tray_item = _ensure_item(
		"FN-DEMO-SEEDLING-TRAY",
		"Demo Seedling Tray",
		"Consumable",
		"Nos",
	)

	commodity = _ensure_doc(
		"Commodity",
		{"company": company, "commodity_name": "Tomato"},
		{
			"company": company,
			"commodity_name": "Tomato",
			"commodity_category": "Vegetable",
			"default_uom": "Nos",
			"is_active": 1,
			"description": "Demo commodity for nursery flow walkthrough.",
		},
	)

	variant = _ensure_doc(
		"Variant",
		{"company": company, "commodity": commodity.name, "variant_name": "Arka Rakshak"},
		{
			"company": company,
			"commodity": commodity.name,
			"variant_name": "Arka Rakshak",
			"item_code": output_item,
			"default_uom": "Nos",
			"is_active": 1,
			"description": "Demo tomato variant linked to a saleable seedling item.",
		},
	)

	site = _ensure_doc(
		"Production Site",
		{"company": company, "site_name": "Demo Production Site"},
		{
			"company": company,
			"site_name": "Demo Production Site",
			"default_warehouse": warehouses["default_warehouse"],
			"wip_warehouse": warehouses["wip_warehouse"],
			"ready_warehouse": warehouses["ready_warehouse"],
			"tray_store_warehouse": warehouses["tray_store_warehouse"],
			"tray_cleaning_warehouse": warehouses["tray_cleaning_warehouse"],
			"location": "Demo Cluster",
			"is_active": 1,
			"description": "Demo site created by GrowOps demo seed data.",
		},
	)

	unit = _ensure_doc(
		"Production Unit",
		{"company": company, "production_site": site.name, "unit_name": "Polyhouse A"},
		{
			"vertical": "Nursery",
			"company": company,
			"production_site": site.name,
			"unit_name": "Polyhouse A",
			"unit_type": "Polyhouse",
			"warehouse": warehouses["wip_warehouse"],
			"is_active": 1,
			"description": "Demo production unit for nursery batch walkthrough.",
		},
	)

	cycle_template = _ensure_cycle_template(
		company=company,
		commodity=commodity.name,
		variant=variant.name,
		output_item=output_item,
		seed_item=seed_item,
		cocopeat_item=cocopeat_item,
		tray_item=tray_item,
	)

	grow_plan = _ensure_grow_plan(
		company=company,
		site=site.name,
		zone=unit.name,
		commodity=commodity.name,
		variant=variant.name,
		cycle_template=cycle_template.name,
		warehouse=warehouses["wip_warehouse"],
	)

	grow_plan.reload()
	batch_name = grow_plan.items[0].grow_batch if grow_plan.items else None

	frappe.db.commit()

	return {
		"company": company,
		"commodity": commodity.name,
		"variant": variant.name,
		"site": site.name,
		"zone": unit.name,
		"cycle_template": cycle_template.name,
		"grow_plan": grow_plan.name,
		"grow_batch": batch_name or "",
	}


def create_demo_sales_orders(company: str | None = None) -> dict[str, list[str] | str]:
	"""Create a few submitted open Sales Orders for nursery planning tests."""

	company = company or _get_demo_company()
	output_item = "FN-DEMO-TOMATO-SEEDLING"
	if not frappe.db.exists("Item", output_item):
		create_demo_data(company=company)

	customer = _get_demo_customer()
	warehouse = _get_company_warehouses(company)["ready_warehouse"]
	sales_orders = [
		_ensure_sales_order(
			company=company,
			customer=customer,
			item_code=output_item,
			warehouse=warehouse,
			qty=1200,
			delivery_date=add_days(nowdate(), 14),
			label="A",
		),
		_ensure_sales_order(
			company=company,
			customer=customer,
			item_code=output_item,
			warehouse=warehouse,
			qty=1800,
			delivery_date=add_days(nowdate(), 17),
			label="B",
		),
		_ensure_sales_order(
			company=company,
			customer=customer,
			item_code=output_item,
			warehouse=warehouse,
			qty=950,
			delivery_date=add_days(nowdate(), 21),
			label="C",
		),
	]

	frappe.db.commit()
	return {"company": company, "customer": customer, "sales_orders": sales_orders}


def _get_demo_company() -> str:
	company = frappe.db.get_value("Company", {}, "name")
	if not company:
		frappe.throw(_("No company found. Create a Company before seeding GrowOps demo data."))
	return company


def _get_demo_customer() -> str:
	customer = frappe.db.get_value("Customer", {}, "name")
	if not customer:
		frappe.throw(_("No Customer found. Create a Customer before seeding nursery demo sales orders."))
	return customer


def _get_company_warehouses(company: str) -> dict[str, str]:
	warehouse_names = frappe.get_all(
		"Warehouse",
		filters={"company": company, "is_group": 0},
		pluck="name",
	)
	if not warehouse_names:
		frappe.throw(_("No warehouses found for company {0}.").format(frappe.bold(company)))

	lookup = {name.lower(): name for name in warehouse_names}

	def pick(*keywords: str) -> str:
		for keyword in keywords:
			for key, warehouse in lookup.items():
				if keyword in key:
					return warehouse
		return warehouse_names[0]

	return {
		"default_warehouse": pick("stores", "raw material", "finished"),
		"wip_warehouse": pick("work in progress", "wip", "stores"),
		"ready_warehouse": pick("finished goods", "finished", "stores"),
		"tray_store_warehouse": pick("tray", "stores", "raw material"),
		"tray_cleaning_warehouse": pick("clean", "wip", "stores"),
	}


def _ensure_item(item_code: str, item_name: str, item_group: str, stock_uom: str) -> str:
	if frappe.db.exists("Item", item_code):
		_update_tray_defaults_if_needed(item_code)
		return item_code

	item = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": item_code,
			"item_name": item_name,
			"item_group": item_group,
			"stock_uom": stock_uom,
			"is_stock_item": 1,
			"is_sales_item": 1 if item_group == "Products" else 0,
			"is_purchase_item": 1,
			"include_item_in_manufacturing": 0,
		}
	)
	item.insert(ignore_permissions=True)
	_update_tray_defaults_if_needed(item.name)
	return item.name


def _update_tray_defaults_if_needed(item_code: str) -> None:
	if "SEEDLING-TRAY" not in item_code:
		return
	item = frappe.get_doc("Item", item_code)
	if hasattr(item, "is_nursery_tray"):
		item.is_nursery_tray = 1
	if hasattr(item, "tray_cell_count") and not item.tray_cell_count:
		item.tray_cell_count = 96
	item.save(ignore_permissions=True)


def _ensure_doc(doctype: str, filters: dict, values: dict):
	name = frappe.db.exists(doctype, filters)
	if name:
		return frappe.get_doc(doctype, name)

	doc = frappe.get_doc({"doctype": doctype, **values})
	doc.insert(ignore_permissions=True)
	return doc


def _ensure_cycle_template(
	*,
	company: str,
	commodity: str,
	variant: str,
	output_item: str,
	seed_item: str,
	cocopeat_item: str,
	tray_item: str,
):
	filters = {"company": company, "template_name": "Demo Tomato 32 Day Cycle"}
	name = frappe.db.exists("Cycle Template", filters)
	if name:
		doc = frappe.get_doc("Cycle Template", name)
		doc.output_item = output_item
		doc.reference_output_qty = 1000
		doc.output_uom = "Nos"
		doc.tray_item = tray_item
		doc.tray_hold_days = 10
		doc.tray_release_stage = "Growth"
		doc.save(ignore_permissions=True)
		frappe.db.set_value("Variant", variant, "default_cycle_template", doc.name, update_modified=False)
		return doc

	doc = frappe.get_doc(
		{
			"doctype": "Cycle Template",
			"company": company,
			"template_name": "Demo Tomato 32 Day Cycle",
			"commodity": commodity,
			"variant": variant,
			"output_item": output_item,
			"reference_output_qty": 1000,
			"output_uom": "Nos",
			"tray_item": tray_item,
			"tray_hold_days": 10,
			"tray_release_stage": "Growth",
			"is_active": 1,
			"description": "Demo cycle template covering sowing to ready stage.",
			"stages": [
				{
					"stage_name": "Sowing",
					"stage_sequence": 1,
					"duration_days": 2,
					"expected_loss_pct": 0,
				},
				{
					"stage_name": "Germination",
					"stage_sequence": 2,
					"duration_days": 8,
					"expected_loss_pct": 5,
				},
				{
					"stage_name": "Growth",
					"stage_sequence": 3,
					"duration_days": 14,
					"expected_loss_pct": 7,
				},
				{
					"stage_name": "Hardening",
					"stage_sequence": 4,
					"duration_days": 8,
					"expected_loss_pct": 3,
					"is_ready_stage": 1,
				},
			],
			"tasks": [
				{
					"stage_name": "Sowing",
					"task_name": "Prepare trays and media",
					"task_type": "General",
					"role": "Nursery Supervisor",
					"due_offset_days": 0,
					"is_mandatory": 1,
				},
				{
					"stage_name": "Sowing",
					"task_name": "Complete sowing and first watering",
					"task_type": "Watering",
					"role": "Nursery Operator",
					"due_offset_days": 0,
					"is_mandatory": 1,
				},
				{
					"stage_name": "Germination",
					"task_name": "Check germination percentage",
					"task_type": "Inspection",
					"role": "Nursery Supervisor",
					"due_offset_days": 5,
					"is_mandatory": 1,
				},
				{
					"stage_name": "Growth",
					"task_name": "Apply growth nutrition",
					"task_type": "Treatment",
					"role": "Nursery Operator",
					"due_offset_days": 4,
					"is_mandatory": 1,
				},
				{
					"stage_name": "Hardening",
					"task_name": "Grade and mark ready stock",
					"task_type": "Inspection",
					"role": "Nursery Manager",
					"due_offset_days": 6,
					"is_mandatory": 1,
				},
			],
			"inputs": [
				{
					"stage_name": "Sowing",
					"item_code": seed_item,
					"input_type": "Consumable",
					"qty": 1050,
					"uom": "Nos",
				},
				{
					"stage_name": "Sowing",
					"item_code": cocopeat_item,
					"input_type": "Consumable",
					"qty": 25,
					"uom": "Kg",
				},
				{
					"stage_name": "Sowing",
					"item_code": tray_item,
					"input_type": "Reusable",
					"qty": 10,
					"uom": "Nos",
				},
			],
		}
	)
	doc.insert(ignore_permissions=True)
	frappe.db.set_value("Variant", variant, "default_cycle_template", doc.name, update_modified=False)
	return doc


def _ensure_grow_plan(
	*,
	company: str,
	site: str,
	zone: str,
	commodity: str,
	variant: str,
	cycle_template: str,
	warehouse: str,
):
	filters = {"company": company, "production_site": site, "planned_date": nowdate()}
	name = frappe.db.exists("Grow Plan", filters)
	if name:
		return frappe.get_doc("Grow Plan", name)

	doc = frappe.get_doc(
		{
			"doctype": "Grow Plan",
			"company": company,
			"production_site": site,
			"planned_date": nowdate(),
			"notes": "Demo grow plan auto-created for GrowOps walkthrough.",
			"items": [
				{
					"commodity": commodity,
					"variant": variant,
					"cycle_template": cycle_template,
					"tray_item": "FN-DEMO-SEEDLING-TRAY",
					"production_unit": zone,
					"planned_qty": 1000,
					"uom": "Nos",
					"warehouse": warehouse,
					"expected_ready_date": add_days(nowdate(), 32),
				}
			],
		}
	)
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc


def _ensure_sales_order(
	*,
	company: str,
	customer: str,
	item_code: str,
	warehouse: str,
	qty: float,
	delivery_date: str,
	label: str,
) -> str:
	po_no = f"FN-DEMO-SO-{label}"
	existing = frappe.db.get_value(
		"Sales Order",
		{"company": company, "po_no": po_no},
		"name",
	)
	if existing:
		return existing

	doc = frappe.get_doc(
		{
			"doctype": "Sales Order",
			"company": company,
			"customer": customer,
			"transaction_date": nowdate(),
			"delivery_date": delivery_date,
			"po_no": po_no,
			"po_date": nowdate(),
			"selling_price_list": "Standard Selling",
			"items": [
				{
					"item_code": item_code,
					"qty": qty,
					"uom": "Nos",
					"stock_uom": "Nos",
					"conversion_factor": 1,
					"rate": 6.5,
					"warehouse": warehouse,
					"delivery_date": delivery_date,
				}
			],
		}
	)
	doc.flags.ignore_permissions = True
	doc.run_method("set_missing_values")
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc.name
