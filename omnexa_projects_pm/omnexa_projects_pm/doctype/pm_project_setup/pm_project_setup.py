import frappe
from frappe import _
from frappe.model.document import Document


class PMProjectSetup(Document):
	def validate(self):
		if self.status == "Completed" and not self.result_project:
			frappe.throw(_("Completed setups must reference the generated Project."))
