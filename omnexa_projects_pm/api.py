from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import add_days, getdate, today

from omnexa_projects_pm.cpm_engine import _compute_cpm_for_project


@frappe.whitelist()
def cpm_timeline(project: str | None = None):
	task_filters = {"docstatus": ["<", 2]}
	if project:
		task_filters["project"] = project
	tasks = frappe.get_all(
		"PM WBS Task",
		fields=[
			"name", "project", "task_name", "planned_start", "planned_end",
			"actual_start", "actual_end", "progress_percent",
			"baseline_start", "baseline_end", "status", "milestone",
		],
		filters=task_filters,
		limit_page_length=5000,
	)
	if not tasks:
		return {"items": []
	}

	dependencies = frappe.get_all(
		"PM Task Dependency",
		fields=["parent", "depends_on_task", "dependency_type", "lag_days"],
		limit_page_length=10000,
	)

	by_project = {}
	for t in tasks:
		by_project.setdefault(t.project, []).append(t)

	items = []
	for project_name, project_tasks in by_project.items():
		task_names = {t.name for t in project_tasks}
		project_deps = [d for d in dependencies if d.parent in task_names and d.depends_on_task in task_names]
		cpm_rows = _compute_cpm_for_project(project_tasks, project_deps, project_name)
		cpm_by_name = {r["name"]: r for r in cpm_rows}
		preds = {}
		for d in project_deps:
			preds.setdefault(d.parent, []).append(
				{"task": d.depends_on_task, "type": d.dependency_type, "lag": d.lag_days}
			)
		for t in project_tasks:
			r = cpm_by_name.get(t.name) or {}
			items.append(
				{
					"id": t.name,
					"project": t.project,
					"title": t.task_name,
					"start_offset": r.get("es"),
					"end_offset": r.get("ef"),
					"float_days": r.get("total_float"),
					"is_critical": r.get("cpm_flag") == "Critical",
					"marker": r.get("gantt_marker") or "",
					"planned_start": str(t.planned_start) if t.planned_start else None,
					"planned_end": str(t.planned_end) if t.planned_end else None,
					"actual_start": str(t.actual_start) if t.actual_start else None,
					"actual_end": str(t.actual_end) if t.actual_end else None,
					"progress": t.progress_percent or 0,
					"baseline_start": str(t.baseline_start) if t.baseline_start else None,
					"baseline_end": str(t.baseline_end) if t.baseline_end else None,
					"status": t.status,
					"milestone": t.milestone,
					"predecessors": preds.get(t.name, []),
	}
			)

	items.sort(key=lambda x: (x["project"] or "", x["start_offset"], x["id"]))
	return {"items": items
	}


@frappe.whitelist()
def cpm_timeline_calendar(project: str | None = None):
	offset_data = cpm_timeline(project=project)
	items = offset_data.get("items", [])
	if not items:
		return {"items": []
	}

	base_dates = _project_base_dates(project)
	fallback = getdate()
	out = []
	for row in items:
		base = base_dates.get(row["project"]) or fallback
		start_date = add_days(base, row["start_offset"])
		# end_offset is EF style, so subtract one day for inclusive end date.
		end_date = add_days(base, max(0, row["end_offset"] - 1))
		out.append(
			{
				**row,
				"base_date": str(base),
				"start_date": str(start_date),
				"end_date": str(end_date)
	}
		)
	return {"items": out
	}


def _project_base_dates(project: str | None = None) -> dict[str, object]:
	base_dates = {}

	baseline_filters = {"docstatus": ["<", 2]}
	if project:
		baseline_filters["project"] = project
	for row in frappe.get_all(
		"PM Baseline Snapshot",
		fields=["project", "baseline_date"],
		filters=baseline_filters,
		order_by="baseline_date asc",
		limit_page_length=5000,
	):
		if row.project and row.project not in base_dates and row.baseline_date:
			base_dates[row.project] = getdate(row.baseline_date)

	task_filters = {"docstatus": ["<", 2]}
	if project:
		task_filters["project"] = project
	for row in frappe.get_all(
		"PM WBS Task",
		fields=["project", "planned_start"],
		filters=task_filters,
		order_by="planned_start asc",
		limit_page_length=5000,
	):
		if row.project and row.project not in base_dates and row.planned_start:
			base_dates[row.project] = getdate(row.planned_start)

	if project and project not in base_dates:
		contract_start = frappe.db.get_value("Project Contract", project, "planned_start")
		base_dates[project] = getdate(contract_start) if contract_start else getdate()

	return base_dates

@frappe.whitelist()
def preview_sector_kpi(scenario: str | None = None, params: str | None = None) -> dict:
	"""SAP Wave C — sector KPI preview (omnexa_core bridge)."""
	from omnexa_core.omnexa_core.vertical_api import preview_sector_kpi as _core_preview

	return _core_preview("projects_pm", scenario=scenario, params=params)



@frappe.whitelist()
def reschedule_wbs_task(task: str, new_start: str, new_end: str | None = None) -> dict:
	"""Drag-drop reschedule: shift a WBS task's planned window.

	``new_end`` may be omitted to keep the original duration. Dependency
	constraints are NOT enforced here — CPM recalculates on next load and
	surfaces violations via float/critical flags.
	"""
	if not frappe.db.exists("PM WBS Task", task):
		frappe.throw(_("PM WBS Task {0} does not exist.").format(task))
	start = getdate(new_start)
	doc = frappe.get_doc("PM WBS Task", task)
	if doc.status in ("Completed", "Cancelled"):
		frappe.throw(_("Cannot reschedule a {0} task.").format(doc.status))
	if new_end:
		end = getdate(new_end)
	else:
		old_start, old_end = getdate(doc.planned_start), getdate(doc.planned_end)
		days = max(0, (old_end - old_start).days) if old_start and old_end else 0
		end = add_days(start, days)
	if end < start:
		frappe.throw(_("Planned end cannot be before planned start."))
	doc.planned_start = start
	doc.planned_end = end
	doc.save(ignore_permissions=True)
	return {"task": task, "planned_start": str(start), "planned_end": str(end)}


@frappe.whitelist()
def capture_schedule_baseline(project_contract: str) -> dict:
	"""Snapshot current planned dates as the schedule baseline.

	Writes baseline_start/baseline_end on every WBS task of the contract
	and creates a PM Baseline Snapshot header for variance reporting.
	"""
	if not frappe.db.exists("Project Contract", project_contract):
		frappe.throw(_("Project Contract {0} does not exist.").format(project_contract))
	tasks = frappe.get_all(
		"PM WBS Task",
		filters={"project": project_contract, "docstatus": ["<", 2]},
		fields=["name", "planned_start", "planned_end"],
		limit_page_length=5000,
	)
	count = 0
	for t in tasks:
		if not t.planned_start:
			continue
		frappe.db.set_value(
			"PM WBS Task", t.name,
			{"baseline_start": t.planned_start, "baseline_end": t.planned_end or t.planned_start},
			update_modified=False,
		)
		count += 1
	snap = frappe.get_doc({
		"doctype": "PM Baseline Snapshot",
		"project": project_contract,
		"baseline_date": today(),
		"snapshot_reference": "Gantt capture",
	})
	snap.insert(ignore_permissions=True)
	return {"tasks": count, "snapshot": snap.name}


# ---------------------------------------------------------------------------
# Strict hierarchy link searches: Stage -> Milestone -> Task
# ---------------------------------------------------------------------------

def _link_search_kwargs(
	doctype=None, txt=None, searchfield=None, start=0, page_length=10, filters=None, **_kw
):
	"""Normalize frappe.desk.search positional/kwarg calling conventions."""
	if isinstance(filters, str):
		try:
			filters = json.loads(filters)
		except ValueError:
			filters = None
	filters = filters or {}
	if isinstance(filters, dict):
		_kw.update({k: v for k, v in filters.items() if v not in (None, "")})
	return txt or "", int(start or 0), int(page_length or 10), _kw


def _like_search(rows, needle, label_keys):
	needle = (needle or "").strip().lower()
	if not needle:
		return rows
	out = []
	for r in rows:
		if needle in (r.get("name") or "").lower() or any(
			needle in str(r.get(k) or "").lower() for k in label_keys
		):
			out.append(r)
	return out


@frappe.whitelist()
def search_project_stages_for_link(
	doctype=None, txt=None, searchfield=None, start=0, page_length=10, filters=None, **kw
):
	"""Stages selectable for a milestone: stages bound to the contract,
	plus legacy stages of the contract's project that have no contract link."""
	txt, start, page_length, kw = _link_search_kwargs(
		doctype, txt, searchfield, start, page_length, filters, **kw
	)
	contract = kw.get("project_contract")
	fields = ["name", "stage_name", "stage_name_ar", "stage_code", "stage_type", "sequence_no", "status", "project_contract"]
	if contract:
		project_name = frappe.db.get_value("Project Contract", contract, "project")
		rows = frappe.get_list(
			"PM Project Stage",
			filters={"project_contract": contract, "docstatus": ["<", 2]},
			fields=fields,
			order_by="sequence_no, creation",
			limit_page_length=500,
		)
		if project_name:
			linked = {r.name for r in rows}
			extra = frappe.get_list(
				"PM Project Stage",
				filters={
					"project": project_name,
					"docstatus": ["<", 2],
					"project_contract": ["in", ["", None]],
				},
				fields=fields,
				order_by="sequence_no, creation",
				limit_page_length=500,
			)
			rows += [r for r in extra if r.name not in linked]
	else:
		# Hierarchy-first UX: stage is picked before the contract, so search
		# across all contracts (optionally narrowed by company).
		filters = {"docstatus": ["<", 2]}
		company = kw.get("company")
		if company:
			filters["company"] = company
		rows = frappe.get_list(
			"PM Project Stage",
			filters=filters,
			fields=fields,
			order_by="creation",
			limit_page_length=500,
		)
	rows = _like_search(rows, txt, ["stage_name", "stage_name_ar", "stage_code"])
	return [
		(
			r.name,
			" · ".join(
				p for p in [r.stage_name or r.name, r.stage_name_ar, r.project_contract] if p
			),
		)
		for r in rows[start : start + page_length]
	]


@frappe.whitelist()
def get_stage_context(stage_name: str) -> dict:
	"""Return contract + org scope for a stage — used by milestone/task forms
	to derive the read-only ``project`` field as soon as a stage is picked."""
	if not stage_name or not frappe.db.exists("PM Project Stage", stage_name):
		return {}
	row = frappe.db.get_value(
		"PM Project Stage", stage_name,
		["project_contract", "project", "company", "branch", "activity"], as_dict=True,
	)
	if not row:
		return {}
	contract = row.project_contract
	if not contract and row.project:
		contract = frappe.db.get_value(
			"Project Contract", {"project": row.project, "docstatus": ["<", 2]}, "name"
		)
	company, branch = row.company, row.branch
	activity = row.activity
	if contract:
		c = frappe.db.get_value(
			"Project Contract", contract, ["project", "company", "branch"], as_dict=True
		)
		if c:
			company = company or c.company
			branch = branch or c.branch
			if not activity and c.project:
				activity = frappe.db.get_value("Project", c.project, "activity")
	return {
		"project_contract": contract,
		"project": row.project,
		"company": company,
		"branch": branch,
		"activity": activity,
	}


@frappe.whitelist()
def search_milestones_for_contract(
	doctype=None, txt=None, searchfield=None, start=0, page_length=10, filters=None, **kw
):
	"""Milestones selectable for a WBS task: milestones of the same contract."""
	txt, start, page_length, kw = _link_search_kwargs(
		doctype, txt, searchfield, start, page_length, filters, **kw
	)
	contract = kw.get("project_contract")
	fields = ["name", "milestone_name", "status", "stage", "project"]
	if contract:
		rows = frappe.get_list(
			"PM Milestone",
			filters={"project": contract, "docstatus": ["<", 2]},
			fields=fields,
			order_by="creation",
			limit_page_length=500,
		)
	else:
		# Hierarchy-first UX: milestone is picked before the contract.
		rows = frappe.get_list(
			"PM Milestone",
			filters={"docstatus": ["<", 2]},
			fields=fields,
			order_by="creation",
			limit_page_length=500,
		)
	rows = _like_search(rows, txt, ["milestone_name"])
	return [
		(
			r.name,
			" · ".join(p for p in [r.milestone_name or r.name, r.project, r.status] if p),
		)
		for r in rows[start : start + page_length]
	]
