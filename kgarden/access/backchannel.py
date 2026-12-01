"""One sign-out for all of K Garden: Keycloak back-channel logout for ERPNext.

When a K Garden (Keycloak) session ends anywhere - the home page's sign-out, another app's sign-out, an admin
ending it - Keycloak POSTs a signed `logout_token` (OpenID Connect Back-Channel Logout 1.0) to every app the
person signed in to. Here: the ERPNext sessions opened from that Keycloak session (its `sid`, which Keycloak
also hands to the sign-in callback as `session_state`) are deleted, so a shared device is not left signed in
as the previous person.
"""

import frappe

EVENT = "http://schemas.openid.net/event/backchannel-logout"
KEY = "kg_keycloak_sid:{}"
KEEP_SECONDS = 2 * 24 * 3600


def remember_keycloak_session(login_manager=None):
	"""on_session_creation: note which Keycloak session this ERPNext session came from."""
	sid = frappe.form_dict.get("session_state")
	if not sid or not getattr(frappe.session, "sid", None) or frappe.session.sid == "Guest":
		return
	key = KEY.format(sid)
	frappe.cache.sadd(key, frappe.session.sid)
	frappe.cache.expire(frappe.cache.make_key(key), KEEP_SECONDS)


def _verified(raw: str) -> dict:
	import jwt

	key = frappe.db.get_value("Social Login Key", "keycloak", ["base_url", "client_id"], as_dict=True)
	if not key or not key.base_url:
		raise ValueError("Keycloak is not set up")
	issuer = key.base_url.rstrip("/")
	signing = jwt.PyJWKClient(f"{issuer}/protocol/openid-connect/certs", cache_keys=True).get_signing_key_from_jwt(raw)
	claims = jwt.decode(raw, signing.key, algorithms=["RS256", "ES256", "PS256"], audience=key.client_id, issuer=issuer,
	                    options={"require": ["iat", "iss", "aud"]})
	if EVENT not in (claims.get("events") or {}) or "nonce" in claims or not claims.get("sid"):
		raise ValueError("not a back-channel logout token")
	return claims


@frappe.whitelist(allow_guest=True, methods=["POST"])
def logout(logout_token: str | None = None):
	"""Keycloak's back-channel logout URL for the ERPNext client."""
	frappe.local.response["http_status_code"] = 200
	try:
		claims = _verified(logout_token or "")
	except Exception as e:
		frappe.logger("kgarden").info(f"K Garden back-channel logout refused: {type(e).__name__}")
		frappe.local.response["http_status_code"] = 400
		return {"error": "invalid_request"}
	key = KEY.format(claims["sid"])
	ended = 0
	for raw in frappe.cache.smembers(key) or []:
		sid = raw.decode() if isinstance(raw, bytes) else raw
		frappe.sessions.delete_session(sid, reason="K Garden sign-out (Keycloak)")
		ended += 1
	frappe.cache.delete_value(key)
	frappe.db.commit()
	frappe.logger("kgarden").info(f"K Garden back-channel logout: {ended} ERPNext session(s) ended")
	return {"ended": ended}
