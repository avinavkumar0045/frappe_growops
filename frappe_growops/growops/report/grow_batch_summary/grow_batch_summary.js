frappe.query_reports["Grow Batch Summary"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "vertical",
			label: __("Vertical"),
			fieldtype: "Select",
			options: "\nNursery\nTissue Culture\nProtected Cultivation\nSoilless Cultivation\nAquaculture\nSericulture\nOther",
		},
		{
			fieldname: "production_site",
			label: __("Production Site"),
			fieldtype: "Link",
			options: "Production Site",
		},
		{
			fieldname: "production_unit",
			label: __("Production Unit"),
			fieldtype: "Link",
			options: "Production Unit",
		},
		{
			fieldname: "status",
			label: __("Batch State"),
			fieldtype: "Select",
			options: "\nPlanned\nActive\nReady for Receipt\nStocked\nClosed\nCancelled",
		},
	],
};
