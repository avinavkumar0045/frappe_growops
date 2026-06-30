frappe.ui.form.on("Grow Plan", {
	setup(frm) {
		frm.set_query("production_site", () => ({
			filters: {
				company: frm.doc.company,
				is_active: 1,
			},
		}));
		frm.set_query("item_code", () => ({
			filters: {
				is_stock_item: 1,
			},
		}));
		frm.set_query("sales_order", "sales_orders", () => ({
			filters: {
				company: frm.doc.company,
				docstatus: 1,
			},
		}));
		frm.set_query("commodity", "items", () => ({
			filters: {
				company: frm.doc.company,
				is_active: 1,
			},
		}));
		frm.set_query("variant", "items", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			return {
				filters: {
					company: frm.doc.company,
					commodity: row.commodity || undefined,
					is_active: 1,
				},
			};
		});
		frm.set_query("item_code", "items", () => ({
			filters: {
				is_stock_item: 1,
			},
		}));
		frm.set_query("cycle_template", "items", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			return {
				filters: {
					company: frm.doc.company,
					commodity: row.commodity || undefined,
					variant: row.variant || undefined,
					is_active: 1,
				},
			};
		});
		frm.set_query("tray_item", "items", () => ({
			filters: {
				is_stock_item: 1,
				is_nursery_tray: 1,
			},
		}));
		frm.set_query("production_unit", "items", () => ({
			filters: {
				company: frm.doc.company,
				production_site: frm.doc.production_site,
				vertical: frm.doc.vertical || undefined,
				is_active: 1,
			},
		}));
		frm.set_query("warehouse", "items", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
			},
		}));
		frm.set_query("tray_source_warehouse", "items", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
			},
		}));
	},
	refresh(frm) {
		toggle_nursery_plan_fields(frm);
		render_plan_entry_help(frm);
		render_plan_state_indicator(frm);

		if (!frm.is_new() && frm.doc.docstatus < 2 && (frm.doc.items || []).length) {
			frm.add_custom_button(__("Create Material Request"), () => {
				frm.call("create_material_request").then(({ message }) => {
					if (!message) return;
					frappe.show_alert({ message: __("Material Request {0} created", [message]), indicator: "green" });
					frappe.set_route("Form", "Material Request", message);
					frm.reload_doc();
				});
			});
		}

		if (!frm.is_new() && (frm.doc.material_requests || []).length) {
			frm.add_custom_button(__("Open Material Requests"), () => {
				const requests = (frm.doc.material_requests || []).map((row) => row.material_request).filter(Boolean);
				if (!requests.length) return;
				if (requests.length === 1) {
					frappe.set_route("Form", "Material Request", requests[0]);
					return;
				}
				frappe.route_options = {
					name: ["in", requests],
				};
				frappe.set_route("List", "Material Request");
			});
		}

		if (!frm.is_new()) {
			frm.trigger("refresh_dashboard");
		} else {
			render_placeholder(frm);
		}
	},
	refresh_dashboard(frm) {
		if (frm.is_new()) {
			render_placeholder(frm);
			return;
		}

		frm.call("get_dashboard_data").then(({ message }) => {
			if (!message) return;
			apply_summary(frm, message.summary || {});
			render_overview(frm, message.summary || {});
			render_capacity(frm, message.capacity_rows || []);
			render_linked_batches(frm, message.linked_batches || []);
			render_exceptions(frm, message.exceptions || [], message.material_shortages || []);
			render_procurement(frm, message.material_requests || [], message.material_shortages || []);
			render_plan_state_indicator(frm, message.summary || {});
		});
	},
	vertical(frm) {
		toggle_nursery_plan_fields(frm);
	},
	get_sales_orders(frm) {
		if (!frm.doc.company) {
			frappe.msgprint(__("Select Company before fetching Sales Orders."));
			return;
		}

		frm.call("get_open_sales_orders").then(() => {
			frm.refresh_fields(["sales_orders"]);
		});
	},
	get_items(frm) {
		if (!frm.doc.sales_orders || !frm.doc.sales_orders.length) {
			frappe.msgprint(__("Select sales orders first, or add plan lines manually in the table below."));
			return;
		}

		frm.call("get_sales_order_items").then(() => {
			frm.refresh_fields([
				"items",
				"item_references",
				"planned_materials",
				"total_planned_qty",
				"total_trays_required",
				"total_tray_shortage",
			]);
			frm.trigger("refresh_dashboard");
		});
	},
});

function toggle_nursery_plan_fields(frm) {
	const isNursery = is_nursery_plan(frm);
	const showCapacity = isNursery && frm.doc.docstatus === 0 && has_nursery_tray_demand(frm);
	frm.toggle_display("capacity_tab", showCapacity);
	frm.fields_dict.items?.grid?.update_docfield_property("tray_item", "hidden", !isNursery);
	frm.fields_dict.items?.grid?.update_docfield_property("tray_cell_count", "hidden", !isNursery);
	frm.fields_dict.items?.grid?.update_docfield_property("trays_required", "hidden", !isNursery);
	frm.fields_dict.items?.grid?.update_docfield_property("tray_source_warehouse", "hidden", !isNursery);
	frm.fields_dict.items?.grid?.update_docfield_property("tray_available_qty", "hidden", !isNursery);
	frm.fields_dict.items?.grid?.update_docfield_property("tray_shortage_qty", "hidden", !isNursery);
	frm.fields_dict.items?.grid?.update_docfield_property("earliest_tray_available_date", "hidden", !isNursery);
}

function is_nursery_plan(frm) {
	return frm.doc.vertical === "Nursery";
}

function has_nursery_tray_demand(frm) {
	return (frm.doc.items || []).some((row) => row.tray_item || flt(row.trays_required) > 0);
}

function render_plan_entry_help(frm) {
	const field = frm.fields_dict.plan_entry_help;
	if (!field?.$wrapper) return;

	field.$wrapper.html(`
		<div style="padding: 12px 14px; border-radius: 12px; background: #f8fafc; border: 1px solid #e2e8f0; color: #334155; margin-bottom: 12px;">
			<div style="font-weight: 700; color: #0f172a; margin-bottom: 4px;">How to build this plan</div>
			<div>Start by adding plan lines directly in the table below with item, quantity, cycle template, and production unit.</div>
			<div style="margin-top: 4px;">The sales order section below is optional. Use it only when you want to pull customer orders into this plan.</div>
			<div style="margin-top: 4px;"><b>Add Selected Sales Order Items</b> brings only the still-available quantity from the selected sales order lines.</div>
			<div style="margin-top: 4px;"><b>Merge Same Item + Date Rows</b> combines sales order lines when item, variety, cycle template, UOM, and delivery date are the same. Turn it off if you want one plan line per sales order line.</div>
			<div style="margin-top: 4px;">If a sales order line is already linked to another Grow Plan, its allocated quantity is reduced here automatically. Fully allocated lines are not shown again.</div>
		</div>
	`);
}

function render_plan_state_indicator(frm, summary = {}) {
	if (frm.is_new()) return;
	const state = summary.status || frm.doc.status || "Planning";
	if (frm.page?.set_indicator) {
		frm.page.set_indicator(state, state_color(state));
	}
}

function state_color(state) {
	if (["Completed", "Closed"].includes(state)) return "green";
	if (["Released", "In Progress", "Partially Ready"].includes(state)) return "blue";
	if (state === "On Hold") return "orange";
	if (state === "Cancelled") return "red";
	return "gray";
}

frappe.ui.form.on("Grow Plan Allocation", {
	qty(frm) {
		sync_item_rows_from_references(frm);
	},
	item_references_remove(frm) {
		sync_item_rows_from_references(frm);
	},
});

frappe.ui.form.on("Grow Plan Line", {
	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code || row.variant) {
			return;
		}

		frappe.db
			.get_list("Variant", {
				fields: ["name", "commodity", "default_cycle_template", "default_uom"],
				filters: {
					company: frm.doc.company,
					item_code: row.item_code,
					is_active: 1,
				},
				limit: 1,
			})
			.then((records) => {
				const message = records?.[0];
				if (!message) {
					return;
				}

				frappe.model.set_value(cdt, cdn, "variant", message.name);
				if (!row.commodity && message.commodity) {
					frappe.model.set_value(cdt, cdn, "commodity", message.commodity);
				}
				if (!row.cycle_template && message.default_cycle_template) {
					frappe.model.set_value(cdt, cdn, "cycle_template", message.default_cycle_template);
				}
				if (!row.uom && message.default_uom) {
					frappe.model.set_value(cdt, cdn, "uom", message.default_uom);
				}
			});
	},
	variant(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.variant) {
			return;
		}

		frappe.db
			.get_value("Variant", row.variant, ["commodity", "item_code", "default_cycle_template", "default_uom"])
			.then(({ message }) => {
				if (!message) {
					return;
				}

				if (!row.commodity && message.commodity) {
					frappe.model.set_value(cdt, cdn, "commodity", message.commodity);
				}
				if (!row.item_code && message.item_code) {
					frappe.model.set_value(cdt, cdn, "item_code", message.item_code);
				}
				if (!row.cycle_template && message.default_cycle_template) {
					frappe.model.set_value(cdt, cdn, "cycle_template", message.default_cycle_template);
				}
				if (!row.uom && message.default_uom) {
					frappe.model.set_value(cdt, cdn, "uom", message.default_uom);
				}
			});
	},
	production_unit(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.production_unit || row.warehouse) {
			return;
		}

		frappe.db.get_value("Production Unit", row.production_unit, "warehouse").then(({ message }) => {
			if (message?.warehouse) {
				frappe.model.set_value(cdt, cdn, "warehouse", message.warehouse);
			}
		});
	},
	cycle_template(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.cycle_template) {
			return;
		}

		frappe.db
			.get_value("Cycle Template", row.cycle_template, ["output_uom", "tray_item"])
			.then(({ message }) => {
				if (!message) return;
				if (!row.uom && message.output_uom) {
					frappe.model.set_value(cdt, cdn, "uom", message.output_uom);
				}
				if (!row.tray_item && message.tray_item) {
					frappe.model.set_value(cdt, cdn, "tray_item", message.tray_item);
				}
			});
	},
	tray_item(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.tray_item) {
			frappe.model.set_value(cdt, cdn, "tray_cell_count", null);
			frappe.model.set_value(cdt, cdn, "trays_required", null);
			return;
		}

		frappe.db
			.get_value("Item", row.tray_item, ["tray_cell_count"])
			.then(({ message }) => {
				if (!message) return;
				frappe.model.set_value(cdt, cdn, "tray_cell_count", message.tray_cell_count || 0);
				update_tray_requirement(cdt, cdn);
			});
	},
	planned_qty(frm, cdt, cdn) {
		update_tray_requirement(cdt, cdn);
	},
	tray_cell_count(frm, cdt, cdn) {
		update_tray_requirement(cdt, cdn);
	},
});

function update_tray_requirement(cdt, cdn) {
	const row = locals[cdt][cdn];
	const planned_qty = flt(row.planned_qty);
	const tray_cell_count = cint(row.tray_cell_count);
	const trays_required = planned_qty > 0 && tray_cell_count > 0 ? Math.ceil(planned_qty / tray_cell_count) : 0;
	frappe.model.set_value(cdt, cdn, "trays_required", trays_required);
}

function sync_item_rows_from_references(frm) {
	const totals = {};
	(frm.doc.item_references || []).forEach((row) => {
		if (!row.item_reference) return;
		totals[row.item_reference] = (totals[row.item_reference] || 0) + flt(row.qty);
	});

	(frm.doc.items || []).forEach((row) => {
		if (!(row.item_reference in totals)) return;
		frappe.model.set_value(row.doctype, row.name, "planned_qty", totals[row.item_reference]);
		frappe.model.set_value(row.doctype, row.name, "pending_qty", totals[row.item_reference]);
	});
}

function apply_summary(frm, summary) {
	const fields = [
		"execution_progress_pct",
		"total_planned_qty",
		"total_actual_sown_qty",
		"total_ready_qty",
		"total_loss_qty",
		"total_trays_required",
		"total_tray_shortage",
		"total_linked_batches",
		"active_batches",
		"ready_batches",
		"delayed_batches",
		"material_shortage_count",
		"total_material_requests",
		"open_material_requests",
	];

	fields.forEach((fieldname) => {
		if (summary[fieldname] === undefined) return;
		frm.doc[fieldname] = summary[fieldname];
		frm.refresh_field(fieldname);
	});
}

function render_placeholder(frm) {
	const trayText = is_nursery_plan(frm) ? ", tray capacity," : "";
	const placeholder = `
		<div style="padding: 16px; border: 1px dashed #d1d5db; border-radius: 12px; color: #6b7280;">
			Save the plan to unlock execution stats${trayText} linked batches, and production exceptions.
		</div>
	`;
	set_html(frm, "overview_html", placeholder);
	set_html(frm, "capacity_html", placeholder);
	set_html(frm, "linked_batches_html", placeholder);
	set_html(frm, "exceptions_html", placeholder);
	set_html(frm, "procurement_html", placeholder);
}

function render_overview(frm, summary) {
	const cards = [
		["Planned Qty", summary.total_planned_qty || 0],
		["Ready Qty", summary.total_ready_qty || 0],
		["Linked Batches", summary.total_linked_batches || 0],
		["Delayed Batches", summary.delayed_batches || 0],
		["Material Shortages", summary.material_shortage_count || 0],
		["Material Requests", summary.total_material_requests || 0],
		["Open Requests", summary.open_material_requests || 0],
		["Execution %", `${summary.execution_progress_pct || 0}%`],
	];
	if (is_nursery_plan(frm)) {
		cards.splice(2, 0, ["Tray Demand", summary.total_trays_required || 0], ["Tray Shortage", summary.total_tray_shortage || 0]);
	}

	const cardsHtml = cards
		.map(
			([label, value]) => `
				<div style="padding: 14px 16px; border-radius: 14px; background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%); border: 1px solid #e5e7eb;">
					<div style="font-size: 12px; color: #64748b; text-transform: uppercase; letter-spacing: 0.04em;">${label}</div>
					<div style="font-size: 24px; font-weight: 700; color: #0f172a; margin-top: 6px;">${value}</div>
				</div>
			`,
		)
		.join("");

	const html = `
		<div style="display: grid; gap: 12px;">
			<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px;">
				${cardsHtml}
			</div>
			<div style="padding: 16px; border-radius: 14px; background: #eff6ff; border: 1px solid #bfdbfe;">
				<div style="font-size: 13px; color: #1d4ed8; font-weight: 600;">Plan state</div>
				<div style="margin-top: 6px; font-size: 18px; font-weight: 700; color: #1e3a8a;">${summary.status || "Planning"}</div>
				<div style="margin-top: 4px; color: #475569;">Batch progress: ${summary.batch_creation_status || "Not Started"}</div>
				<div style="margin-top: 8px; color: #64748b; font-size: 12px;">Draft and Submitted are system states. Operators should follow the Plan state shown here.</div>
			</div>
		</div>
	`;
	set_html(frm, "overview_html", html);
}

function render_capacity(frm, rows) {
	if (!rows.length) {
		set_html(
			frm,
			"capacity_html",
			`<div style="padding: 16px; border-radius: 12px; background: #f8fafc; color: #64748b;">No nursery tray demand is mapped on this draft plan. If this plan does not use trays, you can ignore this check.</div>`,
		);
		return;
	}

	const dateHeaders = rows[0].cells
		.map(
			(cell) => `<th style="padding: 8px; font-size: 12px; color: #64748b; white-space: nowrap;">${frappe.datetime.str_to_user(cell.date)}</th>`,
		)
		.join("");

	const body = rows
		.map((row) => {
			const cells = row.cells
				.map((cell) => {
					const bg = heat_color(cell.utilization_pct);
					return `
						<td title="Available: ${cell.available}, Reserved: ${cell.reserved}" style="padding: 6px; text-align: center; background: ${bg}; color: #0f172a; border-radius: 8px; font-size: 12px;">
							<div style="font-weight: 700;">${cell.available}</div>
							<div style="font-size: 10px; color: #334155;">${Math.round(cell.utilization_pct)}%</div>
						</td>
					`;
				})
				.join("");

			return `
				<tr>
					<td style="padding: 8px; min-width: 220px;">
						<div style="font-weight: 700; color: #0f172a;">${row.tray_label}</div>
						<div style="font-size: 12px; color: #64748b;">${row.warehouse}</div>
						<div style="font-size: 12px; color: #334155; margin-top: 4px;">Stock: ${row.stock_qty} | Needed: ${row.required_qty}</div>
					</td>
					${cells}
				</tr>
			`;
		})
		.join("");

	set_html(
		frm,
		"capacity_html",
		`
			<div style="display: grid; gap: 12px;">
				<div style="padding: 14px 16px; border-radius: 12px; background: #f8fafc; border: 1px solid #e2e8f0; color: #334155;">
					This check is nursery-specific. It helps validate tray availability before release and is not part of the core Grow Plan flow.
				</div>
				<div style="display: flex; gap: 8px; align-items: center; color: #64748b; font-size: 12px;">
					<span style="display:inline-block;width:12px;height:12px;border-radius:999px;background:#dcfce7;"></span> Light load
					<span style="display:inline-block;width:12px;height:12px;border-radius:999px;background:#fde68a;"></span> Tight
					<span style="display:inline-block;width:12px;height:12px;border-radius:999px;background:#fecaca;"></span> Overbooked
				</div>
				<div style="overflow-x: auto;">
					<table style="width: 100%; border-collapse: separate; border-spacing: 6px;">
						<thead>
							<tr>
								<th style="text-align:left; padding: 8px; color: #64748b; font-size: 12px;">Tray / Warehouse</th>
								${dateHeaders}
							</tr>
						</thead>
						<tbody>${body}</tbody>
					</table>
				</div>
			</div>
		`,
	);
}

function render_linked_batches(frm, batches) {
	const isNursery = is_nursery_plan(frm);
	if (!batches.length) {
		set_html(
			frm,
			"linked_batches_html",
			`<div style="padding: 16px; border-radius: 12px; background: #f8fafc; color: #64748b;">No grow batches are linked to this plan yet.</div>`,
		);
		return;
	}

	const rows = batches
		.map(
			(batch) => `
				<tr>
					<td style="padding: 8px;"><a href="/app/grow-batch/${batch.name}" style="font-weight: 600;">${batch.name}</a></td>
					<td style="padding: 8px;">${batch.crop_label || batch.commodity || ""}</td>
					<td style="padding: 8px;">${batch.variant_label || batch.variant || ""}</td>
					<td style="padding: 8px;">${batch.zone_label || batch.production_unit || ""}</td>
					<td style="padding: 8px;">${batch.current_stage || ""}</td>
					<td style="padding: 8px;">${batch.status || ""}</td>
					<td style="padding: 8px;">${batch.ready_qty || 0}</td>
					<td style="padding: 8px;">${batch.loss_qty || 0}</td>
					${
						isNursery
							? `
					<td style="padding: 8px;">${batch.tray_qty_reserved || 0}</td>
					<td style="padding: 8px;">${batch.expected_tray_release_date ? frappe.datetime.str_to_user(batch.expected_tray_release_date) : ""}</td>
					`
							: ""
					}
				</tr>
			`,
		)
		.join("");

	const trayHeaders = isNursery
		? `
							<th style="padding: 10px; text-align: right;">Trays</th>
							<th style="padding: 10px; text-align: left;">Tray Release</th>
			`
		: "";

	set_html(
		frm,
		"linked_batches_html",
		`
			<div style="overflow-x: auto;">
				<table style="width: 100%; border-collapse: collapse;">
					<thead>
						<tr style="background: #f8fafc; color: #475569; font-size: 12px;">
							<th style="padding: 10px; text-align: left;">Batch</th>
							<th style="padding: 10px; text-align: left;">Commodity</th>
							<th style="padding: 10px; text-align: left;">Variant</th>
							<th style="padding: 10px; text-align: left;">Zone</th>
							<th style="padding: 10px; text-align: left;">Stage</th>
							<th style="padding: 10px; text-align: left;">Status</th>
							<th style="padding: 10px; text-align: right;">Ready Qty</th>
							<th style="padding: 10px; text-align: right;">Loss Qty</th>
							${trayHeaders}
						</tr>
					</thead>
					<tbody>${rows}</tbody>
				</table>
			</div>
		`,
	);
}

function render_exceptions(frm, exceptions, materialShortages) {
	const items = [...exceptions];
	if (!items.length && !materialShortages.length) {
		set_html(
			frm,
			"exceptions_html",
			`<div style="padding: 16px; border-radius: 12px; background: #ecfdf5; color: #166534;">No active planning exceptions. Capacity and materials look healthy.</div>`,
		);
		return;
	}

	const cards = items
		.map((item) => {
			const colors =
				item.severity === "danger"
					? { bg: "#fef2f2", border: "#fecaca", text: "#991b1b" }
					: { bg: "#fffbeb", border: "#fde68a", text: "#92400e" };
			return `
				<div style="padding: 14px; border-radius: 12px; border: 1px solid ${colors.border}; background: ${colors.bg};">
					<div style="font-weight: 700; color: ${colors.text};">${item.title}</div>
					<div style="margin-top: 4px; color: #475569;">${item.detail}</div>
				</div>
			`;
		})
		.join("");

	const shortageRows = materialShortages.length
		? `
			<div style="margin-top: 14px; overflow-x: auto;">
				<table style="width: 100%; border-collapse: collapse;">
					<thead>
						<tr style="background: #f8fafc;">
							<th style="padding: 8px; text-align: left;">Material</th>
							<th style="padding: 8px; text-align: right;">Planned</th>
							<th style="padding: 8px; text-align: right;">Available</th>
							<th style="padding: 8px; text-align: right;">Shortage</th>
						</tr>
					</thead>
					<tbody>
						${materialShortages
							.map(
								(row) => `
									<tr>
										<td style="padding: 8px;">${row.item_name}</td>
										<td style="padding: 8px; text-align: right;">${row.planned_qty} ${row.uom}</td>
										<td style="padding: 8px; text-align: right;">${row.available_qty} ${row.uom}</td>
										<td style="padding: 8px; text-align: right; color: #b91c1c; font-weight: 700;">${row.shortage_qty} ${row.uom}</td>
									</tr>
								`,
							)
							.join("")}
					</tbody>
				</table>
			</div>
		`
		: "";

	set_html(frm, "exceptions_html", `<div style="display: grid; gap: 10px;">${cards}${shortageRows}</div>`);
}

function render_procurement(frm, requests, materialShortages) {
	if (!requests.length) {
		const message = materialShortages.length
			? "Material shortages exist. Use Create Material Request to raise procurement for the shortage quantity."
			: "No material requests are linked to this plan yet.";
		set_html(
			frm,
			"procurement_html",
			`<div style="padding: 16px; border-radius: 12px; background: #f8fafc; color: #64748b;">${message}</div>`,
		);
		return;
	}

	const rows = requests
		.map(
			(row) => `
				<tr>
					<td style="padding: 8px;"><a href="/app/material-request/${row.material_request}" style="font-weight: 600;">${row.material_request}</a></td>
					<td style="padding: 8px;">${row.material_request_type || ""}</td>
					<td style="padding: 8px;">${row.status || ""}</td>
					<td style="padding: 8px;">${row.schedule_date ? frappe.datetime.str_to_user(row.schedule_date) : ""}</td>
					<td style="padding: 8px; text-align: right;">${row.total_items || 0}</td>
					<td style="padding: 8px; text-align: right;">${row.total_requested_qty || 0}</td>
					<td style="padding: 8px; text-align: right;">${flt(row.per_ordered || 0)}%</td>
					<td style="padding: 8px; text-align: right;">${flt(row.per_received || 0)}%</td>
				</tr>
			`,
		)
		.join("");

	set_html(
		frm,
		"procurement_html",
		`
			<div style="display: grid; gap: 12px;">
				<div style="padding: 14px 16px; border-radius: 12px; background: #eff6ff; border: 1px solid #bfdbfe; color: #1e3a8a;">
					Linked material requests created from this Grow Plan. Shortages clear only after stock is actually received in the target warehouse.
				</div>
				<div style="overflow-x: auto;">
					<table style="width: 100%; border-collapse: collapse;">
						<thead>
							<tr style="background: #f8fafc; color: #475569; font-size: 12px;">
								<th style="padding: 10px; text-align: left;">Material Request</th>
								<th style="padding: 10px; text-align: left;">Purpose</th>
								<th style="padding: 10px; text-align: left;">Status</th>
								<th style="padding: 10px; text-align: left;">Required By</th>
								<th style="padding: 10px; text-align: right;">Items</th>
								<th style="padding: 10px; text-align: right;">Requested Qty</th>
								<th style="padding: 10px; text-align: right;">% Ordered</th>
								<th style="padding: 10px; text-align: right;">% Received</th>
							</tr>
						</thead>
						<tbody>${rows}</tbody>
					</table>
				</div>
			</div>
		`,
	);
}

function heat_color(utilizationPct) {
	if (utilizationPct >= 90) return "#fecaca";
	if (utilizationPct >= 65) return "#fde68a";
	return "#dcfce7";
}

function set_html(frm, fieldname, html) {
	const field = frm.fields_dict[fieldname];
	if (field?.$wrapper) {
		field.$wrapper.html(html);
	}
}
