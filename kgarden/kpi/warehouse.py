"""Warehouse dashboard (/kpi/warehouse): the four warehouse KPIs, per depot.

| KPI (period)                      | Source    | Formula |
|-----------------------------------|-----------|---------|
| Stock accuracy (weekly)           | OpenBoxes | first counts of cycle-count lines in the last 7 days whose counted qty equals the system qty, ÷ lines counted |
| Stock shortage (weekly)           | OpenBoxes | products with a minimum set for the depot whose on-hand is below it (0 = out of stock) |
| Inventory turnover (monthly)      | ERPNext   | value issued in the last 30 days × 12 ÷ average stock value (now and 30 days ago); transfers excluded |
| Dead stock (monthly)              | ERPNext   | stock value of items with no stock movement in the depot for 90 days, ÷ the depot's stock value |

Every Monday 06:00 ``take_snapshot`` stores each KPI per depot (and for all depots) in KG KPI Snapshot;
the page shows the last 12 weeks and the change against the previous snapshot.

OpenBoxes owns the work on the floor (counts, minimums, on-hand); ERPNext holds the values (its mirrored
stock ledger, posted by services/openboxes-bridge). A depot is the ERPNext warehouse "<depot> - <abbr>".

Site config ``kg_openboxes``: {"url": ".../openboxes", "username": ..., "password": ...} (a service account
in OpenBoxes' KG_LOCAL_LOGIN_USERS; read-only use). Results are cached for 5 minutes.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone

import frappe
import requests
from frappe.utils import add_days, flt, get_datetime, getdate, now_datetime, nowdate

from kgarden.access.user import app_access

CACHE_SECONDS = 300
DEPARTMENT = "Warehouse"
HISTORY_WEEKS = 12
KPI_KEYS = ("accuracy", "shortage", "turnover", "dead")
OPENBOXES_APP = "OPENBOXES"

# Starting thresholds; tune them with the warehouse team.
ACCURACY_GOOD, ACCURACY_WATCH = 98.0, 95.0          # % of counted lines that matched
TURNOVER_GOOD, TURNOVER_WATCH = 4.0, 2.0            # times a year
DEAD_GOOD, DEAD_WATCH = 5.0, 15.0                   # % of stock value
DEAD_DAYS = 90


# --------------------------------------------------------------------------------------------- access

def allowed_warehouses(user: str) -> list[str] | None:
	"""ERPNext warehouses the person may see: None = every depot. Raises if they may not see any."""
	if user == "Administrator" or "System Manager" in frappe.get_roles(user):
		return None
	access = app_access(user, OPENBOXES_APP)
	if not access.get("granted"):
		frappe.throw("ไม่มีสิทธิ์ดู Dashboard คลังสินค้า (ต้องมีสิทธิ์เข้าใช้ OpenBoxes)", frappe.PermissionError)
	return access.get("scopes") or None


# ------------------------------------------------------------------------------------------ OpenBoxes

class OpenBoxes:
	def __init__(self):
		conf = frappe.conf.get("kg_openboxes") or {}
		if not conf.get("url"):
			raise RuntimeError("site config kg_openboxes is not set")
		self.url = conf["url"].rstrip("/")
		self.s = requests.Session()
		r = self.s.post(f"{self.url}/api/login", json={"username": conf.get("username"), "password": conf.get("password")}, timeout=20)
		if r.status_code != 200:
			raise RuntimeError(f"OpenBoxes refused the dashboard's sign-in ({r.status_code})")

	def get(self, path: str):
		r = self.s.get(self.url + path, headers={"Accept": "application/json"}, timeout=60, allow_redirects=False)
		if r.status_code != 200:
			raise RuntimeError(f"OpenBoxes {r.status_code} on {path.split('?')[0]}")
		return r.json().get("data")

	def all(self, resource: str, sort: str | None = None, order: str = "desc", stop=None, page: int = 500) -> list[dict]:
		rows, offset = [], 0
		while True:
			q = f"max={page}&offset={offset}" + (f"&sort={sort}&order={order}" if sort else "")
			batch = self.get(f"/api/generic/{resource}?{q}") or []
			for row in batch:
				if stop and stop(row):
					return rows
				rows.append(row)
			if len(batch) < page:
				return rows
			offset += page


def _openboxes_facts(since_utc: datetime) -> dict:
	ob = OpenBoxes()
	depots = [l for l in (ob.get("/api/locations?locationTypeCode=DEPOT&max=200") or [])
	          if (l.get("locationType") or {}).get("locationTypeCode") == "DEPOT" and l.get("active") is not False]
	depot_ids = {d["id"]: d["name"] for d in depots}

	products = {p["id"]: {"code": p.get("productCode"), "name": p.get("name"), "unit": p.get("unitOfMeasure")}
	            for p in ob.all("product")}

	on_hand: dict[tuple[str, str], float] = defaultdict(float)       # (depot id, product id) -> qty
	for a in ob.all("productAvailability"):
		loc = (a.get("location") or {}).get("id")
		if loc in depot_ids:
			on_hand[(loc, (a.get("product") or {}).get("id"))] += flt(a.get("quantityOnHand"))

	inventory_depot: dict[str, str] = {}
	levels = []
	for lv in ob.all("inventoryLevel"):
		inv = (lv.get("inventory") or {}).get("id")
		if inv and inv not in inventory_depot:
			inventory_depot[inv] = ((ob.get(f"/api/generic/inventory/{inv}") or {}).get("warehouse") or {}).get("id")
		depot = inventory_depot.get(inv)
		if depot in depot_ids and lv.get("minQuantity") is not None:
			levels.append({"depot": depot, "product": (lv.get("product") or {}).get("id"),
			               "min": flt(lv.get("minQuantity")), "reorder": flt(lv.get("reorderQuantity"))})

	since = since_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
	counts = [c for c in ob.all("cycleCountItem", sort="dateCounted", order="desc",
	                            stop=lambda c: (c.get("dateCounted") or "") < since)
	          if c.get("dateCounted") and c.get("quantityCounted") is not None and not c.get("countIndex")]
	return {"depots": depot_ids, "products": products, "on_hand": on_hand, "levels": levels, "counts": counts}


# -------------------------------------------------------------------------------------------- ERPNext

def _erpnext_facts(warehouses: list[str]) -> dict:
	today = getdate(nowdate())
	d30, d90, d7 = add_days(today, -30), add_days(today, -DEAD_DAYS), add_days(today, -7)
	if not warehouses:
		return {"bins": [], "issued_30": {}, "change_30": {}, "last_move": {}, "adjust": {}}
	bins = frappe.get_all("Bin", filters={"warehouse": ["in", warehouses], "actual_qty": [">", 0]},
	                      fields=["item_code", "warehouse", "actual_qty", "stock_value"])
	# Stock issued (out of the depot) in 30 days, by value; moves between depots are not consumption.
	issued = frappe.db.sql("""
		select sle.warehouse, sum(-sle.stock_value_difference)
		from `tabStock Ledger Entry` sle
		left join `tabStock Entry` se on sle.voucher_type = 'Stock Entry' and se.name = sle.voucher_no
		where sle.is_cancelled = 0 and sle.actual_qty < 0 and sle.posting_date >= %(d30)s
		  and sle.warehouse in %(wh)s and coalesce(se.purpose, '') <> 'Material Transfer'
		group by sle.warehouse""", {"d30": d30, "wh": tuple(warehouses)})
	change = frappe.db.sql("""
		select warehouse, sum(stock_value_difference) from `tabStock Ledger Entry`
		where is_cancelled = 0 and posting_date >= %(d30)s and warehouse in %(wh)s
		group by warehouse""", {"d30": d30, "wh": tuple(warehouses)})
	last = frappe.db.sql("""
		select item_code, warehouse, max(posting_date) from `tabStock Ledger Entry`
		where is_cancelled = 0 and warehouse in %(wh)s group by item_code, warehouse""", {"wh": tuple(warehouses)})
	# Count corrections the bridge posted from OpenBoxes in 7 days (Adjustment transactions).
	adjust = frappe.db.sql("""
		select coalesce(d.t_warehouse, d.s_warehouse), count(distinct se.name), sum(abs(d.amount))
		from `tabStock Entry` se join `tabStock Entry Detail` d on d.parent = se.name
		where se.docstatus = 1 and se.kg_idempotency_key like 'openboxes-txn-%%' and se.remarks like '%%(Adjustment%%'
		  and se.remarks not like '%%: openmes-%%'  -- production (OpenMES) receipts are not count corrections
		  and se.posting_date >= %(d7)s and coalesce(d.t_warehouse, d.s_warehouse) in %(wh)s
		group by coalesce(d.t_warehouse, d.s_warehouse)""", {"d7": d7, "wh": tuple(warehouses)})
	return {
		"bins": bins,
		"issued_30": {w: flt(v) for w, v in issued},
		"change_30": {w: flt(v) for w, v in change},
		"last_move": {(i, w): getdate(d) for i, w, d in last},
		"adjust": {w: (int(n), flt(v)) for w, n, v in adjust},
		"d90": d90,
	}


# ---------------------------------------------------------------------------------------------- KPIs

def _status(value, good, watch, higher_is_better=True) -> str:
	if value is None:
		return "none"
	if higher_is_better:
		return "good" if value >= good else "watch" if value >= watch else "bad"
	return "good" if value <= good else "watch" if value <= watch else "bad"


def _kpis(chosen: list[dict], ob: dict | None, erp: dict, abbr: str, item_names: dict) -> tuple[dict, list, float]:
	"""The four KPIs for a set of depots, from facts fetched once. Returns (kpis, todo, stock value)."""
	wh = [d["warehouse"] for d in chosen]
	whs = set(wh)
	chosen_ids = {i for i, n in (ob["depots"].items() if ob else []) if n in {d["name"] for d in chosen}}
	bins = [b for b in erp["bins"] if b.warehouse in whs]
	todo = []

	# 1. Stock accuracy (OpenBoxes cycle counts, 7 days)
	accuracy = {"status": "none", "value": None, "counted": 0, "matched": 0, "mismatches": []}
	if ob:
		rows = [c for c in ob["counts"] if (c.get("facility") or {}).get("id") in chosen_ids]
		matched = [c for c in rows if flt(c["quantityCounted"]) == flt(c.get("quantityOnHand"))]
		accuracy.update(counted=len(rows), matched=len(matched))
		if rows:
			accuracy["value"] = round(100.0 * len(matched) / len(rows), 1)
			accuracy["status"] = _status(accuracy["value"], ACCURACY_GOOD, ACCURACY_WATCH)
			for c in rows:
				if flt(c["quantityCounted"]) != flt(c.get("quantityOnHand")):
					p = ob["products"].get((c.get("product") or {}).get("id"), {})
					accuracy["mismatches"].append({"code": p.get("code"), "name": p.get("name"),
					                               "system": flt(c.get("quantityOnHand")), "counted": flt(c["quantityCounted"]),
					                               "unit": p.get("unit"), "depot": ob["depots"].get((c.get("facility") or {}).get("id"))})
	accuracy["adjustments"] = {"count": sum(erp["adjust"].get(w, (0, 0))[0] for w in wh),
	                           "value": round(sum(erp["adjust"].get(w, (0, 0))[1] for w in wh), 2)}
	if accuracy["status"] in ("watch", "bad"):
		todo.append({"status": accuracy["status"], "kpi": "accuracy", "title": "นับไม่ตรงกับระบบ",
		             "text": f"นับตรง {accuracy['matched']} จาก {accuracy['counted']} รายการ ({accuracy['value']}%) ตรวจรายการที่นับไม่ตรง"})

	# 2. Stock shortage (OpenBoxes minimums vs on-hand)
	shortage = {"status": "none", "value": None, "stockout": 0, "with_min": 0, "items": []}
	if ob:
		lv = [l for l in ob["levels"] if l["depot"] in chosen_ids]
		shortage["with_min"] = len(lv)
		for l in lv:
			qty = ob["on_hand"].get((l["depot"], l["product"]), 0.0)
			if qty < l["min"]:
				p = ob["products"].get(l["product"], {})
				shortage["items"].append({"code": p.get("code"), "name": p.get("name"), "unit": p.get("unit"),
				                          "on_hand": qty, "min": l["min"], "depot": ob["depots"].get(l["depot"])})
		shortage["items"].sort(key=lambda i: (i["on_hand"] > 0, i["on_hand"] / (i["min"] or 1)))
		shortage["stockout"] = sum(1 for i in shortage["items"] if i["on_hand"] <= 0)
		if lv:
			shortage["value"] = len(shortage["items"])
			shortage["status"] = "good" if not shortage["items"] else "bad" if shortage["stockout"] else "watch"
			if shortage["status"] in ("watch", "bad"):
				todo.append({"status": shortage["status"], "kpi": "shortage", "title": "สินค้าต่ำกว่าขั้นต่ำ",
				             "text": f"ต่ำกว่าขั้นต่ำ {len(shortage['items'])} รายการ" + (f" หมดคลัง {shortage['stockout']} รายการ สั่งเติมด่วน" if shortage["stockout"] else "")})

	# 3. Inventory turnover (ERPNext values, 30 days, annualised)
	value_now = sum(flt(b.stock_value) for b in bins)
	value_30 = value_now - sum(erp["change_30"].get(w, 0.0) for w in wh)
	avg = (value_now + max(value_30, 0.0)) / 2
	issued = sum(erp["issued_30"].get(w, 0.0) for w in wh)
	turnover = {"value": None, "status": "none", "issued_30": round(issued, 2), "avg_value": round(avg, 2), "days": None}
	if avg > 0:
		turnover["value"] = round(issued * 12 / avg, 2)
		turnover["days"] = round(365 / turnover["value"]) if turnover["value"] else None
		turnover["status"] = _status(turnover["value"], TURNOVER_GOOD, TURNOVER_WATCH)
		if turnover["status"] in ("watch", "bad"):
			todo.append({"status": turnover["status"], "kpi": "turnover", "title": "สต็อกหมุนช้า",
			             "text": f"{turnover['value']} รอบ/ปี" + (f" ของอยู่ในคลังเฉลี่ย {turnover['days']} วัน" if turnover["days"] else " ไม่มีการเบิกใช้ใน 30 วัน")})

	# 4. Dead stock (ERPNext: no movement for 90 days)
	dead_items = []
	for b in bins:
		last = erp["last_move"].get((b.item_code, b.warehouse))
		if last and last < erp.get("d90", getdate(nowdate())):
			dead_items.append({"code": b.item_code, "name": item_names.get(b.item_code), "qty": flt(b.actual_qty),
			                   "value": round(flt(b.stock_value), 2), "last_move": str(last),
			                   "depot": b.warehouse.rsplit(f" - {abbr}", 1)[0]})
	dead_items.sort(key=lambda i: -i["value"])
	dead_value = sum(i["value"] for i in dead_items)
	dead = {"value": None, "status": "none", "items": dead_items[:15], "count": len(dead_items), "amount": round(dead_value, 2)}
	if value_now > 0:
		dead["value"] = round(100.0 * dead_value / value_now, 1)
		dead["status"] = _status(dead["value"], DEAD_GOOD, DEAD_WATCH, higher_is_better=False)
		if dead_items and dead["status"] in ("watch", "bad"):
			todo.append({"status": dead["status"], "kpi": "dead", "title": "สต็อกค้างนาน",
			             "text": f"{len(dead_items)} รายการไม่เคลื่อนไหวเกิน {DEAD_DAYS} วัน มูลค่า ฿{dead_value:,.0f}"})
	return {"accuracy": accuracy, "shortage": shortage, "turnover": turnover, "dead": dead}, todo, value_now


def compute(selected: str | None, allowed: list[str] | None) -> dict:
	errors = []
	abbr = frappe.db.get_value("Company", frappe.defaults.get_global_default("company") or "K Garden", "abbr") or "KG"
	since = datetime.now(timezone.utc) - timedelta(days=7)
	try:
		ob = _openboxes_facts(since)
	except Exception as e:  # the ERPNext half still works without OpenBoxes
		# The technical reason goes to the Error Log; people get what it means for the page.
		frappe.log_error("K Garden warehouse dashboard: OpenBoxes", frappe.get_traceback())
		errors.append("ติดต่อ OpenBoxes ไม่ได้ตอนนี้ — ความแม่นยำสต็อกและของขาดจึงยังแสดงไม่ได้ "
		              "(มูลค่า การหมุนเวียน และสต็อกค้างนานมาจาก ERPNext ตามปกติ) หากเกิน 10 นาทีแจ้งผู้ดูแลระบบ")
		ob = None

	# Depots: OpenBoxes' active depots that have an ERPNext warehouse, limited to the person's scope.
	if ob:
		names = sorted(ob["depots"].values())
	else:
		names = sorted(w[: -len(f" - {abbr}")] for w in frappe.get_all("Warehouse", filters={"name": ["like", f"โกดัง% - {abbr}"]}, pluck="name"))
	depots = [{"name": n, "warehouse": f"{n} - {abbr}"} for n in names if frappe.db.exists("Warehouse", f"{n} - {abbr}")]
	if allowed is not None:
		depots = [d for d in depots if d["warehouse"] in allowed]
	if selected:
		chosen = [d for d in depots if d["name"] == selected]
		if not chosen:
			frappe.throw("ไม่มีสิทธิ์ดูคลังนี้", frappe.PermissionError)
	else:
		chosen = depots

	# Facts once for every depot the person may see; each scope is a filter over them.
	erp = _erpnext_facts([d["warehouse"] for d in depots])
	item_names = dict(frappe.get_all("Item", filters={"name": ["in", list({b.item_code for b in erp["bins"]}) or [""]]},
	                                 fields=["name", "item_name"], as_list=True))
	kpis, todo, value_now = _kpis(chosen, ob, erp, abbr, item_names)

	by_depot = []
	depot_todo = []
	for d in depots:
		k, t, v = _kpis([d], ob, erp, abbr, item_names)
		statuses = {key: k[key]["status"] for key in KPI_KEYS}
		by_depot.append({"name": d["name"], "stock_value": round(v, 2),
		                 "kpis": {key: {"value": k[key]["value"], "status": k[key]["status"]} for key in KPI_KEYS},
		                 "good": sum(1 for s in statuses.values() if s == "good"),
		                 "measured": sum(1 for s in statuses.values() if s != "none"),
		                 "bad": sum(1 for s in statuses.values() if s == "bad")})
		depot_todo += [dict(x, depot=d["name"]) for x in t]
	order = {"bad": 0, "watch": 1}
	# The "do first" list: per depot when looking at all of them (who has to act), else this depot's.
	todo = depot_todo if not selected else [dict(x, depot=selected) for x in todo]
	todo.sort(key=lambda t: order.get(t["status"], 2))

	history = _history(selected or "")
	last_bridge = frappe.db.get_value("Stock Entry", {"kg_idempotency_key": ["like", "openboxes-txn-%"], "docstatus": 1},
	                                  "creation", order_by="creation desc")
	return {
		"generated_at": str(now_datetime())[:19],
		"depots": depots,
		"selected": selected or "",
		"stock_value": round(value_now, 2),
		"kpis": kpis,
		"by_depot": by_depot,
		"todo": todo,
		"bridge_last": str(last_bridge)[:19] if last_bridge else None,
		"history": history,
		"errors": errors,
		"targets": {"accuracy": [ACCURACY_GOOD, ACCURACY_WATCH], "turnover": [TURNOVER_GOOD, TURNOVER_WATCH],
		            "dead": [DEAD_GOOD, DEAD_WATCH], "dead_days": DEAD_DAYS},
	}


@frappe.whitelist()
def get(depot: str | None = None, refresh: int = 0) -> dict:
	"""The dashboard's data for one depot ('' = every depot the person may see)."""
	allowed = allowed_warehouses(frappe.session.user)
	key = f"kg_kpi_warehouse:{','.join(sorted(allowed)) if allowed is not None else '*'}:{depot or ''}"
	if not int(refresh or 0):
		cached = frappe.cache().get_value(key)
		if cached:
			return cached
	data = compute(depot or None, allowed)
	# A result with an error is kept only briefly, so the page recovers soon after OpenBoxes does.
	frappe.cache().set_value(key, data, expires_in_sec=30 if data["errors"] else CACHE_SECONDS)
	return data


# ------------------------------------------------------------------------------------------- history

def _history(scope: str) -> dict:
	"""Last HISTORY_WEEKS snapshots per KPI for one scope (oldest first)."""
	rows = frappe.get_all("KG KPI Snapshot", filters={"department": DEPARTMENT, "scope": scope or ""},
	                      fields=["kpi", "snapshot_date", "value", "status"], order_by="snapshot_date desc",
	                      limit_page_length=HISTORY_WEEKS * len(KPI_KEYS) * 2)
	out: dict[str, list] = {k: [] for k in KPI_KEYS}
	for r in rows:
		if r.kpi in out and len(out[r.kpi]) < HISTORY_WEEKS:
			out[r.kpi].append({"date": str(r.snapshot_date), "value": r.value, "status": r.status})
	return {k: list(reversed(v)) for k, v in out.items()}


def _snapshot_value(key: str, kpi: dict):
	return kpi.get("value")


def take_snapshot(on_date: str | None = None) -> str:
	"""Store this week's values: every depot and the whole warehouse. Idempotent per date (re-running
	the same day overwrites). Runs from the scheduler; can also be run by hand:
	bench --site <site> execute kgarden.kpi.warehouse.take_snapshot"""
	day = getdate(on_date or nowdate())
	data = compute(None, None)
	scopes = [("", data["kpis"])] + [(d["name"], d["kpis"]) for d in data["by_depot"]]
	written = 0
	for scope, kpis in scopes:
		for key in KPI_KEYS:
			kpi = kpis[key]
			if kpi.get("status") == "none":
				continue  # no data that week: a gap in the chart, not a zero
			detail = {k: v for k, v in kpi.items() if k not in ("items", "mismatches")}
			name = frappe.db.get_value("KG KPI Snapshot", {"department": DEPARTMENT, "kpi": key, "scope": scope, "snapshot_date": day})
			doc = frappe.get_doc("KG KPI Snapshot", name) if name else frappe.new_doc("KG KPI Snapshot")
			doc.update({"department": DEPARTMENT, "kpi": key, "scope": scope, "snapshot_date": day,
			            "value": _snapshot_value(key, kpi), "status": kpi["status"],
			            "detail": frappe.as_json(detail, indent=None)})
			doc.flags.ignore_permissions = True
			doc.save()
			written += 1
	frappe.db.commit()
	if data["errors"]:
		frappe.log_error("K Garden warehouse snapshot", "\n".join(data["errors"]))
	return f"{written} values stored for {day} ({len(scopes)} scopes)"


@frappe.whitelist()
def summary() -> dict:
	"""The home page's card for the warehouse: health (KPIs in target over every depot the person may see), stock
	value and the first things to do. The same data as the dashboard (get(), cached)."""
	d = get()
	statuses = [v["status"] for b in d["by_depot"] for v in b["kpis"].values()]
	n = {s: statuses.count(s) for s in ("good", "watch", "bad", "none")}
	return {
		"generated_at": d["generated_at"],
		"good": n["good"], "watch": n["watch"], "bad": n["bad"], "none": n["none"],
		"measured": n["good"] + n["watch"] + n["bad"],
		"facts": [f"มูลค่าสต็อก ฿{d['stock_value']:,.0f}", f"{len(d['by_depot'])} คลัง"],
		"todo": [{"status": t["status"], "title": t["title"], "where": t.get("depot") or "", "text": t.get("text") or ""}
		         for t in d["todo"][:3]],
		"errors": d["errors"],
	}
