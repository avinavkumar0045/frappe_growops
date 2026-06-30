from __future__ import annotations

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute() -> None:
	custom_fields = {
		"Item": [
			{
				"fieldname": "nursery_tray_section",
				"fieldtype": "Section Break",
				"label": "Nursery Tray",
				"insert_after": "customer_items",
			},
			{
				"fieldname": "is_nursery_tray",
				"fieldtype": "Check",
				"label": "Is Nursery Tray",
				"insert_after": "nursery_tray_section",
				"default": "0",
			},
			{
				"fieldname": "tray_cell_count",
				"fieldtype": "Int",
				"label": "Tray Cell Count",
				"insert_after": "is_nursery_tray",
				"depends_on": "eval:doc.is_nursery_tray==1",
			},
		]
	}
	create_custom_fields(custom_fields, update=True)
