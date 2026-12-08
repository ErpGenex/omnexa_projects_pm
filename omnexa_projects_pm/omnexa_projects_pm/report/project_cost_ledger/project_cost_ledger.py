# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.utils import flt, today

from omnexa_core.omnexa_core.utils.report_charts import auto_chart_for_columns


def _budget_planned() -> dict[str, float]:
	"""Latest approved Project Budget total per project."""
	rows = frappe.db.sql(
		"""
		SELECT pb.project, COALESCE(SUM(pbl.planned_amount), 0) AS planned
		FROM `tabProject Budget` pb
		JOIN `tabProject Budget Line` pbl ON pbl.parent = pb.name
		WHERE pb.docstatus < 2 AND pb.status = 'Approved'
		GROUP BY pb.project
		""",
		as_dict=True,
	)
	return {r.project: flt(r.planned) for r in rows}


def _sales_actual() -> dict[str, float]:
	"""Submitted Sales Invoice grand_total per project (revenue proxy)."""
	if not frappe.db.exists("DocType", "Sales Invoice"):
		return {}
	rows = frappe.db.sql(
		"""
		SELECT project, COALESCE(SUM(grand_total), 0) AS revenue
		FROM `tabSales Invoice`
		WHERE docstatus = 1 AND project IS NOT NULL AND project <> ''
		GROUP BY project
		""",
		as_dict=True,
	)
	return {r.project: flt(r.revenue) for r in rows}


def _committed() -> dict[str, float]:
	"""Open (draft) Purchase Invoice grand_total per project = committed spend."""
	if not frappe.db.exists("DocType", "Purchase Invoice"):
		return {}
	rows = frappe.db.sql(
		"""
		SELECT project, COALESCE(SUM(grand_total), 0) AS committed
		FROM `tabPurchase Invoice`
		WHERE docstatus = 0 AND project IS NOT NULL AND project <> ''
		GROUP BY project
		""",
		as_dict=True,
	)
	return {r.project: flt(r.committed) for r in rows}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company"):
		frappe.throw(_("Company is required."), title=_("Filters"))

	from omnexa_projects_pm.gl_cost_bridge import get_project_actual_cost

	projects = frappe.get_all(
		"Project",
		filters={"company": filters.company, "docstatus": ["<", 2]},
		fields=["name", "project_name", "status", "budget", "currency", "branch", "activity"],
	)
	if filters.get("branch"):
		projects = [p for p in projects if p.branch == filters.branch]
	if filters.get("activity"):
		projects = [p for p in projects if p.activity == filters.activity]

	planned_map = _budget_planned()
	committed_map = _committed()
	sales_map = _sales_actual()

	data = []
	for p in projects:
		ac = get_project_actual_cost(p.name)
		actual = flt(ac.get("total"))
		planned = planned_map.get(p.name) or flt(p.budget)
		committed = committed_map.get(p.name, 0.0)
		revenue = sales_map.get(p.name, 0.0)
		variance = planned - actual - committed if planned else 0.0
		data.append({
			"project": p.name,
			"project_name": p.project_name,
			"status": p.status,
			"budget_planned": planned,
			"actual_cost": actual,
			"cost_source": ac.get("source"),
			"committed_cost": committed,
			"budget_variance": round(variance, 2),
			"actual_revenue": revenue,
			"gross_margin": round(revenue - actual, 2),
		})

	columns = [
		{"label": _("Project"), "fieldname": "project", "fieldtype": "Link", "options": "Project", "width": 140},
		{"label": _("Project Name"), "fieldname": "project_name", "fieldtype": "Data", "width": 180},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 100},
		{"label": _("Budget Planned"), "fieldname": "budget_planned", "fieldtype": "Currency", "width": 130},
		{"label": _("Actual Cost"), "fieldname": "actual_cost", "fieldtype": "Currency", "width": 130},
		{"label": _("Cost Source"), "fieldname": "cost_source", "fieldtype": "Data", "width": 140},
		{"label": _("Committed (Draft PINV)"), "fieldname": "committed_cost", "fieldtype": "Currency", "width": 150},
		{"label": _("Budget Variance"), "fieldname": "budget_variance", "fieldtype": "Currency", "width": 130},
		{"label": _("Actual Revenue"), "fieldname": "actual_revenue", "fieldtype": "Currency", "width": 130},
		{"label": _("Gross Margin"), "fieldname": "gross_margin", "fieldtype": "Currency", "width": 130},
	]

	chart = auto_chart_for_columns(data, columns) if data else None
	return columns, data, None, chart, None, None
