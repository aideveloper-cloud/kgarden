app_name = "kgarden"
app_title = "K Garden"
app_publisher = "K Garden"
app_description = "K Garden ERP customizations and integrations on ERPNext"
app_email = "ai.developer@kgarden.co.th"
app_license = "gpl-3.0"

# Send non-GET requests for this app's endpoints as native `application/json`
# bodies instead of form-encoded, per-key JSON-stringified values.
use_json_request_body = True

# Apps
# ------------------

required_apps = ["erpnext"]

# One "K Garden" tile on the desk's Apps screen: it opens /kgarden-apps, the K Garden home page (the person's
# department dashboards and modules). Shown only to people with at least one.
add_to_apps_screen = [
	{
		"name": "kgarden",
		"logo": "/assets/kgarden/images/apps/kgarden.svg",
		"title": "K Garden",
		# This desk shows only the first entry per app, so the modules and dashboards are reached through the home page.
		"route": "/kgarden-apps",
		"has_permission": "kgarden.access.desktop.has_any_app",
		"sequence_id": 2,
	}
]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `kgarden/dock/kgarden/kgarden.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/kgarden/css/kgarden.css"
# "เปิดใน KGF-Construction" on ERPNext documents linked to ConstructionERP (Project, Supplier, PO, PR, PI)
app_include_js = "/assets/kgarden/js/kg_open_in_app.js"

# include js, css files in header of web template
# web_include_css = "/assets/kgarden/css/kgarden.css"
web_include_js = "/assets/kgarden/js/login.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "kgarden/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# User form: the K Garden super admin sets a person's tablet PIN (kgarden.access.api.set_pin).
doctype_js = {"User": "public/js/user.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "kgarden/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Setup Wizard
# ------------

# open a fresh site's setup in this app's own UI instead of the desk wizard.
# must be a non-desk route (not under /desk or /app); to customize setup within
# desk, use setup_wizard_stages / setup_wizard_complete instead.
# setup_wizard_url = "/kgarden/setup"

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "kgarden.utils.jinja_methods",
# 	"filters": "kgarden.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "kgarden.install.before_install"
after_install = "kgarden.setup.ensure_custom_fields"
after_migrate = "kgarden.setup.after_migrate"

# frappe.boot.kg_apps: which K Garden apps this person may open (the desk's "เปิดใน ..." buttons)
boot_session = "kgarden.access.desktop.boot_session"

# The login page asks for the employee code (kgarden.access.login).
update_website_context = "kgarden.access.login.update_website_context"

# Uninstallation
# ------------

# before_uninstall = "kgarden.uninstall.before_uninstall"
# after_uninstall = "kgarden.uninstall.after_uninstall"

# Disable / Enable
# ----------------
# Called when this app is logically disabled or re-enabled on a site,
# without uninstalling it. Use this to hide/restore fields this app adds
# to other apps' doctypes.

# before_disable = "kgarden.uninstall.before_disable"
# after_disable = "kgarden.uninstall.after_disable"
# before_enable = "kgarden.install.before_enable"
# after_enable = "kgarden.install.after_enable"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "kgarden.utils.before_app_install"
# after_app_install = "kgarden.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "kgarden.utils.before_app_uninstall"
# after_app_uninstall = "kgarden.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "kgarden.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "kgarden.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "kgarden.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["kgarden.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# Department dashboards: weekly values for trends and the weekly summary (Monday 06:00, site time).
scheduler_events = {
	"cron": {
		"0 6 * * 1": ["kgarden.kpi.warehouse.take_snapshot"],
		"*/5 * * * *": ["kgarden.production_sheet.sync"],
	},
}

# scheduler_events = {
# 	"all": [
# 		"kgarden.tasks.all"
# 	],
# 	"daily": [
# 		"kgarden.tasks.daily"
# 	],
# 	"hourly": [
# 		"kgarden.tasks.hourly"
# 	],
# 	"weekly": [
# 		"kgarden.tasks.weekly"
# 	],
# 	"monthly": [
# 		"kgarden.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "kgarden.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "kgarden.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "kgarden.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "kgarden.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["kgarden.utils.before_request"]
# after_request = ["kgarden.utils.after_request"]

# Job Events
# ----------
# before_job = ["kgarden.utils.before_job"]
# after_job = ["kgarden.utils.after_job"]

# after_file_upload = ["kgarden.utils.after_file_upload"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"kgarden.auth.validate"
# ]

# on_social_login = "kgarden.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
export_python_type_annotations = True

# Require all whitelisted methods to have type annotations
require_type_annotated_api_methods = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

# Raw materials reach production through the WIP warehouse (WMS transfers in, MES backflushes out).
doc_events = {
	# App access on the User form (kgarden.access.user).
	"User": {
		"before_validate": "kgarden.access.user.before_validate",
		"on_update": "kgarden.access.user.on_update",
	},
	"Work Order": {
		"before_validate": "kgarden.manufacturing.work_order.enforce_wip_backflush",
		"validate": "kgarden.manufacturing.work_order.enforce_wip_backflush",
	},
}

# Sign-in through ERPNext: a Thai "no access" page, and app role/scope in the userinfo.
override_whitelisted_methods = {
	"frappe.integrations.oauth2.authorize": "kgarden.access.oauth.authorize",
	"frappe.integrations.oauth2.openid_profile": "kgarden.access.oauth.openid_profile",
}

# K Garden: one sign-out for all apps (Keycloak back-channel logout, access/backchannel.py)
on_session_creation = "kgarden.access.backchannel.remember_keycloak_session"
