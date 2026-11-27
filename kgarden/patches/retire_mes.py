"""Retire the MES floor app (2026-11-27): the shop floor moved into production-pos and later Carbon.

Removes the KG App MES_FLOOR with its OAuth client, access role and desktop icon, and disables the
service account the MES called ERPNext with. Safe to run again.
"""

import frappe

APP = "MES_FLOOR"
ICON = "แท็บเล็ตหน้างานผลิต (MES)"
SERVICE_USER = "mes.access@example.com"


def execute():
	client = role = None
	if frappe.db.exists("KG App", APP):
		client, role = frappe.db.get_value("KG App", APP, ["oauth_client", "access_role"])
		frappe.delete_doc("KG App", APP, ignore_permissions=True, force=True)

	if client and frappe.db.exists("OAuth Client", client):
		for doctype in ("OAuth Bearer Token", "OAuth Authorization Code"):
			frappe.db.delete(doctype, {"client": client})
		frappe.delete_doc("OAuth Client", client, ignore_permissions=True, force=True)

	role = role or f"KG App: {APP}"
	if frappe.db.exists("Role", role):
		frappe.db.delete("Has Role", {"role": role})
		frappe.delete_doc("Role", role, ignore_permissions=True, force=True)

	if frappe.db.exists("Desktop Icon", ICON):
		frappe.delete_doc("Desktop Icon", ICON, ignore_permissions=True, force=True)

	if frappe.db.exists("User", SERVICE_USER):
		frappe.db.set_value("User", SERVICE_USER, {"enabled": 0, "api_key": None})

	from frappe.desk.doctype.desktop_icon.desktop_icon import clear_every_users_desktop_icons

	clear_every_users_desktop_icons()
	frappe.clear_cache()
