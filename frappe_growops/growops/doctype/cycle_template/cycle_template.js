frappe.ui.form.on("Cycle Template", {
	setup(frm) {
		frm.set_query("commodity", () => ({
			filters: {
				company: frm.doc.company,
				is_active: 1,
			},
		}));

		frm.set_query("variant", () => ({
			filters: {
				company: frm.doc.company,
				commodity: frm.doc.commodity,
				is_active: 1,
			},
		}));

		frm.set_query("tray_item", () => ({
			filters: {
				is_stock_item: 1,
				is_nursery_tray: 1,
			},
		}));
	},
	refresh(frm) {
		toggle_nursery_tray_fields(frm);
	},
	vertical(frm) {
		toggle_nursery_tray_fields(frm);
	},
});

function toggle_nursery_tray_fields(frm) {
	const isNursery = frm.doc.vertical === "Nursery";
	["tray_tab", "tray_section", "tray_item", "tray_hold_days", "tray_release_stage"].forEach((fieldname) =>
		frm.toggle_display(fieldname, isNursery),
	);

	if (!isNursery) {
		frm.set_value("tray_item", null);
		frm.set_value("tray_hold_days", 0);
		frm.set_value("tray_release_stage", null);
	}
}
