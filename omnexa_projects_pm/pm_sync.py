# Copyright (c) 2026, Omnexa and contributors
# License: MIT

"""Project cost/WBS auto-sync hooks.

When a financial document carrying a `project` dimension is submitted or
cancelled, refresh PM WBS ``actual_cost`` for the linked Project Contract(s).
Failures are logged, never block the document lifecycle.
"""

from __future__ import annotations

import frappe

FINANCIAL_DOCTYPES = {
	"Sales Invoice",
	"Purchase Invoice",
	"Payment Entry",
	"Journal Entry",
	"Stock Entry",
}


def _projects_on_doc(doc) -> list[str]:
	"""Collect core Project names referenced by the document."""
	projects: list[str] = []

	header_project = getattr(doc, "project", None)
	if header_project:
		projects.append(header_project)

	# Journal Entry carries project on account rows, not the header.
	for row in getattr(doc, "accounts", None) or []:
		row_project = getattr(row, "project", None)
		if row_project and row_project not in projects:
			projects.append(row_project)

	return projects


def on_project_financial_doc(doc, method: str | None = None) -> None:
	"""doc_events handler: on_submit / on_cancel for financial doctypes."""
	if doc.doctype not in FINANCIAL_DOCTYPES:
		return
	projects = _projects_on_doc(doc)
	if not projects:
		return
	try:
		from omnexa_projects_pm.gl_cost_bridge import sync_gl_actual_cost_to_wbs

		for project in projects:
			contracts = frappe.get_all(
				"Project Contract",
				filters={"project": project},
				pluck="name",
			)
			for contract in contracts:
				sync_gl_actual_cost_to_wbs(contract)
	except Exception:
		frappe.log_error(
			frappe.get_traceback(),
			"PM Sync: financial doc -> WBS cost refresh failed",
		)
