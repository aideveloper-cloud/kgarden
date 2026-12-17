"""Shared pieces of the department dashboards that use the generic page (templates/includes/kg_kpi_dept.html):
construction (kpi/construction.py) and production (kpi/production.py).

A department's get() returns:
  generated_at, title, facts [str], group_label,
  kpis   [{key, label, period, icon, value, unit, status, sub, formula}]   status: good | watch | bad | none
  groups [{name, cells: {kpi key: {value, unit, status}}}]                 e.g. per project / per production line
  tables [{title, head: [[label, "num"|""]], rows: [[cell text]], empty}]
  todo   [{status, title, where, text, href}]                              most urgent first
  errors [str]
"""

import frappe
from frappe.utils import now_datetime

CACHE_SECONDS = 300
ORDER = {"bad": 0, "watch": 1, "good": 2, "none": 3}


def level(value, good, watch, higher_is_better=True) -> str:
	if value is None:
		return "none"
	if higher_is_better:
		return "good" if value >= good else "watch" if value >= watch else "bad"
	return "good" if value <= good else "watch" if value <= watch else "bad"


def cached(key: str, refresh, compute) -> dict:
	if not int(refresh or 0):
		hit = frappe.cache().get_value(key)
		if hit:
			return hit
	data = compute()
	data.setdefault("generated_at", str(now_datetime())[:19])
	data["todo"].sort(key=lambda t: ORDER.get(t["status"], 9))
	frappe.cache().set_value(key, data, expires_in_sec=30 if data.get("errors") else CACHE_SECONDS)
	return data


def summary_of(d: dict) -> dict:
	"""The home page's department card: health over every group x KPI (or the KPIs when there are no groups)."""
	statuses = [c["status"] for g in d["groups"] for c in g["cells"].values()] or [k["status"] for k in d["kpis"]]
	n = {s: statuses.count(s) for s in ("good", "watch", "bad", "none")}
	return {
		"generated_at": d["generated_at"],
		"good": n["good"], "watch": n["watch"], "bad": n["bad"], "none": n["none"],
		"measured": n["good"] + n["watch"] + n["bad"],
		"facts": d["facts"],
		"todo": [{k: t.get(k) or "" for k in ("status", "title", "where", "text")} for t in d["todo"][:3]],
		"errors": d["errors"],
	}


def is_admin(user: str) -> bool:
	from kgarden.access.user import is_super_admin

	return user == "Administrator" or "System Manager" in frappe.get_roles(user) or is_super_admin(user)


def page_context(context, code: str, path: str, check, api: str, title: str, denied_text: str) -> None:
	"""get_context of a department dashboard page on the generic layout (www/kpi/<department>.py)."""
	from kgarden.access.desktop import nav_context
	from kgarden.access.home import sign_in_url

	user = frappe.session.user
	if user == "Guest":
		frappe.local.flags.redirect_location = sign_in_url(path)
		raise frappe.Redirect(302)
	messages = list(getattr(frappe.local, "message_log", None) or [])
	try:
		check(user)
		context.denied = False
	except frappe.PermissionError:
		frappe.local.message_log = messages
		context.denied = True
	context.update({"api": api, "dash_title": title, "denied_text": denied_text, "title": title, "no_breadcrumbs": 1,
	                "nav": nav_context(code),
	                "first_name": frappe.db.get_value("User", user, "first_name") or frappe.utils.get_fullname(user)})
