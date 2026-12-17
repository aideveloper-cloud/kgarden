"""Production dashboard (/kpi/production): how the production lines keep to plan, per line.

ERPNext owns the Work Orders; services/openmes-bridge sends them to OpenMES (the floor) and brings what was made
back (Manufacture entries, produced qty, Completed / Closed). A line is the Work Order's target warehouse.

| KPI (period)                  | Formula |
|-------------------------------|---------|
| Made to plan (30 days)        | good units made ÷ planned, Work Orders finished (Completed / Closed) in the last 30 days |
| On time (30 days)             | finished orders done by their due date (expected delivery, else planned end) ÷ finished orders with a due date |
| Overdue orders (now)          | open orders (Not Started / In Process) past their due date |
| Waiting to start (now)        | orders Not Started for more than 7 days (planned start, else created) |

Who sees it: people with KGF-Production (OpenMES) access, super admins and System Managers.
"""

import frappe
from frappe.utils import add_days, flt, get_datetime, getdate, now_datetime

from kgarden.access.desktop import open_path
from kgarden.access.user import app_access
from kgarden.kpi.common import cached, is_admin, level

PLAN_GOOD, PLAN_WATCH = 98.0, 90.0           # % of planned units made
ONTIME_GOOD, ONTIME_WATCH = 90.0, 75.0       # % of finished orders on time
OVERDUE_GOOD, OVERDUE_WATCH = 0, 2           # open orders past due
WAIT_GOOD, WAIT_WATCH, WAIT_DAYS = 0, 5, 7   # orders not started after WAIT_DAYS
URL = "/kpi/production"


def allowed(user: str) -> None:
	"""Raises when the person may not see the production dashboard."""
	if is_admin(user):
		return None
	if not app_access(user, "OPENMES").get("granted"):
		frappe.throw("ไม่มีสิทธิ์ดู Dashboard การผลิต (ต้องมีสิทธิ์เข้าใช้ KGF-Production)", frappe.PermissionError)
	return None


def compute() -> dict:
	now = now_datetime()
	since = add_days(now, -30)
	abbr = frappe.db.get_value("Company", frappe.defaults.get_global_default("company") or "K Garden", "abbr") or "KG"
	wos = frappe.get_all("Work Order", filters={"docstatus": 1, "status": ["in", ["Not Started", "In Process", "Completed", "Closed"]]},
	                     fields=["name", "production_item", "item_name", "qty", "produced_qty", "status", "fg_warehouse",
	                             "planned_start_date", "actual_end_date", "expected_delivery_date", "planned_end_date",
	                             "creation", "modified"], limit_page_length=0)
	for w in wos:
		w.line = (w.fg_warehouse or "ไม่ระบุสาย").rsplit(f" - {abbr}", 1)[0]
		due = w.expected_delivery_date or w.planned_end_date
		# a due date is a day: done any time that day is on time
		w.due = get_datetime(f"{getdate(due)} 23:59:59") if due else None
		w.done_at = get_datetime(w.actual_end_date or w.modified) if w.status in ("Completed", "Closed") else None
		w.started_by = get_datetime(w.planned_start_date or w.creation)

	def figures(rows):
		done = [w for w in rows if w.done_at and w.done_at >= since]
		planned = sum(flt(w.qty) for w in done)
		made = sum(min(flt(w.produced_qty), flt(w.qty)) for w in done)
		dated = [w for w in done if w.due]
		open_ = [w for w in rows if w.status in ("Not Started", "In Process")]
		return {
			"done": done,
			"plan": round(100 * made / planned, 1) if planned else None,
			"ontime": round(100 * sum(1 for w in dated if w.done_at <= w.due) / len(dated), 1) if dated else None,
			"dated": dated,
			"overdue": [w for w in open_ if w.due and w.due < now],
			"waiting": [w for w in open_ if w.status == "Not Started" and w.started_by < add_days(now, -WAIT_DAYS)],
			"running": [w for w in open_ if w.status == "In Process"],
		}

	def cells(f):
		return {
			"plan": {"value": f["plan"], "unit": "%", "status": level(f["plan"], PLAN_GOOD, PLAN_WATCH)},
			"ontime": {"value": f["ontime"], "unit": "%", "status": level(f["ontime"], ONTIME_GOOD, ONTIME_WATCH)},
			"overdue": {"value": len(f["overdue"]), "unit": "ใบ", "status": level(len(f["overdue"]), OVERDUE_GOOD, OVERDUE_WATCH, False)},
			"waiting": {"value": len(f["waiting"]), "unit": "ใบ", "status": level(len(f["waiting"]), WAIT_GOOD, WAIT_WATCH, False)},
		}

	f = figures(wos)
	c = cells(f)
	short = [w for w in f["done"] if flt(w.produced_qty) < flt(w.qty)]
	kpis = [
		{"key": "plan", "label": "ผลิตได้ตามแผน", "period": "30 วัน", "icon": "M4 20V10M10 20V4M16 20v-7M22 20H2", **c["plan"],
		 "sub": f"ใบสั่งผลิตที่ปิดแล้ว {len(f['done'])} ใบ · ได้ไม่ครบ {len(short)} ใบ" if f["done"] else "ยังไม่มีใบสั่งผลิตที่ปิดใน 30 วัน",
		 "formula": f"จำนวนที่ผลิตได้ ÷ จำนวนตามแผน ของใบที่ปิดใน 30 วัน · เป้า ≥ {PLAN_GOOD:g}%"},
		{"key": "ontime", "label": "เสร็จตรงเวลา", "period": "30 วัน", "icon": "M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", **c["ontime"],
		 "sub": f"{len(f['dated'])} ใบที่มีวันกำหนดส่ง" if f["dated"] else "ใบสั่งผลิตยังไม่มีวันกำหนดส่ง (Expected Delivery Date)",
		 "formula": f"ใบที่เสร็จภายในวันกำหนดส่ง ÷ ใบที่เสร็จและมีวันกำหนดส่ง · เป้า ≥ {ONTIME_GOOD:g}%"},
		{"key": "overdue", "label": "งานเลยกำหนด", "period": "ตอนนี้", "icon": "M12 9v4M12 17h.01M10.3 3.9L2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z", **c["overdue"],
		 "sub": f"กำลังผลิต {len(f['running'])} ใบ", "formula": "ใบสั่งผลิตที่ยังไม่เสร็จและเลยวันกำหนดส่ง · เป้า 0"},
		{"key": "waiting", "label": "รอเริ่มนาน", "period": "ตอนนี้", "icon": "M10 9v6M14 9v6M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", **c["waiting"],
		 "sub": f"ยังไม่เริ่มเกิน {WAIT_DAYS} วัน", "formula": f"ใบที่ยังไม่เริ่มผลิตเกิน {WAIT_DAYS} วันนับจากวันที่วางแผน · เป้า 0"},
	]

	lines = sorted({w.line for w in wos})
	per_line = {ln: figures([w for w in wos if w.line == ln]) for ln in lines}
	groups = [{"name": ln, "cells": cells(per_line[ln])} for ln in lines]

	href = open_path("OPENMES")
	todo = []
	for ln in lines:
		g = per_line[ln]
		if g["overdue"]:
			todo.append({"status": "bad", "title": "ใบสั่งผลิตเลยกำหนด", "where": ln, "text": f"{len(g['overdue'])} ใบยังผลิตไม่เสร็จ", "href": href})
		if g["waiting"]:
			st = level(len(g["waiting"]), WAIT_GOOD, WAIT_WATCH, False)
			todo.append({"status": st, "title": "ใบสั่งผลิตรอเริ่มนาน", "where": ln,
			             "text": f"{len(g['waiting'])} ใบยังไม่เริ่มเกิน {WAIT_DAYS} วัน จัดคิวหรือปิดใบที่ไม่ใช้", "href": href})
		if g["plan"] is not None and g["plan"] < PLAN_GOOD:
			todo.append({"status": level(g["plan"], PLAN_GOOD, PLAN_WATCH), "title": "ผลิตได้ไม่ครบแผน", "where": ln,
			             "text": f"ได้ {g['plan']:g}% ของแผนใน 30 วัน ตรวจของเสีย/วัตถุดิบ", "href": URL})

	row = lambda w, extra: [w.name, w.item_name or w.production_item, w.line] + extra
	return {
		"title": "Dashboard การผลิต",
		"facts": [f"กำลังผลิต {len(f['running'])} ใบ", f"{len(lines)} สายการผลิต"],
		"group_label": "สายการผลิต",
		"kpis": kpis,
		"groups": groups,
		"tables": [
			{"title": "เลยกำหนดส่ง", "head": [["ใบสั่งผลิต"], ["สินค้า"], ["สาย"], ["กำหนดส่ง", "num"]],
			 "rows": [row(w, [str(getdate(w.due))]) for w in sorted(f["overdue"], key=lambda w: w.due)][:50], "empty": "ไม่มีงานเลยกำหนด"},
			{"title": f"รอเริ่มเกิน {WAIT_DAYS} วัน", "head": [["ใบสั่งผลิต"], ["สินค้า"], ["สาย"], ["วางแผนเริ่ม", "num"]],
			 "rows": [row(w, [str(getdate(w.started_by))]) for w in sorted(f["waiting"], key=lambda w: w.started_by)][:50], "empty": "ไม่มีงานค้างรอเริ่ม"},
			{"title": "ผลิตได้ไม่ครบแผน (30 วัน)", "head": [["ใบสั่งผลิต"], ["สินค้า"], ["สาย"], ["ได้/แผน", "num"]],
			 "rows": [row(w, [f"{flt(w.produced_qty):g}/{flt(w.qty):g}"]) for w in short][:50], "empty": "ทุกใบผลิตได้ครบแผน"},
		],
		"todo": todo,
		"errors": [],
	}


@frappe.whitelist()
def get(refresh: int = 0) -> dict:
	allowed(frappe.session.user)
	return cached("kg_kpi_production", refresh, compute)


@frappe.whitelist()
def summary() -> dict:
	from kgarden.kpi.common import summary_of

	return summary_of(get())
