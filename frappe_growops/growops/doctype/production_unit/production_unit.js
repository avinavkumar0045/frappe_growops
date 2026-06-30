frappe.ui.form.on("Production Unit", {
	setup(frm) {
		frm.set_query("production_site", () => ({
			filters: {
				company: frm.doc.company,
				is_active: 1,
			},
		}));

		frm.set_query("warehouse", () => ({
			filters: {
				company: frm.doc.company,
				is_group: 0,
			},
		}));
	},
});
