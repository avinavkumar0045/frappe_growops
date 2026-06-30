frappe.ui.form.on("Variant", {
	setup(frm) {
		frm.set_query("commodity", () => ({
			filters: {
				company: frm.doc.company,
				is_active: 1,
			},
		}));
		frm.set_query("default_cycle_template", () => ({
			filters: {
				company: frm.doc.company,
				commodity: frm.doc.commodity,
				is_active: 1,
			},
		}));
	},
});
