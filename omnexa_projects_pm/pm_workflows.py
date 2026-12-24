# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Idempotent provisioning of PM approval workflows.

Runs on ``after_migrate`` so every site gets the same approval trees:

* ``PM Change Request Approval`` — two-level tree: PM review, then
  commercial/finance review when the change carries a cost impact.
* ``Risk Register Approval`` — single-level PM/finance approval on the
  ``approval_status`` field (the ``status`` field stays the risk lifecycle).

Workflow State / Action Master records are created on demand; existing
records are never overwritten.
"""

from __future__ import annotations

import frappe

_PM = "Projects Manager"
_PM_ALT = "Project Manager"
_PU = "Projects User"
_AM = "Accounts Manager"
_SM = "System Manager"

_PM_ROLES = [_PU, _PM, _PM_ALT, _SM]
_PM_APPROVER_ROLES = [_PM, _PM_ALT, _SM]


def _ensure_state(name: str, style: str = "Warning") -> str:
	if frappe.db.exists("Workflow State", name):
		return name
	doc = frappe.new_doc("Workflow State")
	doc.workflow_state_name = name
	doc.style = style
	doc.insert(ignore_permissions=True)
	return doc.name


def _ensure_action(name: str) -> str:
	if frappe.db.exists("Workflow Action Master", name):
		return name
	doc = frappe.new_doc("Workflow Action Master")
	doc.workflow_action_name = name
	doc.insert(ignore_permissions=True)
	return doc.name


def _build(wf, states, transitions):
	wf.states = []
	for state in states:
		wf.append("states", {
			"state": _ensure_state(state),
			"doc_status": "0",
			"allow_edit": "All" if state == "Draft" else _SM,
		})
	wf.transitions = []
	for state, action, next_state, roles, condition in transitions:
		_ensure_action(action)
		for role in roles:
			wf.append("transitions", {
				"state": _ensure_state(state),
				"action": _ensure_action(action),
				"next_state": _ensure_state(next_state),
				"allowed": role,
				"condition": condition or "",
			})


def ensure_change_request_workflow():
	name = "PM Change Request Approval"
	if not frappe.db.exists("Workflow", name):
		wf = frappe.new_doc("Workflow")
		wf.name = name
		wf.document_type = "PM Change Request"
		wf.workflow_state_field = "status"
	else:
		wf = frappe.get_doc("Workflow", name)
	wf.is_active = 1
	wf.send_email_alert = 0
	_build(wf,
		["Draft", "Pending PM Review", "Pending Commercial Review", "Approved", "Rejected"],
		[
			("Draft", "Submit for Approval", "Pending PM Review", _PM_ROLES, ""),
			("Pending PM Review", "Approve", "Approved", _PM_APPROVER_ROLES,
			 "(doc.cost_impact or 0) <= 0"),
			("Pending PM Review", "Send for Commercial Review",
			 "Pending Commercial Review", _PM_APPROVER_ROLES,
			 "(doc.cost_impact or 0) > 0"),
			("Pending Commercial Review", "Finance Approve", "Approved",
			 [_AM, _SM], ""),
			("Pending PM Review", "Reject", "Rejected", _PM_APPROVER_ROLES, ""),
			("Pending Commercial Review", "Reject", "Rejected",
			 [_AM] + _PM_APPROVER_ROLES, ""),
			("Rejected", "Resubmit", "Draft", _PM_ROLES, ""),
		])
	wf.save(ignore_permissions=True)


def ensure_risk_workflow():
	name = "Risk Register Approval"
	if not frappe.db.exists("Workflow", name):
		wf = frappe.new_doc("Workflow")
		wf.name = name
		wf.document_type = "Risk Register"
		wf.workflow_state_field = "approval_status"
	else:
		wf = frappe.get_doc("Workflow", name)
	wf.is_active = 1
	wf.send_email_alert = 0
	_build(wf,
		["Draft", "Pending Approval", "Approved", "Rejected"],
		[
			("Draft", "Submit for Approval", "Pending Approval", _PM_ROLES, ""),
			("Pending Approval", "Approve", "Approved",
			 _PM_APPROVER_ROLES + [_AM], ""),
			("Pending Approval", "Reject", "Rejected", _PM_APPROVER_ROLES, ""),
			("Rejected", "Resubmit", "Draft", _PM_ROLES, ""),
		])
	wf.save(ignore_permissions=True)


def ensure_approval_workflows():
	"""Provision both approval trees. Safe to run on every migrate."""
	ensure_change_request_workflow()
	ensure_risk_workflow()
