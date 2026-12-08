import frappe
from frappe import _
from frappe.model.document import Document

from omnexa_projects_pm.pm_org_scope import apply_pm_scope
from omnexa_projects_pm.pm_approvals import (
	require_pm_approver,
	stage_completion_requires_approval,
	stamp_approval,
)


def _resolve_contract(project):
	"""Latest non-cancelled Project Contract anchored to a core Project."""
	if not project or not frappe.db.exists("DocType", "Project Contract"):
		return None
	return frappe.db.get_value(
		"Project Contract",
		{"project": project, "docstatus": ["<", 2]},
		"name",
		order_by="creation desc",
	)


class PMProjectStage(Document):
	def validate(self):
		apply_pm_scope(self)
		if self.project and not self.get("project_contract"):
			self.project_contract = _resolve_contract(self.project)
		if self.status == "Completed":
			if not self.actual_end and not self.actual_start:
				frappe.throw(_("Actual dates are required when a stage is marked Completed."))
			self._validate_milestones_closed()
			# PM Settings / stage flag gate: completion needs an approver role.
			if (self.requires_approval or stage_completion_requires_approval()) and not self.approved_by:
				require_pm_approver(_("complete a stage"))
			stamp_approval(self)
		if self.weight_percent and self.weight_percent < 0:
			frappe.throw(_("Weight percent cannot be negative."))

	def _validate_milestones_closed(self):
		"""A stage cannot close while mandatory milestones remain open."""
		open_ms = frappe.get_all(
			"PM Milestone",
			filters={"stage": self.name, "status": ["not in", ["Completed", "Cancelled"]], "docstatus": ["<", 2]},
			fields=["name", "milestone_name", "status"],
			limit_page_length=50,
		)
		if open_ms:
			names = ", ".join(m.milestone_name or m.name for m in open_ms[:5])
			frappe.throw(
				_("Stage cannot be Completed — {0} milestone(s) still open: {1}").format(len(open_ms), names),
				title=_("Validation"),
			)

	def on_update(self):
		# Roll stage rollup up to the project.
		try:
			from omnexa_projects_pm.pm_rollup import recompute_for_stage

			recompute_for_stage(self.name)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "PM Rollup: stage -> project failed")
