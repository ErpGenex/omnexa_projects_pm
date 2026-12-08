import frappe
from frappe import _
from frappe.model.document import Document

from omnexa_projects_pm.wbs_integration import validate_linked_pm_wbs_task
from omnexa_projects_pm.pm_org_scope import apply_pm_scope
from omnexa_projects_pm.pm_approvals import (
	require_pm_approver,
	stage_completion_requires_approval,
	stamp_approval,
)


class PMMilestone(Document):
	def validate(self):
		apply_pm_scope(self)
		validate_linked_pm_wbs_task(self.project, self.related_wbs_task, label="Related WBS Task")
		self._validate_milestone_lifecycle_controls()
		if self.status == "Completed":
			if not self.actual_date:
				frappe.throw(_("Actual Achievement Date is required to complete a milestone."))
			if self.requires_approval and not self.approved_by:
				require_pm_approver(_("accept this milestone"))
			elif stage_completion_requires_approval() and not self.approved_by:
				require_pm_approver(_("complete a milestone"))
			stamp_approval(self)

	def _validate_milestone_lifecycle_controls(self):
		if self.status == "Completed":
			if not self.actual_date:
				frappe.throw(_("Actual Date is mandatory when milestone is Completed."))
			if not self.acceptance_criteria:
				frappe.throw(_("Acceptance Criteria is mandatory when milestone is Completed."))

		if self.status == "Delayed" and not self.actual_date and not self.acceptance_criteria:
			frappe.throw(
				_("For delayed milestones, provide Actual Date or Acceptance Criteria note for traceability.")
			)

	def on_update(self):
		# Roll milestone rollup up to stage → project.
		try:
			from omnexa_projects_pm.pm_rollup import recompute_for_milestone

			recompute_for_milestone(self.name)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "PM Rollup: milestone -> stage failed")

