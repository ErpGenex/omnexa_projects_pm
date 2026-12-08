# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.utils import flt

from omnexa_core.omnexa_core.branch_access import get_allowed_branches


def _columns():
	return [
		{"fieldname": "project", "label": _("Contract"), "fieldtype": "Link", "options": "Project Contract", "width": 200},
		{"fieldname": "client", "label": _("Client"), "fieldtype": "Link", "options": "Customer", "width": 160},
		{"fieldname": "contract_value", "label": _("Contract Value"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "revised_value", "label": _("Revised Value"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "wbs_actual_cost", "label": _("WBS Actual Cost"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "gl_actual_cost", "label": _("GL Actual Cost"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "cost_source", "label": _("Cost Source"), "fieldtype": "Data", "width": 110},
		{"fieldname": "cost_variance", "label": _("GL vs WBS Variance"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "planned_cost", "label": _("Planned Cost"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "margin", "label": _("Margin (Revised - Actual)"), "fieldtype": "Currency", "width": 160},
		{"fieldname": "margin_pct", "label": _("Margin %"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
	]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = ["c.docstatus < 2"]
	params = {}
	if filters.get("project"):
		conditions.append("c.name = %(project)s")
		params["project"] = filters.project
	if filters.get("company"):
		conditions.append("c.company = %(company)s")
		params["company"] = filters.company
	if filters.get("branch"):
		conditions.append("c.branch = %(branch)s")
		params["branch"] = filters.branch
	if filters.get("activity"):
		conditions.append("c.activity = %(activity)s")
		params["activity"] = filters.activity
	allowed = get_allowed_branches(company=filters.company) if filters.get("company") else None
	if allowed is not None:
		if not allowed:
			return _columns(), []
		params["allowed"] = tuple(allowed)
		conditions.append("c.branch in %(allowed)s")

	rows = frappe.db.sql(
		f"""
		SELECT c.name AS project, c.client,
			c.contract_value, c.revised_contract_value AS revised_value,
			COALESCE(SUM(t.actual_cost),0) AS wbs_actual_cost,
			COALESCE(SUM(t.planned_cost),0) AS planned_cost,
			COALESCE(c.revised_contract_value, c.contract_value, 0)
				- COALESCE(SUM(t.actual_cost),0) AS margin,
			CASE WHEN COALESCE(c.revised_contract_value, c.contract_value,0) > 0
				THEN ROUND((COALESCE(c.revised_contract_value, c.contract_value,0)
					- COALESCE(SUM(t.actual_cost),0))
					/ COALESCE(c.revised_contract_value, c.contract_value,1) * 100, 2)
				ELSE 0 END AS margin_pct,
			c.status
		FROM `tabProject Contract` c
		LEFT JOIN `tabPM WBS Task` t ON t.project = c.name AND t.docstatus < 2
		WHERE {' AND '.join(conditions)}
		GROUP BY c.name
		ORDER BY c.name
		""",
		params, as_dict=True)

	# GL↔PM reconciliation: actual cost prefers posted GL (JE/PI/WIP bridge)
	# and falls back to WBS actuals — see gl_cost_bridge.resolve_project_actual_cost.
	try:
		from omnexa_projects_pm.gl_cost_bridge import get_gl_actual_cost
	except Exception:
		get_gl_actual_cost = None
	for r in rows:
		gl_total = 0.0
		if get_gl_actual_cost:
			try:
				gl_total = flt(get_gl_actual_cost(r.project).get("total"))
			except Exception:
				gl_total = 0.0
		r["gl_actual_cost"] = gl_total
		r["cost_variance"] = round(gl_total - flt(r.wbs_actual_cost), 2)
		r["cost_source"] = "gl" if gl_total > 0 else "wbs"
		actual = gl_total if gl_total > 0 else flt(r.wbs_actual_cost)
		revenue = flt(r.revised_value) or flt(r.contract_value)
		r["margin"] = round(revenue - actual, 2)
		r["margin_pct"] = round((revenue - actual) / revenue * 100, 2) if revenue else 0.0
	return _columns(), rows
