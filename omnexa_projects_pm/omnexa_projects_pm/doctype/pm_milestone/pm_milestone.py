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
		self._derive_contract_from_stage()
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

	def _derive_contract_from_stage(self):
		"""Contract is derived from the selected stage (hierarchy anchor).

		UI picks Stage first; ``project`` (Project Contract) is filled
		server-side so stage → contract → scope always stay consistent.
		Legacy docs that only carry ``project`` get attached to the
		contract's first stage.
		"""
		if self.stage:
			contract = frappe.db.get_value("PM Project Stage", self.stage, "project_contract")
			if not contract:
				proj = frappe.db.get_value("PM Project Stage", self.stage, "project")
				contract = frappe.db.get_value(
					"Project Contract", {"project": proj, "docstatus": ["<", 2]}, "name"
				) if proj else None
			if contract:
				self.project = contract
		elif self.project and not self.stage and self.is_new():
			stage = frappe.db.get_value(
				"PM Project Stage",
				{"project_contract": self.project, "docstatus": ["<", 2]},
				"name", order_by="sequence_no, creation",
			)
			if stage:
				self.stage = stage
		if not self.project:
			frappe.throw(
				_("Select a Stage first — the Project Contract is derived from it."),
				title=_("Validation"),
			)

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

