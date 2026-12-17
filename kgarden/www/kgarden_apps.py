"""/kgarden-apps: the K Garden home page. Everyone signs in here (Keycloak) and lands here (user decision
2026-12-02, replacing "straight to the work page"): a sidebar with the department dashboards and the modules this
person may use - a module opens on their to-do page there (/kgarden-open) - and in the middle an overview card per
department dashboard they may see. Nobody sees another department's menu or figures."""

import frappe

from kgarden.access.desktop import nav_context
from kgarden.access.home import sign_in_url

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = sign_in_url("/kgarden-apps")
		raise frappe.Redirect(302)  # not 301: the URL carries a one-time sign-in state
	context.nav = nav_context("HOME")
	context.apps = context.nav["apps"]
	context.dashboards = context.nav["dashboards"]
	context.first_name = frappe.db.get_value("User", frappe.session.user, "first_name") or context.nav["full_name"]
	context.no_breadcrumbs = 1
	context.title = "K Garden"
