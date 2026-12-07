# Copyright (c) 2026, Omnexa
"""Generate PM WBS structure directly from a contract's BOQ items.

Mapping rules:
- One ``PM WBS Task`` per ``BOQ Item`` (linked via ``boq_item`` + backlink
  ``BOQ Item.pm_wbs_task``).
- BOQ hierarchy (``parent_boq_item``) maps to ``parent_task``.
- ``weight_percent`` = item ``planned_cost`` share within its sibling group
  (sibling weights always sum to ~100%, never above).
- Dates are distributed across the contract window proportional to cost
  share, preserving BOQ order; ``FS`` dependencies chain siblings.
- Non-destructive: refuses to run when the contract already has WBS tasks
  unless ``force=1``.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, today

from omnexa_projects_pm.template_api import _base_dates


def _contract(contract_name: str):
	if not frappe.db.exists("Project Contract", contract_name):
		frappe.throw(_("Project Contract {0} not found.").format(contract_name))
	return frappe.get_doc("Project Contract", contract_name)


def _boq_items(contract_name: str):
	return frappe.get_all(
		"BOQ Item",
		filters={"project_contract": contract_name, "docstatus": ["<", 2]},
		fields=[
			"name", "item_description", "section_name", "parent_boq_item",
			"quantity", "unit_of_measure", "planned_cost", "pm_wbs_task",
		],
		order_by="section_name asc, parent_boq_item asc, name asc",
	)


def _sibling_groups(items):
	"""Group item names by parent (None = root)."""
	groups: dict[str | None, list] = {}
	for it in items:
		groups.setdefault(it.parent_boq_item or None, []).append(it)
	return groups


def generate_wbs_from_boq(project_contract: str, force: int = 0) -> dict:
	contract = _contract(project_contract)
	items = _boq_items(project_contract)
	if not items:
		frappe.throw(_("No BOQ items found for contract {0}.").format(project_contract))

	existing = frappe.db.count("PM WBS Task", {"project": project_contract, "docstatus": ["<", 2]})
	linked = [i for i in items if i.pm_wbs_task]
	if (existing or linked) and not force:
		frappe.throw(
			_("Contract already has {0} WBS tasks ({1} BOQ items linked). Pass force=1 to regenerate.").format(existing, len(linked)),
			title=_("Validation"),
		)

	start, end, _contract_doc = _base_dates(project_contract)
	span = max((end - start).days, 1)

	groups = _sibling_groups(items)
	# cost totals per parent for weight/date allocation
	total_cost = sum(float(i.planned_cost or 0) for i in items) or float(len(items))

	name_by_item: dict[str, str] = {}
	created = []

	def _weight(group_items):
		group_total = sum(float(i.planned_cost or 0) for i in group_items) or float(len(group_items))
		out = []
		acc = 0.0
		for idx, it in enumerate(group_items):
			share = (float(it.planned_cost or 0) or (group_total / len(group_items))) / group_total * 100
			if idx == len(group_items) - 1:
				w = round(100 - acc, 2)
			else:
				w = round(share, 2)
				acc += w
			out.append((it, max(w, 0.01)))
		return out

	# create in parent-first order (roots, then children)
	ordered_parents = [None] + sorted({i.parent_boq_item for i in items if i.parent_boq_item})
	for parent_key in ordered_parents:
		group = groups.get(parent_key) or []
		if not group:
			continue
		parent_task = name_by_item.get(parent_key) if parent_key else None
		prev_task = None
		for it, weight in _weight(group):
			cost_share = (float(it.planned_cost or 0) or (total_cost / len(items))) / total_cost
			days = max(1, round(span * cost_share)) if span > 1 else 1
			if prev_task:
				# chain siblings sequentially inside the contract window
				prev_end = frappe.db.get_value("PM WBS Task", prev_task, "planned_end")
				s = add_days(prev_end, 1) if prev_end else start
			else:
				s = start
			e = min(add_days(s, days - 1), end)
			if e < s:
				e = s
			doc = frappe.get_doc({
				"doctype": "PM WBS Task",
				"project": project_contract,
				"task_name": (it.item_description or it.name)[:140],
				"boq_item": it.name,
				"parent_task": parent_task,
				"planned_start": s,
				"planned_end": e,
				"planned_cost": it.planned_cost or 0,
				"weight_percent": weight,
				"progress_percent": 0,
				"status": "Planned",
			})
			doc.insert()
			name_by_item[it.name] = doc.name
			created.append({"boq_item": it.name, "task": doc.name, "start": str(s), "end": str(e), "weight": weight})
			if prev_task:
				task_doc = frappe.get_doc("PM WBS Task", doc.name)
				task_doc.append("dependencies", {"depends_on_task": prev_task, "dependency_type": "FS", "lag_days": 0})
				task_doc.save()
			prev_task = doc.name
			frappe.db.set_value("BOQ Item", it.name, "pm_wbs_task", doc.name, update_modified=False)

	frappe.db.commit()
	return {
		"contract": project_contract,
		"created": len(created),
		"tasks": created,
		"total_boq_value": total_cost,
	}


def _recompute_weights(contract_name: str) -> None:
	"""Normalize weight_percent across BOQ-generated siblings per parent."""
	rows = frappe.get_all(
		"PM WBS Task",
		filters={"project": contract_name, "boq_item": ["is", "set"], "docstatus": ["<", 2]},
		fields=["name", "parent_task", "planned_cost"],
	)
	groups: dict = {}
	for r in rows:
		groups.setdefault(r.parent_task or "", []).append(r)
	for _key, members in groups.items():
		total = sum(float(m.planned_cost or 0) for m in members) or float(len(members))
		acc = 0.0
		for idx, m in enumerate(sorted(members, key=lambda x: x.name)):
			if idx == len(members) - 1:
				w = round(100 - acc, 2)
			else:
				share = (float(m.planned_cost or 0) or total / len(members)) / total * 100
				w = round(share, 2)
				acc += w
			if abs(flt(frappe.db.get_value("PM WBS Task", m.name, "weight_percent")) - w) > 0.001:
				frappe.db.set_value("PM WBS Task", m.name, "weight_percent", w, update_modified=False)


def sync_single_boq_item(item_name: str) -> str | None:
	"""Create a WBS task for one BOQ item (used by doc_events after bulk generation)."""
	it = frappe.db.get_value(
		"BOQ Item", item_name,
		["name", "project_contract", "item_description", "parent_boq_item", "planned_cost", "pm_wbs_task"],
		as_dict=True,
	)
	if not it or not it.project_contract or it.pm_wbs_task:
		return None
	contract_name = it.project_contract
	# only auto-sync contracts that already use BOQ-generated WBS
	if not frappe.db.exists("PM WBS Task", {"project": contract_name, "boq_item": ["is", "set"]}):
		return None
	start, end, _c = _base_dates(contract_name)
	parent_task = None
	if it.parent_boq_item:
		parent_task = frappe.db.get_value("BOQ Item", it.parent_boq_item, "pm_wbs_task")
	s = today()
	if getdate(s) < start:
		s = start
	e = min(add_days(getdate(s), 30), end)
	if e < s:
		e = s
	doc = frappe.get_doc({
		"doctype": "PM WBS Task",
		"project": contract_name,
		"task_name": (it.item_description or it.name)[:140],
		"boq_item": it.name,
		"parent_task": parent_task,
		"planned_start": s,
		"planned_end": e,
		"planned_cost": it.planned_cost or 0,
		"weight_percent": 0,
		"progress_percent": 0,
		"status": "Planned",
	})
	doc.insert()
	frappe.db.set_value("BOQ Item", it.name, "pm_wbs_task", doc.name, update_modified=False)
	# FS dependency on latest sibling
	parent_filter = {"parent_task": parent_task} if parent_task else {"parent_task": ["in", [None, ""]]}
	siblings = frappe.get_all(
		"PM WBS Task",
		filters={**parent_filter, "project": contract_name, "boq_item": ["is", "set"], "name": ["!=", doc.name], "docstatus": ["<", 2]},
		fields=["name"], order_by="planned_end desc", limit_page_length=1,
	)
	if siblings:
		task_doc = frappe.get_doc("PM WBS Task", doc.name)
		task_doc.append("dependencies", {"depends_on_task": siblings[0].name, "dependency_type": "FS", "lag_days": 0})
		task_doc.save()
	_recompute_weights(contract_name)
	frappe.db.commit()
	return doc.name


def sync_boq_item_to_wbs(doc, method=None) -> None:
	"""doc_event for BOQ Item — auto-create the WBS task after bulk generation."""
	try:
		sync_single_boq_item(doc.name)
	except Exception:
		frappe.log_error(title="BOQ→WBS sync failed", message=frappe.get_traceback())


@frappe.whitelist()
def generate_wbs_from_boq_api(project_contract: str, force: int = 0) -> dict:
	return generate_wbs_from_boq(project_contract, force=frappe.utils.cint(force))
