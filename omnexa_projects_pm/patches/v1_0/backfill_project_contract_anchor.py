# Copyright (c) 2026, Omnexa and contributors
# License: MIT

"""Backfill project_contract on stages/budgets anchored to a core Project."""

import frappe


def execute():
	if not frappe.db.exists("DocType", "Project Contract"):
		return
	for dt in ("PM Project Stage", "Project Budget"):
		if not frappe.db.exists("DocType", dt):
			continue
		if not frappe.db.has_column(dt, "project_contract"):
			continue
		rows = frappe.get_all(
			dt,
			filters={"project": ["is", "set"], "project_contract": ["is", "not set"]},
			fields=["name", "project"],
			limit_page_length=10000,
		)
		for r in rows:
			contract = frappe.db.get_value(
				"Project Contract",
				{"project": r.project, "docstatus": ["<", 2]},
				"name",
				order_by="creation desc",
			)
			if contract:
				frappe.db.set_value(dt, r.name, "project_contract", contract, update_modified=False)
