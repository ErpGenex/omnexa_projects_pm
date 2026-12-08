# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Shared org-scope derivation for PM doctypes.

Every PM document that links to a project (via ``Project Contract`` or the
core ``Project`` doctype) inherits company / branch / activity from that
parent so the top-bar activity filter isolates PM data correctly.
"""

from __future__ import annotations

import frappe
from frappe import _


def _resolve_parent(doc):
	"""Return (company, branch, activity, project_name) from the doc's project link."""
	field = doc.meta.get_field("project")
	if not field or not doc.get("project"):
		return None, None, None, None
	target = field.options
	if target == "Project Contract":
		row = frappe.db.get_value(
			"Project Contract", doc.project,
			["project", "company", "branch"], as_dict=True,
		)
		if not row or isinstance(row, str):
			return None, None, None, None
		activity = (
			frappe.db.get_value("Project", row.project, "activity")
			if row.project else None
		)
		return row.company, row.branch, activity, row.project
	if target == "Project":
		row = frappe.db.get_value(
			"Project", doc.project,
			["company", "branch", "activity"], as_dict=True,
		)
		if not row or isinstance(row, str):
			return None, None, None, None
		return row.company, row.branch, row.activity, doc.project
	return None, None, None, None


def apply_pm_scope(doc) -> None:
	"""Fill company/branch/activity from the linked project and validate scope."""
	company, branch, activity, _project = _resolve_parent(doc)
	for attr, value in (("company", company), ("branch", branch), ("activity", activity)):
		if value and not doc.get(attr):
			setattr(doc, attr, value)
	_validate_activity(doc)


def _validate_activity(doc) -> None:
	activity = doc.get("activity")
	if not activity:
		return
	if not frappe.db.exists("Activity", activity):
		frappe.throw(_("Activity {0} does not exist.").format(activity), title=_("Validation"))
	status = frappe.db.get_value("Activity", activity, "status")
	if status and status != "Active":
		frappe.throw(
			_("Activity {0} is not Active.").format(activity),
			title=_("Validation"),
		)
	# Activity must be assigned to the doc's branch via Branch Activity.
	if doc.get("company") and doc.get("branch") and frappe.db.exists("DocType", "Branch Activity"):
		assigned = frappe.db.exists(
			"Branch Activity",
			{
				"company": doc.company,
				"branch": doc.branch,
				"activity": activity,
				"status": "Active",
			},
		)
		if not assigned:
			frappe.throw(
				_("Activity {0} is not assigned to Branch {1} (company {2}).").format(
					activity, doc.branch, doc.company
				),
				title=_("Validation"),
			)
