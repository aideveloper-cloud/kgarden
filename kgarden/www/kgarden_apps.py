"""/kgarden-apps: the K Garden home page. Everyone signs in here (Keycloak) and sees the apps their user may
open (KG App access from the User form); each app then signs them in without a second password."""

import frappe

from kgarden.access.desktop import my_apps, work_url
from kgarden.access.home import sign_in_url

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = sign_in_url("/kgarden-apps?all=1" if frappe.form_dict.get("all") else "/kgarden-apps")
		raise frappe.Redirect(302)  # not 301: the URL carries a one-time sign-in state
	# straight to the person's work, not this list (?all=1 shows the list, e.g. to switch app)
	if not frappe.form_dict.get("all"):
		target = work_url()
		if target:
			frappe.local.flags.redirect_location = target
			raise frappe.Redirect(302)
	context.apps = my_apps()
	context.desk_user = frappe.session.data.user_type == "System User"
	context.full_name = frappe.utils.get_fullname(frappe.session.user)
	context.no_breadcrumbs = 1
	context.title = "K Garden"
