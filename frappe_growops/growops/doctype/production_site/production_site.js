frappe.ui.form.on("Production Site", {
	setup(frm) {
		const warehouse_query = () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
			},
		});

		frm.set_query("default_warehouse", warehouse_query);
		frm.set_query("wip_warehouse", warehouse_query);
		frm.set_query("ready_warehouse", warehouse_query);
		frm.set_query("tray_store_warehouse", warehouse_query);
		frm.set_query("tray_cleaning_warehouse", warehouse_query);
	},
	refresh(frm) {
		toggle_nursery_site_fields(frm);
	},
	vertical(frm) {
		toggle_nursery_site_fields(frm);
	},
});

function toggle_nursery_site_fields(frm) {
	const isNursery = frm.doc.vertical === "Nursery";
	["tray_store_warehouse", "tray_cleaning_warehouse"].forEach((fieldname) =>
		frm.toggle_display(fieldname, isNursery),
	);

	if (!isNursery) {
		frm.set_value("tray_store_warehouse", null);
		frm.set_value("tray_cleaning_warehouse", null);
	}
}
