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
		apply_pm_scope(self)
		before = self.get_doc_before_save()
		old_status = before.status if before else None
		self._validate_transition(old_status)
		self._validate_hold_reason()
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
