# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt
import frappe
from frappe import _
from frappe.model.document import Document
from omnexa_projects_pm.pm_org_scope import apply_pm_scope


class PMCorrespondence(Document):
	def autoname(self):
		from frappe.model.naming import make_autoname
		self.name = make_autoname(self.naming_series or "CORR-.YYYY.-.#####")
		self.correspondence_no = self.name

	def validate(self):
		apply_pm_scope(self)
		# keep org scope consistent with the contract
		if self.project and frappe.db.exists("Project Contract", self.project):
			c = frappe.db.get_value("Project Contract", self.project,
			                        ["company", "branch"], as_dict=True)
			if c:
				if self.company and c.company and self.company != c.company:
					frappe.throw(_("Company does not match the project contract."), title=_("Validation"))
				if self.branch and c.branch and self.branch != c.branch:
					frappe.throw(_("Branch does not match the project contract."), title=_("Validation"))
				if not self.company:
					self.company = c.company
				if not self.branch:
					self.branch = c.branch
