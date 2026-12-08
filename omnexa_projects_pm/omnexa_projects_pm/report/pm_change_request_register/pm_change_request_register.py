# Copyright (c) 2026, ErpGenEx
# Auto-generated Global Excellence report pack

import frappe
from frappe import _

from omnexa_projects_pm.pm_report_scope import report_scope_condition


def execute(filters=None):
	_scope, _values = report_scope_condition('PM Change Request', filters)
	data = frappe.db.sql(
		f"""
		SELECT `name`, `project`, `change_title`, `change_type`, `status`, `company`
		FROM `tabPM Change Request`
		WHERE 1=1{_scope}
		ORDER BY modified DESC
		LIMIT 500
		""",
		as_dict=True,
		values=_values,
	)
	columns = [
		{"label": _("Name"), "fieldname": "name", "fieldtype": "Link", "width": 140},
		{"label": _("Project Contract"), "fieldname": "project", "fieldtype": "Link", "width": 120},
		{"label": _("Change Title"), "fieldname": "change_title", "fieldtype": "Data", "width": 120},
		{"label": _("Change Type"), "fieldname": "change_type", "fieldtype": "Select", "width": 120},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Select", "width": 120},
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "width": 120}
	]
	return columns, data
