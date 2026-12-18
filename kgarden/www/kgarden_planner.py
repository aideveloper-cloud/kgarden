"""/kgarden-planner: KGF-Planner (Open Planner Studio) inside ERPNext.

The planner is a static platform build (open-planner-studio `npm run build:platform -- --base /assets/kgarden-planner/`)
served by ERPNext's own nginx, so it shares ERPNext's origin and sign-in: a guest goes to Keycloak, and only people with
KG App access to PLANNER (or KG Super Admin) get the page. The bundle itself holds no data; schedules will come from
ERPNext through the planner's site host (window.openaecHost) in phase 4."""

import frappe

from kgarden.access.desktop import my_apps
from kgarden.access.home import sign_in_url

no_cache = 1

BUNDLE = "/assets/kgarden-planner/index.html"


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = sign_in_url("/kgarden-planner")
		raise frappe.Redirect(302)
	if not any(a["code"] == "PLANNER" for a in my_apps()):
		frappe.local.flags.redirect_location = "/kgarden-apps"
		raise frappe.Redirect(302)
	context.bundle = BUNDLE
	from kgarden.production_sheet import allowed

	try:
		allowed(frappe.session.user)
		context.sheet_allowed = True
	except frappe.PermissionError:
		frappe.local.message_log = []
		context.sheet_allowed = False
	context.language = "th" if (frappe.db.get_value("User", frappe.session.user, "language") or "th").startswith("th") else "en"
	context.no_breadcrumbs = 1
	context.title = "KGF-Planner"
