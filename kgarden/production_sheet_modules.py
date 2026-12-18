"""The production sheet (kgarden.production_sheet, KG Sheet Row) handed on from the core to the modules.

| Module      | Direction            | What |
|-------------|----------------------|------|
| OpenMES     | ERPNext -> OpenMES   | every open order of an order tab becomes an OpenMES work order on the tab's line |
| OpenBoxes   | read only            | the stock tabs compared with what OpenBoxes holds (dashboard table); nothing is posted |
| KGF Planner | read only            | the open orders as a schedule (IFC) the planner opens from ERPNext (``planner_ifc``) |

OpenMES (after each sheet sync, ``push_openmes``):
* one OpenMES product per tab (``SHEET-<line>``, one step "ผลิต"): the sheet has no item codes, so the item text
  goes in the order's description; the customer in customer_name, the sheet's เลขที่ in customer_order_no;
* order_no = ``<line>-<เลขที่>``, with ``-<n>`` when one เลขที่ has several rows in the tab (n = its place among them);
  rows with no เลขที่ are not sent (reported);
* only orders whose content changed since the last send are sent (digests in KG Production Sheet); OpenMES itself
  turns a change to an order already in production into a change request, and leaves finished ones alone;
* a row the sheet marks ยกเลิก that was sent before is cancelled in OpenMES; a row the sheet marks done
  (พร้อมส่ง / สำเร็จ) is left to the floor - OpenMES has no "complete" call for the ERP;
* ``external_system`` = ``kg-sheet`` and no ``fg_warehouse``: services/openmes-bridge never posts these to OpenBoxes.

Site config ``kg_openmes``: {"url": "http://kgarden-openmes", "api_key": "omk_..."}  (scopes erp:orders:import,
erp:masterdata:write, erp:masterdata:read). Lines per tab: KG Production Sheet ``openmes_lines`` (JSON), default
below. ``kg_openboxes`` as for the warehouse dashboard (kgarden.kpi.warehouse).
"""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from urllib.parse import quote

import frappe
import requests
from frappe.utils import flt, getdate, nowdate

SETTINGS = "KG Production Sheet"
ROW = "KG Sheet Row"
SOURCE = "kg-sheet"
DEFAULT_LINES = {  # order tab -> (OpenMES line code, product name)
	"ลำดับการสั่งผลิต แผงรั้วตะแกรง": "FENCE",
	"ลำดับการสั่งผลิต ประตูรั้ว": "GATE",
	"ลำดับการสั่งผลิต เสาเข็มเหล็ก": "PILE",
}


def lines() -> dict[str, str]:
	raw = frappe.db.get_single_value(SETTINGS, "openmes_lines")
	return json.loads(raw) if raw else DEFAULT_LINES


def product_code(line: str) -> str:
	return f"SHEET-{line}"


# --------------------------------------------------------------------------------------- order keys

def order_rows() -> list[dict]:
	"""Every order-tab row with its OpenMES order number (or None) and line, in sheet order."""
	by_tab = lines()
	rows = frappe.get_all(ROW, filters={"kind": "order"}, order_by="tab, row_no", limit_page_length=0,
	                      fields=["tab", "row_no", "doc_no", "customer", "job_owner", "category", "item_name", "qty",
	                              "status", "is_open", "order_date", "due_date", "new_due_date", "problem", "remark"])
	seen, count = defaultdict(int), defaultdict(int)
	for r in rows:
		if r.doc_no:
			count[(r.tab, r.doc_no)] += 1
	for r in rows:
		r.line = by_tab.get(r.tab)
		r.order_no = None
		if r.line and r.doc_no:
			seen[(r.tab, r.doc_no)] += 1
			doc = re.sub(r"\s+", "", r.doc_no)
			r.order_no = f"{r.line}-{doc}" + (f"-{seen[(r.tab, r.doc_no)]}" if count[(r.tab, r.doc_no)] > 1 else "")
		r.cancelled = any("ยกเลิก" in str(r.get(f) or "") for f in ("status", "remark"))
	return rows


def payload(r) -> dict:
	due = r.new_due_date or r.due_date
	text = r.item_name if not r.category else f"[{r.category}] {r.item_name}"
	return {
		"order_no": r.order_no, "line_code": r.line, "product_type_code": product_code(r.line),
		"planned_qty": flt(r.qty), "due_date": str(getdate(due)) if due else None,
		"description": text[:2000], "customer_name": (r.customer or "")[:255] or None,
		"customer_order_no": (r.doc_no or "")[:100], "external_system": SOURCE, "external_ref": r.order_no,
		"extra_data": {"sheet_tab": r.tab, "sheet_row": r.row_no, "job_owner": r.job_owner or None,
		               "sheet_status": r.status or None, "problem": r.problem or None,
		               "ordered": str(r.order_date) if r.order_date else None},
	}


def digest(p: dict) -> str:
	return hashlib.sha1(json.dumps(p, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


# ------------------------------------------------------------------------------------------- OpenMES

class OpenMES:
	def __init__(self):
		conf = frappe.conf.get("kg_openmes") or {}
		if not conf.get("url") or not conf.get("api_key"):
			raise RuntimeError("site config kg_openmes (url, api_key) is not set")
		self.base = conf["url"].rstrip("/") + "/api/v1/erp"
		self.headers = {"Authorization": f"Bearer {conf['api_key']}", "Accept": "application/json"}

	def call(self, method: str, path: str, body=None, ok=(200, 207)):
		r = requests.request(method, self.base + path, json=body, headers=self.headers, timeout=60)
		if r.status_code not in ok:
			raise RuntimeError(f"OpenMES {r.status_code} on {path}: {r.text[:300]}")
		return r.status_code, (r.json() if r.content else {})


def push_openmes(dry_run: int = 0) -> dict:
	"""Send the sheet's open orders to OpenMES. ``dry_run`` returns what would be sent and sends nothing."""
	s = frappe.get_single(SETTINGS)
	if not dry_run and not s.openmes_enabled:
		return {"skipped": "OpenMES sending is off (KG Production Sheet)"}
	sent = json.loads(s.openmes_sent or "{}")        # order_no -> digest last accepted by OpenMES
	rows = order_rows()
	no_key = [f"{r.tab} แถว {r.row_no}" for r in rows if r.is_open and r.line and not r.order_no]
	opened = [r for r in rows if r.is_open and r.order_no]
	todo = [(r, p) for r in opened if (p := payload(r)) and sent.get(r.order_no) != digest(p)]
	to_cancel = [r for r in rows if r.order_no and r.cancelled and r.order_no in sent and sent[r.order_no] != "cancelled"]
	products = sorted({r.line for r in opened})
	result = {"open": len(opened), "send": len(todo), "cancel": [r.order_no for r in to_cancel], "no_doc_no": no_key,
	          "lines": products}
	if dry_run:
		result["payload"] = [p for _, p in todo]
		return result

	mes = OpenMES()
	if products:
		names = {v: k.replace("ลำดับการสั่งผลิต ", "") for k, v in lines().items()}
		mes.call("POST", "/products/import", {"products": [
			{"code": product_code(l), "name": f"{names.get(l, l)} (ตามชีต)", "unit_of_measure": "pcs"} for l in products],
			"create_default_template": True, "default_step_name": "ผลิต"})
	errors = []
	for i in range(0, len(todo), 100):
		batch = todo[i:i + 100]
		_, body = mes.call("POST", "/work-orders/import", {"strategy": "update_or_create", "orders": [p for _, p in batch]})
		data = body.get("data") or {}
		bad = {int(e.get("row") or 0) for e in data.get("errors") or []}   # 1-based place in this batch
		for n, (r, p) in enumerate(batch, 1):
			if n not in bad:
				sent[r.order_no] = digest(p)
		errors += [f"{batch[int(e['row']) - 1][0].order_no if 0 < int(e.get('row') or 0) <= len(batch) else '?'}: "
		           f"{e.get('message')}" for e in data.get("errors") or []]
	for r in to_cancel:
		st, body = mes.call("POST", f"/work-orders/{quote(r.order_no, safe='')}/cancel?by=order_no", {},
		                    ok=(200, 202, 404, 409, 422, 429))
		if st == 429:
			break
		if st in (200, 202, 404, 409):
			sent[r.order_no] = "cancelled"
	frappe.db.set_single_value(SETTINGS, {"openmes_sent": json.dumps(sent, ensure_ascii=False),
	                                      "openmes_error": "; ".join(errors)[:1000]})
	frappe.db.commit()
	result["errors"] = errors
	return result


def after_sync() -> None:
	"""Called by kgarden.production_sheet.sync after a good sync: hand the rows on to the modules."""
	try:
		push_openmes()
	except Exception as e:
		frappe.db.rollback()
		frappe.db.set_single_value(SETTINGS, "openmes_error", (str(e).splitlines() or [""])[0][:300])
		frappe.db.commit()
		frappe.log_error(title="KG Production Sheet -> OpenMES", message=frappe.get_traceback())


# ----------------------------------------------------------------------------------------- OpenBoxes

def norm(text: str) -> str:
	return re.sub(r"[\s.]+", "", (text or "").lower())


def openboxes_compare() -> dict:
	"""Stock-tab items next to OpenBoxes' on-hand (all depots), matched by item code, else by name. Read only."""
	from kgarden.kpi.warehouse import OpenBoxes

	stock = frappe.get_all(ROW, filters={"kind": "stock"}, order_by="tab, row_no", limit_page_length=0,
	                       fields=["tab", "section", "item_code", "item_name", "on_hand"])
	ob = OpenBoxes()
	products = ob.all("product")
	by_code = {norm(p.get("productCode")): p["id"] for p in products if p.get("productCode")}
	by_name = {norm(p.get("name")): p["id"] for p in products if p.get("name")}
	on_hand = defaultdict(float)
	for a in ob.all("productAvailability"):
		on_hand[(a.get("product") or {}).get("id")] += flt(a.get("quantityOnHand"))
	rows, same, differ, missing = [], 0, 0, 0
	for r in stock:
		pid = by_code.get(norm(r.item_code)) if r.item_code else None
		pid = pid or by_name.get(norm(r.item_name))
		if not pid:
			missing += 1
			rows.append([r.tab, r.item_name, f"{r.on_hand:,.0f}", "", "ไม่พบใน OpenBoxes"])
			continue
		qty = on_hand.get(pid, 0.0)
		if abs(qty - flt(r.on_hand)) < 0.5:
			same += 1
			continue
		differ += 1
		rows.append([r.tab, r.item_name, f"{r.on_hand:,.0f}", f"{qty:,.0f}", "ไม่ตรงกัน"])
	rows.sort(key=lambda x: x[4] != "ไม่ตรงกัน")
	return {"items": len(stock), "same": same, "differ": differ, "missing": missing, "products": len(products), "rows": rows}


# ------------------------------------------------------------------------------------------- Planner

def ifc_text(s: str) -> str:
	"""IFC STEP string: ' doubled, non-ASCII as \\X2\\ hex (UTF-16) \\X0\\."""
	out, buf = [], []
	for ch in s:
		if ord(ch) < 128 and ch not in "\\":
			if buf:
				out.append("\\X2\\" + "".join(f"{ord(c):04X}" for c in buf) + "\\X0\\")
				buf = []
			out.append("''" if ch == "'" else ch)
		else:
			buf.append(ch)
	if buf:
		out.append("\\X2\\" + "".join(f"{ord(c):04X}" for c in buf) + "\\X0\\")
	return "'" + "".join(out) + "'"


def guid(seed: str) -> str:
	"""A stable 22-character IFC GlobalId from a text (base64 alphabet of IFC)."""
	chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
	n = int(hashlib.md5(seed.encode()).hexdigest(), 16)
	out = [chars[(n >> 2) & 3]]
	for i in range(21):
		out.append(chars[(n >> (6 * (20 - i))) & 63])
	return "".join(out)


def planner_ifc() -> str:
	"""The sheet's open orders as an IFC 4.3 work schedule: one summary task per tab, one task per order from its
	order date to its due date (new due date when set). An order with no due date gets 14 days and says so."""
	today = getdate(nowdate())
	rows = [r for r in order_rows() if r.is_open]
	lines_out, n = [], [0]

	def add(entity: str) -> str:
		n[0] += 1
		lines_out.append(f"#{n[0]}={entity};")
		return f"#{n[0]}"

	def iso(d: date, end: bool = False) -> str:
		return f"'{d.isoformat()}T{'17' if end else '08'}:00:00'"   # a task runs at least the working day

	person = add("IFCPERSON($,'K Garden',$,$,$,$,$,$)")
	org = add("IFCORGANIZATION($,'K Garden & Fence',$,$,$)")
	po = add(f"IFCPERSONANDORGANIZATION({person},{org},$)")
	app = add(f"IFCAPPLICATION({org},'1','kgarden production sheet','kgarden')")
	owner = add(f"IFCOWNERHISTORY({po},{app},$,.NOCHANGE.,$,$,$,0)")
	project = add(f"IFCPROJECT('{guid('kg-sheet-project')}',{owner},{ifc_text('แผนการผลิต (ตามชีต)')},$,$,$,$,$,$)")
	start_all = min([getdate(r.order_date) for r in rows if r.order_date] or [today])
	sched = add(f"IFCWORKSCHEDULE('{guid('kg-sheet-schedule')}',{owner},{ifc_text('ใบสั่งผลิตที่ยังไม่เสร็จ')},$,$,$,"
	            f"'{today.isoformat()}T00:00:00',$,$,$,$,{iso(start_all)},$,.PLANNED.)")
	add(f"IFCRELDECLARES('{guid('kg-sheet-declares')}',{owner},$,$,{project},({sched}))")
	tops = []
	for tab in dict.fromkeys(r.tab for r in rows):
		tab_rows = [r for r in rows if r.tab == tab]
		kids = []
		for r in tab_rows:
			start = getdate(r.order_date) if r.order_date else today
			due = r.new_due_date or r.due_date
			finish = getdate(due) if due else start + timedelta(days=14)
			if finish < start:
				finish = start
			name = f"{r.doc_no or ''} {r.customer or ''} · {r.item_name}".strip()
			note = f"จำนวน {flt(r.qty):,.0f}" + ("" if due else " · ไม่มีกำหนดเสร็จในชีต (ใส่ 14 วัน)") + (
				f" · {r.status}" if r.status else "") + (f" · {r.problem}" if r.problem else "")
			tt = add(f"IFCTASKTIME($,$,$,.WORKTIME.,$,{iso(start)},{iso(finish, end=True)},$,$,$,$,$,$,$,$,$,$,$,$,$)")
			kids.append(add(f"IFCTASK('{guid('kg-sheet-' + (r.order_no or f'{tab}-{r.row_no}'))}',{owner},{ifc_text(name[:250])},"
			                f"{ifc_text(note)},$,{ifc_text(r.order_no or '')},$,$,$,.F.,$,{tt},.CONSTRUCTION.)"))
		top = add(f"IFCTASK('{guid('kg-sheet-tab-' + tab)}',{owner},{ifc_text(tab.replace('ลำดับการสั่งผลิต ', ''))},$,$,$,$,$,$,.F.,$,$,.NOTDEFINED.)")
		add(f"IFCRELNESTS('{guid('kg-sheet-nest-' + tab)}',{owner},$,$,{top},({','.join(kids)}))")
		tops.append(top)
	if tops:
		add(f"IFCRELASSIGNSTOCONTROL('{guid('kg-sheet-assign')}',{owner},$,$,({','.join(tops)}),$,{sched})")
	head = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition [ReferenceView]'),'2;1');\n"
	        f"FILE_NAME('kg-production-sheet.ifc','{today.isoformat()}T00:00:00',(''),(''),'kgarden','kgarden','');\n"
	        "FILE_SCHEMA(('IFC4X3_ADD2'));\nENDSEC;\nDATA;\n")
	return head + "\n".join(lines_out) + "\nENDSEC;\nEND-ISO-10303-21;\n"
