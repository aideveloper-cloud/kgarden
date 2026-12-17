"""/kgarden-open?app=CERP[&path=/projects/<id>]: open a K Garden app from inside ERPNext.

Without `path` the person lands on their to-do page in that app (desktop.WORK_PAGES, as after sign-in); with
`path` on that page of the app (the desk's "เปิดใน KGF-Construction" buttons). The app signs them in through
Keycloak without a second password. Someone who may not open the app gets the home page instead."""

import frappe

from kgarden.access.desktop import app_work_url, my_apps
from kgarden.access.home import sign_in_url

no_cache = 1


def get_context(context):
	code = (frappe.form_dict.get("app") or "").upper()
	path = frappe.form_dict.get("path") or ""
	if frappe.session.user == "Guest":
		here = f"/kgarden-open?app={code}" + (f"&path={frappe.utils.quote(path, safe='')}" if path else "")
		frappe.local.flags.redirect_location = sign_in_url(here)
		raise frappe.Redirect(302)
	target = app_work_url(code)
	if target and path:
		# only a path inside that app: no scheme, no host, no "//" (would leave for another site)
		if path.startswith("/") and not path.startswith("//") and "\\" not in path and "://" not in path:
			base = next(a["url"] for a in my_apps() if a["code"] == code).rstrip("/")
			target = base + path
	frappe.local.flags.redirect_location = target or "/kgarden-apps"
	raise frappe.Redirect(302)
