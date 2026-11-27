"""People for the Keycloak sync (kgarden-platform sync/access_sync.py).

ERPNext owns people; Keycloak owns sign-in and which apps a team may open. The sync reads this one
list instead of the User table: only what it needs (employee code, team, email, names, enabled),
only people with both an employee code and a team, and only for a KG Access Service account.
"""

import frappe

from kgarden.access.api import _require_service


@frappe.whitelist(methods=["GET"])
def people() -> list[dict]:
	_require_service()
	return frappe.get_all(
		"User",
		filters=[["kg_employee_code", "is", "set"], ["kg_team", "is", "set"], ["name", "not in", ["Administrator", "Guest"]]],
		fields=["name", "first_name", "last_name", "enabled", "kg_employee_code", "kg_team"],
		order_by="kg_employee_code asc",
		ignore_permissions=True,
	)
