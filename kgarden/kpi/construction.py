"""Construction dashboard (/kpi/construction): purchasing health of the construction projects, per project.

The numbers come from KGF-Construction (ConstructionERP) purchasing as booked in ERPNext by services/cerp-bridge:
Purchase Orders with kg_cerp_po_number, Purchase Invoices with kg_cerp_invoice_number, ERPNext Projects with
kg_cerp_id (made by site-bridge).

| KPI                         | Formula |
|-----------------------------|---------|
| Deliveries on time          | open construction POs (to receive) whose delivery date has not passed ÷ open POs |
| Overdue supplier invoices   | construction invoices with an outstanding amount past their due date (count, amount) |
| Spend against budget        | ERPNext Project total purchase cost ÷ estimated cost, projects that have a budget |

Who sees what: people with KGF-Construction access, for the projects of that access (KG User App Access scope;
no scope = every project); super admins and System Managers see every project.
"""

import frappe
from frappe.utils import add_days, flt, getdate, nowdate

from kgarden.access.desktop import open_path
from kgarden.access.user import app_access
from kgarden.kpi.common import cached, is_admin, level, summary_of

ONTIME_GOOD, ONTIME_WATCH = 90.0, 75.0        # % of open POs not yet late
BUDGET_GOOD, BUDGET_WATCH = 90.0, 100.0       # % of budget spent
URL = "/kpi/construction"


def allowed_projects(user: str) -> list[str] | None:
	"""ERPNext projects the person may see: None = every project. Raises if they may not see the dashboard."""
	if is_admin(user):
		return None
	access = app_access(user, "CERP")
	if not access.get("granted"):
		frappe.throw("ไม่มีสิทธิ์ดู Dashboard ก่อสร้าง (ต้องมีสิทธิ์เข้าใช้ KGF-Construction)", frappe.PermissionError)
	return access.get("scopes") or None


def _baht(v) -> str:
	return f"฿{flt(v):,.0f}"


def compute(allowed: list[str] | None) -> dict:
	today = getdate(nowdate())
	pf = {"kg_cerp_id": ["is", "set"]}
	if allowed is not None:
		pf["name"] = ["in", allowed or ["-"]]
	projects = {p.name: p for p in frappe.get_all("Project", filters=pf, fields=[
		"name", "project_name", "status", "estimated_costing", "total_purchase_cost"], limit_page_length=0)}
	names = list(projects) or ["-"]

	pos = frappe.get_all("Purchase Order", filters={"docstatus": 1, "kg_cerp_po_number": ["is", "set"], "project": ["in", names]},
	                     fields=["name", "kg_cerp_po_number", "project", "status", "schedule_date", "transaction_date",
	                             "grand_total", "supplier_name"], limit_page_length=0)
	open_pos = [p for p in pos if p.status in ("To Receive and Bill", "To Receive")]
	late_pos = [p for p in open_pos if p.schedule_date and getdate(p.schedule_date) < today]
	pis = frappe.get_all("Purchase Invoice", filters={"docstatus": 1, "kg_cerp_invoice_number": ["is", "set"],
	                                                  "outstanding_amount": [">", 0], "project": ["in", names]},
	                     fields=["name", "kg_cerp_invoice_number", "project", "due_date", "outstanding_amount", "supplier_name"],
	                     limit_page_length=0)
	late_pis = [p for p in pis if p.due_date and getdate(p.due_date) < today]
	soon_pis = [p for p in pis if p.due_date and today <= getdate(p.due_date) <= add_days(today, 7)]
	budgeted = [p for p in projects.values() if flt(p.estimated_costing) > 0]

	def ontime(rows_open, rows_late):
		return round(100 * (len(rows_open) - len(rows_late)) / len(rows_open), 1) if rows_open else None

	def inv_status(late, soon):
		return "bad" if late else "watch" if soon else "good"

	def budget(ps):
		est = sum(flt(p.estimated_costing) for p in ps)
		return round(100 * sum(flt(p.total_purchase_cost) for p in ps) / est, 1) if est else None

	v_ontime, v_budget = ontime(open_pos, late_pos), budget(budgeted)
	kpis = [
		{"key": "ontime", "label": "ของส่งตรงเวลา", "period": "ตอนนี้", "unit": "%", "value": v_ontime,
		 "status": level(v_ontime, ONTIME_GOOD, ONTIME_WATCH),
		 "icon": "M3 7h11v9H3zM14 10h4l3 3v3h-7M7 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
		 "sub": f"PO รอรับ {len(open_pos)} ใบ · เลยกำหนด {len(late_pos)} ใบ" if open_pos else "ไม่มี PO รอรับของ",
		 "formula": f"PO รอรับที่ยังไม่เลยวันส่ง ÷ PO รอรับทั้งหมด · เป้า ≥ {ONTIME_GOOD:g}%"},
		{"key": "overdue", "label": "เจ้าหนี้เกินกำหนด", "period": "ตอนนี้", "unit": "ใบ", "value": len(late_pis),
		 "status": inv_status(late_pis, soon_pis),
		 "icon": "M4 4h16v16H4zM8 9h8M8 13h5M15 16l2 2 3-4",
		 "sub": (f"ค้าง {_baht(sum(flt(p.outstanding_amount) for p in late_pis))}" if late_pis else "ไม่มีใบเกินกำหนด")
		        + (f" · ครบกำหนดใน 7 วัน {len(soon_pis)} ใบ" if soon_pis else ""),
		 "formula": "ใบแจ้งหนี้โครงการที่ยังค้างจ่ายและเลยวันครบกำหนด · เป้า 0"},
		{"key": "budget", "label": "ค่าใช้จ่ายเทียบงบ", "period": "ทั้งโครงการ", "unit": "%", "value": v_budget,
		 "status": level(v_budget, BUDGET_GOOD, BUDGET_WATCH, higher_is_better=False),
		 "icon": "M12 3v18M17 7H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6",
		 "sub": f"{len(budgeted)} โครงการที่ตั้งงบไว้" if budgeted else "ยังไม่มีโครงการที่ตั้งงบ (Estimated Cost ใน Project)",
		 "formula": f"ค่าซื้อรวมของโครงการ ÷ งบประมาณ · เป้า ≤ {BUDGET_GOOD:g}%"},
	]

	# per project: only the projects with something going on
	groups = []
	for name, p in sorted(projects.items()):
		o = [x for x in open_pos if x.project == name]
		li = [x for x in late_pis if x.project == name]
		so = [x for x in soon_pis if x.project == name]
		b = budget([p]) if flt(p.estimated_costing) > 0 else None
		if not (o or [x for x in pis if x.project == name] or b is not None):
			continue
		v = ontime(o, [x for x in late_pos if x.project == name])
		groups.append({"name": p.project_name or name, "cells": {
			"ontime": {"value": v, "unit": "%", "status": level(v, ONTIME_GOOD, ONTIME_WATCH)},
			"overdue": {"value": len(li), "unit": "ใบ", "status": inv_status(li, so)},
			"budget": {"value": b, "unit": "%", "status": level(b, BUDGET_GOOD, BUDGET_WATCH, higher_is_better=False)},
		}})

	po_href = open_path("CERP") + "&path=/procurement"
	pi_href = open_path("CERP") + "&path=" + frappe.utils.quote("/finance?tab=invoices", safe="")
	pname = lambda n: (projects.get(n) or {}).get("project_name") or n
	todo = []
	for name in sorted({p.project for p in late_pos}):
		n = [p for p in late_pos if p.project == name]
		todo.append({"status": "bad", "title": "PO เลยกำหนดส่งของ", "where": pname(name),
		             "text": f"{len(n)} ใบ มูลค่า {_baht(sum(flt(p.grand_total) for p in n))} ตามผู้ขายหรือรับของเข้าระบบ", "href": po_href})
	if late_pis:
		todo.append({"status": "bad", "title": "เจ้าหนี้เกินกำหนดชำระ", "where": "",
		             "text": f"{len(late_pis)} ใบ รวม {_baht(sum(flt(p.outstanding_amount) for p in late_pis))}", "href": pi_href})
	elif soon_pis:
		todo.append({"status": "watch", "title": "เจ้าหนี้ใกล้ครบกำหนด", "where": "",
		             "text": f"{len(soon_pis)} ใบ ครบกำหนดใน 7 วัน", "href": pi_href})
	for p in budgeted:
		b = budget([p])
		if b is not None and b > BUDGET_GOOD:
			todo.append({"status": "bad" if b > BUDGET_WATCH else "watch", "title": "ค่าใช้จ่ายใกล้/เกินงบ",
			             "where": p.project_name or p.name, "text": f"ใช้ไป {b:g}% ของงบ", "href": URL})

	since = add_days(today, -30)
	recent = sum(flt(p.grand_total) for p in pos if p.transaction_date and getdate(p.transaction_date) >= since)
	return {
		"title": "Dashboard ก่อสร้าง",
		"facts": [f"{len(projects)} โครงการ", f"สั่งซื้อ 30 วัน {_baht(recent)}"],
		"group_label": "โครงการ",
		"kpis": kpis,
		"groups": groups,
		"tables": [
			{"title": "PO เลยกำหนดส่งของ", "head": [["PO"], ["โครงการ"], ["ผู้ขาย"], ["กำหนดส่ง", "num"], ["มูลค่า", "num"]],
			 "rows": [[p.kg_cerp_po_number, pname(p.project), p.supplier_name or "", str(p.schedule_date), _baht(p.grand_total)]
			          for p in sorted(late_pos, key=lambda p: p.schedule_date)][:50], "empty": "ไม่มี PO เลยกำหนด"},
			{"title": "เจ้าหนี้ค้างจ่าย", "head": [["ใบแจ้งหนี้"], ["ผู้ขาย"], ["ครบกำหนด", "num"], ["ค้างจ่าย", "num"]],
			 "rows": [[p.kg_cerp_invoice_number, p.supplier_name or "", str(p.due_date or ""), _baht(p.outstanding_amount)]
			          for p in sorted(pis, key=lambda p: str(p.due_date or ""))][:50], "empty": "ไม่มีเจ้าหนี้ค้างจ่าย"},
			{"title": "งบโครงการ", "head": [["โครงการ"], ["งบ", "num"], ["ใช้ไป", "num"], ["%", "num"]],
			 "rows": [[p.project_name or p.name, _baht(p.estimated_costing), _baht(p.total_purchase_cost), f"{budget([p]):g}%"]
			          for p in budgeted], "empty": "ยังไม่มีโครงการที่ตั้งงบ"},
		],
		"todo": todo,
		"errors": [],
	}


@frappe.whitelist()
def get(refresh: int = 0) -> dict:
	allowed = allowed_projects(frappe.session.user)
	key = f"kg_kpi_construction:{','.join(sorted(allowed)) if allowed is not None else '*'}"
	return cached(key, refresh, lambda: compute(allowed))


@frappe.whitelist()
def summary() -> dict:
	return summary_of(get())
