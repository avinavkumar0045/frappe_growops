frappe.ui.form.on("Grow Batch", {
	setup(frm) {
		frm.set_query("grow_plan", () => ({
			filters: {
				company: frm.doc.company,
			},
		}));
		frm.set_query("production_site", () => ({
			filters: {
				company: frm.doc.company,
				is_active: 1,
			},
		}));
		frm.set_query("production_unit", () => ({
			filters: {
				company: frm.doc.company,
				production_site: frm.doc.production_site,
				vertical: frm.doc.vertical || undefined,
				is_active: 1,
			},
		}));
		frm.set_query("commodity", () => ({
			filters: {
				company: frm.doc.company,
				is_active: 1,
			},
		}));
		frm.set_query("variant", () => ({
			filters: {
				company: frm.doc.company,
				is_active: 1,
			},
		}));
		frm.set_query("cycle_template", () => ({
			filters: {
				company: frm.doc.company,
				is_active: 1,
			},
		}));
		frm.set_query("tray_item", () => ({
			filters: {
				is_stock_item: 1,
				is_nursery_tray: 1,
			},
		}));
		frm.set_query("warehouse", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
			},
		}));
		frm.set_query("tray_source_warehouse", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
			},
		}));
	},
	refresh(frm) {
		toggle_nursery_batch_fields(frm);
		set_batch_indicator(frm);
		lock_system_grids(frm);

		if (!frm.is_new() && frm.doc.status === "Planned") {
			frm.add_custom_button(__("Start Work"), () => {
				frm.call("start_batch").then(() => frm.reload_doc());
			});
		}

		if (!frm.is_new() && frm.doc.status === "Active") {
			frm.add_custom_button(__("Complete Current Step"), () => {
				frm.call("move_to_next_stage").then(() => frm.reload_doc());
			});
		}

		if (!frm.is_new() && frm.doc.status === "Ready for Receipt" && !frm.doc.stock_entry) {
			frm.add_custom_button(__("Move Ready Output To Inventory"), () => {
				frm.call("create_ready_stock_entry").then(() => frm.reload_doc());
			});
		}

		if (!frm.is_new() && frm.doc.status === "Stocked") {
			frm.add_custom_button(__("Finish Batch"), () => {
				frm.call("close_batch").then(() => frm.reload_doc());
			});
		}

		if (!frm.is_new() && frm.doc.stock_entry) {
			frm.add_custom_button(__("Open Stock Entry"), () => {
				frappe.set_route("Form", "Stock Entry", frm.doc.stock_entry);
			});
		}

		if (!frm.is_new() && frm.doc.grow_plan) {
			frm.add_custom_button(__("Open Grow Plan"), () => {
				frappe.set_route("Form", "Grow Plan", frm.doc.grow_plan);
			});
		}

		if (!frm.is_new()) {
			frm.add_custom_button(__("Log Activity"), () => {
				frappe.new_doc("Grow Activity Log", {
					company: frm.doc.company,
					production_site: frm.doc.production_site,
					production_unit: frm.doc.production_unit,
					grow_batch: frm.doc.name,
					stage_name: frm.doc.current_stage,
				});
			});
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
			const summary = message.summary || {};
			set_batch_indicator(frm, summary.status);
			if (summary.plan_item_reference !== undefined) {
				frm.doc.plan_item_reference = summary.plan_item_reference || "";
				frm.refresh_field("plan_item_reference");
			}
			render_batch_dashboard(frm, summary);
			render_growth_tracker(frm, summary, message.stages || [], message.tasks || []);
		});
	},
	cycle_template(frm) {
		if (!frm.doc.cycle_template) return;
		frappe.db
			.get_value("Cycle Template", frm.doc.cycle_template, ["tray_item", "tray_hold_days", "tray_release_stage"])
			.then(({ message }) => {
				if (!message) return;
				if (!frm.doc.tray_item && message.tray_item) frm.set_value("tray_item", message.tray_item);
				if (!frm.doc.tray_hold_days && message.tray_hold_days) frm.set_value("tray_hold_days", message.tray_hold_days);
				if (!frm.doc.tray_release_stage && message.tray_release_stage) frm.set_value("tray_release_stage", message.tray_release_stage);
			});
	},
	vertical(frm) {
		toggle_nursery_batch_fields(frm);
	},
	tray_item(frm) {
		if (!frm.doc.tray_item) return;
		frappe.db.get_value("Item", frm.doc.tray_item, ["tray_cell_count"]).then(({ message }) => {
			if (message?.tray_cell_count) {
				frm.set_value("tray_cell_count", message.tray_cell_count);
				if (frm.doc.actual_sown_qty || frm.doc.planned_qty) {
					const qty = flt(frm.doc.actual_sown_qty || frm.doc.planned_qty);
					frm.set_value("tray_qty_reserved", Math.ceil(qty / cint(message.tray_cell_count)));
				}
			}
		});
	},
});

function toggle_nursery_batch_fields(frm) {
	const isNursery = frm.doc.vertical === "Nursery";
	[
		"tray_tab",
		"tray_section",
		"tray_item",
		"tray_cell_count",
		"tray_qty_reserved",
		"tray_source_warehouse",
		"tray_status",
		"tray_hold_days",
		"tray_release_stage",
		"expected_tray_release_date",
		"actual_tray_release_date",
	].forEach((fieldname) => frm.toggle_display(fieldname, isNursery));

	if (!isNursery) {
		frm.set_value("tray_item", null);
		frm.set_value("tray_cell_count", null);
		frm.set_value("tray_qty_reserved", null);
		frm.set_value("tray_source_warehouse", null);
		frm.set_value("tray_status", null);
		frm.set_value("tray_hold_days", 0);
		frm.set_value("tray_release_stage", null);
		frm.set_value("expected_tray_release_date", null);
		frm.set_value("actual_tray_release_date", null);
	}
}

function lock_system_grids(frm) {
	const stageGrid = frm.fields_dict.stage_logs?.grid;
	if (stageGrid) {
		stageGrid.cannot_add_rows = true;
		stageGrid.cannot_delete_rows = true;
		stageGrid.refresh();
	}
}

function set_batch_indicator(frm, status = null) {
	const state = status || frm.doc.status || "Planned";
	const color =
		state === "Closed" || state === "Stocked"
			? "green"
			: state === "Ready for Receipt" || state === "Active"
				? "blue"
				: state === "On Hold"
					? "orange"
					: state === "Cancelled"
						? "red"
						: "gray";
	frm.page?.set_indicator?.(state, color);
}

function render_placeholder(frm) {
	const html = `
		<div style="padding: 16px; border: 1px dashed #cbd5e1; border-radius: 14px; color: #64748b;">
			Save the batch to unlock the execution dashboard, work queue, and stage timeline.
		</div>
	`;
	set_html(frm, "batch_dashboard_html", html);
	set_html(frm, "growth_html", html);
}

function render_batch_dashboard(frm, summary) {
	const cards = [
		["Planned Qty", `${summary.planned_qty || 0} ${summary.uom || ""}`.trim()],
		["Started Qty", `${summary.actual_sown_qty || 0} ${summary.uom || ""}`.trim()],
		["Ready Qty", `${summary.ready_qty || 0} ${summary.uom || ""}`.trim()],
		["Loss Qty", `${summary.loss_qty || 0} ${summary.uom || ""}`.trim()],
		["Open Tasks", summary.open_tasks || 0],
		["Overdue Tasks", summary.overdue_tasks || 0],
		["Steps Done", `${summary.completed_stages || 0}/${summary.total_stages || 0}`],
		["Inventory", summary.stock_entry_status || "Not Created"],
	];

	const cardsHtml = cards
		.map(
			([label, value]) => `
				<div style="padding: 14px 16px; border-radius: 14px; background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%); border: 1px solid #e2e8f0;">
					<div style="font-size: 12px; color: #64748b; text-transform: uppercase; letter-spacing: 0.04em;">${label}</div>
					<div style="font-size: 22px; font-weight: 700; color: #0f172a; margin-top: 6px;">${value}</div>
				</div>
			`,
		)
		.join("");

	const nextAction = get_next_batch_action(summary);
	const inventoryAction = get_inventory_action(summary);
	const readyTiming =
		summary.days_to_ready === null || summary.days_to_ready === undefined
			? "Ready date not planned"
			: summary.days_to_ready >= 0
				? `${summary.days_to_ready} day(s) to ready`
				: `${Math.abs(summary.days_to_ready)} day(s) delayed`;
	const statusTone = get_status_tone(summary.status);
	const alertTone = summary.overdue_tasks > 0
		? { bg: "#fef2f2", border: "#fecaca", text: "#b91c1c", label: "Needs attention" }
		: { bg: "#f0fdf4", border: "#bbf7d0", text: "#166534", label: "On track" };
	const traySupport =
		summary.tray_status || summary.tray_qty_reserved
			? `
				<div style="padding: 16px; border-radius: 16px; background: #fff7ed; border: 1px solid #fed7aa;">
					<div style="font-size: 12px; color: #c2410c; text-transform: uppercase; letter-spacing: 0.08em; font-weight: 700;">Nursery Support</div>
					<div style="margin-top: 8px; font-size: 18px; font-weight: 700; color: #0f172a;">${summary.tray_status || "Tracked"}</div>
					<div style="margin-top: 8px; color: #475569;">Reserved trays: ${summary.tray_qty_reserved || 0}</div>
					<div style="margin-top: 4px; color: #475569;">Release: ${format_tray_release(summary)}</div>
				</div>
			`
			: "";

	const html = `
		<div style="display: grid; gap: 16px;">
			<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; align-items: stretch;">
					<div style="padding: 18px; border-radius: 18px; background: ${statusTone.bg}; border: 1px solid ${statusTone.border};">
						<div style="font-size: 12px; color: ${statusTone.text}; text-transform: uppercase; letter-spacing: 0.08em; font-weight: 700;">Batch State</div>
						<div style="margin-top: 8px; font-size: 24px; font-weight: 800; color: #0f172a;">${summary.status || "Planned"}</div>
						<div style="margin-top: 10px; display: grid; gap: 8px; color: #334155;">
							<div><strong>Current Step:</strong> ${summary.current_stage || "Not started"}</div>
							<div><strong>Progress:</strong> ${flt(summary.execution_progress_pct || 0)}%</div>
							<div><strong>Expected Finish:</strong> ${readyTiming}</div>
						</div>
					</div>
					<div style="padding: 16px; border-radius: 16px; background: ${alertTone.bg}; border: 1px solid ${alertTone.border};">
						<div style="font-size: 12px; color: ${alertTone.text}; text-transform: uppercase; letter-spacing: 0.08em; font-weight: 700;">Do Now</div>
						<div style="margin-top: 8px; font-size: 18px; font-weight: 700; color: #0f172a;">${nextAction.title}</div>
						<div style="margin-top: 10px; display: grid; gap: 6px; color: #475569;">
							<div>${nextAction.detail}</div>
							<div>Overdue tasks: ${summary.overdue_tasks || 0}</div>
							<div>Open tasks: ${summary.open_tasks || 0}</div>
						</div>
					</div>
					<div style="padding: 16px; border-radius: 16px; background: #eff6ff; border: 1px solid #bfdbfe;">
						<div style="font-size: 12px; color: #2563eb; text-transform: uppercase; letter-spacing: 0.08em; font-weight: 700;">Inventory</div>
						<div style="margin-top: 8px; font-size: 18px; font-weight: 700; color: #0f172a;">${inventoryAction.title}</div>
						<div style="margin-top: 10px; display: grid; gap: 6px; color: #475569;">
							<div>${inventoryAction.detail}</div>
							<div>Inventory status: ${summary.stock_entry_status || "Not Created"}</div>
							<div>Ready qty: ${summary.ready_qty || 0} ${summary.uom || ""}</div>
						</div>
					</div>
					${traySupport}
			</div>
			<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px;">
				${cardsHtml}
			</div>
			<div style="padding: 14px 16px; border-radius: 14px; border: 1px solid #e2e8f0; background: #ffffff;">
				<div style="font-size: 12px; color: #64748b; text-transform: uppercase; letter-spacing: 0.04em;">Plan Reference</div>
				<div style="margin-top: 6px; font-size: 16px; font-weight: 700; color: #0f172a;">${summary.plan_item_reference || "Direct batch"}</div>
				<div style="margin-top: 4px; color: #475569;">Grow Plan: ${summary.grow_plan || "-"}</div>
			</div>
		</div>
	`;

	set_html(frm, "batch_dashboard_html", html);
}

function render_growth_tracker(frm, summary, stages, tasks) {
	if (!stages.length) {
		set_html(
			frm,
			"growth_html",
			`<div style="padding: 16px; border-radius: 14px; background: #f8fafc; color: #64748b;">No cycle stages have been initialized for this batch yet.</div>`,
		);
		return;
	}

	const stageCards = stages
		.map((stage) => {
			const colors = stage.is_current
				? { bg: "#eff6ff", border: "#93c5fd", title: "#1d4ed8" }
				: stage.is_completed
					? { bg: "#f0fdf4", border: "#86efac", title: "#166534" }
					: { bg: "#f8fafc", border: "#cbd5e1", title: "#475569" };

			const statusPill = `
				<span style="display:inline-flex; padding:4px 8px; border-radius:999px; font-size:11px; font-weight:700; background:${colors.bg}; color:${colors.title}; border:1px solid ${colors.border};">
					${stage.status}
				</span>
			`;

			const dateLine = stage.expected_end_date
				? `Expected end ${frappe.datetime.str_to_user(stage.expected_end_date)}`
				: "Expected end not set";

			return `
				<div style="padding: 14px; border-radius: 16px; border: 1px solid ${colors.border}; background: ${colors.bg}; min-width: 200px;">
					<div style="display: flex; justify-content: space-between; gap: 8px; align-items: start;">
						<div>
							<div style="font-size: 12px; color: #64748b;">Stage ${stage.index}</div>
							<div style="margin-top: 4px; font-size: 16px; font-weight: 700; color: #0f172a;">${stage.stage_name}</div>
						</div>
						${statusPill}
					</div>
					<div style="margin-top: 10px; color: #475569;">${dateLine}</div>
					<div style="margin-top: 6px; color: #475569;">Duration: ${stage.duration_days || 0} day(s)</div>
					${stage.is_ready_stage ? `<div style="margin-top: 8px; font-size: 12px; color: #166534; font-weight: 700;">Ready stock milestone</div>` : ""}
				</div>
			`;
		})
		.join("");

	const taskRows = tasks.length
		? `
			<div style="margin-top: 12px; overflow-x: auto;">
				<table style="width: 100%; border-collapse: collapse;">
					<thead>
						<tr style="background: #f8fafc; color: #475569; font-size: 12px;">
							<th style="padding: 10px; text-align: left;">Task</th>
							<th style="padding: 10px; text-align: left;">Stage</th>
							<th style="padding: 10px; text-align: left;">Status</th>
							<th style="padding: 10px; text-align: left;">Due Date</th>
							<th style="padding: 10px; text-align: left;">Mandatory</th>
						</tr>
					</thead>
					<tbody>
						${tasks
							.map(
								(task) => `
									<tr>
										<td style="padding: 8px;">${task.task_name}</td>
										<td style="padding: 8px;">${task.stage_name || ""}</td>
										<td style="padding: 8px;">${task.status || ""}</td>
										<td style="padding: 8px;">${task.due_date ? frappe.datetime.str_to_user(task.due_date) : ""}</td>
										<td style="padding: 8px;">${task.is_mandatory ? "Yes" : "No"}</td>
									</tr>
								`,
							)
							.join("")}
					</tbody>
				</table>
			</div>
		`
		: `<div style="margin-top: 12px; padding: 14px; border-radius: 14px; background: #f8fafc; color: #64748b;">No batch tasks are scheduled for this cycle yet.</div>`;

	const html = `
		<div style="display: grid; gap: 14px;">
			<div style="padding: 16px; border-radius: 16px; background: #ffffff; border: 1px solid #e2e8f0;">
				<div style="display: flex; justify-content: space-between; gap: 12px; align-items: center; flex-wrap: wrap;">
					<div>
						<div style="font-size: 13px; color: #64748b; text-transform: uppercase; letter-spacing: 0.04em;">Current work</div>
						<div style="margin-top: 6px; font-size: 22px; font-weight: 800; color: #0f172a;">${summary.current_stage || "Not started"}</div>
					</div>
					<div style="min-width: 220px;">
						<div style="font-size: 12px; color: #475569; margin-bottom: 6px;">Execution progress</div>
						<div style="height: 10px; border-radius: 999px; background: #e2e8f0; overflow: hidden;">
							<div style="height: 100%; width: ${flt(summary.execution_progress_pct || 0)}%; background: linear-gradient(90deg, #0ea5e9 0%, #22c55e 100%);"></div>
						</div>
						<div style="display: flex; justify-content: space-between; margin-top: 6px; font-size: 12px; color: #475569;">
							<span>Cycle ${flt(summary.execution_progress_pct || 0)}%</span>
							<span>Ready ${flt(summary.ready_progress_pct || 0)}%</span>
							<span>Loss ${flt(summary.loss_progress_pct || 0)}%</span>
						</div>
					</div>
				</div>
			</div>
			<div style="display: flex; gap: 12px; overflow-x: auto; padding-bottom: 2px;">
				${stageCards}
			</div>
			<div style="padding: 16px; border-radius: 16px; background: #ffffff; border: 1px solid #e2e8f0;">
				<div style="font-size: 13px; color: #64748b; text-transform: uppercase; letter-spacing: 0.04em;">Open task queue</div>
				${taskRows}
			</div>
		</div>
	`;

	set_html(frm, "growth_html", html);
}

function get_status_tone(status) {
	switch (status) {
		case "Closed":
		case "Stocked":
			return { bg: "#f0fdf4", border: "#bbf7d0", text: "#166534" };
		case "Ready for Receipt":
			return { bg: "#eff6ff", border: "#bfdbfe", text: "#1d4ed8" };
		case "Active":
			return { bg: "#f8fafc", border: "#cbd5e1", text: "#334155" };
		case "On Hold":
		case "Cancelled":
			return { bg: "#fef2f2", border: "#fecaca", text: "#b91c1c" };
		default:
			return { bg: "#fffbeb", border: "#fde68a", text: "#b45309" };
	}
}

function get_next_batch_action(summary) {
	if (summary.status === "Planned") {
		return { title: "Start work", detail: "Begin the first step of this batch and capture the actual started quantity." };
	}
	if (summary.status === "Active") {
		const detail = summary.next_task_name
			? `Finish ${summary.next_task_name}${summary.next_task_due_date ? ` by ${frappe.datetime.str_to_user(summary.next_task_due_date)}` : ""}, then complete the current step when ready.`
			: "Complete the current step when its work is done.";
		return { title: "Run current step", detail };
	}
	if (summary.status === "Ready for Receipt") {
		return { title: "Move output to inventory", detail: "Post the ready quantity into inventory to finish production execution." };
	}
	if (summary.status === "Stocked") {
		return { title: "Finish batch", detail: "Inventory is posted. Close the batch to complete the execution record." };
	}
	if (summary.status === "Closed") {
		return { title: "Execution complete", detail: "This batch is finished." };
	}
	if (summary.status === "On Hold") {
		return { title: "Resolve hold", detail: "This batch is paused. Review the issue before continuing." };
	}
	if (summary.status === "Cancelled") {
		return { title: "Cancelled", detail: "This batch will not continue." };
	}
	return { title: "Review batch", detail: "Check the current state and continue execution." };
}

function get_inventory_action(summary) {
	if (summary.status === "Ready for Receipt") {
		return { title: "Ready to post", detail: "Ready output can now be moved into inventory." };
	}
	if (summary.status === "Stocked") {
		return { title: "Posted to inventory", detail: "Inventory has been created for this batch." };
	}
	if (summary.status === "Closed") {
		return { title: "Inventory complete", detail: "This batch is closed after inventory completion." };
	}
	return { title: "Not ready yet", detail: "Inventory action becomes available after the batch reaches ready output." };
}

function format_tray_release(summary) {
	if (summary.days_to_tray_release === null || summary.days_to_tray_release === undefined) {
		return summary.tray_status || "Not planned";
	}
	return summary.days_to_tray_release >= 0
		? `${summary.days_to_tray_release} day(s) to release`
		: `${Math.abs(summary.days_to_tray_release)} day(s) overdue`;
}

function set_html(frm, fieldname, html) {
	const field = frm.fields_dict[fieldname];
	if (field?.$wrapper) {
		field.$wrapper.html(html);
	}
}
