frappe.ui.form.on("Grow Activity Log", {
	setup(frm) {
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
				is_active: 1,
			},
		}));
		frm.set_query("grow_batch", () => ({
			filters: {
				company: frm.doc.company,
				production_site: frm.doc.production_site || undefined,
				production_unit: frm.doc.production_unit || undefined,
			},
		}));
	},
});
