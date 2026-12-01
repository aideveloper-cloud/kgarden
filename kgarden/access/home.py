"""The K Garden home page (/kgarden-apps) is the one place people sign in: through Keycloak, then the
apps their user may open. Signing out here also ends the Keycloak session, so the next person on the
same device must enter their own employee code and password."""

from urllib.parse import urlencode

import frappe


def keycloak_base() -> str | None:
	key = frappe.db.get_value("Social Login Key", "keycloak", ["enable_social_login", "base_url"], as_dict=True)
	return key.base_url.rstrip("/") if key and key.enable_social_login and key.base_url else None


def sign_in_url(redirect_to: str = "/kgarden-apps") -> str:
	"""Straight to the Keycloak sign-in form (no ERPNext password form in between)."""
	if not keycloak_base():
		return f"/login?redirect-to={redirect_to}"
	from frappe.utils.oauth import get_oauth2_authorize_url

	return get_oauth2_authorize_url("keycloak", redirect_to)


@frappe.whitelist(methods=["POST"])
def logout():
	"""Sign out of ERPNext and Keycloak, then back to the home page (= the Keycloak sign-in form)."""
	frappe.local.login_manager.logout()
	frappe.db.commit()
	base = keycloak_base()
	home = frappe.utils.get_url("/kgarden-apps")
	frappe.local.response["type"] = "redirect"
	if not base:
		frappe.local.response["location"] = "/login"
		return
	q = urlencode({"client_id": frappe.db.get_value("Social Login Key", "keycloak", "client_id") or "erpnext",
	               "post_logout_redirect_uri": home, "ui_locales": "th"})
	frappe.local.response["location"] = f"{base}/protocol/openid-connect/logout?{q}"
