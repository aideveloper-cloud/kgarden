"""The home page's combined overview (/kgarden-apps, "ภาพรวมทั้งหมด"): one summary of every module this person may
open, and one "do first" list across them (user decision 2026-12-02: "รวมจากทุกโมดูลที่ใช้ได้").

Each module is summed only over what its person may see there:

| Module           | Source                                   | Limited to |
|------------------|------------------------------------------|------------|
| ERPNext          | ERPNext, the person's own list rights    | ERPNext permissions (a list they cannot read is left out) |
| KGF-Construction | its purchasing booked in ERPNext by services/cerp-bridge (kg_cerp_po_number / kg_cerp_invoice_number) | the projects of their CERP access (KG User App Access scope) |
| KGF-Warehouse    | OpenBoxes shipments + the warehouse dashboard (kpi/warehouse) | the depots of their OpenBoxes access |
| KGF-Production   | ERPNext Work Orders (sent to OpenMES by services/openmes-bridge) | everyone with OpenMES access |

A module that fails (e.g. OpenBoxes down) shows its error and never holds up the others. Cached per person for a minute.
"""

import frappe
from frappe.utils import flt, getdate, now_datetime, nowdate

from kgarden.access.desktop import my_apps, open_path
from kgarden.access.user import app_access

CACHE_SECONDS = 60
ORDER = {"bad": 0, "watch": 1, "good": 2, "none": 3}


def _stat(label: str, value, status: str, href: str, unit: str = "") -> dict:
	return {"label": label, "value": value, "status": status, "href": href, "unit": unit}


def _todo(status: str, title: str, text: str, href: str) -> dict:
	return {"status": status, "title": title, "text": text, "href": href}


def _baht(v: float) -> str:
	return f"฿{flt(v):,.0f}"


def _desk(doctype: str) -> str:
	return "/desk/" + doctype.lower().replace(" ", "-")


# ------------------------------------------------------------------------------------------------ ERPNext

def _erpnext(user: str) -> dict:
	from kgarden.kpi.common import is_admin

	today = getdate(nowdate())
	stats, todo = [], []
	admin = is_admin(user)   # a super admin sees every list, whatever ERPNext roles the account holds

	def can(doctype):
		return admin or frappe.has_permission(doctype, "read", user=user)

	def rows(doctype, **kw):
		return frappe.get_all(doctype, **kw) if admin else frappe.get_list(doctype, user=user, **kw)

	if can("Purchase Order"):
		pos = rows("Purchase Order", filters={"docstatus": 1, "status": ["in", ["To Receive and Bill", "To Receive"]]},
		                      fields=["name", "schedule_date"], limit_page_length=0)
		late = [p for p in pos if p.schedule_date and getdate(p.schedule_date) < today]
		href = _desk("Purchase Order") + "?status=To%20Receive%20and%20Bill"
		stats.append(_stat("PO รอรับของ", len(pos), "bad" if late else "watch" if pos else "good", href))
		if late:
			todo.append(_todo("bad", "PO เลยกำหนดรับของ", f"{len(late)} ใบเลยวันที่ต้องได้รับของ", href))

	if can("Purchase Invoice"):
		pis = rows("Purchase Invoice", filters={"docstatus": 1, "outstanding_amount": [">", 0]},
		                      fields=["outstanding_amount", "due_date"], limit_page_length=0)
		late = [p for p in pis if p.due_date and getdate(p.due_date) < today]
		href = _desk("Purchase Invoice") + "?status=Unpaid"
		stats.append(_stat("เจ้าหนี้ค้างจ่าย", _baht(sum(flt(p.outstanding_amount) for p in pis)),
		                    "bad" if late else "watch" if pis else "good", href, f"{len(pis)} ใบ"))
		if late:
			todo.append(_todo("bad", "เจ้าหนี้เกินกำหนดชำระ",
			                  f"{len(late)} ใบ รวม {_baht(sum(flt(p.outstanding_amount) for p in late))}", href))

	if can("Sales Invoice"):
		sis = rows("Sales Invoice", filters={"docstatus": 1, "outstanding_amount": [">", 0]},
		                      fields=["outstanding_amount", "due_date"], limit_page_length=0)
		late = [s for s in sis if s.due_date and getdate(s.due_date) < today]
		href = _desk("Sales Invoice") + "?status=Unpaid"
		stats.append(_stat("ลูกหนี้ค้างรับ", _baht(sum(flt(s.outstanding_amount) for s in sis)),
		                    "bad" if late else "watch" if sis else "good", href, f"{len(sis)} ใบ"))
		if late:
			todo.append(_todo("bad", "ลูกหนี้เกินกำหนดชำระ",
			                  f"{len(late)} ใบ รวม {_baht(sum(flt(s.outstanding_amount) for s in late))}", href))
	return {"stats": stats, "todo": todo}


# --------------------------------------------------------------------------------------- KGF-Construction

def _cerp(user: str) -> dict:
	"""CERP purchasing as booked in ERPNext, only for the projects of the person's CERP access."""
	today = getdate(nowdate())
	scopes = app_access(user, "CERP").get("scopes") or []
	where = {"docstatus": 1}
	if scopes:
		where["project"] = ["in", scopes]

	pos = frappe.get_all("Purchase Order", filters=where | {"kg_cerp_po_number": ["is", "set"],
	                                                         "status": ["in", ["To Receive and Bill", "To Receive"]]},
	                     fields=["name", "schedule_date", "grand_total"], limit_page_length=0)
	late = [p for p in pos if p.schedule_date and getdate(p.schedule_date) < today]
	po_href = open_path("CERP") + "&path=/procurement"
	pis = frappe.get_all("Purchase Invoice", filters=where | {"kg_cerp_invoice_number": ["is", "set"], "outstanding_amount": [">", 0]},
	                     fields=["outstanding_amount", "due_date"], limit_page_length=0)
	late_pi = [p for p in pis if p.due_date and getdate(p.due_date) < today]
	pi_href = open_path("CERP") + "&path=" + frappe.utils.quote("/finance?tab=invoices", safe="")

	stats = [
		_stat("PO รอรับของ", len(pos), "bad" if late else "watch" if pos else "good", po_href, _baht(sum(flt(p.grand_total) for p in pos))),
		_stat("ใบแจ้งหนี้ค้างจ่าย", _baht(sum(flt(p.outstanding_amount) for p in pis)),
		      "bad" if late_pi else "watch" if pis else "good", pi_href, f"{len(pis)} ใบ"),
	]
	todo = []
	if late:
		todo.append(_todo("bad", "PO โครงการเลยกำหนดรับของ", f"{len(late)} ใบ ตามผู้ขายหรือรับของเข้าระบบ", po_href))
	if late_pi:
		todo.append(_todo("bad", "ใบแจ้งหนี้โครงการเกินกำหนดชำระ",
		                  f"{len(late_pi)} ใบ รวม {_baht(sum(flt(p.outstanding_amount) for p in late_pi))}", pi_href))
	if scopes:
		stats.append(_stat("โครงการที่ดูได้", len(scopes), "good", open_path("CERP")))
	return {"stats": stats, "todo": todo}


# ------------------------------------------------------------------------------------------ KGF-Warehouse

def _openboxes(user: str) -> dict:
	from kgarden.kpi import warehouse

	allowed = warehouse.allowed_warehouses(user)   # None = every depot
	abbr = frappe.db.get_value("Company", frappe.defaults.get_global_default("company") or "K Garden", "abbr") or "KG"
	depots = None if allowed is None else {w.rsplit(f" - {abbr}", 1)[0] for w in allowed}
	stats, todo, errors = [], [], []

	try:
		ships = [s for s in warehouse.OpenBoxes().all("shipment")
		         if str(s.get("status") or "").upper() == "SHIPPED"
		         and (depots is None or ((s.get("destination") or {}).get("name") in depots))]
		now = now_datetime().strftime("%Y-%m-%dT%H:%M:%S")
		late = [s for s in ships if (s.get("expectedDeliveryDate") or "9") < now]
		href = open_path("OPENBOXES")
		stats.append(_stat("รอรับเข้าคลัง", len(ships), "bad" if late else "watch" if ships else "good", href, "ชิปเมนต์"))
		if late:
			todo.append(_todo("bad", "ของเลยกำหนดถึงคลัง", f"{len(late)} ชิปเมนต์ยังไม่ได้รับเข้า", href))
	except Exception as e:
		errors.append(f"OpenBoxes: {e}")

	d = warehouse.get()   # cached; the same figures as the warehouse dashboard
	short = d["kpis"]["shortage"]
	stats.append(_stat("มูลค่าสต็อก", _baht(d["stock_value"]), "good", "/kpi/warehouse", f"{len(d['by_depot'])} คลัง"))
	if short.get("value") is not None:
		stats.append(_stat("ต่ำกว่าขั้นต่ำ", short["value"], short["status"], "/kpi/warehouse",
		                   f"หมด {short.get('stockout', 0)}" if short.get("stockout") else "รายการ"))
	for t in d["todo"][:3]:
		todo.append(_todo(t["status"], t["title"], (f"{t['depot']} · " if t.get("depot") else "") + (t.get("text") or ""), "/kpi/warehouse"))
	return {"stats": stats, "todo": todo, "errors": errors + d["errors"]}


# ----------------------------------------------------------------------------------------- KGF-Production

def _openmes(user: str) -> dict:
	now = now_datetime()
	wos = frappe.get_all("Work Order", filters={"docstatus": 1, "status": ["in", ["Not Started", "In Process"]]},
	                     fields=["status", "planned_end_date", "expected_delivery_date"], limit_page_length=0)

	def late(w):
		end = w.expected_delivery_date or w.planned_end_date
		return bool(end) and getdate(end) < now.date()   # due any time that day, as the production dashboard

	running = [w for w in wos if w.status == "In Process"]
	waiting = [w for w in wos if w.status == "Not Started"]
	overdue = [w for w in wos if late(w)]
	href = open_path("OPENMES")
	stats = [
		_stat("กำลังผลิต", len(running), "good", href, "ใบสั่งผลิต"),
		_stat("รอเริ่มผลิต", len(waiting), "watch" if waiting else "good", href, "ใบสั่งผลิต"),
		_stat("เลยกำหนดส่ง", len(overdue), "bad" if overdue else "good", href, "ใบสั่งผลิต"),
	]
	todo = [_todo("bad", "ใบสั่งผลิตเลยกำหนด", f"{len(overdue)} ใบยังผลิตไม่เสร็จ", href)] if overdue else []
	return {"stats": stats, "todo": todo}


SOURCES = {"ERPNEXT": _erpnext, "CERP": _cerp, "OPENBOXES": _openboxes, "OPENMES": _openmes}


def compute(user: str) -> dict:
	modules, todo = [], []
	for app in my_apps(user):
		fn = SOURCES.get(app["code"])
		if not fn:
			continue
		short = app["label"].split(" ")[0]
		entry = {"code": app["code"], "label": app["label"], "logo": app["logo"],
		         "open": app["url"] if app["code"] == "ERPNEXT" else open_path(app["code"]), "stats": [], "errors": []}
		messages = list(getattr(frappe.local, "message_log", None) or [])
		try:
			out = fn(user)
			entry["stats"] = out["stats"]
			entry["errors"] = out.get("errors") or []
			todo += [dict(t, module=short) for t in out["todo"]]
		except Exception as e:
			frappe.local.message_log = messages
			if not isinstance(e, frappe.PermissionError):
				frappe.log_error(f"K Garden overview: {app['code']}")
			entry["errors"] = [f"โหลดข้อมูลไม่สำเร็จ ({type(e).__name__})"]
		modules.append(entry)

	todo.sort(key=lambda t: ORDER.get(t["status"], 9))
	statuses = [s["status"] for m in modules for s in m["stats"]]
	return {
		"generated_at": str(now_datetime())[:19],
		"modules": modules,
		"todo": todo,
		"bad": statuses.count("bad"), "watch": statuses.count("watch"), "good": statuses.count("good"),
	}


@frappe.whitelist()
def get(refresh: int = 0) -> dict:
	"""The combined overview of the modules the signed-in person may open."""
	user = frappe.session.user
	if user == "Guest":
		raise frappe.PermissionError
	key = f"kg_overview:{user}"
	if not int(refresh or 0):
		cached = frappe.cache().get_value(key)
		if cached:
			return cached
	data = compute(user)
	frappe.cache().set_value(key, data, expires_in_sec=CACHE_SECONDS)
	return data
