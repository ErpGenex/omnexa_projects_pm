# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Backfill activity (and empty company/branch) on PM documents from their project."""

import frappe


_CONTRACT_LINKED = [
	"PM WBS Task",
	"PM Milestone",
	"PM Issue Log",
	"PM Change Request",
	"PM KPI Snapshot",
	"PM Baseline Snapshot",
	"PM Stakeholder Register",
	"PM Resource Assignment",
	"PM Correspondence",
	"Risk Register",
]


def execute() -> None:
	for dt in _CONTRACT_LINKED:
		if not frappe.db.exists("DocType", dt):
			continue
		frappe.db.sql(
			f"""
			UPDATE `tab{dt}` t
			JOIN `tabProject Contract` c ON c.name = t.project
			JOIN `tabProject` p ON p.name = c.project
			SET
				t.activity = IFNULL(NULLIF(t.activity, ''), p.activity),
				t.company  = IFNULL(NULLIF(t.company, ''), c.company),
				t.branch   = IFNULL(NULLIF(t.branch, ''), c.branch)
			WHERE t.project IS NOT NULL AND t.project != ''
			"""
		)
	if frappe.db.exists("DocType", "Project Budget"):
		frappe.db.sql(
			"""
			UPDATE `tabProject Budget` t
			JOIN `tabProject` p ON p.name = t.project
			SET
				t.activity = IFNULL(NULLIF(t.activity, ''), p.activity),
				t.company  = IFNULL(NULLIF(t.company, ''), p.company),
				t.branch   = IFNULL(NULLIF(t.branch, ''), p.branch)
			WHERE t.project IS NOT NULL AND t.project != ''
			"""
		)
	frappe.db.commit()
