# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

import frappe
from frappe import _

from omnexa_core.omnexa_core.branch_access import get_allowed_branches


def _columns():
	return [
		{"fieldname": "project", "label": _("Contract"), "fieldtype": "Link", "options": "Project Contract", "width": 200},
		{"fieldname": "task_name", "label": _("Task / Stage"), "fieldtype": "Data", "width": 240},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "planned_end", "label": _("Planned End"), "fieldtype": "Date", "width": 110},
		{"fieldname": "days_overdue", "label": _("Days Overdue"), "fieldtype": "Int", "width": 110},
		{"fieldname": "progress_percent", "label": _("Progress %"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "owner_user", "label": _("Owner"), "fieldtype": "Link", "options": "User", "width": 140},
		{"fieldname": "delay_reason", "label": _("Delay Reason"), "fieldtype": "Data", "width": 200},
	]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = [
		"t.docstatus < 2",
		"t.status NOT IN ('Completed','Cancelled')",
		"t.planned_end < CURDATE()",
	]
	params = {}
	if filters.get("project"):
		conditions.append("t.project = %(project)s")
		params["project"] = filters.project
	if filters.get("company"):
		conditions.append("t.company = %(company)s")
		params["company"] = filters.company
	if filters.get("branch"):
		conditions.append("t.branch = %(branch)s")
		params["branch"] = filters.branch
	if filters.get("activity"):
		conditions.append("t.activity = %(activity)s")
		params["activity"] = filters.activity
	allowed = get_allowed_branches(company=filters.company) if filters.get("company") else None
	if allowed is not None:
		if not allowed:
			return _columns(), []
		params["allowed"] = tuple(allowed)
		conditions.append("t.branch in %(allowed)s")

	rows = frappe.db.sql(
		f"""
		SELECT t.project, t.task_name, t.status, t.planned_end,
			DATEDIFF(CURDATE(), t.planned_end) AS days_overdue,
			t.progress_percent, t.owner_user, t.delay_reason
		FROM `tabPM WBS Task` t
		WHERE {' AND '.join(conditions)}
		ORDER BY days_overdue DESC
		LIMIT 500
		""",
		params, as_dict=True)
	return _columns(), rows
