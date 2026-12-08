# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt

from omnexa_core.omnexa_core.branch_access import get_allowed_branches


def _columns():
	return [
		{"fieldname": "project", "label": _("Contract"), "fieldtype": "Link", "options": "Project Contract", "width": 200},
		{"fieldname": "company", "label": _("Company"), "fieldtype": "Link", "options": "Company", "width": 140},
		{"fieldname": "branch", "label": _("Branch"), "fieldtype": "Link", "options": "Branch", "width": 130},
		{"fieldname": "status", "label": _("Contract Status"), "fieldtype": "Data", "width": 100},
		{"fieldname": "wbs_actual_cost", "label": _("WBS Actual Cost"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "gl_actual_cost", "label": _("GL Actual Cost"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "variance", "label": _("GL − WBS Variance"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "abs_variance", "label": _("Abs Variance"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "tolerance", "label": _("Tolerance"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "cost_source", "label": _("GL Cost Source"), "fieldtype": "Data", "width": 170},
		{"fieldname": "recon_status", "label": _("Reconciliation"), "fieldtype": "Data", "width": 110},
	]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = ["c.docstatus < 2"]
	params = {}
	if filters.get("company"):
		conditions.append("c.company = %(company)s")
		params["company"] = filters.company
	if filters.get("branch"):
		conditions.append("c.branch = %(branch)s")
		params["branch"] = filters.branch
	if filters.get("activity"):
		conditions.append("c.activity = %(activity)s")
		params["activity"] = filters.activity
	if filters.get("project"):
		conditions.append("c.name = %(project)s")
		params["project"] = filters.project
	allowed = get_allowed_branches(company=filters.company) if filters.get("company") else None
	if allowed is not None:
		if not allowed:
			return _columns(), []
		params["allowed"] = tuple(allowed)
		conditions.append("c.branch in %(allowed)s")

	contracts = frappe.db.sql(
		f"""
		SELECT c.name AS project, c.company, c.branch, c.status
		FROM `tabProject Contract` c
		WHERE {' AND '.join(conditions)}
		ORDER BY c.creation DESC
		LIMIT 500
		""",
		params,
		as_dict=True,
	)
	if not contracts:
		return _columns(), []

	from omnexa_projects_pm.gl_cost_bridge import get_gl_actual_cost

	data = []
	for c in contracts:
		wbs = flt(
			frappe.db.sql(
				"""
				SELECT COALESCE(SUM(actual_cost), 0)
				FROM `tabPM WBS Task`
				WHERE project = %s AND docstatus < 2
				""",
				c.project,
			)[0][0]
		)
		gl = get_gl_actual_cost(c.project)
		gl_total = flt(gl.get("total"))
		variance = round(gl_total - wbs, 2)
		tolerance = max(1.0, abs(gl_total) * 0.01)
		data.append(
			{
				"project": c.project,
				"company": c.company,
				"branch": c.branch,
				"status": c.status,
				"wbs_actual_cost": round(wbs, 2),
				"gl_actual_cost": gl_total,
				"variance": variance,
				"abs_variance": abs(variance),
				"tolerance": round(tolerance, 2),
				"cost_source": gl.get("source") or "",
				"recon_status": _("Reconciled") if abs(variance) <= tolerance else _("Review"),
			}
		)

	if filters.get("only_variance") and cint(filters.get("only_variance")):
		data = [r for r in data if r["recon_status"] != _("Reconciled")]

	return _columns(), data
