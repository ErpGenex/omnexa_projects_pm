# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Project Control Center — aggregates real project data for the per-project command view."""

from __future__ import annotations

import frappe
from frappe.utils import add_days, cint, flt, getdate, today


def _has_doctype(name: str) -> bool:
	return frappe.db.exists("DocType", name)


# Roles allowed to view the Project Control Center. Portal-only users and
# unrelated modules are denied — the payload contains contract values,
# margins and resource cost rates.
PCC_VIEWER_ROLES = frozenset({
	"System Manager",
	"Projects Manager",
	"Project Manager",
	"Projects User",
	"Accounts Manager",
	"Accounts User",
	"Purchase Manager",
	"Purchase User",
	"Sales Manager",
	"Sales User",
	"Stock Manager",
	"Stock User",
	"Manufacturing Manager",
	"Manufacturing User",
	"HR Manager",
	"HR User",
	"Projects Editor",
})


def _require_pcc_viewer() -> None:
	roles = set(frappe.get_roles())
	if frappe.session.user == "Administrator":
		return
	if not (roles & PCC_VIEWER_ROLES):
		frappe.throw(
			"You do not have permission to view the Project Control Center.",
			title="Permission Denied",
			exc=frappe.PermissionError,
		)


def _pick_contract(project_name: str) -> str | None:
	"""Return the primary Project Contract for a Project (or the contract itself)."""
	if _has_doctype("Project Contract") and frappe.db.exists("Project Contract", project_name):
		return project_name
	if not _has_doctype("Project Contract"):
		return None
	return frappe.db.get_value(
		"Project Contract",
		{"project": project_name, "docstatus": ["<", 2]},
		"name",
		order_by="creation desc",
	)


def _project_of_contract(contract_name: str) -> str | None:
	if _has_doctype("Project Contract"):
		return frappe.db.get_value("Project Contract", contract_name, "project")
	return None


def _gl_actuals(cost_center: str | None, activity: str | None = None) -> float:
	"""Net posted GL movement (debit - credit) scoped to the project's
	cost center AND its activity — warehouses/accounts are activity-bound,
	so the activity dimension keeps actuals isolated per project activity."""
	if not cost_center or not _has_doctype("Journal Entry Account"):
		return 0.0
	meta = frappe.get_meta("Journal Entry Account")
	activity_clause = ""
	params = [cost_center]
	if activity and meta.has_field("activity"):
		activity_clause = " AND ja.activity = %s"
		params.append(activity)
	row = frappe.db.sql(
		f"""
		SELECT COALESCE(SUM(ja.debit - ja.credit), 0) AS net
		FROM `tabJournal Entry Account` ja
		INNER JOIN `tabJournal Entry` je ON je.name = ja.parent
		WHERE ja.cost_center = %s AND je.docstatus = 1{activity_clause}
		""",
		params,
		as_dict=True,
	)
	return flt(row[0].net) if row else 0.0


@frappe.whitelist()
def get_project_picker():
	"""Projects + contracts for the control-center selector."""
	_require_pcc_viewer()
	items = []
	if _has_doctype("Project"):
		for p in frappe.get_all(
			"Project",
			fields=["name", "project_name", "project_code", "status", "company", "branch", "activity"],
			order_by="modified desc",
			limit_page_length=200,
		):
			items.append({"kind": "project", "name": p.name, "label": f"{p.project_name or p.name} ({p.name})", **p})
	if _has_doctype("Project Contract"):
		for c in frappe.get_all(
			"Project Contract",
			fields=["name", "contract_title", "status", "project", "company", "branch"],
			order_by="modified desc",
			limit_page_length=200,
		):
			items.append({"kind": "contract", "name": c.name, "label": f"{c.contract_title or c.name} ({c.name})", **c})
	return {"items": items}


@frappe.whitelist()
def get_project_tasks(project_contract: str) -> dict:
	"""Full task list for Board/Calendar views inside the control center."""
	_require_pcc_viewer()
	contract_name = project_contract
	if not contract_name and _has_doctype("Project Contract"):
		contract_name = _pick_contract(project_contract)
	rows = _tasks(contract_name, limit=500) if contract_name else []
	return {"tasks": rows, "contract": contract_name}


@frappe.whitelist()
def get_portfolio_center() -> dict:
	"""Portfolio roll-up across all projects inside the current org scope.

	Reuses the PM portfolio engine (EVM-weighted SPI, program roll-up,
	QHSE quality KPIs) and enriches each contract row with its Project link
	so the PCC UI can drill straight into a project.
	"""
	_require_pcc_viewer()
	company = branch = None
	try:
		from omnexa_core.omnexa_core.session_context import get_view_context

		ctx = get_view_context() or {}
		company = ctx.get("company")
		branch = ctx.get("branch")
		if branch in (None, "", "__ALL__"):
			branch = None
	except Exception:
		pass
	if not company:
		company = frappe.db.get_value(
			"Project Contract",
			{"docstatus": ["<", 2]},
			"company",
			order_by="creation desc",
		)
	if not company:
		frappe.throw("No company in scope for portfolio view")

	from omnexa_projects_pm.portfolio_api import get_portfolio_dashboard

	data = get_portfolio_dashboard(company, branch)

	# normalize contract row keys (PM engine uses "name", construction engine
	# uses "project_contract") and resolve the Project link for drill-down
	rows = data.get("contracts") or []
	for row in rows:
		if not row.get("name"):
			row["name"] = row.get("project_contract")
	names = [r.get("name") for r in rows if r.get("name")]
	proj_map = {}
	if names and _has_doctype("Project Contract"):
		for prow in frappe.get_all(
			"Project Contract",
			filters={"name": ["in", names]},
			fields=["name", "project"],
		):
			proj_map[prow.name] = prow.project
	for row in rows:
		row["project"] = proj_map.get(row.get("name"))

	return {"portfolio": data, "scope": {"company": company, "branch": branch}}


@frappe.whitelist()
def get_control_center(project: str) -> dict:
	_require_pcc_viewer()
	if not project:
		frappe.throw("project is required")

	contract_name = _pick_contract(project)
	project_name = _project_of_contract(contract_name) if contract_name else project
	if project_name and not frappe.db.exists("Project", project_name):
		project_name = None

	payload = {"project": project_name, "contract": contract_name}
	payload["header"] = _header(project_name, contract_name)
	payload["kpis"] = _kpis(project_name, contract_name)
	payload["stages"] = _stages(contract_name, project_name)
	payload["tasks"] = _tasks(contract_name)
	payload["boq"] = _boq(contract_name)
	payload["budget"] = _budget(project_name)
	payload["finance"] = _finance(project_name, contract_name)
	payload["registers"] = _registers(contract_name)
	payload["hierarchy"] = _hierarchy(project_name, contract_name)
	payload["cost_breakdown"] = _cost_breakdown(project_name, contract_name)
	payload["warehouse"] = _warehouse(project_name, contract_name)
	payload["resources"] = _resources(contract_name)
	payload["capacity"] = _capacity(contract_name)
	payload["documents"] = _documents(project_name, contract_name)
	payload["transactions"] = _transactions(project_name, contract_name)
	payload["regulatory"] = _regulatory(project_name, contract_name)
	payload["alerts"] = _alerts(project_name, contract_name)
	payload["links"] = _links(project_name, contract_name)
	payload["evm"] = _evm(contract_name)
	payload["schedule"] = _schedule(contract_name)
	payload["baseline"] = _baseline_vs_actual(contract_name)
	return payload


def _baseline_vs_actual(contract_name):
	"""Baseline (fallback: current plan) vs actual schedule & cost variance.

	Variance convention: end variance = effective finish (actual_end for
	closed tasks, else planned_end as forecast) minus baseline_end.
	Negative = ahead of baseline, positive = late.
	"""
	if not contract_name:
		return None
	tasks = []
	if _has_doctype("PM WBS Task"):
		tasks = frappe.get_all(
			"PM WBS Task",
			filters={"project": contract_name, "docstatus": ["<", 2]},
			fields=[
				"name", "task_name", "status", "progress_percent", "milestone", "stage",
				"baseline_start", "baseline_end", "planned_start", "planned_end",
				"actual_start", "actual_end", "planned_cost", "actual_cost", "weight_percent",
			],
			limit_page_length=500,
		)

	def _days(a, b):
		if not a or not b:
			return None
		return (getdate(a) - getdate(b)).days

	rows = []
	for t in tasks:
		b_start = t.baseline_start or t.planned_start
		b_end = t.baseline_end or t.planned_end
		eff_end = t.actual_end or t.planned_end
		end_var = _days(eff_end, b_end)
		start_var = _days(t.actual_start, b_start)
		cost_var = flt(t.actual_cost) - flt(t.planned_cost)
		rows.append({
			"name": t.name,
			"task": t.task_name,
			"milestone": t.milestone,
			"stage": t.stage,
			"status": t.status,
			"progress": flt(t.progress_percent),
			"baseline_start": str(b_start or ""),
			"baseline_end": str(b_end or ""),
			"planned_end": str(t.planned_end or ""),
			"actual_start": str(t.actual_start or ""),
			"actual_end": str(t.actual_end or ""),
			"start_variance_days": start_var,
			"end_variance_days": end_var,
			"planned_cost": flt(t.planned_cost),
			"actual_cost": flt(t.actual_cost),
			"cost_variance": cost_var,
		})
	rows.sort(key=lambda r: (r["baseline_end"] or "9999", r["name"]))

	ms_rows = []
	if _has_doctype("PM Milestone"):
		for m in frappe.get_all(
			"PM Milestone",
			filters={"project": contract_name, "docstatus": ["<", 2]},
			fields=["name", "milestone_name", "status", "planned_date", "forecast_date", "actual_date", "weight_percent", "progress_percent"],
			order_by="planned_date asc",
			limit_page_length=200,
		):
			eff = m.actual_date or m.forecast_date or m.planned_date
			ms_rows.append({
				"name": m.name,
				"milestone": m.milestone_name,
				"status": m.status,
				"progress": flt(m.progress_percent),
				"planned_date": str(m.planned_date or ""),
				"forecast_date": str(m.forecast_date or ""),
				"actual_date": str(m.actual_date or ""),
				"variance_days": _days(eff, m.planned_date),
			})

	tracked = [r for r in rows if r["end_variance_days"] is not None]
	on_time = [r for r in tracked if r["end_variance_days"] <= 0]
	late = [r for r in tracked if r["end_variance_days"] > 0]
	summary = {
		"tasks_total": len(rows),
		"tasks_tracked": len(tracked),
		"tasks_on_time": len(on_time),
		"tasks_late": len(late),
		"avg_end_variance_days": round(sum(r["end_variance_days"] for r in tracked) / len(tracked), 1) if tracked else None,
		"max_late_days": max((r["end_variance_days"] for r in late), default=None),
		"planned_cost_total": round(sum(r["planned_cost"] for r in rows), 2),
		"actual_cost_total": round(sum(r["actual_cost"] for r in rows), 2),
		"cost_variance_total": round(sum(r["cost_variance"] for r in rows), 2),
		"milestones_total": len(ms_rows),
		"milestones_late": sum(1 for m in ms_rows if (m["variance_days"] or 0) > 0),
	}

	# contract-level slip: planned completion vs today for open contracts
	contract_row = frappe.db.get_value(
		"Project Contract", contract_name, ["planned_completion", "status"], as_dict=True
	) or {}
	pc = contract_row.get("planned_completion")
	summary["planned_completion"] = str(pc or "")
	if pc and contract_row.get("status") not in ("Completed", "Closed", "Cancelled"):
		summary["completion_slip_days"] = (getdate(today()) - getdate(pc)).days

	return {"tasks": rows, "milestones": ms_rows, "summary": summary}


def _evm(contract_name):
	"""Live EVM snapshot from the PM engine (WBS-based PV/EV, GL-aware AC)."""
	if not contract_name:
		return None
	try:
		from omnexa_projects_pm.evm import compute_evm_for_project
		return compute_evm_for_project(contract_name)
	except Exception:
		return None


def _schedule(contract_name):
	"""WBS rows for the mini-Gantt + PM CPM engine (critical-path + float)."""
	if not contract_name or not _has_doctype("PM WBS Task"):
		return {"tasks": [], "critical": [], "cpms": {}}
	rows = frappe.get_all(
		"PM WBS Task",
		filters={"project": contract_name, "docstatus": ["<", 2]},
		fields=["name", "project", "task_name", "planned_start", "planned_end", "progress_percent", "status", "parent_task", "weight_percent"],
		order_by="planned_start asc, sequence_no asc",
		limit_page_length=300,
	)
	critical, cpm_map = _critical_task_names(rows)
	for r in rows:
		r["is_critical"] = r["name"] in critical
		cpm = cpm_map.get(r["name"]) or {}
		r["es"], r["ef"], r["total_float"] = cpm.get("es"), cpm.get("ef"), cpm.get("total_float")
	return {"tasks": rows, "critical": sorted(critical), "cpms": cpm_map}


def _critical_task_names(rows):
	"""CPM via the PM engine (supports FS/SS/FF/SF + lags + total float)."""
	if not rows:
		return set(), {}
	try:
		from omnexa_projects_pm.cpm_engine import _compute_cpm_for_project
	except Exception:
		return set(), {}
	names = [r["name"] for r in rows]
	deps = frappe.get_all(
		"PM Task Dependency",
		filters={"parent": ["in", names]},
		fields=["parent", "depends_on_task", "dependency_type", "lag_days"],
	) if _has_doctype("PM Task Dependency") else []
	project_name = rows[0].get("project") or ""
	try:
		cpm_rows = _compute_cpm_for_project(rows, deps, project_name)
	except Exception:
		return set(), {}
	critical = set()
	cpm_map = {}
	for r in cpm_rows:
		name = r.get("name")
		is_crit = r.get("cpm_flag") == "Critical"
		if is_crit:
			critical.add(name)
		cpm_map[name] = {"es": r.get("es"), "ef": r.get("ef"), "total_float": r.get("total_float")}
	return critical, cpm_map


def _names(*vals):
	out = {}
	for dt, val in vals:
		if not val:
			continue
		try:
			out[dt] = frappe.db.get_value(dt, val, "name") and frappe.get_meta(dt).get("title_field") or val
			# resolve display label
			meta = frappe.get_meta(dt)
			tf = meta.get("title_field") or "name"
			out[dt] = frappe.db.get_value(dt, val, tf) or val
		except Exception:
			out[dt] = val
	return out


def _header(project_name, contract_name):
	h = {"project": project_name, "contract": contract_name}
	if project_name and frappe.db.exists("Project", project_name):
		p = frappe.db.get_value(
			"Project",
			project_name,
			["project_name", "project_code", "status", "priority", "progress", "start_date", "end_date",
			 "company", "branch", "activity", "customer", "project_manager", "cost_center", "currency",
			 "customer_contract", "contract_value", "approved_budget", "budget", "project_type", "workflow_state"],
			as_dict=True,
		)
		h.update({k: p.get(k) for k in p})
	if contract_name and frappe.db.exists("Project Contract", contract_name):
		c = frappe.db.get_value(
			"Project Contract",
			contract_name,
			["contract_title", "status", "contract_value", "revised_contract_value", "contract_type",
			 "planned_start", "planned_completion", "client", "contract_currency", "retention_held_to_date"],
			as_dict=True,
		)
		h["contract_info"] = {k: c.get(k) for k in c}
	# org labels
	for dt, key in [("Company", "company"), ("Branch", "branch"), ("Activity", "activity"), ("Customer", "customer"), ("User", "project_manager")]:
		val = h.get(key)
		if val:
			tf = {"User": "full_name"}.get(dt, "name")
			h[key + "_label"] = frappe.db.get_value(dt, val, tf) or val
	if h.get("end_date"):
		h["days_remaining"] = (getdate(h["end_date"]) - getdate(today())).days
	return h


def _kpis(project_name, contract_name):
	k = {"progress": 0.0, "tasks_total": 0, "tasks_done": 0, "tasks_open": 0, "tasks_overdue": 0,
	     "stages_total": 0, "milestones_total": 0, "milestones_done": 0,
	     "issues_open": 0, "risks_open": 0, "changes_pending": 0, "resources": 0,
	     "boq_items": 0, "docs": 0}
	if project_name and frappe.db.exists("Project", project_name):
		k["progress"] = flt(frappe.db.get_value("Project", project_name, "progress"))
	if contract_name and _has_doctype("PM WBS Task"):
		rows = frappe.db.sql(
			"""SELECT COUNT(*) total,
			       SUM(IF(status='Completed',1,0)) done,
			       SUM(IF(status NOT IN ('Completed','Cancelled'),1,0)) open_cnt,
			       SUM(IF(status NOT IN ('Completed','Cancelled') AND planned_end < %s,1,0)) overdue
			FROM `tabPM WBS Task` WHERE project=%s AND docstatus<2""",
			(today(), contract_name), as_dict=True)
		if rows:
			r = rows[0]
			k.update(tasks_total=cint(r.total), tasks_done=cint(r.done), tasks_open=cint(r.open_cnt), tasks_overdue=cint(r.overdue))
		k["stages_total"] = frappe.db.count("PM WBS Task", {"project": contract_name, "parent_task": ["is", "not set"]})
	if contract_name and _has_doctype("PM Milestone"):
		k["milestones_total"] = frappe.db.count("PM Milestone", {"project": contract_name})
		k["milestones_done"] = frappe.db.count("PM Milestone", {"project": contract_name, "status": "Completed"})
	if contract_name:
		for dt, key, st in [("PM Issue Log", "issues_open", None), ("Risk Register", "risks_open", None), ("PM Change Request", "changes_pending", "Submitted")]:
			if not _has_doctype(dt):
				continue
			filt = {"project": contract_name}
			if st:
				filt["status"] = st
			elif dt == "PM Issue Log":
				filt["status"] = ["not in", ["Closed", "Resolved", "Cancelled"]]
			elif dt == "Risk Register":
				filt["status"] = ["not in", ["Closed", "Cancelled", "Mitigated"]]
			k[key] = frappe.db.count(dt, filt)
		if _has_doctype("PM Resource Assignment"):
			k["resources"] = frappe.db.count("PM Resource Assignment", {"project": contract_name})
		if _has_doctype("BOQ Item"):
			k["boq_items"] = frappe.db.count("BOQ Item", {"project_contract": contract_name})
	k["docs"] = len(_documents(project_name, contract_name).get("items", [])) if (project_name or contract_name) else 0
	return k


def _stages(contract_name, project_name=None):
	"""Stage list = PM Project Stage rows (canonical) + orphan WBS root tasks.

	The wizard writes ``PM Project Stage`` per template stage; WBS tasks only
	exist when the user adds milestones/tasks.  Show the real stages either
	way, and keep legacy WBS-root "stages" that are not linked to a PM stage.
	"""
	out = []
	pm_stage_names = set()
	if project_name and _has_doctype("PM Project Stage"):
		for r in frappe.db.sql(
			"""SELECT name, stage_name, stage_name_ar, status, sequence_no,
			          progress_percent, planned_start, planned_end,
			          actual_start, actual_end, planned_cost, actual_cost
			   FROM `tabPM Project Stage`
			   WHERE project=%s AND docstatus<2
			   ORDER BY sequence_no, planned_start""",
			(project_name,), as_dict=True):
			pm_stage_names.add(r.name)
			out.append({
				"name": r.name,
				"title": r.stage_name_ar or r.stage_name or r.name,
				"title_en": r.stage_name,
				"link_doctype": "PM Project Stage",
				"status": r.status,
				"progress": flt(r.progress_percent),
				"planned_start": str(r.planned_start or ""), "planned_end": str(r.planned_end or ""),
				"actual_start": str(r.actual_start or ""), "actual_end": str(r.actual_end or ""),
				"planned_cost": flt(r.planned_cost), "actual_cost": flt(r.actual_cost),
				"overdue": bool(r.planned_end and getdate(r.planned_end) < getdate(today())
				                and r.status not in ("Completed", "Cancelled")),
			})
	if contract_name and _has_doctype("PM WBS Task"):
		rows = frappe.db.sql(
			"""SELECT name, task_name, status, progress_percent, planned_start, planned_end,
			          actual_start, actual_end, planned_cost, actual_cost, sequence_no, stage
			   FROM `tabPM WBS Task`
			   WHERE project=%s AND parent_task IS NULL AND docstatus<2
			   ORDER BY sequence_no, planned_start""",
			(contract_name,), as_dict=True)
		for r in rows:
			# skip WBS roots already represented by a PM Project Stage link
			if r.stage and r.stage in pm_stage_names:
				continue
			out.append({
				"name": r.name, "title": r.task_name, "link_doctype": "PM WBS Task",
				"status": r.status,
				"progress": flt(r.progress_percent),
				"planned_start": str(r.planned_start or ""), "planned_end": str(r.planned_end or ""),
				"actual_start": str(r.actual_start or ""), "actual_end": str(r.actual_end or ""),
				"planned_cost": flt(r.planned_cost), "actual_cost": flt(r.actual_cost),
				"overdue": bool(r.planned_end and getdate(r.planned_end) < getdate(today())
				                and r.status not in ("Completed", "Cancelled")),
			})
	return out


def _tasks(contract_name, limit=15):
	if not (contract_name and _has_doctype("PM WBS Task")):
		return []
	return frappe.db.sql(
		"""SELECT name, task_name, status, progress_percent, planned_start, planned_end,
		          owner_user, sequence_no
		   FROM `tabPM WBS Task`
		   WHERE project=%s AND docstatus<2
		   ORDER BY (planned_end < %s AND status NOT IN ('Completed','Cancelled')) DESC,
		            planned_end ASC
		   LIMIT %s""",
		(contract_name, today(), limit), as_dict=True)


def _boq(contract_name):
	if not (contract_name and _has_doctype("BOQ Item")):
		return {"items": [], "summary": {}}
	cols = ["name"]
	avail = {r[0] for r in frappe.db.sql("SHOW COLUMNS FROM `tabBOQ Item`", as_list=True)}
	want = ["item_name", "item_code", "unit", "contract_qty", "executed_qty", "approved_qty",
	        "unit_rate", "total_value", "progress_percent", "status", "parent_boq_item", "pm_wbs_task"]
	cols += [w for w in want if w in avail]
	if "item_name" not in avail:
		cols = ["name"] + [w for w in want if w in avail and w != "item_name"]
	rows = frappe.db.sql(
		"SELECT " + ", ".join(f"`{c}`" for c in cols)
		+ " FROM `tabBOQ Item` WHERE project_contract=%s AND docstatus<2 ORDER BY name LIMIT 200",
		(contract_name,), as_dict=True)
	summary = {"count": len(rows), "planned": 0.0, "executed": 0.0, "value": 0.0}
	for r in rows:
		summary["value"] += flt(r.get("total_value") or r.get("contract_value"))
		summary["executed"] += flt(r.get("executed_qty"))
	return {"items": rows, "summary": summary}


def _budget(project_name):
	if not (project_name and _has_doctype("Project Budget")):
		return {"budgets": [], "totals": {"planned": 0.0, "actual_lines": 0}}
	budgets = frappe.get_all(
		"Project Budget",
		fields=["name", "budget_date", "status", "total_planned"],
		filters={"project": project_name},
		order_by="budget_date desc",
	)
	total = sum(flt(b.total_planned) for b in budgets)
	lines = frappe.db.sql(
		"""SELECT SUM(planned_amount) planned FROM `tabProject Budget Line` l
		   INNER JOIN `tabProject Budget` b ON b.name=l.parent
		   WHERE b.project=%s""", (project_name,), as_dict=True)
	return {"budgets": budgets, "totals": {"planned": total, "lines_planned": flt(lines[0].planned) if lines else 0.0}}


def _finance(project_name, contract_name):
	cost_center = None
	activity = None
	if project_name and frappe.db.exists("Project", project_name):
		cost_center = frappe.db.get_value("Project", project_name, "cost_center")
		activity = frappe.db.get_value("Project", project_name, "activity")
	actual = _gl_actuals(cost_center, activity) if cost_center else 0.0
	out = {"cost_center": cost_center, "activity": activity, "gl_actuals": actual, "contract_value": None,
	       "approved_budget": None, "kpi_snapshot": None}
	if project_name and frappe.db.exists("Project", project_name):
		out["approved_budget"] = flt(frappe.db.get_value("Project", project_name, "approved_budget")
		                             or frappe.db.get_value("Project", project_name, "budget"))
	if contract_name and frappe.db.exists("Project Contract", contract_name):
		out["contract_value"] = flt(frappe.db.get_value(
			"Project Contract", contract_name, "revised_contract_value")
			or frappe.db.get_value("Project Contract", contract_name, "contract_value"))
	if contract_name and _has_doctype("PM KPI Snapshot"):
		out["kpi_snapshot"] = frappe.db.get_value(
			"PM KPI Snapshot",
			{"project": contract_name},
			["snapshot_date", "bac", "pv", "ev", "ac", "spi", "cpi", "estimate_at_completion"],
			order_by="snapshot_date desc", as_dict=True)
	out["variance"] = (out["contract_value"] or 0) - actual if out["contract_value"] else None
	return out


def _transactions(project_name, contract_name):
	"""Project-tagged financial documents: sales/purchase invoices, payments
	(direct or via invoice references), and timesheets on the contract."""
	out = {"sales_invoices": [], "purchase_invoices": [], "payments": [],
	       "timesheets": [], "ipc_certificates": [], "subcontract_certificates": [],
	       "totals": {}}

	# Interim Payment Certificates (IPC) + subcontract payment certificates
	# are contract-keyed — surface them even without a core Project link.
	if contract_name and _has_doctype("IPC Certificate"):
		out["ipc_certificates"] = frappe.get_all(
			"IPC Certificate",
			fields=["name", "ipc_date", "period_from", "period_to",
			        "certificate_reference", "boq_completion_percent",
			        "cumulative_value_billed", "net_amount", "net_after_tax",
			        "retention_deduction", "status", "workflow_state",
			        "sales_invoice"],
			filters={"project_contract": contract_name, "docstatus": ["<", 2]},
			order_by="ipc_date desc, creation desc", limit_page_length=100)
	if contract_name and _has_doctype("Subcontract Payment Certificate"):
		out["subcontract_certificates"] = frappe.get_all(
			"Subcontract Payment Certificate",
			fields=["name", "certificate_date", "subcontractor",
			        "certified_amount", "retention_amount", "net_payable",
			        "status", "payment_date"],
			filters={"project_contract": contract_name, "docstatus": ["<", 2]},
			order_by="certificate_date desc, creation desc", limit_page_length=100)

	if not project_name:
		out["totals"] = {
			"ipc_certified": sum(flt(r.net_after_tax or r.net_amount)
			                     for r in out["ipc_certificates"]
			                     if r.status != "Cancelled"),
			"ipc_retention": sum(flt(r.retention_deduction)
			                     for r in out["ipc_certificates"]
			                     if r.status != "Cancelled"),
			"subcontract_certified": sum(flt(r.certified_amount)
			                             for r in out["subcontract_certificates"]
			                             if r.status != "Retention Released"),
			"subcontract_net": sum(flt(r.net_payable)
			                       for r in out["subcontract_certificates"]),
		}
		return out

	if _has_doctype("Sales Invoice"):
		out["sales_invoices"] = frappe.get_all(
			"Sales Invoice",
			fields=["name", "posting_date", "customer", "grand_total",
			        "outstanding_amount", "docstatus", "workflow_state"],
			filters={"project": project_name, "docstatus": ["<", 2]},
			order_by="posting_date desc", limit_page_length=100)
	if _has_doctype("Purchase Invoice"):
		out["purchase_invoices"] = frappe.get_all(
			"Purchase Invoice",
			fields=["name", "posting_date", "supplier", "grand_total",
			        "outstanding_amount", "docstatus", "workflow_state"],
			filters={"project": project_name, "docstatus": ["<", 2]},
			order_by="posting_date desc", limit_page_length=100)

	# Payments: direct project tag OR allocated against a project invoice.
	inv_names = [r.name for r in out["sales_invoices"]] + [r.name for r in out["purchase_invoices"]]
	pe_names = set()
	if _has_doctype("Payment Entry"):
		pe_names = set(frappe.get_all(
			"Payment Entry", filters={"project": project_name, "docstatus": ["<", 2]}, pluck="name"))
		if inv_names and _has_doctype("Payment Entry Reference"):
			pe_names.update(frappe.get_all(
				"Payment Entry Reference",
				filters={"reference_name": ["in", inv_names]}, pluck="parent"))
		if pe_names:
			out["payments"] = frappe.get_all(
				"Payment Entry",
				fields=["name", "posting_date", "party_type", "party",
				        "paid_amount", "docstatus", "mode_of_payment", "payment_purpose"],
				filters={"name": ["in", list(pe_names)], "docstatus": ["<", 2]},
				order_by="posting_date desc", limit_page_length=100)

	if contract_name and _has_doctype("Timesheet Entry"):
		out["timesheets"] = frappe.get_all(
			"Timesheet Entry",
			fields=["name", "employee", "task_title", "posting_date",
			        "hours", "boq_item", "cost_amount", "billable_amount",
			        "docstatus", "workflow_state"],
			filters={"project_contract": contract_name, "docstatus": ["<", 2]},
			order_by="posting_date desc", limit_page_length=500)
		emp = {}
		task = {}
		for r in out["timesheets"]:
			e = emp.setdefault(r.employee or "—", {"employee": r.employee or "—",
			                                       "entries": 0, "hours": 0.0,
			                                       "cost": 0.0, "billable": 0.0})
			e["entries"] += 1
			e["hours"] += flt(r.hours)
			e["cost"] += flt(r.cost_amount)
			e["billable"] += flt(r.billable_amount)
			k = r.boq_item or r.task_title or "—"
			t = task.setdefault(k, {"task": k, "entries": 0, "hours": 0.0,
			                        "cost": 0.0, "billable": 0.0})
			t["entries"] += 1
			t["hours"] += flt(r.hours)
			t["cost"] += flt(r.cost_amount)
			t["billable"] += flt(r.billable_amount)
		out["timesheet_by_employee"] = sorted(emp.values(),
		                                    key=lambda x: -x["cost"])[:50]
		out["timesheet_by_task"] = sorted(task.values(),
		                                  key=lambda x: -x["cost"])[:50]

	si = out["sales_invoices"]
	pi = out["purchase_invoices"]
	out["totals"] = {
		"sales_billed": sum(flt(r.grand_total) for r in si),
		"sales_outstanding": sum(flt(r.outstanding_amount) for r in si),
		"purchase_billed": sum(flt(r.grand_total) for r in pi),
		"purchase_outstanding": sum(flt(r.outstanding_amount) for r in pi),
		"payments_received": sum(flt(r.paid_amount) for r in out["payments"]
		                         if r.party_type == "Customer"),
		"payments_made": sum(flt(r.paid_amount) for r in out["payments"]
		                     if r.party_type == "Supplier"),
		"timesheet_cost": sum(flt(r.cost_amount) for r in out["timesheets"]),
		"timesheet_billable": sum(flt(r.billable_amount) for r in out["timesheets"]),
		"ipc_certified": sum(flt(r.net_after_tax or r.net_amount)
		                     for r in out["ipc_certificates"]
		                     if r.status != "Cancelled"),
		"ipc_retention": sum(flt(r.retention_deduction)
		                     for r in out["ipc_certificates"]
		                     if r.status != "Cancelled"),
		"subcontract_certified": sum(flt(r.certified_amount)
		                             for r in out["subcontract_certificates"]
		                             if r.status != "Retention Released"),
		"subcontract_net": sum(flt(r.net_payable)
		                       for r in out["subcontract_certificates"]),
	}
	return out


# Regulatory / compliance doctypes anchored to the project contract (or the
# core Project where no contract link exists). Empty tables still surface so
# the control center shows the full regulatory picture.
_REGULATORY_DOCTYPES = [
	("Construction Work Approval Request", "Work Approvals", "project_contract",
	 ["name", "request_date", "status", "recipient_title", "contractor_name"]),
	("Construction Permit to Work", "Permits to Work", "project_contract",
	 ["name", "permit_date", "status"]),
	("Construction Inspection Request", "Inspection Requests", "project_contract",
	 ["name", "inspection_date", "status"]),
	("Construction HSE Incident", "HSE Incidents", "project_contract",
	 ["name", "incident_date", "incident_type", "status"]),
	("Construction Material Approval Request", "Material Approvals", "project_contract",
	 ["name", "request_date", "status", "project_name"]),
	("Engineering Project Compliance Profile", "Compliance Profile", "project",
	 ["name", "contract_framework"]),
	("Engineering Submittal", "Submittals", "project",
	 ["name", "document_title", "revision_no", "workflow_state", "approval_status",
	  "submitted_on", "review_due_date", "engineering_stage"]),
	("Construction Internal Audit", "Internal Audits", "project_contract",
	 ["name", "audit_date", "status", "audit_scope", "auditor"]),
	("Quality Inspection", "Quality Inspections", "project",
	 ["name", "inspection_date", "inspection_type", "result", "item", "qty", "inspector"]),
]


def _regulatory(project_name, contract_name):
	groups = []
	counts = {}
	for dt, label, anchor, fields in _REGULATORY_DOCTYPES:
		if not _has_doctype(dt):
			continue
		meta = frappe.get_meta(dt)
		avail = {f.fieldname for f in meta.fields}
		use_fields = ["name"] + [f for f in fields if f in avail]
		or_filters = []
		if contract_name and "project_contract" in avail:
			or_filters.append(["project_contract", "=", contract_name])
		# `project` links to the core Project on some doctypes and to the
		# Project Contract on others — match either.
		if "project" in avail:
			seen = set()
			for val in (project_name, contract_name):
				if val and val not in seen:
					or_filters.append(["project", "=", val])
					seen.add(val)
		if not or_filters:
			continue
		rows = frappe.get_all(
			dt, fields=use_fields,
			filters={"docstatus": ["<", 2]},
			or_filters=or_filters,
			order_by="modified desc", limit_page_length=100)
		for r in rows:
			r["_doctype"] = dt
		counts[label] = counts.get(label, 0) + len(rows)
		groups.append({"doctype": dt, "label": label, "rows": rows})
	return {"groups": groups, "counts": counts}


def _registers(contract_name):
	out = {}
	for dt, key in [("PM Change Request", "changes"), ("PM Issue Log", "issues"),
	                ("Risk Register", "risks"), ("PM Resource Assignment", "resources"),
	                ("PM Milestone", "milestones"), ("PM Task Dependency", "deps"),
	                ("PM Correspondence", "correspondence"), ("PM Stakeholder Register", "stakeholders")]:
		if not (contract_name and _has_doctype(dt)):
			out[key] = []
			continue
		filt = {"project": contract_name} if dt != "PM Task Dependency" else {}
		if dt == "PM Task Dependency":
			# deps are child rows; gather via parents
			parents = frappe.get_all("PM WBS Task", filters={"project": contract_name}, pluck="name")
			filt = {"parent": ["in", parents[:500]]} if parents else {"parent": "__none__"}
		limit = 100 if dt != "PM Task Dependency" else 200
		out[key] = frappe.get_all(dt, fields=["*"], filters=filt,
		                          order_by="modified desc", limit_page_length=limit)
		# strip heavy fields
		for r in out[key]:
			for k in ("_user_tags", "_comments", "_assign", "_liked_by"):
				r.pop(k, None)
	return out


def _hierarchy(project_name, contract_name):
	"""Stage → Milestone tree with rolled-up progress/cost/dates (G: full WBS visibility).

	PM Project Stage links the core Project; PM Milestone links the
	Project Contract — query each on its own anchor.
	"""
	if not (project_name or contract_name):
		return {"stages": [], "totals": {}}
	stages = []
	if _has_doctype("PM Project Stage"):
		stages = frappe.get_all(
			"PM Project Stage",
			filters={"project": project_name, "docstatus": ["<", 2]},
			fields=["name", "stage_code", "stage_name", "stage_name_ar", "status",
			        "sequence_no", "weight_percent", "progress_percent",
			        "planned_start", "planned_end", "actual_start", "actual_end",
			        "planned_cost", "actual_cost", "cost_breakdown"],
			order_by="sequence_no asc, planned_start asc",
			limit_page_length=200,
		)
	milestones = []
	if _has_doctype("PM Milestone"):
		milestones = frappe.get_all(
			"PM Milestone",
			filters={"project": contract_name, "docstatus": ["<", 2]},
			fields=["name", "milestone_name", "stage", "status", "weight_percent",
			        "progress_percent", "planned_date", "actual_date",
			        "planned_cost", "actual_cost", "cost_breakdown", "related_wbs_task"],
			order_by="planned_date asc",
			limit_page_length=500,
		)
	by_stage = {}
	for m in milestones:
		by_stage.setdefault(m.stage or "", []).append(m)

	# Tasks nest under milestones; stage-direct and fully unassigned tasks
	# surface separately so nothing is hidden.
	tasks = []
	if contract_name and _has_doctype("PM WBS Task"):
		tasks = frappe.get_all(
			"PM WBS Task",
			filters={"project": contract_name, "docstatus": ["<", 2]},
			fields=["name", "task_name", "milestone", "stage", "status",
			        "progress_percent", "planned_start", "planned_end",
			        "actual_start", "actual_end", "planned_cost", "actual_cost"],
			order_by="sequence_no asc, planned_start asc",
			limit_page_length=1000,
		)
	tasks_by_milestone = {}
	tasks_by_stage = {}
	unassigned_tasks = []
	for t in tasks:
		if t.milestone:
			tasks_by_milestone.setdefault(t.milestone, []).append(t)
		elif t.stage:
			tasks_by_stage.setdefault(t.stage, []).append(t)
		else:
			unassigned_tasks.append(t)
	for m in milestones:
		m["tasks"] = tasks_by_milestone.get(m.name, [])
		m["task_count"] = len(m["tasks"])
	for s in stages:
		s["milestones"] = by_stage.get(s.name, [])
		s["milestone_count"] = len(s["milestones"])
		s["direct_tasks"] = tasks_by_stage.get(s.name, [])
		s["task_count"] = len(s["direct_tasks"]) + sum(len(mm.get("tasks") or []) for mm in s["milestones"])
	# Orphan milestones (no stage) surface under a virtual bucket.
	orphans = by_stage.get("", [])
	totals = {
		"stages": len(stages),
		"milestones": len(milestones),
		"tasks": len(tasks),
		"planned_cost": sum(flt(s.get("planned_cost")) for s in stages),
		"actual_cost": sum(flt(s.get("actual_cost")) for s in stages),
		"progress": _weighted_avg(stages),
	}
	return {"stages": stages, "orphans": orphans, "unassigned_tasks": unassigned_tasks, "totals": totals}


def _weighted_avg(rows):
	tw = sum(flt(r.get("weight_percent")) for r in rows)
	if tw > 0:
		return sum(flt(r.get("progress_percent")) * flt(r.get("weight_percent")) for r in rows) / tw
	return sum(flt(r.get("progress_percent")) for r in rows) / len(rows) if rows else 0.0


_DIRECT_CATEGORIES = {"Direct Material", "Direct Labor", "Equipment", "Subcontract"}


def _cost_breakdown(project_name, contract_name):
	"""Planned cost by category (direct vs indirect) + actuals + labour/material estimates."""
	out = {"planned_by_category": {}, "planned_direct": 0.0, "planned_indirect": 0.0,
	       "labor_estimate": 0.0, "material_estimate": 0.0, "actual": None}
	if project_name:
		rows = frappe.db.sql(
			"""SELECT l.cost_category, COALESCE(SUM(l.planned_amount),0) AS amt
			   FROM `tabProject Budget Line` l
			   INNER JOIN `tabProject Budget` b ON b.name = l.parent
			   WHERE b.project = %s AND b.docstatus < 2
			   GROUP BY l.cost_category""",
			(project_name,), as_dict=True)
		for r in rows:
			cat = r.cost_category or "Other"
			amt = flt(r.amt)
			out["planned_by_category"][cat] = amt
			if cat in _DIRECT_CATEGORIES:
				out["planned_direct"] += amt
			else:
				out["planned_indirect"] += amt
	if contract_name and _has_doctype("PM Resource Assignment"):
		res = frappe.get_all(
			"PM Resource Assignment",
			filters={"project": contract_name, "docstatus": ["<", 2]},
			fields=["resource_type", "planned_hours", "actual_hours", "cost_rate",
			        "planned_units", "actual_units"],
			limit_page_length=2000,
		)
		for r in res:
			rate = flt(r.cost_rate)
			if r.resource_type in ("Human", "Equipment"):
				out["labor_estimate"] += flt(r.actual_hours or r.planned_hours) * rate
			elif r.resource_type == "Material":
				out["material_estimate"] += flt(r.actual_units or r.planned_units) * rate
	fin = _finance(project_name, contract_name)
	out["actual"] = fin.get("gl_actuals")
	out["variance"] = (out["planned_direct"] + out["planned_indirect"]) - (out["actual"] or 0.0)
	return out


def _warehouse(project_name, contract_name):
	"""Material consumption: stock issues against the project + material resource rows."""
	out = {"stock_entries": [], "items_issued": [], "material_resources": [],
	       "material_approvals": [], "totals": {"issued_value": 0.0, "issued_qty": 0.0}}
	core_project = project_name
	if not core_project and contract_name:
		core_project = _project_of_contract(contract_name)
	if core_project and _has_doctype("Stock Entry"):
		# Header-level or line-level project dimension both count.
		rows = frappe.db.sql(
			"""SELECT se.name, se.posting_date, se.purpose, se.docstatus,
			          se.from_warehouse, se.to_warehouse, se.total_qty
			   FROM `tabStock Entry` se
			   WHERE se.docstatus = 1 AND se.purpose = 'Material Issue'
			     AND (se.project = %s
			          OR EXISTS (SELECT 1 FROM `tabStock Entry Item` si
			                     WHERE si.parent = se.name AND si.project = %s))
			   ORDER BY se.posting_date DESC LIMIT 100""",
			(core_project, core_project), as_dict=True)
		qty_rows = frappe.db.sql(
			"""SELECT COALESCE(si.item_code, si.item) AS item_code,
			          SUM(si.qty) AS qty, SUM(si.amount) AS amount
			   FROM `tabStock Entry Item` si
			   INNER JOIN `tabStock Entry` se ON se.name = si.parent
			   WHERE se.docstatus = 1 AND se.purpose = 'Material Issue'
			     AND (se.project = %s OR si.project = %s)
			   GROUP BY COALESCE(si.item_code, si.item)
			   ORDER BY qty DESC LIMIT 50""",
			(core_project, core_project), as_dict=True)
		out["stock_entries"] = rows
		out["items_issued"] = qty_rows
		out["totals"]["issued_value"] = sum(flt(r.amount) for r in qty_rows)
		out["totals"]["issued_qty"] = sum(flt(r.qty) for r in qty_rows)
	if contract_name and _has_doctype("PM Resource Assignment"):
		out["material_resources"] = frappe.get_all(
			"PM Resource Assignment",
			filters={"project": contract_name, "resource_type": "Material", "docstatus": ["<", 2]},
			fields=["name", "resource_label", "item", "planned_units", "actual_units",
			        "unit_of_measure", "from_date", "to_date"],
			order_by="modified desc", limit_page_length=100)
	# Material approval requests (construction app) tied to this contract
	if contract_name and _has_doctype("Construction Material Approval Request"):
		out["material_approvals"] = frappe.get_all(
			"Construction Material Approval Request",
			filters={"project_contract": contract_name},
			fields=["name", "status", "request_date", "project_name"],
			order_by="modified desc", limit_page_length=50)
	return out


def _resources(contract_name):
	if not (contract_name and _has_doctype("PM Resource Assignment")):
		return []
	return frappe.get_all(
		"PM Resource Assignment",
		fields=["name", "resource_type", "resource_label", "planned_units", "actual_units",
		        "planned_hours", "actual_hours", "cost_rate", "from_date", "to_date", "user"],
		filters={"project": contract_name},
		order_by="modified desc", limit_page_length=100)


def _capacity(contract_name):
	"""Weekly resource-capacity heatmap.

	Spreads each assignment/task's planned hours evenly across its date
	window into ISO weeks, then compares against a 40h/week standard
	capacity. Returns per-resource weekly hour vectors for the UI heatmap.
	"""
	from datetime import timedelta

	if not contract_name:
		return None
	CAPACITY_PER_WEEK = 40.0
	resources = {}
	spans = []  # (start, end, res_key, hours)

	def _res(key, name, rtype):
		return resources.setdefault(key, {
			"key": key, "name": name, "type": rtype or "Resource",
			"planned_hours": 0.0, "actual_hours": 0.0, "planned_units": 0.0,
		})

	if _has_doctype("PM Resource Assignment"):
		for a in frappe.get_all(
			"PM Resource Assignment",
			filters={"project": contract_name, "docstatus": ["<", 2]},
			fields=["name", "resource_type", "resource_label", "item", "user",
			        "planned_units", "actual_units", "planned_hours", "actual_hours",
			        "from_date", "to_date"],
			limit_page_length=300,
		):
			label = a.resource_label or a.user or a.item or a.name
			r = _res(f"ra:{a.name}", label, a.resource_type)
			r["planned_hours"] += flt(a.planned_hours)
			r["actual_hours"] += flt(a.actual_hours)
			r["planned_units"] += flt(a.planned_units)
			if a.from_date and a.to_date:
				spans.append((getdate(a.from_date), getdate(a.to_date), r["key"], flt(a.planned_hours)))

	if _has_doctype("PM WBS Task"):
		for t in frappe.get_all(
			"PM WBS Task",
			filters={"project": contract_name, "docstatus": ["<", 2]},
			fields=["name", "task_name", "owner_user", "responsible_party",
			        "planned_hours", "actual_hours", "planned_start", "planned_end"],
			limit_page_length=500,
		):
			who = t.owner_user or t.responsible_party
			if not who:
				continue
			r = _res(f"u:{who}", who, "User")
			r["planned_hours"] += flt(t.planned_hours)
			r["actual_hours"] += flt(t.actual_hours)
			if t.planned_start and t.planned_end:
				spans.append((getdate(t.planned_start), getdate(t.planned_end), r["key"], flt(t.planned_hours)))

	out_resources = []
	for r in resources.values():
		out_resources.append({**r, "planned_hours": round(r["planned_hours"], 1),
		                      "actual_hours": round(r["actual_hours"], 1),
		                      "planned_units": round(r["planned_units"], 2)})
	if not out_resources:
		return {"periods": [], "labels": [], "resources": [], "capacity_per_week": CAPACITY_PER_WEEK}

	if spans:
		w0 = min(s for s, _, _, _ in spans)
		w0 = w0 - timedelta(days=w0.weekday())  # Monday
		w1 = max(e for _, e, _, _ in spans)
	else:
		w0 = w1 = getdate(today())
	periods = []
	cur = w0
	while cur <= w1 and len(periods) < 53:
		periods.append(cur)
		cur += timedelta(days=7)

	for r in resources.values():
		r["weeks"] = [0.0] * len(periods)
	for s, e, key, hours in spans:
		if hours <= 0 or key not in resources:
			continue
		total = max(1, (e - s).days + 1)
		for i, pstart in enumerate(periods):
			pend = pstart + timedelta(days=6)
			overlap = (min(e, pend) - max(s, pstart)).days + 1
			if overlap > 0:
				resources[key]["weeks"][i] += hours * overlap / total

	for r in resources.values():
		r["peak_hours"] = round(max(r["weeks"] or [0.0]), 1)
		r["over_weeks"] = sum(1 for w in r["weeks"] if w > CAPACITY_PER_WEEK)
		r["weeks"] = [round(w, 1) for w in r["weeks"]]

	out_resources = []
	for r in resources.values():
		out_resources.append({
			"key": r["key"], "name": r["name"], "type": r["type"],
			"planned_hours": round(r["planned_hours"], 1),
			"actual_hours": round(r["actual_hours"], 1),
			"planned_units": round(r["planned_units"], 2),
			"weeks": r["weeks"], "peak_hours": r["peak_hours"], "over_weeks": r["over_weeks"],
		})
	out_resources.sort(key=lambda x: -x["planned_hours"])

	return {
		"periods": [str(p) for p in periods],
		"labels": [p.strftime("%d %b") for p in periods],
		"resources": out_resources,
		"capacity_per_week": CAPACITY_PER_WEEK,
	}


_DOC_KEYWORDS = {
	"contract": ("contract", "agreement", "عقد"),
	"drawing": ("drawing", "dwg", "plan", "رسم", "مخطط"),
	"approval": ("approval", "approved", "permit", "noc", "اعتماد", "تصريح"),
	"invoice": ("invoice", "ipc", "certificate", "payment", "مستخلص", "فاتورة"),
	"report": ("report", "study", "assessment", "تقرير", "دراسة"),
	"safety": ("safety", "hse", "inspection", "quality", "سلامة", "جودة"),
}


def _doc_category(file_name):
	name = (file_name or "").lower()
	for cat, keys in _DOC_KEYWORDS.items():
		if any(k in name for k in keys):
			return cat
	return "other"


def _documents(project_name, contract_name):
	items = []
	names = [("Project", project_name), ("Project Contract", contract_name)]
	for dt, dn in names:
		if not (dt and dn and _has_doctype("File")):
			continue
		files = frappe.get_all(
			"File",
			fields=["name", "file_name", "file_type", "file_size", "creation", "file_url", "is_private"],
			filters={"attached_to_doctype": dt, "attached_to_name": dn},
			order_by="creation desc", limit_page_length=50)
		for f in files:
			f["attached_to"] = dn
			f["kind"] = "attachment"
			f["category"] = _doc_category(f.get("file_name"))
			items.append(f)
	# Controlled-Document-Register (CDE) entries sourced from this project/contract
	if _has_doctype("Omnexa Document Register") and (project_name or contract_name):
		filters = {"source_document": ["in", [n for _, n in names if n]]}
		cde = frappe.get_all(
			"Omnexa Document Register",
			fields=["name", "document_title", "document_number", "document_category",
			        "revision_no", "registration_status", "confidentiality",
			        "registration_date", "expiry_date", "source_doctype", "source_document", "file_attachment"],
			filters=filters, order_by="registration_date desc, creation desc", limit_page_length=100)
		for d in cde:
			items.append({
				"name": d.name, "file_name": d.document_title or d.document_number or d.name,
				"kind": "cde", "category": (d.document_category or "").lower() or "other",
				"revision": d.revision_no, "status": d.registration_status,
				"confidentiality": d.confidentiality, "creation": d.registration_date,
				"expiry_date": d.expiry_date, "attached_to": d.source_document,
				"file_url": d.file_attachment, "file_type": "link",
			})
	# ISO 19650 Controlled Document Environment entries for this contract
	if _has_doctype("Construction CDE Document") and contract_name:
		cde_docs = frappe.get_all(
			"Construction CDE Document",
			fields=["name", "document_number", "document_title", "revision",
			        "version_number", "cde_status", "approval_status",
			        "iso19650_stage", "suitability_code", "issued_date",
			        "file_attachment", "project_contract"],
			filters={"project_contract": contract_name, "docstatus": ["<", 2]},
			order_by="creation desc", limit_page_length=100)
		for d in cde_docs:
			items.append({
				"name": d.name, "file_name": d.document_title or d.document_number or d.name,
				"kind": "cde", "category": "cde",
				"revision": d.revision, "status": d.cde_status,
				"approval_status": d.approval_status,
				"iso19650_stage": d.iso19650_stage,
				"suitability_code": d.suitability_code,
				"cde_name": d.name,
				"creation": d.issued_date,
				"attached_to": d.project_contract,
				"file_url": d.file_attachment, "file_type": "link",
			})
	items.sort(key=lambda x: x.get("creation") or "", reverse=True)
	return {"items": items[:150], "count": len(items)}


def _resource_over_allocations(contract_name):
	"""Per-day overloads from the PM resource-leveling engine (8h/day capacity)."""
	if not contract_name or not _has_doctype("PM Resource Assignment"):
		return []
	try:
		from omnexa_projects_pm.resource_leveling import detect_resource_overloads
		rows = detect_resource_overloads(contract_name)
	except Exception:
		return []
	worst = {}
	for r in rows:
		key = r.get("resource") or "?"
		if key not in worst or r["overload_hours"] > worst[key]["overload_hours"]:
			worst[key] = r
	out_rows = [{
		"who": key, "date": r.get("date"), "planned": r.get("hours"),
		"capacity": r.get("capacity"), "pct": round((r.get("hours") or 0) / (r.get("capacity") or 1) * 100),
	} for key, r in worst.items()]
	return out_rows[:10]


def _alerts(project_name, contract_name):
	alerts = []
	for ov in _resource_over_allocations(contract_name):
		alerts.append({"severity": "warning", "type": "resource_over_allocation",
		               "title": f"Resource over-allocated: {ov['who']}",
		               "detail": f"{ov['date']}: {ov['planned']}h vs {ov['capacity']}h capacity",
		               "link_doctype": "PM Resource Assignment", "link_name": ""})
	if contract_name and _has_doctype("PM WBS Task"):
		overdue = frappe.db.sql(
			"""SELECT name, task_name, planned_end FROM `tabPM WBS Task`
			   WHERE project=%s AND status NOT IN ('Completed','Cancelled')
			     AND planned_end < %s AND docstatus<2 ORDER BY planned_end LIMIT 10""",
			(contract_name, today()), as_dict=True)
		for t in overdue:
			alerts.append({"severity": "danger", "type": "overdue_task", "title": t.task_name,
			               "detail": f"Planned end {t.planned_end}", "link_doctype": "PM WBS Task", "link_name": t.name})
	if project_name and frappe.db.exists("Project", project_name):
		end = frappe.db.get_value("Project", project_name, "end_date")
		if end and getdate(end) >= getdate(today()) and (getdate(end) - getdate(today())).days <= 30:
			alerts.append({"severity": "warning", "type": "deadline", "title": "Project end date approaching",
			               "detail": f"Ends {end}", "link_doctype": "Project", "link_name": project_name})
	# Defects-liability expiry: retention still held past estimated DLP end
	if contract_name and frappe.db.exists("Project Contract", contract_name):
		dlp_end = frappe.db.get_value("Project Contract", contract_name, "defects_liability_end_date")
		retention = flt(frappe.db.get_value("Project Contract", contract_name, "retention_held_to_date"))
		if dlp_end and retention > 0 and getdate(dlp_end) < getdate(today()):
			alerts.append({"severity": "warning", "type": "dlp_expired",
			               "title": "Defects liability period ended",
			               "detail": f"DLP ended {dlp_end}; retention {retention:,.2f} eligible for release review",
			               "link_doctype": "Project Contract", "link_name": contract_name})
	fin = _finance(project_name, contract_name)
	thr = None
	if project_name and frappe.db.exists("Project", project_name):
		thr = flt(frappe.db.get_value("Project", project_name, "variance_threshold_percent"))
	if fin.get("contract_value") and fin.get("gl_actuals") and thr:
		variance_pct = (fin["gl_actuals"] / fin["contract_value"]) * 100 if fin["contract_value"] else 0
		if variance_pct > thr:
			alerts.append({"severity": "warning", "type": "budget_variance",
			               "title": f"Cost at {variance_pct:.0f}% of contract value",
			               "detail": f"Threshold {thr}%", "link_doctype": "Project", "link_name": project_name})
	return alerts


def _links(project_name, contract_name):
	return {
		"new_task": {"doctype": "PM WBS Task", "project": contract_name},
		"new_stage": {"doctype": "PM WBS Task", "project": contract_name, "parent_task": ""},
		"new_boq": {"doctype": "BOQ Item", "project_contract": contract_name},
		"new_change": {"doctype": "PM Change Request", "project": contract_name},
		"new_issue": {"doctype": "PM Issue Log", "project": contract_name},
		"new_risk": {"doctype": "Risk Register", "project": contract_name},
		"new_resource": {"doctype": "PM Resource Assignment", "project": contract_name},
		"project": project_name, "contract": contract_name,
	}


# ---------------------------------------------------------------------------
# CDE (ISO 19650) workflow actions surfaced inside the control center
# ---------------------------------------------------------------------------

_CDE_APPROVAL_ACTIONS = {
	"submit_review": {"from": {"Draft", "Rejected"}, "to": "Under Review"},
	"approve": {"from": {"Under Review"}, "to": "Approved"},
	"reject": {"from": {"Under Review"}, "to": "Rejected"},
	"resubmit": {"from": {"Rejected"}, "to": "Draft"},
}


@frappe.whitelist()
def cde_action(document_name: str, action: str) -> dict:
	"""Advance a Construction CDE Document through its review/publish cycle.

	Actions: submit_review | approve | reject | resubmit | share | publish | archive.
	Server-side guards mirror the doctype rules (transition matrix, publish
	roles) so the PCC cannot bypass them.
	"""
	if not frappe.db.exists("Construction CDE Document", document_name):
		frappe.throw("Document not found", exc=frappe.DoesNotExistError)
	doc = frappe.get_doc("Construction CDE Document", document_name)
	if not frappe.has_permission("Construction CDE Document", "write", doc=doc):
		frappe.throw("No permission to modify this document", frappe.PermissionError)

	if action in _CDE_APPROVAL_ACTIONS:
		spec = _CDE_APPROVAL_ACTIONS[action]
		if doc.approval_status not in spec["from"]:
			frappe.throw(
				f"Cannot {action.replace('_', ' ')} from approval status "
				f"'{doc.approval_status}'.")
		if action in ("approve", "reject"):
			from omnexa_projects_pm.pm_approvals import user_can_approve_pm
			if not user_can_approve_pm():
				frappe.throw("Only PM approver roles can approve/reject CDE documents.",
				             frappe.PermissionError)
		doc.approval_status = spec["to"]
		doc.save()
	elif action in ("share", "publish", "archive"):
		mapping = {"share": "Shared", "publish": "Published", "archive": "Archived"}
		target = mapping[action]
		if action == "publish":
			from omnexa_construction.cde_workflow import user_can_publish_cde
			if not user_can_publish_cde():
				frappe.throw(
					"Only Document Controller / Project Manager can publish CDE documents.",
					frappe.PermissionError)
		doc.cde_status = target
		doc.save()  # controller validates transition + auto-transmittal on publish
	else:
		frappe.throw(f"Unknown CDE action '{action}'")

	return {"name": doc.name, "cde_status": doc.cde_status,
	        "approval_status": doc.approval_status}
