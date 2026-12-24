# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from omnexa_projects_pm.wbs_integration import validate_linked_pm_wbs_task
from omnexa_projects_pm.pm_org_scope import apply_pm_scope


class PMResourceAssignment(Document):
	def validate(self):
		apply_pm_scope(self)
		validate_linked_pm_wbs_task(self.project, self.pm_wbs_task)
		if self.from_date and self.to_date and self.to_date < self.from_date:
			frappe.throw(_("To Date cannot be before From Date."))
		if self.resource_type == "Human":
			if not (self.user or self.employee or (self.resource_label or "").strip()):
				frappe.throw(
					_("For Human resources, set User, Employee, or Resource Name."),
					title=_("Resource"),
				)
		elif self.resource_type == "Equipment":
			if not (self.equipment_asset or (self.resource_label or "").strip()):
				frappe.throw(
					_("For Equipment, set Equipment / Asset or Resource Name."),
					title=_("Resource"),
				)
		elif not (self.resource_label or "").strip():
			frappe.throw(
				_("Set Resource Name for material or other types."),
				title=_("Resource"),
			)
		if flt(self.planned_hours) < 0 or flt(self.actual_hours) < 0:
			frappe.throw(_("Hours cannot be negative."))
		if flt(self.planned_units) < 0 or flt(self.actual_units) < 0:
			frappe.throw(_("Units cannot be negative."))
		self._check_capacity()

	def _check_capacity(self):
		from omnexa_projects_pm.resource_leveling import (
			check_assignment_capacity, resource_overload_action)

		overloads = check_assignment_capacity(self)
		if not overloads:
			return
		action = resource_overload_action()
		detail = "; ".join(
			f"{o['date']}: {o['hours']}h" for o in overloads[:3])
		if action == "Block":
			frappe.throw(
				_("Resource {0} is over-allocated ({1} vs 8h/day). "
				  "Adjust dates/hours or ask a PM to apply resource leveling.").format(
					self.user or self.employee or self.resource_label, detail),
				title=_("Resource Over-allocation"),
			)
		frappe.msgprint(
			_("Warning: resource {0} exceeds 8h/day capacity on {1}. "
			  "Consider running Resource Leveling.").format(
				self.user or self.employee or self.resource_label, detail),
			indicator="orange",
			title=_("Resource Over-allocation"),
		)
