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
from frappe.utils import add_days, today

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


@frappe.whitelist()
def generate_wbs_from_boq_api(project_contract: str, force: int = 0) -> dict:
	return generate_wbs_from_boq(project_contract, force=frappe.utils.cint(force))
