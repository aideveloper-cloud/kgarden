"""People for the Keycloak sync (kgarden-platform sync/access_sync.py).

ERPNext owns people; Keycloak owns sign-in and which apps a team may open. The sync reads this one
list instead of the User table: only what it needs (employee code, team, email, names, enabled, and
for each app of the team the person's role and scope from the User form's app access table), only
people with both an employee code and a team, and only for a KG Access Service account.
"""

import frappe

from kgarden.access.api import _require_service
from kgarden.access.user import app_access

# team -> KG App codes it may open. Same table as poc/keycloak/setup-teams.sh (confirmed 2026-11-27).
TEAM_APPS = {
	"ทีมบัญชี": ["ERPNEXT", "HR"],
	"ทีมก่อสร้าง": ["CERP", "HR"],
	"ทีมคลัง": ["OPENBOXES", "HR"],
	"ทีมผลิต": ["OPENMES", "MRP", "HR"],  # KGF-MRP (2026-12-19): production planning
	"ผู้ดูแลระบบ": ["ERPNEXT", "CERP", "OPENBOXES", "OPENMES", "CRM", "MRP", "HR"],
	"ทีมขาย": ["CRM", "HR"],  # KGF-CRM (2026-12-19); Keycloak also lets them into ERPNext for the home page
}
# KGF-HR (2026-12-19) is in every team: every employee may sign in to see their own leave / attendance.


@frappe.whitelist(methods=["GET"])
def people() -> list[dict]:
	_require_service()
	rows = frappe.get_all(
		"User",
		filters=[["kg_employee_code", "is", "set"], ["kg_team", "is", "set"], ["name", "not in", ["Administrator", "Guest"]]],
		fields=["name", "first_name", "last_name", "enabled", "kg_employee_code", "kg_team", "kg_superadmin"],
		order_by="kg_employee_code asc",
		ignore_permissions=True,
	)
	for r in rows:
		r["access"] = {}
		for app in TEAM_APPS.get(r.kg_team, []):
			a = app_access(r.name, app)
			# role None = may sign in (team) but has no role in the app yet: the app shows nothing
			r["access"][app] = {
				"role": a.get("role") if a.get("granted") else None,
				"scopes": a.get("scopes", []),
				"scope_doctype": a.get("scope_doctype", ""),
				"scope_refs": a.get("scope_refs", {}),
			}
	return rows
