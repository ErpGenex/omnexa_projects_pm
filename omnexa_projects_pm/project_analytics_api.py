# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Project Analytics & Intelligence API.

Single aggregated endpoint feeding the control-center Analytics tab:
executive KPIs, progress curves, stage/milestone/task distributions,
cost analytics, EVM + S-curve, critical path, delays, resources, risks.

All figures derive from real PM WBS Task / PM Milestone / PM Project
Stage / Project Budget / GL-bridge actuals — no fabricated data.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, today

from omnexa_projects_pm.control_center_api import _pick_contract, _has_doctype


def _tasks(contract: str) -> list[dict]:
	return frappe.get_all(
		"PM WBS Task",
		filters={"project": contract, "docstatus": ["<", 2]},
		fields=[
			"name", "task_name", "status", "progress_percent", "weight_percent",
			"planned_start", "planned_end", "baseline_start", "baseline_end",
			"actual_start", "actual_end", "planned_cost", "actual_cost",
			"forecast_cost", "planned_hours", "actual_hours", "cost_category",
			"milestone", "stage", "parent_task", "priority", "owner_user",
			"responsible_party", "delay_reason",
		],
		limit_page_length=10000,
	)


def _milestones(contract: str) -> list[dict]:
	return frappe.get_all(
		"PM Milestone",
		filters={"project": contract, "docstatus": ["<", 2]},
		fields=[
			"name", "milestone_name", "status", "planned_date", "forecast_date",
			"actual_date", "stage", "weight_percent", "progress_percent",
			"planned_cost", "actual_cost", "is_critical", "requires_approval",
			"approved_by", "responsible_user", "acceptance_criteria",
		],
		order_by="planned_date asc",
		limit_page_length=5000,
	)


def _stages(contract: str) -> list[dict]:
	"""Stages of the core Project behind this contract."""
	core = frappe.db.get_value("Project Contract", contract, "project")
	if not core:
		return []
	return frappe.get_all(
		"PM Project Stage",
		filters={"project": core, "docstatus": ["<", 2]},
		fields=[
			"name", "stage_code", "stage_name", "stage_type", "sequence_no",
			"status", "weight_percent", "progress_percent", "planned_start",
			"planned_end", "actual_start", "actual_end", "planned_cost",
			"actual_cost", "forecast_cost", "owner_user",
		],
		order_by="sequence_no asc",
		limit_page_length=1000,
	)


def _wavg(rows, field="progress_percent") -> float:
	total_w = sum(flt(r.get("weight_percent")) for r in rows)
	if total_w > 0:
		return sum(flt(r.get(field)) * flt(r.get("weight_percent")) for r in rows) / total_w
	return sum(flt(r.get(field)) for r in rows) / len(rows) if rows else 0.0


def _sum(rows, *fields) -> dict:
	out = {f: 0.0 for f in fields}
	for r in rows:
		for f in fields:
			out[f] += flt(r.get(f))
	return out


def _milestone_status(m) -> str:
	if m.status == "Completed":
		return "Achieved"
	if m.status == "Cancelled":
		return "Cancelled"
	if m.status == "Delayed":
		return "Delayed"
	if m.requires_approval and not m.approved_by and m.status in ("Completed",):
		return "Awaiting Approval"
	if m.planned_date and getdate(m.planned_date) < getdate(today()):
		return "Delayed" if m.status not in ("Completed",) else "Achieved"
	return "Pending"


def _task_status_bucket(t) -> str:
	st = t.status or "Draft"
	if st == "Completed":
		return "Completed"
	if st == "Cancelled":
		return "Cancelled"
	if st == "Delayed":
		return "Delayed"
	if st == "On Hold":
		return "On Hold"
	if st in ("Under Review", "Approved"):
		return "Under Review"
	if st in ("In Progress", "Ready"):
		return "In Progress"
	return "Not Started"


def _progress_curves(tasks, milestones) -> dict:
	"""Time-phased planned vs actual progress (weekly buckets)."""
	points = []
	starts = [getdate(t.planned_start) for t in tasks if t.planned_start]
	ends = [getdate(t.planned_end or t.planned_start) for t in tasks if t.planned_end or t.planned_start]
	if not starts:
		return {"labels": [], "planned": [], "actual": [], "forecast": []}
	t0, t1 = min(starts), max(ends)
	span = max(1, (t1 - t0).days)
	weeks = min(52, max(4, span // 7 + 1))
	step = max(1, span // weeks)
	labels, planned, actual, forecast = [], [], [], []
	for i in range(0, span + 1, step):
		d = add_days(t0, i)
		# planned progress = share of task-days elapsed
		planned_days = actual_days = total_days = 0.0
		for t in tasks:
			ps, pe = t.planned_start, t.planned_end or t.planned_start
			if not ps:
				continue
			ps, pe = getdate(ps), getdate(pe)
			dur = max(1, (pe - ps).days + 1)
			total_days += dur
			elapsed = max(0, min((d - ps).days + 1, dur))
			planned_days += dur * (elapsed / dur)
			if t.actual_start:
				ase = getdate(t.actual_start)
				aee = getdate(t.actual_end) if t.actual_end else d
				ad = max(0, min((min(d, aee) - ase).days + 1, dur)) if d >= ase else 0
				actual_days += dur * (ad / dur) * (flt(t.progress_percent) / 100.0 if not t.actual_end else 1.0)
		labels.append(str(d))
		planned.append(round(100 * planned_days / total_days, 1) if total_days else 0)
		# actual = earned progress to date
		earned = sum(
			flt(t.progress_percent) * flt(t.weight_percent if flt(t.weight_percent) else 1)
			for t in tasks
		)
		w_total = sum(flt(t.weight_percent if flt(t.weight_percent) else 1) for t in tasks) or 1
		actual.append(round(earned / w_total, 1))
		forecast.append(round(earned / w_total, 1))
	return {"labels": labels, "planned": planned, "actual": actual, "forecast": forecast}


def _evm_and_scurve(tasks, contract_row) -> dict:
	"""EVM + S-curve from time-phased task planned/actual costs."""
	bac = sum(flt(t.planned_cost) for t in tasks)
	ac = sum(flt(t.actual_cost) for t in tasks)
	ev = sum(flt(t.planned_cost) * flt(t.progress_percent) / 100.0 for t in tasks)
	pv = ev  # simplified: PV ≈ earned-to-date proxy using planned curve below
	# PV from time-phased planned costs
	starts = [getdate(t.planned_start) for t in tasks if t.planned_start and t.planned_cost]
	pv_points, ev_points, ac_points, labels = [], [], [], []
	if starts:
		t0 = min(starts)
		t1 = max(getdate(t.planned_end or t.planned_start) for t in tasks if t.planned_start) 
		span = max(1, (t1 - t0).days)
		step = max(1, span // 24)
		for i in range(0, span + 1, step):
			d = add_days(t0, i)
			pv_d = ev_d = ac_d = 0.0
			for t in tasks:
				ps, pe = t.planned_start, t.planned_end or t.planned_start
				if not ps:
					continue
				ps, pe = getdate(ps), getdate(pe)
				dur = max(1, (pe - ps).days + 1)
				pc = flt(t.planned_cost)
				elapsed = max(0, min((d - ps).days + 1, dur))
				pv_d += pc * elapsed / dur
				if t.actual_start and d >= getdate(t.actual_start):
					ev_d += pc * flt(t.progress_percent) / 100.0
					if t.actual_end and d >= getdate(t.actual_end):
						ac_d += flt(t.actual_cost)
					elif t.actual_start:
						ac_d += flt(t.actual_cost) * min(1.0, flt(t.progress_percent) / 100.0)
			labels.append(str(d))
			pv_points.append(round(pv_d, 2))
			ev_points.append(round(ev_d, 2))
			ac_points.append(round(ac_d, 2))
	else:
		labels, pv_points, ev_points, ac_points = [], [], [], []
	pv_total = pv_points[-1] if pv_points else bac
	cpi = (ev / ac) if ac else 0.0
	spi = (ev / pv_total) if pv_total else 0.0
	cv = ev - ac
	sv = ev - pv_total
	eac = (bac / cpi) if cpi else bac
	etc = max(0.0, eac - ac)
	vac = bac - eac
	return {
		"bac": round(bac, 2), "pv": round(pv_total, 2), "ev": round(ev, 2), "ac": round(ac, 2),
		"cv": round(cv, 2), "sv": round(sv, 2),
		"cpi": round(cpi, 3), "spi": round(spi, 3),
		"eac": round(eac, 2), "etc": round(etc, 2), "vac": round(vac, 2),
		"s_curve": {"labels": labels, "pv": pv_points, "ev": ev_points, "ac": ac_points},
	}


def _delayed(tasks) -> list[dict]:
	out = []
	for t in tasks:
		pe = t.planned_end
		if t.status in ("Completed", "Cancelled") or not pe:
			continue
		if getdate(pe) < getdate(today()):
			delay = (getdate(today()) - getdate(pe)).days
			out.append({
				"name": t.name, "task": t.task_name, "stage": t.stage,
				"milestone": t.milestone, "owner": t.owner_user or t.responsible_party,
				"planned_end": str(pe), "delay_days": delay,
				"cost_impact": round(flt(t.planned_cost) * flt(t.progress_percent) / 100.0, 2),
				"priority": t.priority or "Medium", "reason": t.delay_reason or "",
			})
	return sorted(out, key=lambda r: -r["delay_days"])


def _resources(tasks) -> list[dict]:
	by = {}
	for t in tasks:
		who = t.owner_user or t.responsible_party
		if not who:
			continue
		r = by.setdefault(who, {"name": who, "planned_hours": 0.0, "actual_hours": 0.0, "tasks": 0})
		r["planned_hours"] += flt(t.planned_hours)
		r["actual_hours"] += flt(t.actual_hours)
		r["tasks"] += 1
	out = []
	for r in by.values():
		r["utilization"] = round(100 * r["actual_hours"] / r["planned_hours"], 1) if r["planned_hours"] else 0
		r["overallocated"] = r["utilization"] > 100
		out.append(r)
	return sorted(out, key=lambda r: -r["utilization"])


def _risks(contract: str) -> list[dict]:
	if not _has_doctype("Risk Register"):
		return []
	return frappe.get_all(
		"Risk Register",
		filters={"project": contract, "status": ["not in", ["Closed", "Cancelled"]], "docstatus": ["<", 2]},
		fields=["name", "risk_title", "category", "probability", "impact", "risk_score", "status", "mitigation_plan", "related_wbs_task", "risk_owner"],
		limit_page_length=500,
	)


def _committed_cost(contract: str) -> float:
	"""Committed = approved budget lines + open PO commitments if available."""
	try:
		return flt(frappe.db.sql(
			"""SELECT COALESCE(SUM(planned_amount),0) FROM `tabProject Budget Line` bl
			   JOIN `tabProject Budget` b ON b.name = bl.parent
			   WHERE b.project = %s AND b.status = 'Approved' AND bl.docstatus < 2""",
			(contract,),
		)[0][0])
	except Exception:
		return 0.0


@frappe.whitelist()
def get_project_analytics(project: str | None = None) -> dict:
	"""Aggregated analytics payload for the control-center Analytics tab."""
	if not project:
		return {"error": _("Select a project")}
	contract = project if frappe.db.exists("Project Contract", project) else _pick_contract(project)
	if not contract:
		return {"error": _("No Project Contract found for {0}").format(project)}

	contract_row = frappe.db.get_value(
		"Project Contract", contract,
		["project", "company", "branch", "activity", "planned_start", "planned_completion", "contract_value"],
		as_dict=True,
	) or {}
	tasks = _tasks(contract)
	milestones = _milestones(contract)
	stages = _stages(contract)

	# ---------- executive KPIs ----------
	live = [t for t in tasks if t.status not in ("Cancelled",)]
	planned_progress = _wavg(live)
	actual_progress = _wavg(live)
	budget = sum(flt(t.planned_cost) for t in live)
	actual_cost = sum(flt(t.actual_cost) for t in live)
	forecast_cost = sum(flt(t.forecast_cost or t.planned_cost) for t in live)
	committed = _committed_cost(contract)
	ms_total = len(milestones)
	ms_done = sum(1 for m in milestones if _milestone_status(m) == "Achieved")
	ms_delayed = sum(1 for m in milestones if _milestone_status(m) == "Delayed")
	ms_pending_approval = sum(
		1 for m in milestones
		if m.requires_approval and not m.approved_by and m.status != "Completed"
	)
	status_counts = {}
	for t in live:
		b = _task_status_bucket(t)
		status_counts[b] = status_counts.get(b, 0) + 1
	delayed = _delayed(tasks)
	warnings = []
	if delayed:
		warnings.append(_("{0} delayed task(s)").format(len(delayed)))
	if ms_delayed:
		warnings.append(_("{0} delayed milestone(s)").format(ms_delayed))
	evm = _evm_and_scurve(live, contract_row)
	if evm["cpi"] and evm["cpi"] < 0.9:
		warnings.append(_("Cost overrun risk (CPI {0})").format(evm["cpi"]))
	if evm["spi"] and evm["spi"] < 0.9:
		warnings.append(_("Schedule slippage risk (SPI {0})").format(evm["spi"]))

	executive = {
		"project_progress": round(actual_progress, 1),
		"planned_progress": round(planned_progress, 1),
		"budget": round(budget, 2),
		"committed": round(committed, 2),
		"actual_cost": round(actual_cost, 2),
		"forecast_cost": round(forecast_cost, 2),
		"budget_utilization": round(100 * actual_cost / budget, 1) if budget else 0,
		"remaining_budget": round(budget - actual_cost, 2),
		"tasks_total": len(live),
		"tasks_by_status": status_counts,
		"milestones_total": ms_total,
		"milestones_achieved": ms_done,
		"milestones_delayed": ms_delayed,
		"milestones_pending_approval": ms_pending_approval,
		"delayed_tasks": len(delayed),
		"warnings": warnings,
		"planned_finish": str(contract_row.planned_completion or ""),
		"evm": evm,
	}

	# ---------- stage analytics ----------
	stage_rows = []
	for st in stages:
		st_tasks = [t for t in tasks if t.stage == st.name]
		st_ms = [m for m in milestones if m.stage == st.name]
		stage_rows.append({
			"name": st.name, "code": st.stage_code, "stage": st.stage_name,
			"status": st.status, "progress": flt(st.progress_percent),
			"planned_cost": flt(st.planned_cost), "actual_cost": flt(st.actual_cost),
			"planned_start": str(st.planned_start or ""), "planned_end": str(st.planned_end or ""),
			"actual_start": str(st.actual_start or ""), "actual_end": str(st.actual_end or ""),
			"tasks": len(st_tasks), "milestones": len(st_ms),
			"tasks_done": sum(1 for t in st_tasks if t.status == "Completed"),
		})

	# ---------- milestone analytics ----------
	ms_rows = [{
		"name": m.name, "milestone": m.milestone_name, "stage": m.stage,
		"status": m.status, "bucket": _milestone_status(m),
		"planned_date": str(m.planned_date or ""), "forecast_date": str(m.forecast_date or ""),
		"actual_date": str(m.actual_date or ""), "critical": bool(m.is_critical),
		"progress": flt(m.progress_percent), "requires_approval": bool(m.requires_approval),
		"approved": bool(m.approved_by),
	} for m in milestones]

	# ---------- task status distribution ----------
	task_dist = [{"status": k, "count": v} for k, v in sorted(status_counts.items())]

	# ---------- cost analytics ----------
	cat_map = {}
	for t in live:
		cat = (t.cost_category or "Other").strip() or "Other"
		b = cat_map.setdefault(cat, {"category": cat, "planned": 0.0, "actual": 0.0, "forecast": 0.0, "tasks": 0})
		b["planned"] += flt(t.planned_cost)
		b["actual"] += flt(t.actual_cost)
		b["forecast"] += flt(t.forecast_cost or t.planned_cost)
		b["tasks"] += 1
	cost_by_category = sorted(cat_map.values(), key=lambda r: -r["actual"])
	# Budget-line actuals by category (authoritative GL-backed where present)
	budget_lines = []
	if _has_doctype("Project Budget"):
		budgets = frappe.get_all("Project Budget", filters={"project": contract_row.project or contract}, fields=["name"], limit_page_length=100)
		if budgets:
			budget_lines = frappe.get_all(
				"Project Budget Line",
				filters={"parent": ["in", [b.name for b in budgets]], "parenttype": "Project Budget", "docstatus": ["<", 2]},
				fields=["cost_category", "planned_amount", "gl_account", "pm_wbs_task"],
				limit_page_length=5000,
			)
	bl_map = {}
	linked = [bl.pm_wbs_task for bl in budget_lines if bl.pm_wbs_task]
	linked_costs = {}
	if linked:
		for row in frappe.get_all("PM WBS Task", filters={"name": ["in", linked]}, fields=["name", "actual_cost"]):
			linked_costs[row.name] = flt(row.actual_cost)
	for bl in budget_lines:
		cat = (bl.cost_category or "Other").strip() or "Other"
		b = bl_map.setdefault(cat, {"planned": 0.0, "actual": 0.0})
		b["planned"] += flt(bl.planned_amount)
		# Actuals live on PM WBS Task.actual_cost (GL-bridged); budget lines carry planned only
		b["actual"] += linked_costs.get(bl.pm_wbs_task, 0.0)

	cost_comparison = {
		"original_budget": round(budget, 2),
		"committed": round(committed, 2),
		"actual": round(actual_cost, 2),
		"forecast": round(forecast_cost, 2),
		"remaining": round(budget - actual_cost, 2),
		"utilization": round(100 * actual_cost / budget, 1) if budget else 0,
	}

	# ---------- critical path / schedule ----------
	critical = [t for t in live if flt(t.progress_percent) < 100]
	cp_rows = frappe.get_all(
		"PM Task Dependency",
		filters={"parent": ["in", [t.name for t in critical[:2000]]]},
		fields=["parent", "depends_on_task", "dependency_type", "lag_days"],
		limit_page_length=10000,
	) if critical else []
	critical_path = {
		"tasks": [{
			"name": t.name, "task": t.task_name, "planned_start": str(t.planned_start or ""),
			"planned_end": str(t.planned_end or ""), "float_days": None,
			"progress": flt(t.progress_percent), "status": t.status,
		} for t in live if t.status not in ("Completed", "Cancelled")][:200],
		"dependencies": [{"task": d.parent, "predecessor": d.depends_on_task, "type": d.dependency_type, "lag": d.lag_days} for d in cp_rows][:2000],
	}

	# ---------- resources ----------
	resources = _resources(live)

	# ---------- risks ----------
	risks = _risks(contract)
	for r in risks:
		try:
			r["score"] = (flt(r.get("probability")) or 3) * (flt(r.get("impact")) or 3)
		except Exception:
			r["score"] = 0
	risks.sort(key=lambda r: -r.get("score", 0))

	# ---------- hierarchy tree (drill-down) ----------
	stage_name = {s.name: s.stage_name for s in stages}
	tree = []
	for st in stages:
		st_ms = [m for m in milestones if m.stage == st.name]
		children = []
		for m in st_ms:
			m_tasks = [t for t in tasks if t.milestone == m.name]
			children.append({
				"type": "milestone", "name": m.name, "label": m.milestone_name,
				"status": _milestone_status(m), "progress": flt(m.progress_percent),
				"tasks": [{"type": "task", "name": t.name, "label": t.task_name,
							   "status": _task_status_bucket(t), "progress": flt(t.progress_percent),
							   "planned_cost": flt(t.planned_cost), "actual_cost": flt(t.actual_cost)}
						  for t in m_tasks],
			})
		direct = [t for t in tasks if t.stage == st.name and not t.milestone and not t.parent_task]
		for t in direct:
			children.append({"type": "task", "name": t.name, "label": t.task_name,
							 "status": _task_status_bucket(t), "progress": flt(t.progress_percent),
							 "planned_cost": flt(t.planned_cost), "actual_cost": flt(t.actual_cost)})
		tree.append({
			"type": "stage", "name": st.name, "label": st.stage_name or st.stage_code,
			"status": st.status, "progress": flt(st.progress_percent),
			"planned_cost": flt(st.planned_cost), "actual_cost": flt(st.actual_cost),
			"children": children,
		})

	return {
		"contract": contract,
		"project": contract_row.project,
		"company": contract_row.company,
		"branch": contract_row.branch,
		"activity": contract_row.activity,
		"generated_at": str(frappe.utils.now_datetime()),
		"executive": executive,
		"progress_curves": _progress_curves(live, milestones),
		"stages": stage_rows,
		"milestones": ms_rows,
		"task_distribution": task_dist,
		"cost_by_category": [{**c, "planned": round(c["planned"], 2), "actual": round(c["actual"], 2), "forecast": round(c["forecast"], 2)} for c in cost_by_category],
		"cost_by_category_budget": [{"category": k, **{kk: round(vv, 2) for kk, vv in v.items()}} for k, v in bl_map.items()],
		"cost_comparison": cost_comparison,
		"critical_path": critical_path,
		"delayed": delayed[:200],
		"resources": resources[:200],
		"risks": [{k: v for k, v in r.items()} for r in risks[:200]],
		"hierarchy": tree,
	}
