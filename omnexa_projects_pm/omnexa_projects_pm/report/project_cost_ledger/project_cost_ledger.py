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


def _sales_actual(date_from: str | None = None, date_to: str | None = None) -> dict[str, float]:
	"""Submitted Sales Invoice grand_total per project (revenue proxy)."""
	if not frappe.db.exists("DocType", "Sales Invoice"):
		return {}
	date_cond = ""
	params: list = []
	if date_from:
		date_cond += " AND posting_date >= %s"
		params.append(date_from)
	if date_to:
		date_cond += " AND posting_date <= %s"
		params.append(date_to)
	rows = frappe.db.sql(
		f"""
		SELECT project, COALESCE(SUM(grand_total), 0) AS revenue
		FROM `tabSales Invoice`
		WHERE docstatus = 1 AND project IS NOT NULL AND project <> ''{date_cond}
		GROUP BY project
		""",
		params,
		as_dict=True,
	)
	return {r.project: flt(r.revenue) for r in rows}


def _committed(date_from: str | None = None, date_to: str | None = None) -> dict[str, float]:
	"""Open (draft) Purchase Invoice grand_total per project = committed spend."""
	if not frappe.db.exists("DocType", "Purchase Invoice"):
		return {}
	date_cond = ""
	params: list = []
	if date_from:
		date_cond += " AND posting_date >= %s"
		params.append(date_from)
	if date_to:
		date_cond += " AND posting_date <= %s"
		params.append(date_to)
	rows = frappe.db.sql(
		f"""
		SELECT project, COALESCE(SUM(grand_total), 0) AS committed
		FROM `tabPurchase Invoice`
		WHERE docstatus = 0 AND project IS NOT NULL AND project <> ''{date_cond}
		GROUP BY project
		""",
		params,
		as_dict=True,
	)
	return {r.project: flt(r.committed) for r in rows}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from omnexa_core.omnexa_core.session_context import get_view_context
	ctx = get_view_context() or {}

	company = filters.get("company") or ctx.get("company")
	if not ctx.get("can_switch"):
		company = ctx.get("company") or company
	if not company:
		frappe.throw(_("Company is required."), title=_("Filters"))

	# Intersect desk scope with explicit filters: a filter outside the
	# permitted scope must narrow (never widen) the result set.
	scope_branches = {b for b in (ctx.get("branch"), filters.get("branch")) if b}
	scope_activities = {a for a in (ctx.get("selected_activity"), filters.get("activity")) if a}
	scope_conflict = len(scope_branches) > 1 or len(scope_activities) > 1
	branch_f = next(iter(scope_branches), None)
	activity_f = next(iter(scope_activities), None)
	status_f = filters.get("status")
	project_f = filters.get("project")

	projects = []
	if not scope_conflict:
		projects = frappe.get_all(
			"Project",
			filters={"company": company, "docstatus": ["<", 2]},
			fields=["name", "project_name", "status", "budget", "currency", "branch", "activity"],
		)
		if project_f:
			projects = [p for p in projects if p.name == project_f]
		if branch_f:
			projects = [p for p in projects if p.branch == branch_f]
		if activity_f:
			projects = [p for p in projects if p.activity == activity_f]
		if status_f and status_f != "All Statuses":
			projects = [p for p in projects if p.status == status_f]

	from omnexa_projects_pm.gl_cost_bridge import get_project_actual_cost

	date_from = filters.get("from_date")
	date_to = filters.get("to_date")
	if date_from and date_to and date_from > date_to:
		frappe.throw(_("Date To cannot be before Date From."), title=_("Filters"))

	planned_map = _budget_planned()
	committed_map = _committed(date_from, date_to)
	sales_map = _sales_actual(date_from, date_to)

	data = []
	for idx, p in enumerate(projects, start=1):
		ac = get_project_actual_cost(p.name, as_of_date=date_to)
		actual = flt(ac.get("total"))
		planned = planned_map.get(p.name) or flt(p.budget)
		committed = committed_map.get(p.name, 0.0)
		revenue = sales_map.get(p.name, 0.0)
		variance = planned - actual - committed if planned else 0.0
		data.append({
			"sr_no": idx,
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
			"actions": "",
		})

	tot_p = sum(flt(r["budget_planned"]) for r in data)
	tot_a = sum(flt(r["actual_cost"]) for r in data)
	tot_c = sum(flt(r["committed_cost"]) for r in data)
	tot_r = sum(flt(r["actual_revenue"]) for r in data)
	tot_v = sum(flt(r["budget_variance"]) for r in data)
	tot_g = sum(flt(r["gross_margin"]) for r in data)
	consumption = (tot_a / tot_p * 100.0) if tot_p else 0.0

	report_summary = [
		{"label": _("Total Projects"), "value": len(data), "datatype": "Int", "indicator": "Blue"},
		{"label": _("Total Planned Budget"), "value": tot_p, "datatype": "Currency", "indicator": "Blue"},
		{"label": _("Total Actual Cost"), "value": tot_a, "datatype": "Currency", "indicator": "Orange"},
		{"label": _("Total Committed"), "value": tot_c, "datatype": "Currency", "indicator": "Orange"},
		{"label": _("Total Actual Revenue"), "value": tot_r, "datatype": "Currency", "indicator": "Green"},
		{"label": _("Total Gross Profit"), "value": tot_g, "datatype": "Currency", "indicator": "Green"},
		{"label": _("Total Budget Variance"), "value": tot_v, "datatype": "Currency", "indicator": "Blue"},
		{"label": _("Cost Consumption %"), "value": round(consumption, 1), "datatype": "Float", "indicator": "Purple"},
	]

	columns = [
		{"label": _("#"), "fieldname": "sr_no", "fieldtype": "Data", "width": 50},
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
		{"label": _("Actions"), "fieldname": "actions", "fieldtype": "Data", "width": 110},
	]

	chart = auto_chart_for_columns(data, columns) if data else None
	return columns, data, None, chart, report_summary, None
