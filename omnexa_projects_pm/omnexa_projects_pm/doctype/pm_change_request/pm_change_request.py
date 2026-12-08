import frappe
from frappe import _
from frappe.model.document import Document
from omnexa_projects_pm.pm_org_scope import apply_pm_scope
from omnexa_projects_pm.pm_approvals import require_pm_approver, stamp_approval


class PMChangeRequest(Document):
	def validate(self):
		apply_pm_scope(self)
		before = self.get_doc_before_save()
		was_approved = bool(before and before.status == "Approved")
		if self.status == "Approved" and not was_approved:
			require_pm_approver(_("approve a change request"))
		if self.status == "Approved":
			stamp_approval(self, date_field="approval_date")

	def on_update(self):
		if self.status == "Rejected":
			self.approved_by = None
			self.approval_date = None
