"""Shared scoping helpers for PM script reports.

Raw-SQL reports previously ignored the Company/Branch/Activity filters
declared in their Report JSON and bypassed branch-level permissions.
`report_scope_condition` builds a WHERE fragment (plus bind values) that
applies both the user-supplied filters and the same branch/company scope
used by list views (via permission_query_conditions_for_branch_field).
"""

import frappe

_ORG_FIELDS = ("company", "branch", "activity")


def _clean(value):
	if isinstance(value, str):
		value = value.strip()
		return None if value in ("", "__ALL__") else value
	return value or None


def report_scope_condition(doctype, filters=None, alias="", scope_doctype=None):
	"""Return (where_fragment, values) for a single-table report query.

	doctype:      doctype the report reads (used to check field existence).
	scope_doctype: doctype used for user branch/company permission scope;
	               defaults to `doctype`. Pass the table actually queried
	               when it differs (e.g. reports over Journal Entry).
	alias:        optional table alias; column refs become `alias`.`col`.
	"""
	filters = filters or {}
	conds: list[str] = []
	values: list = []

	try:
		meta = frappe.get_meta(doctype)
	except Exception:
		meta = None

	def col(field):
		if alias:
			return f"`{alias}`.`{field}`"
		return f"`{field}`"

	for field in _ORG_FIELDS:
		val = _clean(filters.get(field))
		if not val:
			continue
		if meta is not None and not meta.has_field(field):
			continue
		conds.append(f"{col(field)} = %s")
		values.append(val)

	# User session scope — same rules as list views / PQC.
	try:
		from omnexa_core.omnexa_core.branch_access import (
			permission_query_conditions_for_branch_field,
		)
		scope_cond = permission_query_conditions_for_branch_field(scope_doctype or doctype)
	except Exception:
		scope_cond = ""
	if scope_cond:
		conds.append(f"({scope_cond})")

	fragment = (" AND " + " AND ".join(conds)) if conds else ""
	return fragment, values
