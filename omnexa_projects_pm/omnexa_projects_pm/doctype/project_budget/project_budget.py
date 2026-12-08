# Copyright (c) 2026, Omnexa and contributors
# License: MIT

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime
from omnexa_projects_pm.pm_org_scope import apply_pm_scope


class ProjectBudget(Document):
	def validate(self):
		apply_pm_scope(self)
		if self.project and self.company:
			project_company = frappe.db.get_value("Project", self.project, "company")
			if project_company and project_company != self.company:
				frappe.throw(
					_("Project {0} belongs to company {1}, not {2}.").format(
						self.project, project_company, self.company
					),
					title=_("Validation"),
				)
		if self.project and not self.get("project_contract") and frappe.db.exists("DocType", "Project Contract"):
			self.project_contract = frappe.db.get_value(
				"Project Contract",
				{"project": self.project, "docstatus": ["<", 2]},
				"name",
				order_by="creation desc",
			)
		self.total_planned = sum(flt(line.planned_amount) for line in self.lines or [])

	def on_update(self):
		if self.status == "Draft" and self._was_approved:
			self.db_set("status", "Draft", update_modified=False)

	def _was_approved(self):
		if self.is_new():
			return False
		return frappe.db.get_value("Project Budget", self.name, "status") == "Approved"

	@frappe.whitelist()
	def approve_budget(self):
		from omnexa_projects_pm.pm_approvals import require_pm_approver

		require_pm_approver(_("approve a budget"))
		if self.status == "Approved":
			frappe.throw(_("Budget is already approved."))
		self.db_set({
			"status": "Approved",
			"approved_by": frappe.session.user,
			"approved_on": now_datetime(),
		})
		frappe.msgprint(_("Budget approved."))
