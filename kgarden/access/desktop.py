"""The K Garden apps on the ERPNext desk.

The desk's Apps screen gets one "K Garden" tile (hooks.add_to_apps_screen) leading to
/kgarden-apps, which lists `my_apps()`. For sites that use Frappe's Desktop Icon grid instead,
`sync_desktop_icons` keeps one icon per app as well.

One icon per app that has an address (KG App.base_url), opening it in a new tab. An icon is shown
only to people who may use the app (its access role, given from the User form) and to super
admins, so each person's desktop lists exactly the apps they can sign in to. Idempotent: runs after
migrate, when a KG App changes, and from deploy.provision.
"""

import frappe

from kgarden.k_garden.doctype.kg_app.kg_app import SUPER_ADMIN_ROLE

# app_code -> (desktop label, logo)
ICONS = {
	"OPENBOXES": ("KGF-Warehouse คลังสินค้า", "/assets/kgarden/images/apps/openboxes.svg?v=kgf1"),
	"OPENMES": ("KGF-Production การผลิต", "/assets/kgarden/images/apps/mes.svg?v=kgf1"),
	"CERP": ("KGF-Construction ก่อสร้าง", "/assets/kgarden/images/apps/cerp.svg?v=kgf1"),
	"WMS": ("WMS คลังวัตถุดิบ", "/assets/kgarden/images/apps/wms.svg?v=kgf1"),
	"PLANNER": ("KGF-Planner วางแผนโครงการ", "/assets/kgarden/images/apps/planner.svg?v=kgf1"),
	"CRM": ("KGF-CRM ลูกค้าสัมพันธ์", "/assets/kgarden/images/apps/crm.svg?v=kgf1"),
	"MRP": ("KGF-MRP วางแผนการผลิต", "/assets/kgarden/images/apps/mrp.svg?v=kgf1"),
	"HR": ("KGF-HR บุคคล", "/assets/kgarden/images/apps/hr.svg?v=kgf1"),
}
# apps every person with a team may open (decided 2026-12-19: KGF-HR is self-service for all employees;
# what each person sees inside is set in KGF-HR itself)
EVERYONE_APPS = {"HR"}
# Desktop Icon is named by its label: icons made under an earlier label are renamed, not duplicated
# (K Garden rebrand 2026-12-01).
OLD_LABELS = {
	"OPENBOXES": ("คลังสินค้า",),
	"OPENMES": ("ฝ่ายผลิต",),
	"CERP": ("ConstructionERP",),
}


def sync_desktop_icons() -> None:
	from frappe.desk.doctype.desktop_icon.desktop_icon import clear_every_users_desktop_icons

	changed = False
	for app in frappe.get_all("KG App", fields=["name", "enabled", "is_desk", "base_url", "access_role"]):
		if app.is_desk or app.name not in ICONS:
			continue
		label, logo = ICONS[app.name]
		for previous in OLD_LABELS.get(app.name, ()):
			if frappe.db.exists("Desktop Icon", previous) and not frappe.db.exists("Desktop Icon", label):
				frappe.rename_doc("Desktop Icon", previous, label, force=True)
				frappe.db.set_value("Desktop Icon", label, "label", label)
				changed = True
		want_hidden = 0 if (app.enabled and app.base_url) else 1
		# through /kgarden-open, so the icon lands on the person's to-do page in that app (signed in by Keycloak)
		changed |= _upsert_icon(label, open_path(app.name), logo, want_hidden, {app.access_role, SUPER_ADMIN_ROLE})
	# the department dashboards (www/kpi), for the people each one allows
	for d in DASHBOARDS:
		role = frappe.db.get_value("KG App", d["app"], "access_role")
		changed |= _upsert_icon(d["label"], d["url"], d["logo"], 0, {role, SUPER_ADMIN_ROLE, "System Manager"})
	if changed:
		clear_every_users_desktop_icons()


def _upsert_icon(label: str, link: str, logo: str, hidden: int, roles: set) -> bool:
	"""One desk icon opening `link`, shown to `roles`. True when it was made or changed."""
	roles = sorted(roles - {None})
	if frappe.db.exists("Desktop Icon", label):
		icon = frappe.get_doc("Desktop Icon", label)
	else:
		icon = frappe.new_doc("Desktop Icon")
		icon.label = label
	before = (icon.link, icon.hidden, icon.logo_url, sorted(r.role for r in icon.roles))
	icon.update({
		"icon_type": "App", "link_type": "External", "app": "kgarden", "standard": 1,
		"link": link, "logo_url": logo, "hidden": hidden, "restrict_removal": 1,
	})
	icon.set("roles", [{"role": r} for r in roles])
	if icon.is_new() or before != (icon.link, icon.hidden, icon.logo_url, roles):
		icon.save(ignore_permissions=True)
		return True
	return False


# Department dashboards in ERPNext (www/kpi): label, address, icon, the app whose access lets people see it, and
# the function that decides (raises frappe.PermissionError when the person may not).
DASHBOARDS = [
	{"code": "KPI_WAREHOUSE", "label": "Dashboard คลังสินค้า", "department": "คลังสินค้า", "url": "/kpi/warehouse",
	 "logo": "/assets/kgarden/images/apps/kpi.svg?v=kgf1", "app": "OPENBOXES", "hint": "ตัวชี้วัดคลัง รายสัปดาห์",
	 "icon": "M21 8l-9-5-9 5v11a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1zM3 8h18M8 20v-7h8v7",
	 "check": "kgarden.kpi.warehouse.allowed_warehouses",
	 # the home page's overview card for this department: GET /api/method/<summary>
	 "summary": "kgarden.kpi.warehouse.summary"},
	{"code": "KPI_CONSTRUCTION", "label": "Dashboard ก่อสร้าง", "department": "ก่อสร้าง", "url": "/kpi/construction",
	 "logo": "/assets/kgarden/images/apps/kpi.svg?v=kgf1", "app": "CERP", "hint": "จัดซื้อโครงการ รายโครงการ",
	 "icon": "M2 20h20M4 20V10l8-6 8 6v10M9 20v-6h6v6",
	 "check": "kgarden.kpi.construction.allowed_projects", "summary": "kgarden.kpi.construction.summary"},
	{"code": "KPI_PRODUCTION", "label": "Dashboard การผลิต", "department": "การผลิต", "url": "/kpi/production",
	 "logo": "/assets/kgarden/images/apps/kpi.svg?v=kgf1", "app": "OPENMES", "hint": "ใบสั่งผลิต รายสายการผลิต",
	 "icon": "M2 20h20V9l-6 4V9l-6 4V4H2zM6 16h2M11 16h2M16 16h2",
	 "check": "kgarden.kpi.production.allowed", "summary": "kgarden.kpi.production.summary"},
	{"code": "KPI_PRODUCTION_SHEET", "label": "สถานะการสั่งผลิต", "department": "การผลิต", "url": "/kpi/production-sheet",
	 "logo": "/assets/kgarden/images/apps/kpi.svg?v=kgf1", "app": "OPENMES", "hint": "จาก Google Sheet ทุก 5 นาที",
	 "icon": "M4 3h16v18H4zM4 9h16M4 15h16M10 3v18",
	 "check": "kgarden.production_sheet.allowed", "summary": "kgarden.production_sheet.summary"},
]


def my_dashboards(user: str | None = None) -> list[dict]:
	"""The department dashboards this person may see (the same rule as the dashboard page itself)."""
	user = user or frappe.session.user
	if user == "Guest":
		return []
	out = []
	for d in DASHBOARDS:
		messages = list(getattr(frappe.local, "message_log", None) or [])
		try:
			frappe.get_attr(d["check"])(user)
		except frappe.PermissionError:
			frappe.local.message_log = messages   # the check's refusal is not news for whoever views this page
			continue
		out.append({k: d[k] for k in ("code", "label", "department", "logo", "url", "hint", "icon", "summary")} | {"new_tab": False})
	return out


def nav_context(current: str, user: str | None = None) -> dict:
	"""What the shared sidebar (templates/includes/kg_sidebar.html) shows this person: the department dashboards
	they may see and the modules they may open - nothing else, so nobody sees another department's menu.
	A module opens on the person's to-do page there (/kgarden-open); ERPNext opens the desk."""
	user = user or frappe.session.user
	apps = [dict(a, open=a["url"] if a["code"] == "ERPNEXT" else open_path(a["code"])) for a in my_apps(user)]
	return {"current": current, "apps": apps, "dashboards": my_dashboards(user),
	        "full_name": frappe.utils.get_fullname(user)}


def my_apps(user: str | None = None) -> list[dict]:
	"""The K Garden apps this person may open: enabled, with an address, and either their access
	role or KG Super Admin. Ordered as on the desktop."""
	from kgarden.access.user import is_super_admin

	user = user or frappe.session.user
	if user == "Guest":
		return []
	roles = set(frappe.get_roles(user))
	admin = is_super_admin(user)
	has_team = bool(frappe.db.get_value("User", user, "kg_team"))
	out = []
	desk = frappe.db.get_value("KG App", "ERPNEXT", ["enabled", "access_role"], as_dict=True)
	if desk and desk.enabled and (admin or desk.access_role in roles):
		out.append({"code": "ERPNEXT", "label": "ERPNext บัญชี / จัดซื้อ", "logo": "/assets/kgarden/images/apps/erpnext.svg?v=kgf1",
		            "url": "/desk", "new_tab": False})
	for code, (label, logo) in ICONS.items():
		app = frappe.db.get_value("KG App", code, ["enabled", "base_url", "access_role"], as_dict=True)
		if not app or not app.enabled or not app.base_url:
			continue
		if admin or app.access_role in roles or (code in EVERYONE_APPS and has_team):
			base = app.base_url.rstrip("/")
			out.append({"code": code, "label": label, "logo": logo, "url": base, "new_tab": True})
	return out


def has_any_app() -> bool:
	return bool(my_apps() or my_dashboards())


# Where each app's work starts ("หน้างานที่ต้องทำ"), per role code from the User form; "" = the app's own start.
WORK_PAGES = {
	"CERP": {"purchaser": "/procurement", "accountant": "/finance", "viewer": "/dashboard", "*": "/approvals"},
	"OPENBOXES": {"*": "/stockMovement/list?direction=INBOUND"},  # what is waiting to be received
	"OPENMES": {"supervisor": "/supervisor/work-orders", "admin": "/admin/work-orders", "*": ""},  # operator: line queue
	"ERPNEXT": {"*": ""},  # its address is already /desk
	"WMS": {"*": ""},
	"PLANNER": {"*": ""},
	"CRM": {"*": "/crm/opportunities/opportunities-view/"},  # the deal pipeline
	"MRP": {"*": ""},  # frePPLe's own start page (plan overview)
	"HR": {"*": ""},  # KGF-HR's own home page (the person's own leave / attendance)
}


def work_url(user: str | None = None) -> str | None:
	"""The to-do page this person lands on after signing in, or None for the app list.

	Their landing app from the User form (หน้าแรกหลังเข้าระบบ) when they may open it; else their only app.
	People with several apps and no landing app get the app list (/kgarden-apps)."""
	user = user or frappe.session.user
	apps = my_apps(user)
	if not apps:
		return None
	landing = frappe.db.get_value("User", user, "kg_landing_app")
	app = next((a for a in apps if a["code"] == landing), None) or (apps[0] if len(apps) == 1 else None)
	return _work_page(app, user) if app else None


def app_work_url(code: str, user: str | None = None) -> str | None:
	"""The to-do page of one app (e.g. CERP) for this person, or None when they may not open it."""
	user = user or frappe.session.user
	app = next((a for a in my_apps(user) if a["code"] == code), None)
	return _work_page(app, user) if app else None


def open_path(code: str) -> str:
	"""ERPNext's own address that opens an app on the person's to-do page (www/kgarden-open)."""
	return f"/kgarden-open?app={code}"


def boot_session(bootinfo) -> None:
	"""frappe.boot.kg_apps = {code: address} of the apps this person may open: the desk's
	"เปิดใน KGF-Construction" buttons (public/js/kg_open_in_app.js) appear only for these."""
	try:
		bootinfo.kg_apps = {a["code"]: a["url"] for a in my_apps() if a.get("new_tab")}
	except Exception:   # never break the desk over a button
		frappe.log_error("K Garden: kg_apps boot")
		bootinfo.kg_apps = {}


def _work_page(app: dict, user: str) -> str:
	role = frappe.db.get_value("KG User App Access", {"parent": user, "parenttype": "User", "app": app["code"]}, "app_role")
	pages = WORK_PAGES.get(app["code"], {})
	path = pages.get(role or "", pages.get("*", ""))
	return app["url"].rstrip("/") + path if path else app["url"]
