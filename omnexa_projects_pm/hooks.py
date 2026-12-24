app_name = "omnexa_projects_pm"
app_title = "ErpGenEx — Projects PM"
app_publisher = "ErpGenEx"
app_description = "Project management vertical"
app_email = "dev@erpgenex.com"
app_license = "mit"

# Apps
# ------------------

required_apps = ["omnexa_core"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "omnexa_projects_pm",
# 		"logo": "/assets/omnexa_projects_pm/logo.png",
# 		"title": "Omnexa Projects PM",
# 		"route": "/omnexa_projects_pm",
# 		"has_permission": "omnexa_projects_pm.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = [
	"/assets/omnexa_projects_pm/css/project_control_center.css?v=20261224a",
]
app_include_js = [
	"/assets/omnexa_projects_pm/js/pcc_return_button.js?v=20261213b",
]

# include js, css files in header of web template
# web_include_css = "/assets/omnexa_projects_pm/css/omnexa_projects_pm.css"
# web_include_js = "/assets/omnexa_projects_pm/js/omnexa_projects_pm.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "omnexa_projects_pm/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "omnexa_projects_pm/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "omnexa_projects_pm.utils.jinja_methods",
# 	"filters": "omnexa_projects_pm.utils.jinja_filters"
# }

# Installation
# ------------

before_install = "omnexa_projects_pm.omnexa_projects_pm.install.enforce_supported_frappe_version"
before_migrate = "omnexa_projects_pm.omnexa_projects_pm.install.enforce_supported_frappe_version"
after_install = "omnexa_projects_pm.omnexa_projects_pm.install.after_install"
after_migrate = "omnexa_projects_pm.omnexa_projects_pm.install.after_migrate"

# Uninstallation
# ------------

# before_uninstall = "omnexa_projects_pm.uninstall.before_uninstall"
# after_uninstall = "omnexa_projects_pm.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "omnexa_projects_pm.utils.before_app_install"
# after_app_install = "omnexa_projects_pm.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "omnexa_projects_pm.utils.before_app_uninstall"
# after_app_uninstall = "omnexa_projects_pm.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "omnexa_projects_pm.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }

permission_query_conditions = {
	"Risk Register": "omnexa_projects_pm.permissions.risk_register_query_conditions",
	"PM Issue Log": "omnexa_projects_pm.permissions.pm_issue_log_query_conditions",
	"PM KPI Snapshot": "omnexa_projects_pm.permissions.pm_kpi_snapshot_query_conditions",
	"PM WBS Task": "omnexa_projects_pm.permissions.pm_wbs_task_query_conditions",
	"PM Baseline Snapshot": "omnexa_projects_pm.permissions.pm_baseline_snapshot_query_conditions",
	"PM Milestone": "omnexa_projects_pm.permissions.pm_milestone_query_conditions",
	"PM Resource Assignment": "omnexa_projects_pm.permissions.pm_resource_assignment_query_conditions",
}
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Sales Invoice": {
		"on_submit": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
		"on_cancel": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
	},
	"Purchase Invoice": {
		"on_submit": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
		"on_cancel": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
	},
	"Payment Entry": {
		"on_submit": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
		"on_cancel": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
	},
	"Journal Entry": {
		"on_submit": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
		"on_cancel": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
	},
	"Stock Entry": {
		"on_submit": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
		"on_cancel": "omnexa_projects_pm.pm_sync.on_project_financial_doc",
	},
	"BOQ Item": {
		"after_insert": "omnexa_projects_pm.boq_bridge.sync_boq_item_to_wbs",
		"on_update": "omnexa_projects_pm.boq_bridge.sync_boq_item_to_wbs",
	},
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"daily": [
		"omnexa_projects_pm.tasks.capture_daily_kpi_snapshot",
		"omnexa_projects_pm.tasks.send_pm_alerts",
	]}

# Testing
# -------

# before_tests = "omnexa_projects_pm.omnexa_projects_pm.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "omnexa_projects_pm.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "omnexa_projects_pm.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["omnexa_projects_pm.utils.before_request"]
# after_request = ["omnexa_projects_pm.utils.after_request"]

# Job Events
# ----------
# before_job = ["omnexa_projects_pm.utils.before_job"]
# after_job = ["omnexa_projects_pm.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{}",
# 		"filter_by": "{}",
# 		"redact_fields": ["{}", "{}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{}",
# 		"filter_by": "{}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"omnexa_projects_pm.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

