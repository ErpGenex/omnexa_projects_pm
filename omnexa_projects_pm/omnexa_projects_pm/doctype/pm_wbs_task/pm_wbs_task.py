# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate
from omnexa_projects_pm.pm_org_scope import apply_pm_scope

# Allowed lifecycle transitions: Draft → Planned → Ready → In Progress →
# Under Review → Approved → Completed, plus On Hold / Delayed / Cancelled.
_ALLOWED = {
	"Draft": {"Planned", "Cancelled"},
	"Planned": {"Ready", "In Progress", "On Hold", "Delayed", "Cancelled"},
	"Ready": {"In Progress", "On Hold", "Delayed", "Cancelled"},
	"In Progress": {"Under Review", "On Hold", "Delayed", "Cancelled"},
	"Under Review": {"Approved", "In Progress", "On Hold", "Delayed"},
	"Approved": {"Completed", "In Progress"},
	"On Hold": {"Planned", "Ready", "In Progress", "Cancelled"},
	"Delayed": {"Planned", "Ready", "In Progress", "On Hold", "Cancelled"},
	"Completed": set(),
	"Cancelled": set(),
}
_TERMINAL = {"Completed", "Cancelled"}


class PMWBSTask(Document):
	def validate(self):
		self._derive_project()
		apply_pm_scope(self)
		before = self.get_doc_before_save()
		old_status = before.status if before else None
		self._derive_stage()
		self._validate_hierarchy_anchor()
		self._validate_transition(old_status)
		self._validate_hold_reason()
		self._validate_dependencies_acyclic()
		self._stamp_dates(old_status)
		self._validate_weight_total()

	def on_update(self):
		# Roll task progress/cost up to milestone → stage → project.
		try:
			from omnexa_projects_pm.pm_rollup import recompute_for_task

			recompute_for_task(self.name)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "PM Rollup: task -> milestone failed")

	def _validate_transition(self, old_status):
		if not old_status or old_status == self.status:
			return
		allowed = _ALLOWED.get(old_status, set())
		if self.status not in allowed:
			frappe.throw(
				_("Invalid status transition: {0} → {1}.").format(old_status, self.status),
				title=_("Validation"),
			)
		if self.status == "Completed" and flt_progress(self) < 100 and not frappe.flags.get(
			"allow_incomplete_completion"
		):
			frappe.throw(
				_("Task cannot be Completed while progress is {0}%.").format(self.progress_percent),
				title=_("Validation"),
			)

	def _validate_hold_reason(self):
		if self.status in ("On Hold", "Delayed") and not (self.delay_reason or "").strip():
			frappe.throw(
				_("Delay / Hold Reason is required when status is {0}.").format(self.status),
				title=_("Validation"),
			)

	def _stamp_dates(self, old_status):
		if self.status == "In Progress" and not self.actual_start and old_status != "In Progress":
			self.actual_start = nowdate()
		if self.status in _TERMINAL and not self.actual_end:
			self.actual_end = nowdate()

	def _derive_project(self):
		"""Contract is derived from the hierarchy anchor (milestone → stage →
		parent task). ``project`` is read-only in the UI; server-side writers
		(e.g. BOQ sync) may still set it directly when no anchor exists yet."""
		proj = None
		if self.milestone:
			proj = frappe.db.get_value("PM Milestone", self.milestone, "project")
		if not proj and self.stage:
			proj = frappe.db.get_value("PM Project Stage", self.stage, "project_contract")
		if not proj and self.parent_task:
			proj = frappe.db.get_value("PM WBS Task", self.parent_task, "project")
		if proj:
			self.project = proj
		elif not self.project:
			frappe.throw(
				_("Select a Milestone (or Stage / Parent Task) first — the Project Contract is derived from it."),
				title=_("Validation"),
			)

	def _derive_stage(self):
		"""Stage is derived from the milestone; kept in sync for rollups."""
		if self.milestone:
			stage = frappe.db.get_value("PM Milestone", self.milestone, "stage")
			if stage and stage != self.stage:
				self.stage = stage
		elif self.parent_task:
			parent_stage = frappe.db.get_value("PM WBS Task", self.parent_task, "stage")
			if parent_stage and not self.stage:
				self.stage = parent_stage

	def _validate_hierarchy_anchor(self):
		"""Every task must anchor to the hierarchy: milestone, stage, or parent.

		Unanchored tasks (BOQ sync, template import, manual entry) are
		auto-attached to the contract's default milestone so progress and
		cost always roll up — the WBS tree never has orphans.
		"""
		if self.milestone or self.stage or self.parent_task:
			return
		if not self.is_new():
			return
		self.milestone = _ensure_default_milestone(self.project)
		if self.milestone:
			self.stage = frappe.db.get_value("PM Milestone", self.milestone, "stage")

	def _validate_dependencies_acyclic(self):
		"""Reject dependencies that would create a cycle in the project graph."""
		deps = [d.depends_on_task for d in (self.dependencies or []) if d.depends_on_task]
		if not deps:
			return
		# BFS from each predecessor — reaching self means a cycle.
		project_deps = frappe.get_all(
			"PM Task Dependency",
			filters={"parent": ["!=", self.name]},
			fields=["parent", "depends_on_task"],
			limit_page_length=10000,
		)
		graph = {}
		for d in project_deps:
			graph.setdefault(d.parent, []).append(d.depends_on_task)
		for d in (self.dependencies or []):
			if not d.depends_on_task:
				continue
			seen, stack = set(), [d.depends_on_task]
			while stack:
				node = stack.pop()
				if node == self.name:
					frappe.throw(
						_("Circular dependency detected: {0} already depends (directly or indirectly) on this task.").format(d.depends_on_task),
						title=_("Validation"),
					)
				if node in seen:
					continue
				seen.add(node)
				stack.extend(graph.get(node, []))

	def _validate_weight_total(self):
		# Sum of sibling weights (same parent under same project) must not exceed 100%
		if self.weight_percent in (None, 0):
			return
		parent = self.parent_task or ""
		siblings = frappe.get_all(
			"PM WBS Task",
			filters={"project": self.project, "parent_task": parent, "name": ["!=", self.name]},
			fields=["weight_percent"],
		)
		total = sum(flt_safe(s.weight_percent) for s in siblings) + flt_safe(self.weight_percent)
		if total > 100:
			frappe.throw(
				_("Total weight of sibling tasks/stages cannot exceed 100% (current: {0}%).").format(total),
				title=_("Validation"),
			)


def _ensure_default_milestone(project_contract):
	"""Find-or-create the contract's default milestone for unanchored tasks."""
	if not project_contract or not frappe.db.exists("DocType", "PM Milestone"):
		return None
	name = frappe.db.get_value(
		"PM Milestone",
		{"project": project_contract, "milestone_name": "Contract Work Packages", "docstatus": ["<", 2]},
		"name",
	)
	if name:
		return name
	contract = frappe.db.get_value(
		"Project Contract", project_contract,
		["company", "branch", "activity", "planned_start"], as_dict=True,
	) or {}
	doc = frappe.get_doc({
		"doctype": "PM Milestone",
		"project": project_contract,
		"milestone_name": "Contract Work Packages",
		"planned_date": contract.get("planned_start") or nowdate(),
		"status": "Planned",
		"company": contract.get("company"),
		"branch": contract.get("branch"),
		"activity": contract.get("activity"),
	})
	doc.insert(ignore_permissions=True)
	return doc.name


def flt_safe(v):
	try:
		return float(v or 0)
	except (TypeError, ValueError):
		return 0.0


def flt_progress(doc):
	try:
		return float(doc.progress_percent or 0)
	except (TypeError, ValueError):
		return 0.0
