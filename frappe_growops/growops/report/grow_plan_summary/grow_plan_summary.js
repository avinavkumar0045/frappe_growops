frappe.query_reports["Grow Plan Summary"] = {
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
			fieldname: "status",
			label: __("Plan State"),
			fieldtype: "Select",
			options: "\nPlanning\nReady for Release\nReleased\nIn Progress\nPartially Ready\nCompleted\nClosed\nOn Hold\nCancelled",
		},
		{
			fieldname: "from_date",
			label: __("From Planned Start"),
			fieldtype: "Date",
		},
		{
			fieldname: "to_date",
			label: __("To Planned Start"),
			fieldtype: "Date",
		},
	],
};
