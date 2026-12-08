# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Hierarchical rollup: PM WBS Task → PM Milestone → PM Project Stage → Project.

Every level computes progress %, planned cost and actual cost from its
children so the whole project tree stays consistent:

    Task (progress_percent, planned_cost, actual_cost)
      └─ Milestone  (weighted by milestone.weight_percent / task.weight_percent)
           └─ Stage    (weighted by stage.weight_percent / milestone.weight_percent)
                └─ Project.progress (weighted by stage.weight_percent)

Costs flow upward from task.actual_cost (fed by gl_cost_bridge) and
planned_cost. Labour / materials / direct / indirect detail lives on
Project Budget lines (cost_category) and PM Resource Assignments.
"""

from __future__ import annotations

import json

import frappe
from frappe.utils import flt


def _category_breakdown(rows) -> str:
	"""{cost_category: {planned, actual}} JSON for labour/material/direct/indirect splits."""
	out: dict[str, dict] = {}
	for r in rows:
		cat = (r.get("cost_category") or "Other").strip() or "Other"
		bucket = out.setdefault(cat, {"planned": 0.0, "actual": 0.0})
		bucket["planned"] += flt(r.get("planned_cost"))
		bucket["actual"] += flt(r.get("actual_cost"))
	for b in out.values():
		b["planned"] = round(b["planned"], 2)
		b["actual"] = round(b["actual"], 2)
	return json.dumps(out, ensure_ascii=False) if out else ""


def _rollup_values(rows, with_breakdown: bool) -> dict:
	values = {
		"progress_percent": round(_weighted_progress(rows), 2),
	}
	costs = _sums(rows, "planned_cost", "actual_cost")
	values["planned_cost"] = round(costs["planned_cost"], 2)
	values["actual_cost"] = round(costs["actual_cost"], 2)
	if with_breakdown:
		values["cost_breakdown"] = _category_breakdown(rows)
	return values


def _weighted_progress(rows) -> float:
	"""Weight rows by weight_percent; fall back to simple average."""
	total_w = sum(flt(r.get("weight_percent")) for r in rows)
	if total_w > 0:
		return sum(flt(r.get("progress_percent")) * flt(r.get("weight_percent")) for r in rows) / total_w
	if not rows:
		return 0.0
	return sum(flt(r.get("progress_percent")) for r in rows) / len(rows)


def _sums(rows, *fields) -> dict:
	out = {f: 0.0 for f in fields}
	for r in rows:
		for f in fields:
			out[f] += flt(r.get(f))
	return out


def _db_set(doctype, name, values: dict) -> None:
	"""Persist computed values without re-triggering validate hooks."""
	if not values:
		return
	frappe.db.set_value(doctype, name, values, update_modified=False)


def recompute_milestone(milestone: str) -> dict:
	"""Aggregate linked PM WBS Tasks into the milestone."""
	if not milestone or not frappe.db.exists("PM Milestone", milestone):
		return {}
	rows = frappe.get_all(
		"PM WBS Task",
		filters={"milestone": milestone, "docstatus": ["<", 2]},
		fields=["name", "progress_percent", "weight_percent", "planned_cost", "actual_cost", "cost_category"],
		limit_page_length=5000,
	)
	values = _rollup_values(rows, with_breakdown=True)
	_db_set("PM Milestone", milestone, values)
	return values


def recompute_stage(stage: str) -> dict:
	"""Aggregate the stage's milestones (each already rolled up from tasks)."""
	if not stage or not frappe.db.exists("PM Project Stage", stage):
		return {}
	milestones = frappe.get_all(
		"PM Milestone",
		filters={"stage": stage, "docstatus": ["<", 2]},
		fields=["name", "progress_percent", "weight_percent", "planned_cost", "actual_cost", "cost_breakdown"],
		limit_page_length=5000,
	)
	values = _rollup_values(milestones, with_breakdown=False)
	# Merge child category breakdowns so the stage shows the same split.
	merged: dict[str, dict] = {}
	for m in milestones:
		try:
			for cat, b in (json.loads(m.cost_breakdown or "{}") or {}).items():
				bucket = merged.setdefault(cat, {"planned": 0.0, "actual": 0.0})
				bucket["planned"] += flt(b.get("planned"))
				bucket["actual"] += flt(b.get("actual"))
		except Exception:
			continue
	if merged:
		for b in merged.values():
			b["planned"] = round(b["planned"], 2)
			b["actual"] = round(b["actual"], 2)
		values["cost_breakdown"] = json.dumps(merged, ensure_ascii=False)
	_db_set("PM Project Stage", stage, values)
	return values


def recompute_project(project_name: str) -> dict:
	"""Roll stage progress up to the core Project.progress field."""
	if not project_name or not frappe.db.exists("Project", project_name):
		return {}
	# Stages link to Project Contract rows; collect contracts for this project.
	contracts = frappe.get_all(
		"Project Contract",
		filters={"project": project_name, "docstatus": ["<", 2]},
		pluck="name",
		limit_page_length=200,
	)
	if not contracts:
		return {}
	stages = frappe.get_all(
		"PM Project Stage",
		filters={"project": ["in", contracts], "docstatus": ["<", 2]},
		fields=["name", "progress_percent", "weight_percent", "planned_cost", "actual_cost"],
		limit_page_length=5000,
	)
	progress = _weighted_progress(stages)
	costs = _sums(stages, "planned_cost", "actual_cost")
	values = {
		"progress": round(progress, 2),
		"planned_cost": round(costs["planned_cost"], 2),
		"actual_cost": round(costs["actual_cost"], 2),
	}
	# Project has a progress field; cost fields may not exist — write what exists.
	meta = frappe.get_meta("Project")
	payload = {k: v for k, v in values.items() if meta.has_field(k)}
	if payload:
		frappe.db.set_value("Project", project_name, payload, update_modified=False)
	return values


def recompute_for_task(task_name: str) -> None:
	"""Entry point after a WBS task save: task → milestone → stage → project."""
	if not task_name or not frappe.db.exists("PM WBS Task", task_name):
		return
	row = frappe.db.get_value(
		"PM WBS Task", task_name, ["milestone", "project"], as_dict=True
	)
	if not row:
		return
	if row.milestone:
		recompute_milestone(row.milestone)
		stage = frappe.db.get_value("PM Milestone", row.milestone, "stage")
	else:
		stage = None
	if stage:
		recompute_stage(stage)
	_core_project = frappe.db.get_value("Project Contract", row.project, "project") if row.project else None
	if _core_project:
		recompute_project(_core_project)


def recompute_for_milestone(milestone_name: str) -> None:
	"""Entry point after a milestone save: milestone → stage → project."""
	if not milestone_name or not frappe.db.exists("PM Milestone", milestone_name):
		return
	row = frappe.db.get_value(
		"PM Milestone", milestone_name, ["stage", "project"], as_dict=True
	)
	if row and row.stage:
		recompute_stage(row.stage)
	if row and row.project:
		core = frappe.db.get_value("Project Contract", row.project, "project")
		if core:
			recompute_project(core)


def recompute_for_stage(stage_name: str) -> None:
	"""Entry point after a stage save: stage → project."""
	if not stage_name or not frappe.db.exists("PM Project Stage", stage_name):
		return
	contract = frappe.db.get_value("PM Project Stage", stage_name, "project")
	if contract:
		core = frappe.db.get_value("Project Contract", contract, "project")
		if core:
			recompute_project(core)


def recompute_all_for_contract(project_contract: str) -> dict:
	"""Full refresh used by the GL cost bridge after actual_cost sync."""
	milestones = frappe.get_all(
		"PM Milestone",
		filters={"project": project_contract, "docstatus": ["<", 2]},
		pluck="name",
		limit_page_length=5000,
	)
	for m in milestones:
		recompute_milestone(m)
	stages = frappe.get_all(
		"PM Project Stage",
		filters={"project": project_contract, "docstatus": ["<", 2]},
		pluck="name",
		limit_page_length=2000,
	)
	for s in stages:
		recompute_stage(s)
	core = frappe.db.get_value("Project Contract", project_contract, "project")
	project_result = recompute_project(core) if core else {}
	return {"milestones": len(milestones), "stages": len(stages), "project": project_result}
