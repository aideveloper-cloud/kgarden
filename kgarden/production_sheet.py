"""The production status Google Sheet ("รายงานสถานะการสั่งผลิต") pulled into ERPNext (the core).

The team keeps working in the sheet. Every 5 minutes ``sync`` downloads the whole workbook (xlsx export of the
link-shared sheet set in KG Production Sheet), reads every tab and replaces that tab's KG Sheet Row records:

* order tabs (ลำดับการสั่งผลิต ...): one row per production order - customer, item, qty, ordered / due dates, status;
* stock tabs (Stock ..., เสาเข็มเหล็ก มาตรฐาน มอก.): one row per item - on hand, min / max, status.

Rules that keep a bad download from doing damage: the download must be a real xlsx (a revoked share link answers
200 with a sign-in page); a tab whose header row cannot be found keeps its last good rows; a tab is replaced in one
transaction. Every cell is also kept as the sheet shows it (``data``), so nothing the parser skips is lost.

Dates: the sheet mixes Gregorian (4/3/26) and Buddhist-era years (16/12/69), and some cells are stored as US dates
(m/d/yy) although people read them as day/month. A date is therefore rebuilt as the sheet *shows* it and read as
day/month/year; a 2-digit year 60-99 is BE (69 -> 2569 -> 2026).

Used by: /kpi/production-sheet (the dashboard), the home page card (``summary``) and the modules via
``GET /api/method/kgarden.production_sheet.rows`` (same access rule as the dashboard).
"""

import io
import json
import re
from datetime import date, datetime

import frappe
import requests
from frappe.utils import add_days, get_datetime, getdate, now_datetime, nowdate

from kgarden.kpi.common import cached, is_admin, level

SETTINGS = "KG Production Sheet"
ROW = "KG Sheet Row"
URL = "/kpi/production-sheet"
DONE = ("พร้อมส่ง", "สำเร็จ", "ยกเลิก")       # statuses of an order that is finished
SHORT = ("สินค้าขาดแคลน",)                   # stock statuses that need production now
LOW = ("สินค้าใกล้หมด",)
SUB_HEADERS = ("เริ่ม", "เสร็จ")             # sub-columns named only together with the group above them
XLSX_MAGIC = b"PK\x03\x04"
STALE_SECONDS = 15 * 60
SERVICE_ROLE = "KG Access Service"            # the service account the bridges / modules read with

# sheet header text (newlines and spaces squeezed) -> KG Sheet Row field
FIELDS = {
	"ลำดับ": "seq", "เลขที่": "doc_no", "รหัสสินค้า": "item_code", "รายการ": "item_name", "รายการสินค้า": "item_name",
	"ลูกค้า": "customer", "ชื่อเจ้าของงาน": "job_owner", "ประเภทสินค้า": "category", "Type": "category",
	"จำนวน สั่งผลิต": "qty", "จำนวนสั่งผลิต": "qty", "คงเหลือ": "on_hand", "คงเหลือสุทธิ": "on_hand",
	"จำนวน ต่ำสุด": "min_qty", "จำนวน สูงสุด": "max_qty", "สถานะ": "status", "ปัญหา": "problem",
	"สั่งผลิต": "order_date", "วันที่สั่งผลิต": "order_date", "วันสั่งผลิต": "order_date",
	"กำหนดเสร็จ": "due_date", "กำหนดเสร็จใหม่": "new_due_date", "หมายเหตุ": "remark",
}
NUMBERS = ("qty", "on_hand", "min_qty", "max_qty")
DATES = ("order_date", "due_date", "new_due_date")


# -------------------------------------------------------------------------------------------- access

def allowed(user: str) -> None:
	"""Raises when the person may not see the sheet: production (OpenMES) or warehouse (OpenBoxes) people,
	super admins, System Managers and the service account the modules' bridges use (KG Access Service)."""
	from kgarden.access.user import app_access

	if is_admin(user) or SERVICE_ROLE in frappe.get_roles(user):
		return None
	if not any(app_access(user, a).get("granted") for a in ("OPENMES", "OPENBOXES")):
		frappe.throw("ไม่มีสิทธิ์ดูสถานะการสั่งผลิต — ต้องมีสิทธิ์เข้าใช้ KGF-Production หรือ KGF-Warehouse", frappe.PermissionError)
	return None


# ------------------------------------------------------------------------------------------ download

def export_url(sheet_url: str) -> str:
	m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})", sheet_url or "")
	if not m:
		raise ValueError("ลิงก์ Google Sheet ไม่ถูกต้อง (ต้องเป็น https://docs.google.com/spreadsheets/d/<id>/...)")
	return f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=xlsx"


def download(sheet_url: str) -> bytes:
	r = requests.get(export_url(sheet_url), timeout=60)
	kind = r.headers.get("content-type", "")
	if r.status_code != 200 or "spreadsheetml" not in kind or not r.content.startswith(XLSX_MAGIC):
		raise RuntimeError(f"ดาวน์โหลดชีตไม่ได้ (HTTP {r.status_code}, {kind.split(';')[0] or '-'}) — "
		                   "ตรวจว่าชีตยังแชร์แบบ 'ทุกคนที่มีลิงก์ดูได้'")
	return r.content


# -------------------------------------------------------------------------------------------- parsing

def squeeze(v) -> str:
	return re.sub(r"\s+", " ", str(v)).strip() if v not in (None, "") else ""


def shown(cell) -> str:
	"""The cell as the sheet shows it (dates in the cell's own day/month order, no time)."""
	v = cell.value
	if isinstance(v, datetime):
		fmt = re.sub(r'"[^"]*"|\\.', "", (cell.number_format or "").lower())
		if "mmm" in fmt:
			return v.strftime("%d %b %Y")
		year = v.strftime("%y") if "yyyy" not in fmt else str(v.year)
		dm = (v.month, v.day) if fmt.find("m") < fmt.find("d") else (v.day, v.month)
		return f"{dm[0]}/{dm[1]}/{year}"
	if isinstance(v, float) and v.is_integer():
		return str(int(v))
	return squeeze(v)


def to_date(text: str) -> date | None:
	"""Read a date as people do: day/month/year; 2-digit 60-99 and 4-digit 2400+ are Buddhist-era years."""
	m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})", (text or "").strip())
	if not m:
		return None
	d, mth, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
	if y < 100:
		y = y + 2500 - 543 if y >= 60 else y + 2000
	elif y > 2400:
		y -= 543
	try:
		return date(y, mth, d)
	except ValueError:
		return None


def to_number(text: str) -> float | None:
	t = (text or "").replace(",", "").strip()
	try:
		return float(t) if t and t != "-" else None
	except ValueError:
		return None


def header_row(ws) -> int | None:
	for r in range(1, min(ws.max_row, 8) + 1):
		if any(squeeze(c.value) in ("รายการ", "รายการสินค้า") for c in ws[r]):
			return r
	return None


def merged_value(ws, r: int, c: int):
	"""The value shown at (r, c), following merged ranges to their top-left cell."""
	for rng in ws.merged_cells.ranges:
		if rng.min_row <= r <= rng.max_row and rng.min_col <= c <= rng.max_col:
			return ws.cell(rng.min_row, rng.min_col).value
	return ws.cell(r, c).value


def columns(ws, hr: int) -> dict[int, str]:
	"""Column number -> name. A sub-header (เริ่ม / เสร็จ) is named with the group above it."""
	out = {}
	for c in range(1, ws.max_column + 1):
		sub = squeeze(ws.cell(hr, c).value)
		top = squeeze(merged_value(ws, hr - 1, c)) if hr > 1 else ""
		name = f"{top} {sub}".strip() if (sub in SUB_HEADERS or not sub) and top and not top.startswith("อัพเดท") else sub
		if hr > 1 and not sub and isinstance(merged_value(ws, hr - 1, c), datetime):
			name = ""  # the "updated" date over the header, not a column
		if name:
			out[c] = name
	return out


def parse_tab(ws) -> dict | None:
	"""{tab, kind, updated, rows: [field dicts]} or None when the tab has no recognisable header."""
	hr = header_row(ws)
	if not hr:
		return None
	cols = columns(ws, hr)
	names = set(cols.values())
	kind = "order" if any(n.startswith("จำนวน สั่งผลิต") for n in names) and "กำหนดเสร็จ" in names else (
		"stock" if names & {"คงเหลือ", "คงเหลือสุทธิ"} else None)
	if not kind:
		return None
	item_col = next(c for c, n in cols.items() if n in ("รายการ", "รายการสินค้า"))
	width = max(cols)
	wide = {rng.min_row: rng for rng in ws.merged_cells.ranges if rng.min_row > hr and rng.min_col == 1}
	updated = ""
	for r in range(1, hr):
		for c in ws[r]:
			if isinstance(c.value, datetime):
				updated = shown(c)
	rows, section = [], ""
	for r in range(hr + 1, ws.max_row + 1):
		rng = wide.get(r)
		if rng and rng.min_col == 1:
			if rng.max_col > width // 2:
				break  # a full-width note: the table above has ended (weights, notes ... follow)
			section = squeeze(ws.cell(r, 1).value)
			continue
		cells = {name: shown(ws.cell(r, c)) for c, name in cols.items()}
		if squeeze(ws.cell(r, 1).value) in ("รายการ", "ขนาดเพลท"):
			break  # another table starts
		item = cells.get(cols[item_col], "")
		if not item:
			continue
		if not any(v for k, v in cells.items() if k != cols[item_col]) and kind == "stock" and r > hr + 1 and not rng:
			# an item name alone in a stock tab is a section heading (V-Shape ลวด 6 มม. ...)
			section = item
			continue
		row = {"row_no": r, "section": section, "data": {k: v for k, v in cells.items() if v}}
		for name, value in cells.items():
			field = FIELDS.get(name)
			if not field or field in row and row[field] not in (None, ""):
				continue
			row[field] = to_number(value) if field in NUMBERS else to_date(value) if field in DATES else value
		status = row.get("status") or ""
		cancelled = any("ยกเลิก" in str(row.get(f) or "") for f in ("status", "item_code", "remark"))
		row["is_open"] = int(kind == "order" and bool(row.get("qty")) and not status.startswith(DONE) and not cancelled)
		rows.append(row)
	return {"tab": ws.title.strip(), "kind": kind, "updated": updated, "rows": rows}


def parse(content: bytes) -> tuple[list[dict], list[str]]:
	import openpyxl

	wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
	tabs, skipped = [], []
	for ws in wb.worksheets:
		t = parse_tab(ws)
		(tabs.append(t) if t else skipped.append(ws.title.strip()))
	return tabs, skipped


# ---------------------------------------------------------------------------------------------- store

STORED = ("row_no", "section", "seq", "doc_no", "item_code", "item_name", "category", "customer", "job_owner", "qty",
          "on_hand", "min_qty", "max_qty", "status", "is_open", "order_date", "due_date", "new_due_date", "problem", "remark")


def store(tab: dict, at) -> None:
	"""Replace the tab's rows (the caller commits, so a failure leaves the last good rows)."""
	frappe.db.delete(ROW, {"tab": tab["tab"]})
	user = frappe.session.user
	fields = ["name", "creation", "modified", "owner", "modified_by", "docstatus", "tab", "kind", "data", *STORED]
	values = [(frappe.generate_hash(length=12), at, at, user, user, 0, tab["tab"], tab["kind"],
	           json.dumps(row["data"], ensure_ascii=False),
	           *((row.get(f) or 0) if f in NUMBERS + ("row_no", "is_open") else row.get(f) for f in STORED))
	          for row in tab["rows"]]   # a blank number is stored as 0 (Float is NOT NULL); `data` keeps the blank
	frappe.db.bulk_insert(ROW, fields, values)


def sync(force: int = 0) -> dict:
	"""Scheduler (every 5 minutes) and the dashboard's refresh: copy the sheet into KG Sheet Row."""
	s = frappe.get_single(SETTINGS)
	if not s.sheet_url or not (s.enabled or int(force)):
		return {"skipped": "not enabled"}
	now = now_datetime()
	try:
		tabs, skipped = parse(download(s.sheet_url))
		if not tabs:
			raise RuntimeError("ไม่พบตารางที่อ่านได้ในชีต (หัวตาราง 'รายการ' หายไป?) — เก็บข้อมูลเดิมไว้")
		info, kept = [], set(skipped)
		for t in tabs:
			if not t["rows"] and frappe.db.exists(ROW, {"tab": t["tab"]}):
				kept.add(t["tab"])   # header found but no rows: more likely a layout change than an empty tab
				info.append({"tab": t["tab"], "kind": t["kind"], "rows": 0, "kept_last_good": 1})
				continue
			store(t, now)
			info.append({"tab": t["tab"], "kind": t["kind"], "rows": len(t["rows"])})
		info += [{"tab": name, "kind": "", "rows": 0, "skipped": 1} for name in skipped]
		current = {t["tab"] for t in tabs} | kept
		for gone in set(frappe.get_all(ROW, pluck="tab", distinct=True)) - current:
			frappe.db.delete(ROW, {"tab": gone})   # the tab was renamed or removed in the sheet
		frappe.db.set_single_value(SETTINGS, {"last_sync": now, "last_try": now, "last_error": "",
		                                      "tabs": json.dumps(info, ensure_ascii=False, indent=1)})
		frappe.db.commit()
		frappe.cache().delete_value("kg_production_sheet")
		from kgarden.production_sheet_modules import after_sync

		after_sync()   # hand the rows on to the modules (OpenMES); its errors never undo the sync
		return {"tabs": info}
	except Exception as e:
		frappe.db.rollback()
		frappe.db.set_single_value(SETTINGS, {"last_try": now, "last_error": (str(e).splitlines() or [""])[0][:300]})
		frappe.db.commit()
		frappe.log_error(title="KG Production Sheet sync", message=frappe.get_traceback())
		return {"error": str(e)}


# ------------------------------------------------------------------------------------------ read API

@frappe.whitelist()
def rows(tab: str | None = None, kind: str | None = None, open_only: int = 0) -> list[dict]:
	"""The sheet rows for the modules (OpenMES, Planner, ...): GET /api/method/kgarden.production_sheet.rows"""
	allowed(frappe.session.user)
	filters = {}
	if tab:
		filters["tab"] = tab
	if kind:
		filters["kind"] = kind
	if int(open_only):
		filters["is_open"] = 1
	out = frappe.get_all(ROW, filters=filters, order_by="tab, row_no", limit_page_length=0,
	                     fields=["tab", "kind", "row_no", "section", "seq", "doc_no", "item_code", "item_name", "category",
	                             "customer", "job_owner", "qty", "on_hand", "min_qty", "max_qty", "status", "is_open",
	                             "order_date", "due_date", "new_due_date", "problem", "remark", "data"])
	for r in out:
		r["data"] = json.loads(r["data"] or "{}")
	return out


@frappe.whitelist()
def planner_file() -> str:
	"""The open orders as an IFC schedule, for KGF Planner (opened read-only from ERPNext)."""
	allowed(frappe.session.user)
	from kgarden.production_sheet_modules import planner_ifc

	return planner_ifc()


# ----------------------------------------------------------------------------------------- dashboard

def due_of(r) -> date | None:
	d = r.new_due_date or r.due_date
	return getdate(d) if d else None


def compute() -> dict:
	s = frappe.get_single(SETTINGS)
	today = getdate(nowdate())
	soon = getdate(add_days(today, 7))
	all_rows = frappe.get_all(ROW, fields=["tab", "kind", "section", "doc_no", "item_name", "customer", "job_owner", "qty",
	                                       "on_hand", "min_qty", "status", "is_open", "order_date", "due_date",
	                                       "new_due_date", "problem"], order_by="tab, row_no", limit_page_length=0)
	tabs = list(dict.fromkeys(r.tab for r in all_rows))
	errors = []
	if not s.sheet_url:
		errors.append("ยังไม่ได้ตั้งลิงก์ Google Sheet (KG Production Sheet)")
	elif s.last_error:
		errors.append(f"ดึงชีตครั้งล่าสุดไม่สำเร็จ: {s.last_error} — แสดงข้อมูลชุดก่อนหน้า")
	if s.sheet_url and (not s.last_sync or (now_datetime() - get_datetime(s.last_sync)).total_seconds() > STALE_SECONDS):
		errors.append(f"ข้อมูลไม่ได้อัปเดตจากชีตตั้งแต่ {str(s.last_sync or '-')[:16]} — ตรวจว่าเปิด KG Production Sheet และ scheduler ทำงาน")
	for t in json.loads(s.tabs or "[]"):
		if t.get("kept_last_good"):
			errors.append(f"แท็บ '{t['tab']}' อ่านแถวไม่ได้ — แสดงข้อมูลชุดก่อนหน้า")
		elif t.get("skipped"):
			errors.append(f"แท็บ '{t['tab']}' ไม่พบหัวตาราง จึงไม่ได้ดึง")

	def overdue(r):
		d = due_of(r)
		return bool(r.is_open and d and d < today)

	def late(r):   # a blank status may just be a cell nobody filled: listed apart, not counted as late
		return overdue(r) and bool(r.status)

	def figures(rs):
		open_ = [r for r in rs if r.is_open]
		return {
			"open": len(open_),
			"late": sum(1 for r in open_ if late(r)),
			"soon": sum(1 for r in open_ if due_of(r) and today <= due_of(r) <= soon),
			"short": sum(1 for r in rs if r.kind == "stock" and (r.status or "").startswith(SHORT)),
		}

	def cells(f):
		if not all_rows:
			return {k: {"value": None, "unit": "", "status": "none"} for k in ("open", "late", "soon", "short")}
		return {
			"open": {"value": f["open"], "unit": "", "status": "none" if not f["open"] else "good"},
			"late": {"value": f["late"], "unit": "", "status": level(f["late"], 0, 2, higher_is_better=False)},
			"soon": {"value": f["soon"], "unit": "", "status": "good" if not f["soon"] else "watch"},
			"short": {"value": f["short"], "unit": "", "status": level(f["short"], 0, 5, higher_is_better=False)},
		}

	total = figures(all_rows)
	kpis = [
		dict(key="open", label="ใบสั่งผลิตที่ยังไม่เสร็จ", period="ตอนนี้", icon="📋", sub="ทุกแท็บสั่งผลิต",
		     formula="แถวที่มีจำนวนสั่งผลิต และสถานะยังไม่ใช่ พร้อมส่ง / สำเร็จ", **cells(total)["open"]),
		dict(key="late", label="เลยกำหนดเสร็จ", period="ตอนนี้", icon="⏰", sub="ใบที่ยังไม่เสร็จ",
		     formula="ใบที่ยังไม่เสร็จ ซึ่งกำหนดเสร็จ (ใช้กำหนดเสร็จใหม่ถ้ามี) ผ่านมาแล้ว", **cells(total)["late"]),
		dict(key="soon", label="ครบกำหนดใน 7 วัน", period="7 วันข้างหน้า", icon="📅", sub="ใบที่ยังไม่เสร็จ",
		     formula="ใบที่ยังไม่เสร็จ ซึ่งกำหนดเสร็จอยู่ในวันนี้ถึงอีก 7 วัน", **cells(total)["soon"]),
		dict(key="short", label="สินค้าขาดแคลน", period="ตามชีตสต็อก", icon="📦", sub="แท็บสต็อก",
		     formula="รายการในแท็บสต็อกที่สถานะ สินค้าขาดแคลน", **cells(total)["short"]),
	]
	groups = [{"name": t, "cells": cells(figures([r for r in all_rows if r.tab == t]))} for t in tabs]

	def when(d):
		return d.strftime("%d/%m/%Y") if d else ""

	open_rows = sorted((r for r in all_rows if r.is_open), key=lambda r: (due_of(r) or date.max))
	tables = [{
		"title": "ใบสั่งผลิตที่ยังไม่เสร็จ (เรียงตามกำหนดเสร็จ)",
		"head": [["แท็บ", ""], ["เลขที่", ""], ["ลูกค้า", ""], ["รายการ", ""], ["จำนวน", "num"], ["สั่งผลิต", ""],
		         ["กำหนดเสร็จ", ""], ["สถานะ", ""], ["ปัญหา", ""]],
		"rows": [[r.tab.replace("ลำดับการสั่งผลิต ", ""), r.doc_no or "", r.customer or "", r.item_name or "",
		          f"{r.qty:,.0f}" if r.qty else "", when(r.order_date), when(due_of(r)) + (" ⚠" if overdue(r) else ""),
		          r.status or "", r.problem or ""] for r in open_rows],
		"empty": "ไม่มีใบสั่งผลิตค้าง",
	}, {
		"title": "สินค้าขาดแคลน / ใกล้หมด (แท็บสต็อก)",
		"head": [["แท็บ", ""], ["รายการ", ""], ["คงเหลือ", "num"], ["ต่ำสุด", "num"], ["สถานะ", ""]],
		"rows": [[r.tab, r.item_name or "", f"{r.on_hand:,.0f}" if r.on_hand is not None else "",
		          f"{r.min_qty:,.0f}" if r.min_qty else "", r.status or ""]
		         for r in all_rows if r.kind == "stock" and (r.status or "").startswith(SHORT + LOW)],
		"empty": "ไม่มีรายการขาดแคลน",
	}]
	todo = [{"status": "bad", "title": f"เลยกำหนด {r.doc_no or ''} {r.customer or ''}".strip(),
	         "where": r.tab, "text": f"{r.item_name} · กำหนด {when(due_of(r))}" + (f" · {r.problem}" if r.problem else "")
,
	         "href": URL} for r in open_rows if late(r)]
	todo += [{"status": "watch", "title": f"ครบกำหนด {when(due_of(r))} {r.doc_no or ''}".strip(), "where": r.tab,
	          "text": f"{r.customer or ''} · {r.item_name}", "href": URL}
	         for r in open_rows if due_of(r) and today <= due_of(r) <= soon]
	todo += [{"status": "watch", "title": f"ยังไม่ใส่สถานะ {r.doc_no or ''} {r.customer or ''}".strip(), "where": r.tab,
	          "text": f"{r.item_name} · กำหนด {when(due_of(r))} ผ่านมาแล้ว — ตรวจในชีตว่าเสร็จหรือยัง", "href": URL}
	         for r in open_rows if overdue(r) and not r.status]
	if s.openmes_enabled and s.openmes_error:
		errors.append(f"ส่งใบสั่งผลิตเข้า OpenMES ไม่สำเร็จบางส่วน: {s.openmes_error[:300]}")
	if frappe.conf.get("kg_openboxes") and any(r.kind == "stock" for r in all_rows):
		from kgarden.production_sheet_modules import openboxes_compare

		try:
			c = openboxes_compare()
			tables.append({
				"title": f"สต็อกในชีตเทียบกับ OpenBoxes · ตรงกัน {c['same']} · ไม่ตรง {c['differ']} · ไม่พบใน OpenBoxes {c['missing']}",
				"head": [["แท็บ", ""], ["รายการ", ""], ["ชีต", "num"], ["OpenBoxes", "num"], ["ผล", ""]],
				"rows": c["rows"], "empty": "สต็อกในชีตตรงกับ OpenBoxes ทุกรายการ"})
		except Exception as e:
			errors.append(f"อ่าน OpenBoxes ไม่ได้: {(str(e).splitlines() or [''])[0][:200]}")
	no_status = sum(1 for r in open_rows if not r.status)
	return {
		"generated_at": str(s.last_sync or now_datetime())[:19],
		"title": "สถานะการสั่งผลิต",
		"facts": [f"{len(all_rows)} แถวจาก {len(tabs)} แท็บ", f"{no_status} ใบยังไม่ใส่สถานะ", "ดึงจาก Google Sheet ทุก 5 นาที"],
		"group_label": "แท็บ",
		"kpis": kpis, "groups": groups, "tables": tables, "todo": todo, "errors": errors,
	}


@frappe.whitelist()
def get(refresh: int = 0) -> dict:
	allowed(frappe.session.user)
	if int(refresh):
		last = frappe.db.get_single_value(SETTINGS, "last_try")
		if not last or (now_datetime() - get_datetime(last)).total_seconds() > 60:
			sync()
	return cached("kg_production_sheet", refresh, compute)


@frappe.whitelist()
def summary() -> dict:
	from kgarden.kpi.common import summary_of

	return summary_of(get())
