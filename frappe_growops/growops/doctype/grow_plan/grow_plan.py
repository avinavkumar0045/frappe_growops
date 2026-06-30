from __future__ import annotations

from collections import OrderedDict, defaultdict

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, getdate, nowdate
from erpnext.stock.get_item_details import get_conversion_factor

from frappe_growops.utils import (
	compute_trays_required,
	get_item_tray_defaults,
	get_link_title,
	get_growops_settings,
	get_stock_qty,
	is_nursery_vertical,
	is_release_pending,
	validate_linked_company,
	validate_warehouse_company,
)


class GrowPlan(Document):
	def validate(self) -> None:
		if not self.status:
			self.status = "Planning"
		if not self.batch_creation_status:
			self.batch_creation_status = "Not Started"

		validate_linked_company(self.company, "Production Site", self.production_site, "Production Site")
		settings = get_growops_settings()
		self.vertical = self.vertical or settings.default_vertical
		self._sync_item_rows_with_references()
		self._validate_item_reference_allocations(settings)

		site_defaults = self._get_site_defaults()
		self._prepare_plan_rows(site_defaults)
		self._refresh_planned_materials()
		self.refresh_execution_metrics(site_defaults=site_defaults, settings=settings)

	def _get_site_defaults(self) -> frappe._dict:
		if not self.production_site:
			return frappe._dict()
		return (
			frappe.db.get_value(
				"Production Site",
				self.production_site,
				[
					"wip_warehouse",
					"default_warehouse",
					"ready_warehouse",
					"tray_store_warehouse",
					"tray_cleaning_warehouse",
				],
				as_dict=True,
			)
			or frappe._dict()
		)

	def _prepare_plan_rows(self, site_defaults: frappe._dict) -> None:
		is_nursery = is_nursery_vertical(self.vertical)
		total_qty = 0
		planned_tray_usage: dict[tuple[str, str], float] = defaultdict(float)
		default_zone = self._get_default_zone()

		for row in self.items:
			if not row.item_reference:
				row.item_reference = f"SPI-{row.idx}"
			if not row.production_unit:
				row.production_unit = default_zone or row.production_unit
			if not row.production_unit:
				if self.docstatus == 0:
					row.execution_status = "Zone Required"
				else:
					frappe.throw(_("Row #{0}: Production Unit is required.").format(row.idx))

			mapping = self._resolve_row_mapping(row)
			template_details = self._get_template_details(row.cycle_template)

			validate_linked_company(self.company, "Commodity", row.commodity, "Commodity")
			validate_linked_company(self.company, "Variant", row.variant, "Variant")
			validate_linked_company(
				self.company, "Cycle Template", row.cycle_template, "Cycle Template"
			)
			if row.production_unit:
				validate_linked_company(self.company, "Production Unit", row.production_unit, "Production Unit")

			if not row.item_code:
				row.item_code = mapping.item_code or template_details.output_item
			if not row.uom:
				row.uom = mapping.default_uom or template_details.output_uom
			if not row.pending_qty:
				row.pending_qty = row.planned_qty

			if not row.warehouse:
				row.warehouse = (
					(frappe.db.get_value("Production Unit", row.production_unit, "warehouse") if row.production_unit else None)
					or site_defaults.wip_warehouse
					or site_defaults.default_warehouse
				)
			validate_warehouse_company(self.company, row.warehouse)

			if not row.expected_ready_date and self.planned_date and row.cycle_template:
				duration = template_details.total_duration_days
				if duration:
					row.expected_ready_date = add_days(getdate(self.planned_date), duration)

			if is_nursery:
				if not row.tray_item:
					row.tray_item = template_details.tray_item
				if not row.tray_source_warehouse:
					row.tray_source_warehouse = site_defaults.tray_store_warehouse or site_defaults.default_warehouse
				validate_warehouse_company(self.company, row.tray_source_warehouse, "Tray Source Warehouse")

				tray_defaults = get_item_tray_defaults(row.tray_item)
				if row.tray_item and not tray_defaults.get("is_nursery_tray"):
					frappe.throw(
						_("Row #{0}: Tray Item must be marked as a nursery tray in Item master.").format(row.idx)
					)

				row.tray_cell_count = tray_defaults.tray_cell_count
				row.trays_required = compute_trays_required(row.planned_qty, row.tray_cell_count)

				availability = self._get_tray_availability_snapshot(
					tray_item=row.tray_item,
					warehouse=row.tray_source_warehouse,
					required_qty=row.trays_required,
					planned_offset_qty=planned_tray_usage[(row.tray_item, row.tray_source_warehouse)],
				)
				row.tray_available_qty = availability.available_now
				row.tray_shortage_qty = availability.shortage_qty
				row.earliest_tray_available_date = availability.earliest_available_date
				planned_tray_usage[(row.tray_item, row.tray_source_warehouse)] += flt(row.trays_required)
			else:
				row.tray_item = None
				row.tray_cell_count = 0
				row.trays_required = 0
				row.tray_source_warehouse = None
				row.tray_available_qty = 0
				row.tray_shortage_qty = 0
				row.earliest_tray_available_date = None

			batch_stats = self._get_plan_item_batch_stats(row.name)
			row.linked_batch_count = batch_stats.count
			if row.production_unit:
				row.execution_status = batch_stats.status

			total_qty += flt(row.planned_qty)

		self.total_planned_qty = total_qty

	def refresh_execution_metrics(
		self, site_defaults: frappe._dict | None = None, settings: frappe._dict | None = None
	) -> None:
		site_defaults = site_defaults or self._get_site_defaults()
		settings = settings or get_growops_settings()
		linked_batches = self._get_linked_batches()
		today = getdate(nowdate())
		ready_like_statuses = {"Ready for Receipt", "Stocked", "Closed"}
		closed_like_statuses = {"Closed"} if settings.require_stock_receipt_before_batch_close else ready_like_statuses
		stocked_like_statuses = {"Stocked", "Closed"}

		self.total_actual_sown_qty = sum(flt(row.actual_sown_qty) for row in linked_batches)
		self.total_ready_qty = sum(flt(row.ready_qty) for row in linked_batches)
		self.total_loss_qty = sum(flt(row.loss_qty) for row in linked_batches)
		self.total_linked_batches = len(linked_batches)
		self.active_batches = len([row for row in linked_batches if row.status == "Active"])
		self.ready_batches = len([row for row in linked_batches if row.status in ready_like_statuses])
		self.delayed_batches = len(
			[
				row
				for row in linked_batches
				if row.status not in closed_like_statuses | {"Cancelled"}
				and row.expected_ready_date
				and getdate(row.expected_ready_date) < today
			]
		)
		self.total_trays_required = sum(flt(row.trays_required) for row in self.items)
		self.total_tray_shortage = sum(flt(row.tray_shortage_qty) for row in self.items)

		material_shortages = self._build_material_shortages(site_defaults)
		self.material_shortage_count = len(material_shortages)

		progress_base = self.total_actual_sown_qty or self.total_planned_qty
		self.execution_progress_pct = (
			round((flt(self.total_ready_qty) / flt(progress_base)) * 100, 2) if progress_base else 0
		)

		if self.docstatus < 2 and self.status == "On Hold":
			return

		if self.docstatus == 2:
			self.status = "Cancelled"
		elif self.docstatus == 0:
			self.status = "Ready for Release" if not self._get_release_blockers(site_defaults, settings) else "Planning"
		elif self.total_linked_batches:
			batch_statuses = {row.status for row in linked_batches}
			if settings.close_plan_only_after_all_batches_stocked and batch_statuses and batch_statuses <= stocked_like_statuses:
				self.status = "Closed"
			elif batch_statuses <= ready_like_statuses:
				self.status = "Completed"
			elif batch_statuses & ready_like_statuses:
				self.status = "Partially Ready"
			elif "Active" in batch_statuses:
				self.status = "In Progress"
			else:
				self.status = "Released"
		else:
			self.status = "Released"

	@frappe.whitelist()
	def get_dashboard_data(self) -> dict:
		site_defaults = self._get_site_defaults()
		settings = get_growops_settings()
		self._prepare_plan_rows(site_defaults)
		self._refresh_planned_materials()
		self.refresh_execution_metrics(site_defaults=site_defaults, settings=settings)
		linked_material_requests = self._get_linked_material_requests()

		return {
			"summary": {
				"status": self.status,
				"batch_creation_status": self.batch_creation_status,
				"execution_progress_pct": self.execution_progress_pct,
				"total_planned_qty": self.total_planned_qty,
				"total_actual_sown_qty": self.total_actual_sown_qty,
				"total_ready_qty": self.total_ready_qty,
				"total_loss_qty": self.total_loss_qty,
				"total_trays_required": self.total_trays_required,
				"total_tray_shortage": self.total_tray_shortage,
				"total_linked_batches": self.total_linked_batches,
				"active_batches": self.active_batches,
				"ready_batches": self.ready_batches,
				"delayed_batches": self.delayed_batches,
				"material_shortage_count": self.material_shortage_count,
				"total_material_requests": len(linked_material_requests),
				"open_material_requests": len(
					[row for row in linked_material_requests if row.status not in {"Cancelled", "Stopped", "Received"}]
				),
			},
			"linked_batches": self._get_linked_batches(),
			"capacity_rows": self._build_capacity_rows(),
			"exceptions": self._build_exceptions(site_defaults),
			"material_shortages": self._build_material_shortages(site_defaults),
			"material_requests": linked_material_requests,
		}

	@frappe.whitelist()
	def get_open_sales_orders(self) -> None:
		self.set("sales_orders", [])
		for row in self._query_open_sales_orders():
			self.append("sales_orders", row)

	@frappe.whitelist()
	def get_sales_order_items(self) -> None:
		self._validate_selected_sales_orders()
		rows = self._query_sales_order_items()
		if not rows:
			frappe.msgprint(
				self._build_sales_order_item_fetch_diagnostic()
				or _("All selected Sales Order demand is already planned, cancelled, or delivered.")
			)
			return

		self.set("items", [])
		self.set("item_references", [])

		row_index = 0
		grouped_rows: OrderedDict[tuple, dict] = OrderedDict()
		skipped_items: list[str] = []
		site_defaults = self._get_site_defaults()

		for row in rows:
			mapping = self._get_item_mapping(row.item_code)
			if not mapping or not mapping.variant:
				skipped_items.append(
					_("Item {0} is not mapped to an active Variant for company {1}.").format(
						frappe.bold(row.item_code), frappe.bold(self.company)
					)
				)
				continue

			if not mapping.cycle_template:
				skipped_items.append(
					_("Variant {0} does not have a default or active Cycle Template.").format(
						frappe.bold(mapping.variant)
					)
				)
				continue

			if self.combine_items:
				group_key = (
					row.item_code,
					mapping.variant,
					mapping.cycle_template,
					row.uom or mapping.default_uom,
					row.delivery_date,
				)
				existing = grouped_rows.get(group_key)
				if existing:
					existing["planned_qty"] += row.pending_qty
					existing["pending_qty"] += row.pending_qty
					item_reference = existing["item_reference"]
				else:
					row_index += 1
					item_reference = f"SPI-{row_index}"
					grouped_rows[group_key] = self._build_item_row(
						row, mapping, item_reference, site_defaults=site_defaults
					)
			else:
				row_index += 1
				item_reference = f"SPI-{row_index}"
				grouped_rows[(item_reference,)] = self._build_item_row(
					row, mapping, item_reference, site_defaults=site_defaults
				)

			self.append(
				"item_references",
				{
					"item_reference": item_reference,
					"sales_order": row.sales_order,
					"sales_order_item": row.sales_order_item,
					"available_qty": row.available_qty,
					"qty": row.available_qty,
				},
			)

		for item_row in grouped_rows.values():
			self.append("items", item_row)

		if not self.items:
			reasons = "<br>".join(dict.fromkeys(skipped_items))
			frappe.msgprint(
				reasons
					or _(
						"No planning-ready Sales Order items were found for the selected Sales Orders. Check item-to-variant and cycle template mapping."
					)
			)
			return

		self._sync_item_rows_with_references()
		self._prepare_plan_rows(site_defaults)
		self._refresh_planned_materials()
		self.refresh_execution_metrics(site_defaults=site_defaults, settings=get_growops_settings())

	def before_submit(self) -> None:
		settings = get_growops_settings()
		if settings.require_production_unit_before_release:
			for row in self.items:
				if not row.production_unit:
					frappe.throw(_("Row #{0}: Production Unit is required before release.").format(row.idx))

		site_defaults = self._get_site_defaults()
		blockers = self._get_release_blockers(site_defaults, settings)
		if blockers and not settings.allow_release_with_exceptions:
			frappe.throw("<br>".join(blockers))
		self.status = "Ready for Release"

	def on_submit(self) -> None:
		settings = get_growops_settings()
		self.create_batches()
		site_defaults = self._get_site_defaults()
		self.refresh_execution_metrics(site_defaults=site_defaults, settings=settings)
		self.db_set("status", self.status, update_modified=False)
		self.db_set("batch_creation_status", "Completed", update_modified=False)

	def on_cancel(self) -> None:
		self.db_set("status", "Cancelled", update_modified=False)

	def create_batches(self) -> None:
		settings = get_growops_settings()
		for row in self.items:
			if row.grow_batch:
				continue

			batch = frappe.new_doc("Grow Batch")
			batch.update(
				{
					"company": self.company,
					"vertical": self.vertical or settings.default_vertical,
					"grow_plan": self.name,
					"grow_plan_line": row.name,
					"plan_item_reference": row.item_reference,
					"production_site": self.production_site,
					"production_unit": row.production_unit,
					"commodity": row.commodity,
					"variant": row.variant,
					"item_code": row.item_code,
					"cycle_template": row.cycle_template,
					"tray_item": row.tray_item,
					"tray_cell_count": row.tray_cell_count,
					"tray_qty_reserved": row.trays_required,
					"tray_source_warehouse": row.tray_source_warehouse,
					"warehouse": row.warehouse,
					"sowing_date": self.planned_date,
					"expected_ready_date": row.expected_ready_date,
					"planned_qty": row.planned_qty,
					"actual_sown_qty": row.planned_qty if settings.activate_batches_on_plan_release else 0,
					"uom": row.uom,
					"status": "Active" if settings.activate_batches_on_plan_release else "Planned",
				}
			)
			batch.insert()

			frappe.db.set_value(row.doctype, row.name, "grow_batch", batch.name, update_modified=False)

	@frappe.whitelist()
	def create_material_request(self) -> str:
		self.reload()
		if not self.name:
			frappe.throw(_("Save the Grow Plan before creating a Material Request."))
		if self.docstatus == 2:
			frappe.throw(_("Cannot create a Material Request from a cancelled Grow Plan."))

		site_defaults = self._get_site_defaults()
		if not site_defaults.default_warehouse:
			frappe.throw(_("Default Warehouse is required in Production Site before creating a Material Request."))

		active_requests = [
			row for row in self._get_linked_material_requests() if row.status not in {"Cancelled", "Stopped", "Received"}
		]
		if active_requests:
			frappe.throw(
				_("Material Request {0} is already linked to this Grow Plan. Complete or cancel it before creating another one.").format(
					frappe.bold(active_requests[0].material_request)
				)
			)

		self._prepare_plan_rows(site_defaults)
		self._refresh_planned_materials()
		shortages = self._build_material_shortages(site_defaults)
		if not shortages:
			frappe.throw(_("No material shortages were found for this Grow Plan."))

		material_request = frappe.new_doc("Material Request")
		material_request.update(
			{
				"material_request_type": "Purchase",
				"company": self.company,
				"transaction_date": nowdate(),
				"schedule_date": self.planned_date or nowdate(),
				"set_warehouse": site_defaults.default_warehouse,
			}
		)

		for row in shortages:
			row = frappe._dict(row)
			item_details = (
				frappe.db.get_value("Item", row.item_code, ["item_name", "stock_uom", "description"], as_dict=True)
				or frappe._dict()
			)
			uom = row.uom or item_details.stock_uom
			conversion_factor = flt(get_conversion_factor(row.item_code, uom).get("conversion_factor") or 1)
			material_request.append(
				"items",
				{
					"item_code": row.item_code,
					"item_name": item_details.item_name or row.item_name,
					"description": item_details.description or row.item_name,
					"qty": row.shortage_qty,
					"uom": uom,
					"stock_uom": item_details.stock_uom or uom,
					"conversion_factor": conversion_factor,
					"schedule_date": self.planned_date or nowdate(),
					"warehouse": site_defaults.default_warehouse,
				},
			)

		material_request.insert(ignore_permissions=True)
		self.append("material_requests", {"material_request": material_request.name})
		self.save(ignore_permissions=True)
		return material_request.name

	def _refresh_planned_materials(self) -> None:
		self.set("planned_materials", [])
		for row in self._build_planned_materials():
			self.append("planned_materials", row)

	def _build_planned_materials(self) -> list[dict]:
		materials: list[dict] = []
		for row in self.items:
			if not row.cycle_template or not row.planned_qty:
				continue

			template = frappe.get_doc("Cycle Template", row.cycle_template)
			reference_output_qty = flt(template.reference_output_qty) or 1
			factor = flt(row.planned_qty) / reference_output_qty

			for input_row in template.inputs:
				materials.append(
					{
						"item_code": input_row.item_code,
						"item_name": frappe.db.get_value("Item", input_row.item_code, "item_name"),
						"input_type": input_row.input_type,
						"uom": input_row.uom,
						"planned_qty": flt(input_row.qty) * factor,
						"source_row": f"Row {row.idx}",
						"stage_name": input_row.stage_name,
						"notes": input_row.notes,
					}
				)

		return materials

	def _get_linked_material_requests(self) -> list[frappe._dict]:
		request_names = []
		for row in self.material_requests or []:
			name = (row.material_request or "").strip()
			if name and name not in request_names:
				request_names.append(name)

		if not request_names:
			return []

		requests = frappe.get_all(
			"Material Request",
			filters={"name": ["in", request_names]},
			fields=[
				"name",
				"material_request_type",
				"status",
				"transaction_date",
				"schedule_date",
				"per_ordered",
				"per_received",
				"docstatus",
			],
		)
		request_map = {row.name: frappe._dict(row) for row in requests}

		item_totals = frappe.db.sql(
			"""
			SELECT
				parent AS material_request,
				COUNT(name) AS total_items,
				SUM(qty) AS total_requested_qty
			FROM `tabMaterial Request Item`
			WHERE parent IN %(request_names)s
			GROUP BY parent
			""",
			{"request_names": tuple(request_names)},
			as_dict=True,
		)
		total_map = {row.material_request: frappe._dict(row) for row in item_totals}

		rows = []
		for request_name in request_names:
			row = request_map.get(request_name, frappe._dict(name=request_name, status="Missing", docstatus=2))
			totals = total_map.get(request_name, frappe._dict())
			row.material_request = row.name
			row.total_items = cint(totals.total_items or 0)
			row.total_requested_qty = flt(totals.total_requested_qty or 0)
			rows.append(row)
		return rows

	def _get_template_details(self, template_name: str | None) -> frappe._dict:
		if not template_name:
			return frappe._dict()
		return (
			frappe.db.get_value(
				"Cycle Template",
				template_name,
				[
					"output_item",
					"output_uom",
					"reference_output_qty",
					"total_duration_days",
					"tray_item",
					"tray_hold_days",
					"tray_release_stage",
				],
				as_dict=True,
			)
			or frappe._dict()
		)

	def _resolve_row_mapping(self, row):
		if row.variant:
			mapping = frappe.db.get_value(
				"Variant",
				row.variant,
				["commodity", "item_code", "default_uom", "default_cycle_template"],
				as_dict=True,
			) or frappe._dict()
			if not row.commodity and mapping.commodity:
				row.commodity = mapping.commodity
			if not row.item_code and mapping.item_code:
				row.item_code = mapping.item_code
			if not row.cycle_template and mapping.default_cycle_template:
				row.cycle_template = mapping.default_cycle_template
			return mapping

		if row.item_code:
			mapping = self._get_item_mapping(row.item_code)
			if mapping:
				row.commodity = row.commodity or mapping.commodity
				row.variant = row.variant or mapping.variant
				row.cycle_template = row.cycle_template or mapping.cycle_template
				row.uom = row.uom or mapping.default_uom
				return mapping

		return frappe._dict()

	def _get_item_mapping(self, item_code: str):
		variant_name = frappe.db.get_value(
			"Variant",
			{"company": self.company, "item_code": item_code, "is_active": 1},
			"name",
		)
		if not variant_name:
			return None

		mapping = frappe.db.get_value(
			"Variant",
			variant_name,
			["commodity", "default_cycle_template", "default_uom"],
			as_dict=True,
		) or frappe._dict()
		mapping.variant = variant_name
		mapping.item_code = item_code
		mapping.cycle_template = mapping.default_cycle_template or frappe.db.get_value(
			"Cycle Template",
			{"company": self.company, "variant": variant_name, "is_active": 1},
			"name",
			order_by="modified desc",
		)
		return mapping

	def _build_item_row(self, sales_order_item, mapping, item_reference: str, site_defaults: frappe._dict) -> dict:
		template_details = self._get_template_details(mapping.cycle_template)
		row = {
			"item_reference": item_reference,
			"item_code": sales_order_item.item_code,
			"commodity": mapping.commodity,
			"variant": mapping.variant,
			"cycle_template": mapping.cycle_template,
			"production_unit": self._get_default_zone(),
			"planned_qty": sales_order_item.available_qty,
			"pending_qty": sales_order_item.available_qty,
			"uom": sales_order_item.uom or mapping.default_uom,
			"expected_ready_date": sales_order_item.delivery_date,
		}
		if is_nursery_vertical(self.vertical):
			tray_item = template_details.tray_item
			tray_defaults = get_item_tray_defaults(tray_item)
			row.update(
				{
					"tray_item": tray_item,
					"tray_cell_count": tray_defaults.tray_cell_count,
					"tray_source_warehouse": site_defaults.tray_store_warehouse or site_defaults.default_warehouse,
				}
			)
		return row

	def _get_release_blockers(self, site_defaults: frappe._dict, settings: frappe._dict) -> list[str]:
		blockers: list[str] = []
		if not self.items:
			blockers.append(_("Add at least one sowing item before release."))

		if settings.require_production_unit_before_release:
			for row in self.items:
				if not row.production_unit:
					blockers.append(_("Row #{0}: Production Unit is required before release.").format(row.idx))

		if is_nursery_vertical(self.vertical) and settings.require_tray_availability_for_release:
			for row in self.items:
				if flt(row.tray_shortage_qty) > 0:
					blockers.append(
						_(
							"Row #{0}: Tray shortage of {1} detected for {2}."
						).format(row.idx, row.tray_shortage_qty, row.commodity or row.item_code)
					)

		if settings.require_material_availability_for_release:
			for row in self._build_material_shortages(site_defaults):
				blockers.append(
					_(
						"Material shortage: {0} needs {1} {2}, available {3} {2}."
					).format(row["item_name"], row["planned_qty"], row["uom"], row["available_qty"])
				)

		return blockers

	def _sync_item_rows_with_references(self) -> None:
		reference_totals: dict[str, float] = defaultdict(float)
		for row in self.item_references:
			row.item_reference = (row.item_reference or "").strip()
			row.sales_order_item = (row.sales_order_item or "").strip()
			row.qty = flt(row.qty)
			row.available_qty = flt(row.available_qty)
			if row.item_reference:
				reference_totals[row.item_reference] += row.qty

		for row in self.items:
			if row.item_reference in reference_totals:
				row.planned_qty = reference_totals[row.item_reference]
				row.pending_qty = reference_totals[row.item_reference]

	def _validate_item_reference_allocations(self, settings: frappe._dict | None = None) -> None:
		settings = settings or get_growops_settings()
		if not self.item_references:
			return

		allocated_by_sales_order_item: dict[str, float] = defaultdict(float)
		for row in self.item_references:
			if not row.item_reference:
				frappe.throw(_("Every demand allocation row must be linked to a sowing plan item reference."))
			if not row.sales_order:
				frappe.throw(_("Sales Order is required for every demand allocation row."))
			if not row.sales_order_item:
				frappe.throw(_("Sales Order Item is required for every demand allocation row."))
			if flt(row.qty) <= 0:
				frappe.throw(_("Allocated Qty must be greater than zero for Sales Order {0}.").format(row.sales_order))
			allocated_by_sales_order_item[row.sales_order_item] += flt(row.qty)

		open_qty_map = self._get_sales_order_item_open_qty_map(allocated_by_sales_order_item.keys())
		other_allocations = self._get_existing_sales_order_item_allocations(
			allocated_by_sales_order_item.keys(), exclude_current=True
		)

		for sales_order_item, local_allocated_qty in allocated_by_sales_order_item.items():
			open_qty = flt(open_qty_map.get(sales_order_item))
			other_allocated_qty = flt(other_allocations.get(sales_order_item))
			available_qty = max(open_qty - other_allocated_qty, 0)

			for row in self.item_references:
				if row.sales_order_item == sales_order_item:
					row.available_qty = available_qty

			if not settings.allow_over_allocation and local_allocated_qty > available_qty + 0.0001:
				frappe.throw(
					_(
						"Sales Order Item {0} has only {1} qty available for planning. Another sowing plan has already allocated the balance."
					).format(frappe.bold(sales_order_item), frappe.bold(available_qty))
				)

	def _get_sales_order_item_open_qty_map(self, sales_order_items) -> dict[str, float]:
		sales_order_items = [row for row in sales_order_items if row]
		if not sales_order_items:
			return {}

		rows = frappe.db.sql(
			"""
			SELECT
				soi.name,
				soi.qty,
				soi.delivered_qty
			FROM `tabSales Order Item` soi
			INNER JOIN `tabSales Order` so ON so.name = soi.parent
			WHERE so.docstatus = 1
				AND so.company = %(company)s
				AND soi.name IN %(sales_order_items)s
			""",
			{
				"company": self.company,
				"sales_order_items": tuple(sales_order_items),
			},
			as_dict=True,
		)

		open_qty_map: dict[str, float] = {}
		for row in rows:
			open_qty_map[row.name] = max(flt(row.qty) - flt(row.delivered_qty), 0)
		return open_qty_map

	def _validate_selected_sales_orders(self) -> None:
		so_list = [row.sales_order for row in self.sales_orders if row.sales_order]
		if not so_list:
			return

		rows = frappe.get_all(
			"Sales Order",
			filters={"name": ["in", so_list]},
			fields=["name", "company", "docstatus"],
		)
		row_map = {row.name: row for row in rows}

		missing = [sales_order for sales_order in so_list if sales_order not in row_map]
		if missing:
			frappe.throw(_("Selected Sales Orders not found: {0}").format(", ".join(missing)))

		for sales_order in so_list:
			row = row_map[sales_order]
			if row.docstatus != 1:
				frappe.throw(_("Sales Order {0} must be submitted before planning.").format(frappe.bold(sales_order)))
			if self.company and row.company != self.company:
				frappe.throw(
					_("Sales Order {0} belongs to company {1}, but this Grow Plan is for {2}.").format(
						frappe.bold(sales_order), frappe.bold(row.company), frappe.bold(self.company)
					)
				)

	def _build_sales_order_item_fetch_diagnostic(self) -> str | None:
		so_list = [row.sales_order for row in self.sales_orders if row.sales_order]
		if not so_list:
			return _("Please add at least one Sales Order before fetching items.")

		placeholders = ", ".join(["%s"] * len(so_list))
		rows = frappe.db.sql(
			f"""
			SELECT
				so.name AS sales_order,
				so.company,
				COUNT(soi.name) AS item_count,
				SUM(GREATEST(soi.qty - IFNULL(soi.delivered_qty, 0), 0)) AS open_qty
			FROM `tabSales Order` so
			LEFT JOIN `tabSales Order Item` soi ON soi.parent = so.name
			WHERE so.name IN ({placeholders})
			GROUP BY so.name, so.company
			ORDER BY so.name
			""",
			so_list,
			as_dict=True,
		)

		if not rows:
			return None

		lines = [
			_("{0}: company {1}, item rows {2}, open qty {3}").format(
				frappe.bold(row.sales_order),
				frappe.bold(row.company or "-"),
				frappe.bold(cint(row.item_count or 0)),
				frappe.bold(flt(row.open_qty or 0)),
			)
			for row in rows
		]
		return _(
			"No eligible Sales Order items were returned for planning. Selected Sales Orders summary:"
		) + "<br>" + "<br>".join(lines)

	def _get_existing_sales_order_item_allocations(
		self, sales_order_items=None, exclude_current: bool = False
	) -> dict[str, float]:
		settings = get_growops_settings()
		docstatus_condition = "sp.docstatus < 2" if settings.reserve_sales_order_demand_on == "Draft" else "sp.docstatus = 1"
		conditions = [
			docstatus_condition,
			"ref.sales_order_item IS NOT NULL",
			"ref.sales_order_item != ''",
		]
		filters = {}

		if exclude_current and self.name:
			conditions.append("sp.name != %(current_plan)s")
			filters["current_plan"] = self.name

		sales_order_items = [row for row in (sales_order_items or []) if row]
		if sales_order_items:
			conditions.append("ref.sales_order_item IN %(sales_order_items)s")
			filters["sales_order_items"] = tuple(sales_order_items)

		rows = frappe.db.sql(
			f"""
			SELECT
				ref.sales_order_item,
				SUM(ref.qty) AS allocated_qty
			FROM `tabGrow Plan Allocation` ref
			INNER JOIN `tabGrow Plan` sp ON sp.name = ref.parent
			WHERE {" AND ".join(conditions)}
			GROUP BY ref.sales_order_item
			""",
			filters,
			as_dict=True,
		)

		return {row.sales_order_item: flt(row.allocated_qty) for row in rows}

	def _get_default_zone(self) -> str | None:
		if not self.production_site:
			return None
		zones = frappe.get_all(
			"Production Unit",
			filters={"company": self.company, "production_site": self.production_site, "is_active": 1},
			pluck="name",
		)
		if len(zones) == 1:
			return zones[0]
		return None

	def _get_tray_availability_snapshot(
		self,
		tray_item: str | None,
		warehouse: str | None,
		required_qty: float | int,
		planned_offset_qty: float = 0,
	):
		required_qty = flt(required_qty)
		if not tray_item or not warehouse or required_qty <= 0:
			return frappe._dict(
				available_now=0,
				shortage_qty=0,
				earliest_available_date=None,
			)

		stock_qty = get_stock_qty(tray_item, warehouse)
		reservations = self._get_active_tray_reservations(tray_item, warehouse)
		today = getdate(nowdate())
		reserved_now = sum(
			flt(row.tray_qty_reserved)
			for row in reservations
			if not row.release_date or getdate(row.release_date) > today
		)
		available_now = max(flt(stock_qty) - reserved_now - flt(planned_offset_qty), 0)
		shortage_qty = max(required_qty - available_now, 0)

		return frappe._dict(
			available_now=available_now,
			shortage_qty=shortage_qty,
			earliest_available_date=self._find_earliest_tray_availability(
				stock_qty=stock_qty,
				required_qty=required_qty + flt(planned_offset_qty),
				reservations=reservations,
			),
		)

	def _find_earliest_tray_availability(self, stock_qty: float, required_qty: float, reservations: list[frappe._dict]):
		if not required_qty:
			return None

		today = getdate(nowdate())

		def available_on(day):
			reserved = sum(
				flt(row.tray_qty_reserved)
				for row in reservations
				if not row.release_date or getdate(row.release_date) > day
			)
			return max(flt(stock_qty) - reserved, 0)

		if available_on(today) >= required_qty:
			return today

		for release_date in sorted(
			{
				getdate(row.release_date)
				for row in reservations
				if row.release_date and getdate(row.release_date) >= today
			}
		):
			if available_on(release_date) >= required_qty:
				return release_date

		return None

	def _get_active_tray_reservations(self, tray_item: str, warehouse: str) -> list[frappe._dict]:
		rows = frappe.get_all(
			"Grow Batch",
			filters={
				"company": self.company,
				"production_site": self.production_site,
				"tray_item": tray_item,
				"tray_source_warehouse": warehouse,
				"status": ["not in", ["Cancelled"]],
			},
			fields=[
				"name",
				"tray_qty_reserved",
				"expected_tray_release_date",
				"actual_tray_release_date",
				"status",
			],
		)

		reservations = []
		for row in rows:
			release_date = row.actual_tray_release_date or row.expected_tray_release_date
			if row.actual_tray_release_date and not is_release_pending(row.actual_tray_release_date):
				continue
			reservations.append(
				frappe._dict(
					name=row.name,
					tray_qty_reserved=flt(row.tray_qty_reserved),
					release_date=release_date,
					status=row.status,
				)
			)
		return reservations

	def _get_plan_item_batch_stats(self, plan_item_name: str) -> frappe._dict:
		if not self.name or not plan_item_name:
			return frappe._dict(count=0, status="Pending Batch")

		rows = frappe.get_all(
			"Grow Batch",
			filters={"grow_plan": self.name, "grow_plan_line": plan_item_name},
			fields=["name", "status", "ready_qty", "planned_qty"],
		)
		if not rows:
			return frappe._dict(count=0, status="Pending Batch")

		statuses = {row.status for row in rows}
		if statuses <= {"Ready for Receipt", "Stocked", "Closed"}:
			label = "Ready"
		elif "Active" in statuses:
			label = "In Progress"
		elif statuses <= {"Planned"}:
			label = "Released"
		else:
			label = ", ".join(sorted(statuses))
		return frappe._dict(count=len(rows), status=label)

	def _get_linked_batches(self) -> list[frappe._dict]:
		if not self.name:
			return []
		rows = frappe.get_all(
			"Grow Batch",
			filters={"grow_plan": self.name},
			fields=[
				"name",
				"grow_plan_line",
				"commodity",
				"variant",
				"production_unit",
				"status",
				"current_stage",
				"sowing_date",
				"expected_ready_date",
				"planned_qty",
				"actual_sown_qty",
				"ready_qty",
				"loss_qty",
				"tray_item",
				"tray_qty_reserved",
				"expected_tray_release_date",
				"actual_tray_release_date",
				"tray_status",
			],
			order_by="sowing_date asc, creation asc",
		)
		for row in rows:
			row.crop_label = get_link_title("Commodity", row.commodity)
			row.variant_label = get_link_title("Variant", row.variant)
			row.zone_label = get_link_title("Production Unit", row.production_unit)
			row.tray_item_label = get_link_title("Item", row.tray_item)
		return rows

	def _build_capacity_rows(self) -> list[dict]:
		if not is_nursery_vertical(self.vertical):
			return []

		start_date = getdate(self.planned_date or nowdate())
		horizon = 14
		grouped_requirements: dict[tuple[str, str], float] = defaultdict(float)
		for row in self.items:
			if row.tray_item and row.tray_source_warehouse:
				grouped_requirements[(row.tray_item, row.tray_source_warehouse)] += flt(row.trays_required)

		capacity_rows = []
		for (tray_item, warehouse), required_qty in grouped_requirements.items():
			stock_qty = get_stock_qty(tray_item, warehouse)
			reservations = self._get_active_tray_reservations(tray_item, warehouse)
			cells = []
			for offset in range(horizon):
				day = add_days(start_date, offset)
				reserved = sum(
					flt(row.tray_qty_reserved)
					for row in reservations
					if not row.release_date or getdate(row.release_date) > day
				)
				available = max(flt(stock_qty) - reserved, 0)
				utilization_pct = round((reserved / stock_qty) * 100, 2) if stock_qty else (100 if reserved else 0)
				cells.append(
					{
						"date": day,
						"available": available,
						"reserved": reserved,
						"utilization_pct": utilization_pct,
					}
				)

			capacity_rows.append(
				{
					"tray_item": tray_item,
					"tray_label": frappe.db.get_value("Item", tray_item, "item_name") or tray_item,
					"warehouse": warehouse,
					"stock_qty": stock_qty,
					"required_qty": required_qty,
					"cells": cells,
				}
			)
		return capacity_rows

	def _build_material_shortages(self, site_defaults: frappe._dict) -> list[dict]:
		if not site_defaults.default_warehouse:
			return []

		required_by_item: dict[tuple[str, str], float] = defaultdict(float)
		for row in self.planned_materials:
			if row.item_code:
				required_by_item[(row.item_code, row.uom)] += flt(row.planned_qty)

		shortages = []
		for (item_code, uom), planned_qty in required_by_item.items():
			available_qty = get_stock_qty(item_code, site_defaults.default_warehouse)
			shortage_qty = max(planned_qty - available_qty, 0)
			if shortage_qty > 0:
				shortages.append(
					{
						"item_code": item_code,
						"item_name": frappe.db.get_value("Item", item_code, "item_name") or item_code,
						"uom": uom,
						"planned_qty": planned_qty,
						"available_qty": available_qty,
						"shortage_qty": shortage_qty,
					}
				)

		return shortages

	def _build_exceptions(self, site_defaults: frappe._dict) -> list[dict]:
		exceptions: list[dict] = []
		for row in self.items:
			if is_nursery_vertical(self.vertical) and row.tray_item and not row.tray_cell_count:
				exceptions.append(
					{
						"severity": "warning",
						"title": f"Missing tray cell count for row {row.idx}",
						"detail": f"Tray item {row.tray_item} does not have tray metadata in Item master.",
					}
				)
			if is_nursery_vertical(self.vertical) and flt(row.tray_shortage_qty) > 0:
				exceptions.append(
					{
						"severity": "danger",
						"title": f"Tray shortage on row {row.idx}",
						"detail": f"{row.tray_shortage_qty} trays short for {row.commodity or row.item_code}. Earliest availability: {row.earliest_tray_available_date or 'unknown'}.",
					}
				)
			if not row.cycle_template:
				exceptions.append(
					{
						"severity": "danger",
						"title": f"Missing cycle template on row {row.idx}",
						"detail": "Map the variant to a cycle template before execution.",
					}
				)

		for row in self._build_material_shortages(site_defaults):
			exceptions.append(
				{
					"severity": "warning",
					"title": f"Material shortage: {row['item_name']}",
					"detail": f"Need {row['planned_qty']} {row['uom']}, available {row['available_qty']} {row['uom']}.",
				}
			)

		for batch in self._get_linked_batches():
			if batch.status not in {"Ready for Receipt", "Stocked", "Closed", "Cancelled"} and batch.expected_ready_date and getdate(
				batch.expected_ready_date
			) < getdate(nowdate()):
				exceptions.append(
					{
						"severity": "danger",
						"title": f"Delayed batch {batch.name}",
						"detail": f"Expected ready date was {batch.expected_ready_date}; current stage is {batch.current_stage or 'Unknown'}.",
					}
				)
		return exceptions

	def _query_open_sales_orders(self) -> list[dict]:
		settings = get_growops_settings()
		allocation_condition = "sp.docstatus < 2" if settings.reserve_sales_order_demand_on == "Draft" else "sp.docstatus = 1"
		conditions = [
			"so.docstatus = 1",
			"so.company = %(company)s",
			"soi.qty > IFNULL(soi.delivered_qty, 0)",
			"v.is_active = 1",
			"(soi.qty - IFNULL(soi.delivered_qty, 0) - IFNULL(alloc.allocated_qty, 0)) > 0",
		]
		filters = {"company": self.company}

		allocation_exclusion = ""
		if self.name:
			allocation_exclusion = " AND sp.name != %(current_plan)s"
			filters["current_plan"] = self.name

		if self.customer:
			conditions.append("so.customer = %(customer)s")
			filters["customer"] = self.customer
		if self.item_code:
			conditions.append("soi.item_code = %(item_code)s")
			filters["item_code"] = self.item_code
		if self.from_date:
			conditions.append("so.transaction_date >= %(from_date)s")
			filters["from_date"] = self.from_date
		if self.to_date:
			conditions.append("so.transaction_date <= %(to_date)s")
			filters["to_date"] = self.to_date
		if self.from_delivery_date:
			conditions.append("soi.delivery_date >= %(from_delivery_date)s")
			filters["from_delivery_date"] = self.from_delivery_date
		if self.to_delivery_date:
			conditions.append("soi.delivery_date <= %(to_delivery_date)s")
			filters["to_delivery_date"] = self.to_delivery_date

		return frappe.db.sql(
			f"""
			SELECT DISTINCT
				so.name AS sales_order,
				so.transaction_date AS sales_order_date,
				so.customer,
				so.base_grand_total AS grand_total
			FROM `tabSales Order` so
			INNER JOIN `tabSales Order Item` soi ON soi.parent = so.name
			INNER JOIN `tabVariant` v
				ON v.item_code = soi.item_code
				AND v.company = so.company
				LEFT JOIN (
					SELECT
						ref.sales_order_item,
						SUM(ref.qty) AS allocated_qty
					FROM `tabGrow Plan Allocation` ref
					INNER JOIN `tabGrow Plan` sp ON sp.name = ref.parent
					WHERE {allocation_condition}
						AND ref.sales_order_item IS NOT NULL
						AND ref.sales_order_item != ''
						{allocation_exclusion}
					GROUP BY ref.sales_order_item
				) alloc ON alloc.sales_order_item = soi.name
			WHERE {" AND ".join(conditions)}
			ORDER BY so.transaction_date DESC, so.name DESC
			""",
			filters,
			as_dict=True,
		)

	def _query_sales_order_items(self):
		settings = get_growops_settings()
		so_list = [row.sales_order for row in self.sales_orders if row.sales_order]
		if not so_list:
			frappe.throw(_("Please add at least one Sales Order before fetching items."))

		placeholders = ", ".join(["%s"] * len(so_list))
		allocation_condition = "sp.docstatus < 2" if settings.reserve_sales_order_demand_on == "Draft" else "sp.docstatus = 1"
		allocation_exclusion = ""
		params = []
		if self.name:
			allocation_exclusion = " AND sp.name != %s"
			params.append(self.name)
		return frappe.db.sql(
			f"""
				SELECT
					soi.parent AS sales_order,
					so.company,
					soi.name AS sales_order_item,
					soi.item_code,
					soi.uom,
					soi.delivery_date,
					(soi.qty - IFNULL(soi.delivered_qty, 0)) AS open_qty,
					IFNULL(alloc.allocated_qty, 0) AS planned_qty,
					GREATEST((soi.qty - IFNULL(soi.delivered_qty, 0)) - IFNULL(alloc.allocated_qty, 0), 0) AS available_qty
				FROM `tabSales Order Item` soi
				INNER JOIN `tabSales Order` so ON so.name = soi.parent
				LEFT JOIN (
					SELECT
						ref.sales_order_item,
						SUM(ref.qty) AS allocated_qty
					FROM `tabGrow Plan Allocation` ref
					INNER JOIN `tabGrow Plan` sp ON sp.name = ref.parent
					WHERE {allocation_condition}
						AND ref.sales_order_item IS NOT NULL
						AND ref.sales_order_item != ''
						{allocation_exclusion}
					GROUP BY ref.sales_order_item
				) alloc ON alloc.sales_order_item = soi.name
				WHERE so.docstatus = 1
					AND soi.parent IN ({placeholders})
					AND soi.qty > IFNULL(soi.delivered_qty, 0)
					AND GREATEST((soi.qty - IFNULL(soi.delivered_qty, 0)) - IFNULL(alloc.allocated_qty, 0), 0) > 0
				ORDER BY soi.delivery_date, soi.parent, soi.idx
				""",
				[*params, *so_list],
			as_dict=True,
		)
