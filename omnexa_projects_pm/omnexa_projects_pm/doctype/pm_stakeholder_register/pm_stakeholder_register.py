import frappe
from frappe.model.document import Document

from omnexa_projects_pm.pm_org_scope import apply_pm_scope


class PMStakeholderRegister(Document):
	def validate(self):
		apply_pm_scope(self)
