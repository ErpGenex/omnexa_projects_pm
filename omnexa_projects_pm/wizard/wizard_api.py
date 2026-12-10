# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Backend API for the generic Project Wizard (omnexa_projects_pm).

The wizard edits a ``PM Project Setup`` draft; ``generate_project``
materializes a core ``Project`` + ``PM Project Stage`` rows + optional
``Project Budget`` + team members. Fully independent of
omnexa_construction — only shared ERP masters (Company/Branch/Activity/
Customer/Supplier/Employee/User) are referenced.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, today

from omnexa_projects_pm.wizard.contract_clauses import DEFAULT_CONTRACT_CLAUSES
from omnexa_projects_pm.wizard.template_engine import (
	get_template_profile,
	seed_generic_templates,
)
from omnexa_projects_pm.wizard.project_bundle import sync_setup_activity

WIZARD_STEPS = [
	{"step": 1, "key": "template", "title": "Template & Type"},
	{"step": 2, "key": "basics", "title": "Basic Data"},
	{"step": 3, "key": "contract", "title": "Contract"},
	{"step": 4, "key": "scope", "title": "Scope"},
	{"step": 5, "key": "specs", "title": "Specifications"},
	{"step": 6, "key": "parties", "title": "Customer & Parties"},
	{"step": 7, "key": "stages", "title": "Stages & Tasks"},
	{"step": 8, "key": "workforce", "title": "Workforce & HR"},
	{"step": 9, "key": "suppliers", "title": "Suppliers & Subcontractors"},
	{"step": 10, "key": "materials", "title": "Materials & Equipment"},
	{"step": 11, "key": "budget", "title": "Budget & Costs"},
	{"step": 12, "key": "documents", "title": "Documents"},
	{"step": 13, "key": "schedule", "title": "Schedule"},
	{"step": 14, "key": "quality", "title": "Quality & Risks"},
	{"step": 15, "key": "review", "title": "Review & Approve"},
]

# payload keys promoted to real columns on PM Project Setup
_PROMOTED = {
	"project_name", "project_code", "project_type", "description",
	"scope_of_work", "company", "branch", "activity", "customer",
	"project_manager", "priority", "start_date", "end_date",
	"currency", "budget",
}


def _payload(setup) -> dict:
	raw = setup.get("payload")
	if not raw:
		return {}
	try:
		return json.loads(raw) if isinstance(raw, str) else (raw or {})
	except Exception:
		return {}


def _lookup(doctype: str, filters: dict | None = None, fields: list | None = None, limit: int = 500, or_filters: list | None = None):
	if not frappe.db.exists("DocType", doctype):
		return []
	kwargs = {"or_filters": or_filters} if or_filters else {}
	return frappe.get_all(
		doctype,
		filters=filters or {},
		fields=fields or ["name"],
		limit_page_length=limit,
		order_by="name asc",
		**kwargs,
	)


def _static_activity_names() -> list:
	"""Static (is_system) activities express apps, not selectable business
	scopes — records tagged with them are effectively shared across
	dynamic activities (mirrors the frontend ``_row_context_ok`` rule)."""
	if not frappe.db.exists("DocType", "Activity"):
		return []
	return frappe.get_all("Activity", filters={"is_system": 1}, pluck="name")


def _activity_scope_or_filters(scope: dict) -> list | None:
	"""Widen an ``{"activity": ["in", allowed]}`` scope into or_filters that
	also keep shared rows: untagged (NULL/'') and static-activity tagged."""
	act = scope.pop("activity", None)
	if not act:
		return None
	allowed = act[1] if isinstance(act, list) and len(act) > 1 and act[0] == "in" else []
	return [
		["activity", "in", list(allowed) + _static_activity_names()],
		["activity", "is", "not set"],
	]


def _scope_activity_filter() -> dict:
	"""Org-scope filter: restrict lookups to activities the user may touch.

	Returns a frappe filters dict; empty dict = unrestricted (admin or no
	scope configured). Prevents picking records the user cannot save.
	"""
	try:
		from omnexa_core.omnexa_core.org_scope import allowed_activities
		allowed = allowed_activities()
	except Exception:
		return {}
	if allowed is None:
		return {}
	if not allowed:
		return {"name": "__out_of_scope__"}
	return {"activity": ["in", allowed]}


def _lookup_scoped(doctype: str, fields: list, limit: int = 500, extra_filters: dict | None = None):
	filters = dict(extra_filters or {})
	scope = _scope_activity_filter()
	or_filters = _activity_scope_or_filters(scope)
	filters.update(scope)
	return _lookup(doctype, filters, fields, limit, or_filters=or_filters)


def _party_profile_lookup(profile_doctype: str, company: str | None = None, limit: int = 300) -> list:
	"""Subcontractor/Contractor Profile → Party rows for pickers."""
	if not frappe.db.exists("DocType", profile_doctype):
		return []
	profiles = _lookup(profile_doctype, {"status": "Active"}, ["party"], limit)
	party_names = [p.party for p in profiles if p.party]
	if not party_names:
		return []
	filters = {"name": ["in", party_names]}
	if company:
		filters["company"] = company
	return [
		{"name": p.name, "supplier_name": p.party_name_en, "activity": p.activity, "company": p.company}
		for p in _lookup("Party", filters, ["name", "party_name_en", "activity", "company"], limit)
	]


@frappe.whitelist()
def get_wizard_context(setup_name: str | None = None) -> dict:
	"""Everything the wizard UI needs in one call."""
	seed_generic_templates()
	setup = None
	payload = {}
	if setup_name and frappe.db.exists("PM Project Setup", setup_name):
		setup = frappe.get_doc("PM Project Setup", setup_name)
		payload = _payload(setup)
		# heal stale/empty Activity from the selected customer (coherence)
		try:
			sync_setup_activity(setup)
		except Exception:
			frappe.clear_last_message()

	templates = []
	for t in _lookup(
		"PM Project Template",
		filters={"status": "Active"},
		fields=["name", "template_code", "template_name", "template_name_ar",
				"project_type", "wizard_profile"],
	):
		profile = get_template_profile(t.name)
		templates.append({
			"name": t.name,
			"template_code": t.template_code,
			"template_name": t.template_name,
			"template_name_ar": t.template_name_ar,
			"project_type": t.project_type,
			"profile": profile,
		})

	company = frappe.defaults.get_user_default("Company") or (
		_lookup("Company", {"status": "Active"}, ["name"], 1)[0]["name"]
		if _lookup("Company", {"status": "Active"}, ["name"], 1) else None
	)
	# Counterparties are company-scoped, not activity-scoped: a customer may
	# be registered on any branch/activity of the selected company.
	party_company = (setup.company if setup else None) or company
	party_filters = {"status": "Active"}
	if party_company:
		party_filters["company"] = party_company

	return {
		"setup": setup.as_dict() if setup else None,
		"payload": payload,
		"steps": WIZARD_STEPS,
		"templates": templates,
		"lookups": {
			"companies": _lookup("Company", {"status": "Active"}, ["name", "company_name", "default_currency"], 50),
			"branches": _lookup("Branch", {"status": "Active"}, ["name", "branch_name", "company"], 200),
			# Dynamic activities only — static (is_system=1) activities express
			# apps and are managed inside Company/Branch settings.
			"activities": _lookup("Activity", {"status": "Active", "is_system": 0}, ["name", "activity_name_en", "activity_name_ar"], 200),
			"customers": _lookup("Customer", party_filters, ["name", "customer_name", "customer_code", "activity", "branch", "company"], 500),
			# Suppliers are counterparties too — company-scoped, not activity-scoped.
			"suppliers": _lookup("Supplier", dict(party_filters), ["name", "supplier_name", "supplier_code", "activity", "company"], 500),
			"employees": _lookup_scoped("Employee", ["name", "employee_name", "activity"], 500, {"status": "Active"}),
			"subcontractors": _party_profile_lookup("Subcontractor Profile", party_company),
			"contractors": _party_profile_lookup("Contractor Profile", party_company),
			"consultants": _party_profile_lookup("Consultant Profile", party_company),
			"templates": _lookup_scoped(
				"PM Project Template",
				["name", "template_name", "template_name_ar", "project_type", "activity"],
				200,
				{"status": "Active"},
			),
			"gl_accounts": _lookup(
				"Chart of Account",
				{"is_group": 0},
				["name", "account_name", "account_type"],
				1000,
			),
			"users": _lookup("User", {"enabled": 1}, ["name", "full_name"], 500),
			"items": _lookup_scoped("Item", ["name", "item_name", "item_name_ar", "activity", "stock_uom", "standard_buying_rate", "standard_selling_rate"], 1000, {"disabled": 0}),
			"uoms": _lookup("UOM", {}, ["name"], 200),
			"currencies": _lookup("Currency", {}, ["name"], 200),
			"cost_centers": _lookup("Cost Center", {}, ["name", "company", "activity"], 200),
			"branch_activities": _lookup("Branch Activity", {"status": "Active"}, ["branch", "activity", "company"], 2000),
		},
		"defaults": {"company": company},
		"default_clauses": DEFAULT_CONTRACT_CLAUSES,
	}


@frappe.whitelist()
def create_setup() -> dict:
	"""Create a new wizard draft."""
	setup = frappe.new_doc("PM Project Setup")
	setup.status = "Draft"
	setup.wizard_step = 1
	setup.payload = "{}"
	setup.company = frappe.defaults.get_user_default("Company") or None
	setup.insert(ignore_permissions=True)
	return {"name": setup.name}


@frappe.whitelist()
def save_wizard_step(setup_name: str, step: int, data: str | dict | None = None) -> dict:
	"""Merge step data into the setup payload + promote known fields."""
	if not frappe.db.exists("PM Project Setup", setup_name):
		frappe.throw(_("Setup {0} not found.").format(setup_name), title=_("Wizard"))
	setup = frappe.get_doc("PM Project Setup", setup_name)
	payload = _payload(setup)
	step_key = (WIZARD_STEPS[cint(step) - 1] or {}).get("key") if 1 <= cint(step) <= len(WIZARD_STEPS) else None

	incoming = data
	if isinstance(incoming, str):
		try:
			incoming = json.loads(incoming)
		except Exception:
			incoming = {"_raw": incoming}
	incoming = incoming or {}

	# section payloads stored per step key
	payload[step_key or f"step_{step}"] = incoming

	# promote flat known fields to columns (empty string clears the column)
	flat = incoming.get("fields") if isinstance(incoming.get("fields"), dict) else incoming
	for key in _PROMOTED:
		if key in flat and flat[key] is not None:
			setattr(setup, key, flat[key] or None)
	if isinstance(incoming.get("fields"), dict):
		# keep promoted values also inside fields bag for UI round-trip
		pass

	setup.payload = json.dumps(payload, ensure_ascii=False, default=str)
	setup.wizard_step = max(cint(setup.wizard_step or 1), cint(step))
	if setup.status == "Draft":
		setup.status = "In Progress"
	# keep Activity coherent with the selected customer before saving
	try:
		sync_setup_activity(setup)
	except Exception:
		frappe.clear_last_message()
	setup.flags.ignore_permissions = True
	setup.save()
	return {"ok": True, "wizard_step": setup.wizard_step}


@frappe.whitelist()
def select_template(setup_name: str, template_name: str) -> dict:
	"""Attach a PM Project Template and seed its profile defaults."""
	if not frappe.db.exists("PM Project Setup", setup_name):
		frappe.throw(_("Setup {0} not found.").format(setup_name), title=_("Wizard"))
	if not frappe.db.exists("PM Project Template", template_name):
		frappe.throw(_("Template {0} not found.").format(template_name), title=_("Wizard"))
	setup = frappe.get_doc("PM Project Setup", setup_name)
	tpl = frappe.get_doc("PM Project Template", template_name)
	setup.template = tpl.name
	if not setup.project_type:
		setup.project_type = tpl.project_type or get_template_profile(tpl.name).get("project_type_label")
	payload = _payload(setup)
	payload["template_profile"] = get_template_profile(tpl.name)
	payload["template_stages"] = [
		{
			"stage_code": s.stage_code,
			"stage_name": s.stage_name,
			"stage_name_ar": s.stage_name_ar,
			"stage_type": s.stage_type,
			"sequence_no": s.sequence_no,
			"duration_days": s.duration_days,
			"weight_percent": s.weight_percent,
			"depends_on_codes": s.depends_on_codes,
		}
		for s in (tpl.stages or [])
	]
	setup.payload = json.dumps(payload, ensure_ascii=False, default=str)
	setup.save(ignore_permissions=True)
	return {"ok": True, "template": tpl.name, "profile": payload["template_profile"],
			"stages": len(payload["template_stages"]),
			"template_stages": payload["template_stages"]}


@frappe.whitelist()
def preview_stages(setup_name: str) -> dict:
	"""Return the stages that will be generated (dates distributed)."""
	setup = frappe.get_doc("PM Project Setup", setup_name) if frappe.db.exists("PM Project Setup", setup_name) else None
	if not setup:
		frappe.throw(_("Setup not found."), title=_("Wizard"))
	payload = _payload(setup)
	from omnexa_projects_pm.wizard.project_bundle import _wizard_stages
	stages = _wizard_stages(payload)
	start = getdate(setup.start_date or today())
	end = getdate(setup.end_date) if setup.end_date else None
	span = max((end - start).days, 1) if end else sum(int(s.get("duration_days") or 1) for s in stages) or 30
	cursor = start
	out = []
	for s in sorted(stages, key=lambda r: int(r.get("sequence_no") or 0)):
		days = max(1, int(s.get("duration_days") or round(span * flt(s.get("weight_percent")) / 100) or 1))
		sd = cursor
		ed = frappe.utils.add_days(cursor, days - 1)
		out.append({**s, "planned_start": str(sd), "planned_end": str(ed)})
		cursor = frappe.utils.add_days(ed, 1)
	return {"stages": out}


@frappe.whitelist()
def log_js_error(step: int | str = 0, message: str = "", stack: str = "") -> dict:
	"""Receive client-side wizard errors into Error Log for diagnosis."""
	try:
		frappe.log_error(
			title=f"ProjectWizard JS error (step {cint(step)})",
			message=f"{message}\n\n{stack}"[:60000],
		)
	except Exception:
		pass
	return {"ok": True}


@frappe.whitelist()
def generate_project(setup_name: str, force: int | str = 0) -> dict:
	"""Materialize the wizard draft into a real Project."""
	from omnexa_projects_pm.wizard.project_bundle import create_project_from_setup

	frappe.flags.in_wizard = True
	try:
		return create_project_from_setup(setup_name, force=cint(force))
	except Exception:
		if frappe.db.exists("PM Project Setup", setup_name):
			setup = frappe.get_doc("PM Project Setup", setup_name)
			setup.status = "Failed"
			setup.error_log = frappe.get_traceback(with_context=True)
			setup.flags.ignore_permissions = True
			setup.save()
		raise
	finally:
		frappe.flags.in_wizard = False
