"""Production moved from Carbon to OpenMES (2026-11-30): the KG App CARBON becomes OPENMES.

Every person's CARBON row on the User form becomes an OPENMES row with the same role (and scope), then the
CARBON app, its access role and its desktop icon are removed. Idempotent.
"""

import frappe


def execute():
	from kgarden.access.setup import ensure

	ensure()  # creates KG App OPENMES (and its access role) if missing
	if frappe.db.exists("KG App", "CARBON"):
		users = frappe.get_all("KG User App Access", filters={"app": "CARBON", "parenttype": "User"}, pluck="parent")
		for name in sorted(set(users)):
			user = frappe.get_doc("User", name)
			for row in user.get("kg_app_access"):
				if row.app == "CARBON":
					row.app = "OPENMES"
			user.save(ignore_permissions=True)  # the User form's hooks give / take the access roles
		frappe.delete_doc("KG App", "CARBON", force=True, ignore_permissions=True)
	for role in ("KG App: CARBON",):
		if frappe.db.exists("Role", role):
			frappe.delete_doc("Role", role, force=True, ignore_permissions=True)
	frappe.db.commit()
