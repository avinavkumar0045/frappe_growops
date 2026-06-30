app_name = "frappe_growops"
app_title = "GrowOps"
app_publisher = "GrowOps Contributors"
app_description = "Modular biological operations platform built on Frappe."
app_email = "vs.charan@agrevolution.in"
app_license = "mit"

required_apps = ["erpnext"]

fixtures = [
	{
		"dt": "Role",
		"filters": [["name", "in", ["GrowOps Manager", "GrowOps Operator", "GrowOps Viewer"]]],
	},
	{
		"dt": "Custom DocPerm",
		"filters": [
			[
				"name",
				"in",
				[
					"growops_commodity_manager",
					"growops_commodity_operator",
					"growops_commodity_viewer",
					"growops_variant_manager",
					"growops_variant_operator",
					"growops_variant_viewer",
					"growops_cycle_template_manager",
					"growops_cycle_template_operator",
					"growops_cycle_template_viewer",
					"growops_production_site_manager",
					"growops_production_site_operator",
					"growops_production_site_viewer",
					"growops_production_unit_manager",
					"growops_production_unit_operator",
					"growops_production_unit_viewer",
					"growops_settings_manager",
					"growops_settings_operator",
					"growops_settings_viewer",
					"growops_plan_manager",
					"growops_plan_operator",
					"growops_plan_viewer",
					"growops_batch_manager",
					"growops_batch_operator",
					"growops_batch_viewer",
					"growops_activity_manager",
					"growops_activity_operator",
					"growops_activity_viewer",
				],
			]
		],
	},
]

doc_events = {
	"Stock Entry": {
		"on_submit": "frappe_growops.growops.doctype.grow_batch.grow_batch.sync_batches_for_stock_entry",
		"on_cancel": "frappe_growops.growops.doctype.grow_batch.grow_batch.sync_batches_for_stock_entry",
	}
}
