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
}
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
		roles = sorted({app.access_role, SUPER_ADMIN_ROLE} - {None})
		if frappe.db.exists("Desktop Icon", label):
			icon = frappe.get_doc("Desktop Icon", label)
		else:
			icon = frappe.new_doc("Desktop Icon")
			icon.label = label
		before = (icon.link, icon.hidden, icon.logo_url, sorted(r.role for r in icon.roles))
		icon.update({
			"icon_type": "App", "link_type": "External", "app": "kgarden", "standard": 1,
			"link": (app.base_url or "").rstrip("/"), "logo_url": logo, "hidden": want_hidden,
			"restrict_removal": 1,
		})
		icon.set("roles", [{"role": r} for r in roles])
		if icon.is_new() or before != (icon.link, icon.hidden, icon.logo_url, roles):
			icon.save(ignore_permissions=True)
			changed = True
	if changed:
		clear_every_users_desktop_icons()


def my_apps(user: str | None = None) -> list[dict]:
	"""The K Garden apps this person may open: enabled, with an address, and either their access
	role or KG Super Admin. Ordered as on the desktop."""
	from kgarden.access.user import is_super_admin

	user = user or frappe.session.user
	if user == "Guest":
		return []
	roles = set(frappe.get_roles(user))
	admin = is_super_admin(user)
	out = []
	desk = frappe.db.get_value("KG App", "ERPNEXT", ["enabled", "access_role"], as_dict=True)
	if desk and desk.enabled and (admin or desk.access_role in roles):
		out.append({"code": "ERPNEXT", "label": "ERPNext บัญชี / จัดซื้อ", "logo": "/assets/kgarden/images/apps/erpnext.svg?v=kgf1",
		            "url": "/desk", "new_tab": False})
	for code, (label, logo) in ICONS.items():
		app = frappe.db.get_value("KG App", code, ["enabled", "base_url", "access_role"], as_dict=True)
		if not app or not app.enabled or not app.base_url:
			continue
		if admin or app.access_role in roles:
			base = app.base_url.rstrip("/")
			out.append({"code": code, "label": label, "logo": logo, "url": base, "new_tab": True})
	return out


def has_any_app() -> bool:
	return bool(my_apps())


# Where each app's work starts ("หน้างานที่ต้องทำ"), per role code from the User form; "" = the app's own start.
WORK_PAGES = {
	"CERP": {"purchaser": "/procurement", "accountant": "/finance", "viewer": "/dashboard", "*": "/approvals"},
	"OPENBOXES": {"*": "/stockMovement/list?direction=INBOUND"},  # what is waiting to be received
	"OPENMES": {"supervisor": "/supervisor/work-orders", "admin": "/admin/work-orders", "*": ""},  # operator: line queue
	"ERPNEXT": {"*": ""},  # its address is already /desk
	"WMS": {"*": ""},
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
	if not app:
		return None
	role = frappe.db.get_value("KG User App Access", {"parent": user, "parenttype": "User", "app": app["code"]}, "app_role")
	pages = WORK_PAGES.get(app["code"], {})
	path = pages.get(role or "", pages.get("*", ""))
	return app["url"].rstrip("/") + path if path else app["url"]
