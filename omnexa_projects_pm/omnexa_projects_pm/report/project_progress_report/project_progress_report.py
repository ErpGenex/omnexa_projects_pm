# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

import frappe
from frappe import _

from omnexa_core.omnexa_core.branch_access import get_allowed_branches


def _columns():
	return [
		{"fieldname": "project", "label": _("Contract"), "fieldtype": "Link", "options": "Project Contract", "width": 200},
		{"fieldname": "stages", "label": _("Stages"), "fieldtype": "Int", "width": 90},
		{"fieldname": "tasks", "label": _("Tasks"), "fieldtype": "Int", "width": 90},
		{"fieldname": "completed", "label": _("Completed"), "fieldtype": "Int", "width": 100},
		{"fieldname": "in_progress", "label": _("In Progress"), "fieldtype": "Int", "width": 110},
		{"fieldname": "avg_progress", "label": _("Avg Progress %"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "overdue", "label": _("Overdue"), "fieldtype": "Int", "width": 90},
		{"fieldname": "planned_cost", "label": _("Planned Cost"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "actual_cost", "label": _("Actual Cost"), "fieldtype": "Currency", "width": 130},
	]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = ["t.docstatus < 2"]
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
		SELECT t.project,
			SUM(t.parent_task IS NULL) AS stages,
			COUNT(*) AS tasks,
			SUM(t.status = 'Completed') AS completed,
			SUM(t.status = 'In Progress') AS in_progress,
			AVG(t.progress_percent) AS avg_progress,
			SUM(t.status NOT IN ('Completed','Cancelled') AND t.planned_end < CURDATE()) AS overdue,
			SUM(t.planned_cost) AS planned_cost,
			SUM(t.actual_cost) AS actual_cost
		FROM `tabPM WBS Task` t
		WHERE {' AND '.join(conditions)}
		GROUP BY t.project
		ORDER BY t.project
		""",
		params, as_dict=True)
	return _columns(), rows
