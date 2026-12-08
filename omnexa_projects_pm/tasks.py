import frappe
from frappe import _
from frappe.utils import add_days, nowdate

from omnexa_projects_pm.evm import compute_evm_for_project


def capture_daily_kpi_snapshot():
	"""Daily job: PM KPI Snapshot per active Project Contract (ISO 21500 performance measurement)."""
	if not frappe.db.exists("DocType", "Project Contract"):
		return
	projects = frappe.get_all(
		"Project Contract",
		filters={"status": ["in", ["Active", "Draft"]], "docstatus": ["<", 2]},
		fields=["name", "company", "branch"],
		limit_page_length=500,
	)
	today = nowdate()
	for p in projects:
		if frappe.db.exists("PM KPI Snapshot", {"project": p.name, "snapshot_date": today
	}):
			continue
		evm = compute_evm_for_project(p.name, today, sync_gl_ac=True)
		doc = frappe.new_doc("PM KPI Snapshot")
		doc.project = p.name
		doc.snapshot_date = today
		doc.company = p.company
		doc.branch = p.branch
		for key, value in evm.items():
			if hasattr(doc, key):
				setattr(doc, key, value)
		doc.insert(ignore_permissions=True)


def _raise_todo(assigned_to, description, reference_type, reference_name):
	"""Create a ToDo only if an identical open alert doesn't already exist."""
	if not assigned_to or not frappe.db.exists("User", assigned_to):
		return
	if frappe.db.exists("ToDo", {
		"allocated_to": assigned_to,
		"reference_type": reference_type,
		"reference_name": reference_name,
		"status": "Open",
		"description": description,
	}):
		return
	todo = frappe.new_doc("ToDo")
	todo.allocated_to = assigned_to
	todo.assigned_by = "Administrator"
	todo.description = description
	todo.reference_type = reference_type
	todo.reference_name = reference_name
	todo.status = "Open"
	todo.date = nowdate()
	todo.insert(ignore_permissions=True)


def send_pm_alerts():
	"""Daily proactive alerts (G-09): overdue WBS tasks and milestones due soon.

	Creates ToDo notifications for the task owner / contract owner so delays
	surface before they become variances.
	"""
	if not frappe.db.exists("DocType", "PM WBS Task"):
		return
	today = nowdate()
	horizon = add_days(today, 7)

	tasks = frappe.get_all(
		"PM WBS Task",
		filters={
			"status": ["not in", ["Completed", "Cancelled"]],
			"planned_date": ["<", today],
			"docstatus": ["<", 2],
		},
		fields=["name", "task_name", "project", "owner_user", "planned_date"],
		limit_page_length=500,
	)
	for t in tasks:
		_raise_todo(
			t.owner_user,
			_("Overdue PM task {0} ({1}) planned for {2} on {3}").format(
				t.task_name or t.name, t.name, t.planned_date, t.project
			),
			"PM WBS Task",
			t.name,
		)

	if frappe.db.exists("DocType", "PM Milestone"):
		milestones = frappe.get_all(
			"PM Milestone",
			filters={
				"status": ["not in", ["Completed", "Achieved", "Cancelled"]],
				"planned_date": ["<=", horizon],
				"docstatus": ["<", 2],
			},
			fields=["name", "milestone_name", "project", "planned_date"],
			limit_page_length=500,
		)
		for m in milestones:
			owner = frappe.db.get_value("Project Contract", m.project, "contract_owner")
			due = _("overdue") if m.planned_date < today else _("due on {0}").format(m.planned_date)
			_raise_todo(
				owner,
				_("PM milestone {0} ({1}) {2} — project {3}").format(
					m.milestone_name or m.name, m.name, due, m.project
				),
				"PM Milestone",
				m.name,
			)


