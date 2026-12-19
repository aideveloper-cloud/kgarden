"""K Garden apps, their roles and their OAuth Clients (sign-in through ERPNext).

Idempotent; runs after migrate. Redirect URIs and addresses start as the local development ones;
deploy.provision sets the deployed ones, and this never overwrites them.
"""

import frappe

from kgarden.k_garden.doctype.kg_app.kg_app import SUPER_ADMIN_ROLE, ensure_role
from kgarden.access.api import SERVICE_ROLE

APPS = [
	{
		"app_code": "ERPNEXT",
		"app_name": "ERPNext (บัญชี / จัดซื้อ / วางแผน)",
		"is_desk": 1,
		"roles": [
			("accounting", "บัญชี", "Accounts User"),
			("accounting_manager", "ผู้จัดการบัญชี", "Accounts User, Accounts Manager"),
			("purchasing", "จัดซื้อ", "Purchase User"),
			("stock", "คลังสินค้า", "Stock User"),
			("manufacturing", "วางแผนผลิต", "Manufacturing User, Stock User"),
			("manager", "ผู้บริหาร", "Accounts Manager, Purchase Manager, Stock Manager, Manufacturing Manager"),
		],
	},
	{
		"app_code": "WMS",
		"app_name": "WMS คลังวัตถุดิบ (production-pos)",
		# not part of the platform yet (warehouse work runs in OpenBoxes): a new site starts with it switched off
		"enabled": 0,
		"scope_doctype": "Warehouse",
		"redirect": "http://127.0.0.1:8300/auth/kgarden/callback",
		"base_url": "http://127.0.0.1:8300",
		"roles": [("operator", "พนักงานคลัง", ""), ("supervisor", "หัวหน้าคลัง", ""), ("admin", "ผู้ดูแล WMS", "")],
	},
	{
		"app_code": "CERP",
		"app_name": "KGF-Construction ก่อสร้าง",
		"scope_doctype": "Project",
		"redirect": "http://127.0.0.1:5173/auth/oidc/callback",  # ConstructionERP's own OIDC callback route
		"token_auth": "Client Secret Post",  # ConstructionERP sends the secret in the form body
		"base_url": "http://127.0.0.1:5173",
		"roles": [
			("viewer", "ดูอย่างเดียว", ""),
			("purchaser", "จัดซื้อ", ""),
			("approver", "ผู้อนุมัติ", ""),
			("project_manager", "ผู้จัดการโครงการ", ""),
			("accountant", "บัญชี", ""),
			("admin", "ผู้ดูแลระบบก่อสร้าง", ""),
		],
	},
	# Platform plan apps (sign-in through Keycloak, so no OAuth client here). Role and scope still come
	# from the User form; sync/access_sync.py in kgarden-platform carries them to Keycloak and the app.
	{
		"app_code": "OPENBOXES",
		"app_name": "KGF-Warehouse คลังสินค้า",
		"scope_doctype": "Warehouse",
		"roles": [("operator", "พนักงานคลัง", ""), ("supervisor", "หัวหน้าคลัง", ""), ("admin", "ผู้ดูแลระบบคลัง", "")],
	},
	{
		# Production (replaced Carbon on 2026-11-30): sign-in through Keycloak, accounts by the access sync
		"app_code": "OPENMES",
		"app_name": "KGF-Production การผลิต",
		"roles": [("operator", "พนักงานผลิต", ""), ("supervisor", "หัวหน้างานผลิต", ""), ("admin", "ผู้ดูแลระบบผลิต", "")],
	},
	{
		# KGF-CRM (Horilla CRM, added 2026-12-19): leads and deals. K Garden sign-in through Keycloak client
		# `crm` (poc/crm patch 0003; the role below becomes its user's role at sign-in); won deals become
		# Customers through kgarden-platform services/crm-bridge.
		"app_code": "CRM",
		"app_name": "KGF-CRM ลูกค้าสัมพันธ์",
		"base_url": "http://localhost:8031",
		"roles": [("sales", "พนักงานขาย", ""), ("sales_manager", "ผู้จัดการฝ่ายขาย", ""), ("admin", "ผู้ดูแลระบบ CRM", "")],
	},
	{
		# KGF-MRP (frePPLe Community, MIT, added 2026-12-19): production / material planning. Its own sign-in
		# for now; services/mrp-bridge in kgarden-platform copies items, BOMs, WOs, POs, SOs and stock into it
		# (read-only towards ERPNext).
		"app_code": "MRP",
		"app_name": "KGF-MRP วางแผนการผลิต",
		"base_url": "http://localhost:8032",
		"roles": [("viewer", "ดูแผนผลิต", ""), ("planner", "ผู้วางแผนผลิต", ""), ("admin", "ผู้ดูแลระบบ MRP", "")],
	},
	{
		# KGF-HR (Horilla HR, LGPL-2.1, added 2026-12-18): owner of employee records (byteHR import). K Garden
		# sign-in through Keycloak client `hrm` (poc/hrm patch 0003), for every employee; the tile shows to everyone
		# with a team (desktop.EVERYONE_APPS). Only admin matters as a role here: it makes a KGF-HR superuser;
		# HR staff rights are given inside KGF-HR. Employees go to ERPNext through services/hrm-bridge.
		"app_code": "HR",
		"app_name": "KGF-HR บุคคล",
		"base_url": "http://localhost:8030",
		"roles": [("employee", "พนักงาน", ""), ("admin", "ผู้ดูแลระบบ HR", "")],
	},
	{
		# KGF-Planner (Open Planner Studio), served inside ERPNext at /kgarden-planner: ERPNext's own sign-in,
		# so no OAuth client and nothing for the Keycloak sync
		"app_code": "PLANNER",
		"app_name": "KGF-Planner วางแผนโครงการ",
		"scope_doctype": "Project",
		"base_url": "/kgarden-planner",
		"roles": [("viewer", "ดูแผนงาน", ""), ("planner", "ผู้วางแผน", ""), ("admin", "ผู้ดูแลแผนงาน", "")],
	},
]


def ensure():
	ensure_role(SUPER_ADMIN_ROLE, desk_access=1)
	ensure_role(SERVICE_ROLE, desk_access=0)
	for spec in APPS:
		name = spec["app_code"]
		doc = frappe.get_doc("KG App", name) if frappe.db.exists("KG App", name) else frappe.new_doc("KG App")
		# keep the app's OAuth client when the shown name changes (it is looked up by name otherwise)
		linked = doc.get("oauth_client") if doc.get("oauth_client") and frappe.db.exists("OAuth Client", doc.oauth_client) else None
		client = linked or (_oauth_client(spec) if spec.get("redirect") else None)
		doc.update(
			{
				"app_code": name,
				"app_name": spec["app_name"],
				"is_desk": spec.get("is_desk", 0),
				"scope_doctype": spec.get("scope_doctype"),
				"oauth_client": client or doc.get("oauth_client"),
			}
		)
		if doc.is_new():
			doc.enabled = spec.get("enabled", 1)
		# The development address only seeds a new app: a deployed address (set by deploy.provision
		# or by hand) must survive every migrate.
		if not doc.base_url:
			doc.base_url = spec.get("base_url")
		have = {r.role_code: r for r in doc.roles}
		for code, label, erp_roles in spec["roles"]:
			if code in have:
				have[code].role_label = label  # shown names follow the code (e.g. the 2026-12-01 rebrand)
			else:
				doc.append("roles", {"role_code": code, "role_label": label, "erpnext_roles": erp_roles})
		doc.save(ignore_permissions=True)
	from kgarden.access.desktop import sync_desktop_icons

	sync_desktop_icons()
	frappe.db.commit()


def _oauth_client(spec) -> str:
	existing = frappe.db.get_value("OAuth Client", {"app_name": spec["app_name"]}, "name")
	if existing:
		return existing
	doc = frappe.get_doc(
		{
			"doctype": "OAuth Client",
			"app_name": spec["app_name"],
			"scopes": "openid all",
			"redirect_uris": spec["redirect"],
			"default_redirect_uri": spec["redirect"],
			"grant_type": "Authorization Code",
			"response_type": "Code",
			"skip_authorization": 1,  # company apps: no consent screen
			"token_endpoint_auth_method": spec.get("token_auth", "Client Secret Basic"),
		}
	).insert(ignore_permissions=True)
	return doc.name
