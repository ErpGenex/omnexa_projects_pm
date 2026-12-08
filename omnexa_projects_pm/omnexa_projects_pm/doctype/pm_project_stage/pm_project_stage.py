import frappe
from frappe import _
from frappe.model.document import Document

from omnexa_projects_pm.pm_org_scope import apply_pm_scope


class PMProjectStage(Document):
	def validate(self):
		apply_pm_scope(self)
		if self.status == "Completed" and not self.actual_end and not self.actual_start:
			frappe.throw(_("Actual dates are required when a stage is marked Completed."))
		if self.weight_percent and self.weight_percent < 0:
			frappe.throw(_("Weight percent cannot be negative."))
