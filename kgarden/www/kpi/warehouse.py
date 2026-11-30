"""/kpi/warehouse: the warehouse dashboard (data from kgarden.kpi.warehouse.get)."""

import frappe

from kgarden.kpi.warehouse import allowed_warehouses

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/kpi/warehouse"
		raise frappe.Redirect
	try:
		allowed_warehouses(frappe.session.user)
		context.denied = False
	except frappe.PermissionError:
		context.denied = True
	context.full_name = frappe.utils.get_fullname(frappe.session.user)
	context.first_name = frappe.db.get_value("User", frappe.session.user, "first_name") or context.full_name
	context.no_breadcrumbs = 1
	context.title = "Dashboard คลังสินค้า"
