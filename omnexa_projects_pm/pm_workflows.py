# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Idempotent provisioning of PM approval workflows.

Runs on ``after_migrate`` so every site gets the same approval trees:

* ``PM Change Request Approval`` — two-level tree: PM review, then
  commercial/finance review when the change carries a cost impact.
* ``Risk Register Approval`` — single-level PM/finance approval on the
  ``approval_status`` field (the ``status`` field stays the risk lifecycle).
* Lifecycle workflows for WBS Task, Issue Log, Milestone, Program and
  Correspondence matching each doctype's real status options.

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
			"allow_edit": "All" if state in ("Draft", "Open", "Planned", "Received") else _SM,
		})
	wf.transitions = []
	for state, action, next_state, roles, condition in transitions:
		for role in roles:
			wf.append("transitions", {
				"state": _ensure_state(state),
				"action": _ensure_action(action),
				"next_state": _ensure_state(next_state),
				"allowed": role,
				"condition": condition or "",
			})


def _ensure_workflow(name, doc_type, state_field, states, transitions):
	if not frappe.db.exists("DocType", doc_type):
		return
	if frappe.db.exists("Workflow", name):
		wf = frappe.get_doc("Workflow", name)
	else:
		wf = frappe.new_doc("Workflow")
		wf.name = name
		wf.workflow_name = name
		wf.document_type = doc_type
		wf.workflow_state_field = state_field
	wf.is_active = 1
	wf.send_email_alert = 0
	_build(wf, states, transitions)
	wf.save(ignore_permissions=True)


def ensure_change_request_workflow():
	_ensure_workflow("PM Change Request Approval", "PM Change Request", "status",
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


def ensure_risk_workflow():
	_ensure_workflow("Risk Register Approval", "Risk Register", "approval_status",
		["Draft", "Pending Approval", "Approved", "Rejected"],
		[
			("Draft", "Submit for Approval", "Pending Approval", _PM_ROLES, ""),
			("Pending Approval", "Approve", "Approved",
			 _PM_APPROVER_ROLES + [_AM], ""),
			("Pending Approval", "Reject", "Rejected", _PM_APPROVER_ROLES, ""),
			("Rejected", "Resubmit", "Draft", _PM_ROLES, ""),
		])


def ensure_wbs_task_workflow():
	"""Task lifecycle: plan → ready → in progress → review → approved → done."""
	_ensure_workflow("PM WBS Task Approval", "PM WBS Task", "status",
		["Draft", "Planned", "Ready", "In Progress", "Under Review",
		 "Approved", "Completed", "On Hold", "Delayed", "Cancelled"],
		[
			("Draft", "Plan", "Planned", _PM_ROLES, ""),
			("Planned", "Mark Ready", "Ready", _PM_ROLES, ""),
			("Ready", "Start", "In Progress", _PM_ROLES, ""),
			("In Progress", "Submit for Review", "Under Review", _PM_ROLES, ""),
			("In Progress", "Put On Hold", "On Hold", _PM_ROLES, ""),
			("In Progress", "Mark Delayed", "Delayed", _PM_ROLES, ""),
			("Under Review", "Approve", "Approved", _PM_APPROVER_ROLES, ""),
			("Under Review", "Return for Rework", "In Progress", _PM_APPROVER_ROLES, ""),
			("Approved", "Complete", "Completed", _PM_APPROVER_ROLES, ""),
			("On Hold", "Resume", "In Progress", _PM_ROLES, ""),
			("Delayed", "Resume", "In Progress", _PM_ROLES, ""),
			("Draft", "Cancel", "Cancelled", _PM_ROLES, ""),
			("Planned", "Cancel", "Cancelled", _PM_ROLES, ""),
			("Ready", "Cancel", "Cancelled", _PM_ROLES, ""),
		])


def ensure_issue_log_workflow():
	_ensure_workflow("PM Issue Log Approval", "PM Issue Log", "status",
		["Open", "In Progress", "Escalated", "Closed"],
		[
			("Open", "Start Work", "In Progress", _PM_ROLES, ""),
			("In Progress", "Escalate", "Escalated", _PM_ROLES, ""),
			("Escalated", "Return to In Progress", "In Progress", _PM_APPROVER_ROLES, ""),
			("Open", "Close", "Closed", _PM_APPROVER_ROLES, ""),
			("In Progress", "Close", "Closed", _PM_APPROVER_ROLES, ""),
			("Escalated", "Close", "Closed", _PM_APPROVER_ROLES, ""),
			("Closed", "Reopen", "Open", _PM_APPROVER_ROLES, ""),
		])


def ensure_milestone_workflow():
	_ensure_workflow("PM Milestone Approval", "PM Milestone", "status",
		["Planned", "In Progress", "Completed", "Delayed"],
		[
			("Planned", "Start", "In Progress", _PM_ROLES, ""),
			("In Progress", "Complete", "Completed", _PM_APPROVER_ROLES, ""),
			("In Progress", "Mark Delayed", "Delayed", _PM_ROLES, ""),
			("Delayed", "Resume", "In Progress", _PM_ROLES, ""),
		])


def ensure_program_workflow():
	_ensure_workflow("PM Program Approval", "PM Program", "status",
		["Draft", "Active", "On Hold", "Closed"],
		[
			("Draft", "Activate", "Active", _PM_APPROVER_ROLES, ""),
			("Active", "Put On Hold", "On Hold", _PM_APPROVER_ROLES, ""),
			("On Hold", "Resume", "Active", _PM_APPROVER_ROLES, ""),
			("Active", "Close", "Closed", _PM_APPROVER_ROLES, ""),
		])


def ensure_correspondence_workflow():
	_ensure_workflow("PM Correspondence Approval", "PM Correspondence", "status",
		["Draft", "Sent", "Received", "Under Review", "Closed"],
		[
			("Draft", "Mark Sent", "Sent", _PM_ROLES, ""),
			("Draft", "Mark Received", "Received", _PM_ROLES, ""),
			("Received", "Start Review", "Under Review", _PM_ROLES, ""),
			("Under Review", "Close", "Closed", _PM_APPROVER_ROLES, ""),
			("Sent", "Close", "Closed", _PM_APPROVER_ROLES, ""),
			("Received", "Close", "Closed", _PM_APPROVER_ROLES, ""),
		])


def ensure_approval_workflows():
	"""Provision all PM workflows. Safe to run on every migrate."""
	ensure_change_request_workflow()
	ensure_risk_workflow()
	ensure_wbs_task_workflow()
	ensure_issue_log_workflow()
	ensure_milestone_workflow()
	ensure_program_workflow()
	ensure_correspondence_workflow()
