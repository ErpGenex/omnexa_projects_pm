# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Materialize a PM Project Setup wizard draft into real documents.

Creates: core ``Project`` (with applied_template + contract/budget/org
fields), ``PM Project Stage`` rows from the template stages, an optional
``Project Budget`` draft, and ``team_members`` on the Project.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import cint, flt, getdate, today, add_days


def _next_project_code() -> str:
	"""Auto project code — Project is named by fieldname `project_code`."""
	return make_autoname("PM-.YYYY.-.#####", ignore_validate=True)


def _payload(setup) -> dict:
	raw = setup.get("payload")
	if not raw:
		return {}
	try:
		return json.loads(raw) if isinstance(raw, str) else (raw or {})
	except Exception:
		return {}


def _section(payload: dict, step_key: str) -> dict:
	v = payload.get(step_key)
	return v if isinstance(v, dict) else {}


def _fields(section: dict) -> dict:
	f = section.get("fields")
	return f if isinstance(f, dict) else section


def _validate_setup(setup) -> None:
	required = ["project_name", "company", "branch"]
	for f in required:
		if not setup.get(f):
			frappe.throw(_("Missing required field: {0}").format(f), title=_("Wizard"))


def create_project_from_setup(setup_name: str, force: int = 0) -> dict:
	setup = frappe.get_doc("PM Project Setup", setup_name)
	if setup.status == "Completed" and not force:
		frappe.throw(
			_("Setup already completed. Generated Project: {0}").format(setup.result_project),
			title=_("Wizard"),
		)
	if setup.result_project and not force:
		frappe.throw(
			_("Project {0} already generated. Use force=1 to regenerate.").format(setup.result_project),
			title=_("Wizard"),
		)
	_validate_setup(setup)

	save_point = f"pm_wizard_{frappe.generate_hash(length=10)}"
	frappe.db.savepoint(save_point)
	try:
		result = _execute(setup)
	except Exception:
		try:
			frappe.db.rollback(save_point=save_point)
		except Exception:
			frappe.db.rollback()
		raise
	try:
		frappe.db.release_savepoint(save_point)
	except Exception:
		pass
	return result


def _execute(setup) -> dict:
	payload = _payload(setup)
	specs = _fields(_section(payload, "specs"))
	parties = _section(payload, "parties")
	workforce = _section(payload, "workforce")
	suppliers = _section(payload, "suppliers")
	materials = _section(payload, "materials")
	budget_sec = _section(payload, "budget")
	schedule = _section(payload, "schedule")
	quality = _section(payload, "quality")

	project = _create_project(setup, payload, specs)
	stages = _create_stages(project.name, setup, payload)
	team_count = _apply_team(project, workforce, parties)
	stakeholder_count = _create_stakeholders(project.name, setup, parties)
	budget_count = _create_budget(project, setup, budget_sec)
	# risks stay in the setup payload — Risk Register is contract-bound
	_risks = len(quality.get("risks") or [])

	final = frappe.get_doc("PM Project Setup", setup.name)
	final.result_project = project.name
	final.status = "Completed"
	final.wizard_step = 14
	final.generated_stage_count = len(stages)
	final.generated_budget_count = budget_count
	final.generated_team_count = team_count
	final.flags.ignore_permissions = True
	final.save()

	return {
		"project": project.name,
		"stages": stages,
		"stage_count": len(stages),
		"budget_lines": budget_count,
		"team_members": team_count,
		"stakeholders": stakeholder_count,
		"risks": _risks,
	}


def _create_project(setup, payload: dict, specs: dict):
	basics = _fields(_section(payload, "basics"))
	budget_f = _fields(_section(payload, "budget"))
	candidate = {
		"doctype": "Project",
		"project_name": setup.project_name or basics.get("project_name") or setup.name,
		"project_code": setup.project_code or basics.get("project_code") or _next_project_code(),
		"project_type": _map_project_type(setup.project_type),
		"status": "Active",
		"priority": setup.priority or "Medium",
		"description": setup.description or basics.get("description"),
		"company": setup.company,
		"branch": setup.branch,
		"activity": _resolve_activity(setup, basics),
		"customer": setup.customer or basics.get("customer"),
		"project_manager": setup.project_manager or basics.get("project_manager") or frappe.session.user,
		"cost_center": basics.get("cost_center"),
		"start_date": getdate(setup.start_date or basics.get("start_date") or today()),
		"end_date": getdate(setup.end_date or basics.get("end_date")) if (setup.end_date or basics.get("end_date")) else None,
		"currency": setup.currency or basics.get("currency") or frappe.defaults.get_global_default("currency"),
		"budget": flt(setup.budget or basics.get("budget") or budget_f.get("total_budget")),
		"contract_value": flt(setup.budget or budget_f.get("total_budget") or 0),
		"applied_template": setup.template or None,
		"project_template": (setup.template or ""),
		"site_address": specs.get("site_address") or specs.get("location"),
	}
	meta = frappe.get_meta("Project")
	doc = frappe.get_doc({k: v for k, v in candidate.items()
					   if k == "doctype" or meta.has_field(k)})
	doc.insert(ignore_permissions=True)
	return doc


def _resolve_activity(setup, basics: dict) -> str | None:
	"""Project requires an Active Activity scoped to the branch (Branch Activity).

	Fallback chain: explicit choice → activity assigned to the setup's
	branch → first Active activity assigned to any branch of the company →
	first Active activity overall.
	"""
	activity = setup.activity or basics.get("activity")
	if activity:
		return activity
	company, branch = setup.company, setup.branch
	filters = {"status": "Active"}
	if company:
		filters["company"] = company
	if branch and frappe.db.exists("DocType", "Branch Activity"):
		row = frappe.db.get_value(
			"Branch Activity",
			{**filters, "branch": branch},
			"activity",
		)
		if row:
			return row
	if frappe.db.exists("DocType", "Branch Activity"):
		row = frappe.db.get_value("Branch Activity", filters, "activity")
		if row:
			return row
	return frappe.db.get_value("Activity", {"status": "Active"}, "name")


def _map_project_type(project_type: str | None) -> str:
	"""Map free project_type to Project.project_type Select options."""
	mapping = {
		"construction": "Construction",
		"customer": "Customer",
		"internal": "Internal",
		"grant": "Grant",
		"research": "Research",
		"maintenance": "Maintenance",
	}
	key = (project_type or "").strip().lower()
	return mapping.get(key, "Other")


def _wizard_stages(payload: dict) -> list:
	"""Stages edited in wizard step 6 take precedence over template stages."""
	edited = _section(payload, "stages").get("stages")
	if isinstance(edited, list) and edited:
		return [s for s in edited if isinstance(s, dict)]
	return payload.get("template_stages") or []


def _create_stages(project_name: str, setup, payload: dict) -> list[str]:
	stages = _wizard_stages(payload)
	if not stages:
		return []
	# allow user-adjusted schedule dates from schedule step
	schedule = _section(payload, "schedule")
	overrides = schedule.get("stage_dates") or {}

	start = getdate(setup.start_date or today())
	end = getdate(setup.end_date) if setup.end_date else None
	span = max((end - start).days, 1) if end else sum(
		max(1, cint(s.get("duration_days") or 1)) for s in stages
	) or 30

	created = []
	cursor = start
	ordered = sorted(stages, key=lambda r: cint(r.get("sequence_no") or 0))
	total_weight = sum(flt(s.get("weight_percent")) for s in ordered) or 100.0
	for s in ordered:
		code = s.get("stage_code") or f"ST-{len(created)+1:02d}"
		days = max(1, cint(s.get("duration_days")) or max(1, round(span * flt(s.get("weight_percent")) / total_weight)))
		sd = getdate(overrides.get(code, {}).get("start")) if overrides.get(code, {}).get("start") else cursor
		ed = getdate(overrides.get(code, {}).get("end")) if overrides.get(code, {}).get("end") else add_days(sd, days - 1)
		if ed < sd:
			ed = sd
		doc = frappe.get_doc({
			"doctype": "PM Project Stage",
			"project": project_name,
			"stage_code": code,
			"stage_name": s.get("stage_name") or code,
			"stage_name_ar": s.get("stage_name_ar"),
			"stage_type": s.get("stage_type") or "TASK",
			"sequence_no": cint(s.get("sequence_no")) or (len(created) + 1),
			"planned_start": sd,
			"planned_end": ed,
			"weight_percent": flt(s.get("weight_percent")),
			"status": "Planned",
			"depends_on": s.get("depends_on_codes"),
			"description": s.get("description"),
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
		})
		doc.insert(ignore_permissions=True)
		created.append(doc.name)
		_create_stage_tasks(project_name, setup, code, s, sd, ed)
		if not overrides.get(code, {}).get("end"):
			cursor = add_days(ed, 1)
	return created


def _create_stage_tasks(project_name: str, setup, stage_code: str, stage: dict, sd, ed) -> int:
	"""Create PM WBS Task rows for tasks defined under a wizard stage."""
	if not frappe.db.exists("DocType", "PM WBS Task"):
		return 0
	tasks = stage.get("tasks") or []
	count = 0
	for t in tasks:
		if not isinstance(t, dict):
			continue
		name = (t.get("task_name") or "").strip()
		if not name:
			continue
		tdoc = frappe.get_doc({
			"doctype": "PM WBS Task",
			"project": project_name,
			"task_name": name,
			"planned_start": sd,
			"planned_end": ed,
			"weight_percent": flt(t.get("weight_percent")),
			"progress_percent": 0,
			"status": "Planned",
			"sequence_no": cint(t.get("sequence_no")) or None,
			"reporting_tag": stage_code,
			"description": t.get("description"),
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
		})
		tdoc.insert(ignore_permissions=True)
		count += 1
	return count


_PARTY_ROLE_MAP = {
	"customer": "Client",
	"client": "Client",
	"sponsor": "Sponsor",
	"supplier": "Contractor",
	"subcontractor": "Contractor",
	"contractor": "Contractor",
	"consultant": "Consultant",
	"government": "Regulator",
	"regulator": "Regulator",
	"employee": "Other",
	"other": "Other",
}

_PARTY_DOCTYPE = {"Customer": "Customer", "Supplier": "Supplier", "Employee": "Employee"}
_PARTY_NAME_FIELD = {"Customer": "customer_name", "Supplier": "supplier_name", "Employee": "employee_name"}


def _create_stakeholders(project_name: str, setup, parties: dict) -> int:
	"""Register wizard parties as PM Stakeholder Register rows."""
	if not frappe.db.exists("DocType", "PM Stakeholder Register"):
		return 0
	rows = parties.get("parties") or []
	count = 0
	for r in rows:
		if not isinstance(r, dict):
			continue
		party = (r.get("party") or r.get("stakeholder_name") or "").strip()
		if not party:
			continue
		ptype = (r.get("party_type") or "").strip()
		role = _PARTY_ROLE_MAP.get(ptype.lower(), "Other")
		organization = r.get("organization")
		dt = _PARTY_DOCTYPE.get(ptype)
		if dt and frappe.db.exists(dt, party):
			organization = organization or frappe.db.get_value(dt, party, _PARTY_NAME_FIELD[dt])
		contact = (r.get("contact") or "").strip()
		doc = frappe.get_doc({
			"doctype": "PM Stakeholder Register",
			"project": project_name,
			"stakeholder_name": party,
			"organization": organization,
			"role": role,
			"engagement_strategy": r.get("role"),
			"contact_email": contact if "@" in contact else None,
			"contact_phone": None if "@" in contact else (contact or None),
			"status": "Active",
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
		})
		doc.insert(ignore_permissions=True)
		count += 1
	return count


def _apply_team(project_doc, workforce: dict, parties: dict) -> int:
	"""Fill Project.team_members from workforce/parties payload."""
	meta = frappe.get_meta("Project Team Member")
	fields = {f.fieldname for f in meta.fields}
	role_options = set()
	for f in meta.fields:
		if f.fieldname == "role_in_project" and f.options:
			role_options = {o.strip() for o in f.options.split("\n") if o.strip()}
	members = []
	for row in (workforce.get("internal_team") or workforce.get("members")
				or parties.get("team") or []):
		if not isinstance(row, dict):
			continue
		user = row.get("user") or row.get("employee") or row.get("name")
		if not user:
			continue
		if not frappe.db.exists("User", user):
			# allow picking an Employee record — resolve to its linked user
			if frappe.db.exists("Employee", user):
				user = frappe.db.get_value("Employee", user, "user")
			if not user or not frappe.db.exists("User", user):
				continue
		role = row.get("role_in_project") or row.get("role") or "Member"
		if role_options and role not in role_options:
			role = "Member" if "Member" in role_options else sorted(role_options)[0]
		entry = {"user": user, "role_in_project": role,
				 "allocation_percent": flt(row.get("allocation_percent") or 100)}
		members.append({k: v for k, v in entry.items() if k in fields and v not in (None, "")})
	if not members:
		return 0
	project_doc.set("team_members", members[:50])
	project_doc.save(ignore_permissions=True)
	return len(project_doc.team_members or [])


def _create_budget(project_name: str, setup, budget_sec: dict) -> int:
	lines = budget_sec.get("lines") or budget_sec.get("budget_lines") or []
	if not frappe.db.exists("DocType", "Project Budget"):
		return 0
	if not lines and not flt(setup.budget):
		return 0
	if not lines:
		lines = [{"description": "Project Budget", "planned_amount": flt(setup.budget),
				  "cost_category": "Direct Material"}]
	pbl_meta = frappe.get_meta("Project Budget Line")
	pbl_fields = {f.fieldname for f in pbl_meta.fields}
	budget = frappe.get_doc({
		"doctype": "Project Budget",
		"project": project_name,
		"company": setup.company,
		"branch": setup.branch,
		"activity": setup.activity,
		"budget_date": today(),
		"status": "Draft",
		"notes": "Generated by Project Wizard",
	})
	for ln in lines:
		if not isinstance(ln, dict):
			continue
		entry = {
			"description": ln.get("description") or ln.get("line_name") or ln.get("name") or ln.get("category") or "Line",
			"planned_amount": flt(ln.get("planned_amount") or ln.get("amount") or ln.get("budget")),
			"cost_category": ln.get("cost_category") or ln.get("category"),
			"cost_code": ln.get("cost_code"),
			"notes": ln.get("notes"),
		}
		entry = {k: v for k, v in entry.items() if k in pbl_fields and v not in (None, "")}
		if entry.get("planned_amount"):
			budget.append("lines", entry)
	if not budget.lines:
		return 0
	budget.insert(ignore_permissions=True)
	return len(budget.lines or [])
