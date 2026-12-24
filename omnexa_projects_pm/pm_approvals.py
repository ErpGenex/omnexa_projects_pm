# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""PM approval guards — role-based sign-off for commercial transitions.

``PM Settings`` toggles and role membership decide who may approve budgets,
change requests and stage/milestone completion. Server-side enforcement so
the rules cannot be bypassed from the UI or API.
"""

from __future__ import annotations

import frappe
from frappe import _

APPROVER_ROLES = frozenset({
	"System Manager",
	"Projects Manager",
	"Project Manager",
	"Accounts Manager",
	"Purchase Manager",
})


def user_can_approve_pm(user: str | None = None) -> bool:
	"""True for Administrator or holders of an approver role."""
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False
	if user == "Administrator":
		return True
	return bool(APPROVER_ROLES & set(frappe.get_roles(user)))


def require_pm_approver(action: str = _("approve")) -> None:
	"""Throw unless the session user may approve PM transitions."""
	if not user_can_approve_pm():
		frappe.throw(
			_("Only users with a PM approver role can {0}.").format(action),
			title=_("Approval Required"),
			exc=frappe.PermissionError,
		)


def stamp_approval(doc, date_field: str = "approved_on") -> None:
	"""Fill approver fields when empty (self-service sign-off contexts)."""
	from frappe.utils import nowdate

	if not doc.get("approved_by"):
		doc.approved_by = frappe.session.user
	if date_field and not doc.get(date_field):
		setattr(doc, date_field, nowdate())


def stage_completion_requires_approval() -> bool:
	"""PM Settings flag: completed stages need an approver role."""
	try:
		return bool(frappe.db.get_single_value("PM Settings", "require_approval_for_completed_stage"))
	except Exception:
		return False
