from __future__ import annotations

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
