"""ERPNext side of the ConstructionERP integration (decided 2026-11-18; company changed 2026-12-01).

ConstructionERP keeps purchasing (PR -> PO -> approval); ERPNext books it in the company K Garden, with
the rest of K Garden (user decision 2026-12-01: construction is part of K Garden; ERPNext also refuses a
project of another company on a purchase order). The earlier separate company "KGF Construction" holds
test data only and is no longer used.
`ensure()` is idempotent: bench --site <site> execute kgarden.construction.setup.ensure
"""

import frappe

COMPANY = "K Garden"   # created by the K Garden setup; _company() only makes it on an empty site
ABBR = "KG"
ITEM_GROUP = "Construction Costs"

# One non-stock purchase item per ConstructionERP cost category; the PO line keeps its own text.
COST_ITEMS = {
	"CON-MATERIAL": "วัสดุก่อสร้าง (Material)",
	"CON-LABOR": "ค่าแรง (Labour)",
	"CON-SUBCONTRACT": "ผู้รับเหมาช่วง (Subcontract)",
	"CON-EQUIPMENT": "เครื่องจักร/อุปกรณ์ (Equipment)",
	"CON-OTHER": "ค่าใช้จ่ายอื่น (Other)",
}

# Thai WHT deducted when paying suppliers, owed to the Revenue Department (ภ.ง.ด.3 / 53).
WHT_ACCOUNT_NAME = "ภาษีหัก ณ ที่จ่ายค้างจ่าย"

API_USER = "cerp.integration@example.com"
API_ROLES = (
	"Purchase User",
	"Purchase Manager",
	"Purchase Master Manager",
	"Projects Manager",
	"Item Manager",
	"Accounts User",  # purchase invoices and payment entries
)


def ensure():
	_company()
	_wht_account()
	_item_group()
	for code, name in COST_ITEMS.items():
		_cost_item(code, name)
	_api_user()
	frappe.db.commit()
	print("company:", COMPANY, "| items:", ", ".join(COST_ITEMS), "| user:", API_USER)


def _company():
	if frappe.db.exists("Company", COMPANY):
		return
	frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": COMPANY,
			"abbr": ABBR,
			"country": "Thailand",
			"default_currency": "THB",
			"create_chart_of_accounts_based_on": "Standard Template",
			"chart_of_accounts": "Standard",
		}
	).insert()


def _wht_account():
	if frappe.db.exists("Account", {"account_name": WHT_ACCOUNT_NAME, "company": COMPANY}):
		return
	# the "Duties and Taxes" group: English chart, or the Thai chart's อากรและภาษี
	parent = frappe.db.get_value(
		"Account", {"account_name": ["in", ["Duties and Taxes", "อากรและภาษี"]], "company": COMPANY, "is_group": 1}
	)
	frappe.get_doc(
		{
			"doctype": "Account",
			"account_name": WHT_ACCOUNT_NAME,
			"parent_account": parent,
			"company": COMPANY,
			"account_type": "Tax",
			"root_type": "Liability",
		}
	).insert()


def _item_group():
	if not frappe.db.exists("Item Group", ITEM_GROUP):
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": ITEM_GROUP, "parent_item_group": "All Item Groups"}
		).insert()


def _cost_item(code, name):
	if frappe.db.exists("Item", code):
		return
	frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": code,
			"item_name": name,
			"item_group": ITEM_GROUP,
			"stock_uom": "Nos",
			"is_stock_item": 0,
			"is_purchase_item": 1,
			"is_sales_item": 0,
			"include_item_in_manufacturing": 0,
			"description": "ConstructionERP cost category, used for PO lines booked from ConstructionERP",
		}
	).insert()


def _api_user():
	if not frappe.db.exists("User", API_USER):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": API_USER,
				"first_name": "ConstructionERP Integration",
				"user_type": "System User",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", API_USER)
	have = {r.role for r in user.roles}
	for role in API_ROLES:
		if role not in have:
			user.append("roles", {"role": role})
	user.save(ignore_permissions=True)
