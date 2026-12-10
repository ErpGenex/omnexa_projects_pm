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
from frappe.utils import cint, escape_html, flt, getdate, today, add_days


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
	sync_setup_activity(setup)
	_check_org_scope(setup)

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


def _check_org_scope(setup) -> None:
	"""Fail fast with a clear message when the resolved Activity is outside
	the user's permitted org scope — before any document is created."""
	try:
		from omnexa_core.omnexa_core.org_scope import allowed_activities
		allowed = allowed_activities()
	except Exception:
		return
	activity = setup.activity
	if allowed is None or not activity or activity in allowed:
		return
	permitted = ", ".join(allowed) if allowed else _("(none)")
	frappe.throw(
		_("Org scope: activity {0} is outside your permitted scope ({1}). "
		  "Ask an administrator to grant it, or pick a customer/party inside your scope.").format(activity, permitted),
		title=_("Org Scope"),
	)


def _wizard_insert(doc):
	"""Insert wizard-generated docs bypassing the view-branch UI guard.

	The wizard already validates company/branch/activity scope up front;
	doc.flags.wizard_save tells branch_access.enforce_branch_access to skip
	the "viewing branch X only" check that is meant for interactive saves.
	"""
	doc.flags.wizard_save = True
	return doc.insert(ignore_permissions=True)


_LINK_MASTER_DOCTYPES = ("Customer", "Supplier", "Employee", "Party", "Cost Center", "Item")


def _master_dims(dt: str, name: str) -> dict:
	"""activity/company dimensions of a master record (missing cols → {})."""
	dims = {}
	for f in ("activity", "company"):
		try:
			if frappe.db.has_column(dt, f):
				dims[f] = frappe.db.get_value(dt, name, f)
		except Exception:
			pass
	return dims


def _is_dynamic_activity(act: str | None) -> bool:
	return bool(act) and frappe.db.exists("Activity", act) and not frappe.db.get_value("Activity", act, "is_system")


def _check_link_coherence(issues: list, label: str, name: str | None, activity: str | None, company: str | None) -> None:
	"""Mirror of activity_coherence for wizard payload links — a master
	tagged with a *dynamic* activity must match the resolved project
	activity, and counterparties/cost centers must belong to the company.
	Untagged and static-activity masters stay shared (same as backend)."""
	name = (name or "").strip()
	if not name:
		return
	for dt in _LINK_MASTER_DOCTYPES:
		if not frappe.db.exists(dt, name):
			continue
		dims = _master_dims(dt, name)
		ma = dims.get("activity")
		if _is_dynamic_activity(ma) and activity and ma != activity:
			issues.append(_("{0} {1} belongs to activity {2}, not {3}").format(label, name, ma, activity))
		mc = dims.get("company")
		if mc and company and mc != company:
			issues.append(_("{0} {1} belongs to company {2}, not {3}").format(label, name, mc, company))
		return
	issues.append(_("{0} {1} was not found").format(label, name))


def _validate_payload_coherence(setup, payload: dict, basics: dict, parties: dict, suppliers: dict, workforce: dict, materials: dict) -> None:
	"""Refuse generation when the payload links masters that contradict the
	resolved activity/company — nothing is recorded on failure."""
	activity = _resolve_activity(setup, basics)
	company = setup.company
	issues: list[str] = []
	_check_link_coherence(issues, _("Customer"), setup.customer or basics.get("customer"), activity, company)
	_check_link_coherence(issues, _("Cost Center"), basics.get("cost_center"), activity, company)
	for r in (parties.get("parties") or []):
		if isinstance(r, dict):
			_check_link_coherence(issues, _("Party") + f" ({r.get('party_type') or '?'})", r.get("party"), activity, company)
	for r in ((suppliers or {}).get("suppliers") or []):
		if isinstance(r, dict):
			_check_link_coherence(issues, _("Supplier"), r.get("party"), activity, company)
	for r in (workforce.get("internal_team") or []):
		if isinstance(r, dict):
			_check_link_coherence(issues, _("Employee"), r.get("employee") or r.get("member"), activity, company)
	for r in (materials.get("materials") or []):
		if isinstance(r, dict):
			_check_link_coherence(issues, _("Item"), r.get("item"), activity, company)
	if issues:
		frappe.throw(
			_("Cannot generate project — coherence violations:") + "<br>" + "<br>".join(escape_html(i) for i in issues),
			title=_("Validation"),
		)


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
	documents = _section(payload, "documents")
	basics = _fields(_section(payload, "basics"))

	_validate_payload_coherence(setup, payload, basics, parties, suppliers, workforce, materials)

	project = _create_project(setup, payload, specs)
	contract = _ensure_contract(project, setup, _section(payload, "contract"))
	# PM WBS Task / Stakeholder / Risk Register / BOQ Item / Correspondence
	# all link to Project Contract — the PM anchor, not the core Project.
	pm_anchor = contract.name if contract else None

	stages = _create_stages(project.name, setup, payload, pm_anchor)
	team_count = _apply_team(project, workforce, parties)
	stakeholder_count = _create_stakeholders(pm_anchor, setup, parties, suppliers)
	risk_count = _create_risks(pm_anchor, setup, quality)
	material_count = _create_material_boq(pm_anchor, setup, materials)
	resource_count = _create_resource_assignments(pm_anchor, setup, workforce, suppliers, materials)
	doc_count = _create_document_log(pm_anchor, setup, documents)
	budget_count = _create_budget(project.name, setup, budget_sec)

	final = frappe.get_doc("PM Project Setup", setup.name)
	final.result_project = project.name
	final.status = "Completed"
	final.wizard_step = 15
	final.generated_stage_count = len(stages)
	final.generated_budget_count = budget_count
	final.generated_team_count = team_count
	final.flags.ignore_permissions = True
	final.save()

	return {
		"project": project.name,
		"contract": contract.name if contract else None,
		"stages": stages,
		"stage_count": len(stages),
		"budget_lines": budget_count,
		"team_members": team_count,
		"stakeholders": stakeholder_count,
		"risks": risk_count,
		"materials": material_count,
		"resource_assignments": resource_count,
		"documents": doc_count,
	}


def _create_project(setup, payload: dict, specs: dict):
	basics = _fields(_section(payload, "basics"))
	budget_f = _fields(_section(payload, "budget"))
	scope = _fields(_section(payload, "scope"))
	quality_f = _fields(_section(payload, "quality"))
	description = "\n\n".join(
		p for p in dict.fromkeys([
			setup.description,
			basics.get("description"),
			scope.get("scope_text"),
			specs.get("technical_specifications"),
			("Quality requirements: " + quality_f["quality_requirements"]) if quality_f.get("quality_requirements") else None,
		]) if p
	) or None
	candidate = {
		"doctype": "Project",
		"project_name": setup.project_name or basics.get("project_name") or setup.name,
		"project_code": setup.project_code or basics.get("project_code") or _next_project_code(),
		"project_type": _map_project_type(setup.project_type),
		"status": "Active",
		"priority": setup.priority or "Medium",
		"description": description,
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
	_wizard_insert(doc)
	return doc


_CONTRACT_FIELD_MAP = {
	"contract_type": "contract_type",
	"payment_terms": "payment_terms",
	"penalty_clause": "penalty_clause",
	"governing_standard": "governing_standard",
	"contract_clause_reference": "contract_clause_reference",
	"insurance_summary": "insurance_summary",
	"retention_percent": "retention_percent",
	"retention_account": "retention_account",
	"advance_payment": "advance_payment",
	"advance_payment_guarantee": "advance_payment_guarantee",
	"liquidated_damages_per_day": "liquidated_damages_per_day",
	"liquidated_damages_cap_percent": "liquidated_damages_cap_percent",
	"defects_liability_months": "defects_liability_months",
	"defects_liability_end_date": "defects_liability_end_date",
	"performance_security_percent": "performance_security_percent",
	"site_location": "site_location",
	"contract_owner": "contract_owner",
}


def _ensure_contract(project, setup, contract_data: dict | None = None):
	"""Return the Project Contract anchoring all PM documents.

	PM WBS Task, PM Stakeholder Register, Risk Register, BOQ Item and PM
	Correspondence all link to ``Project Contract`` — not the core
	``Project``. Reuse an existing contract for the project when present.
	``contract_data`` (wizard step-2 payload) fills payment terms,
	penalties, governing standard and boilerplate ``contract_terms``.
	"""
	if not frappe.db.exists("DocType", "Project Contract"):
		return None
	existing = frappe.db.get_value("Project Contract", {"project": project.name}, "name")
	if existing:
		return frappe.get_doc("Project Contract", existing)
	if not project.get("customer"):
		# client is mandatory on Project Contract — cannot anchor PM docs
		return None
	cd = contract_data or {}
	candidate = {
		"doctype": "Project Contract",
		"contract_title": f"{project.project_name} — Contract",
		"contract_type": cd.get("contract_type") or "Lump Sum",
		"client": project.customer,
		"project": project.name,
		"contract_value": flt(project.get("contract_value") or project.get("budget") or 0),
		"status": "Draft",
		"company": setup.company,
		"branch": setup.branch,
		"activity": setup.activity,
		"planned_start": project.get("start_date"),
		"planned_end": project.get("end_date"),
	}
	# wizard contract fields — only those the doctype actually defines
	for src, dst in _CONTRACT_FIELD_MAP.items():
		val = cd.get(src)
		if val not in (None, ""):
			candidate[dst] = val
	meta = frappe.get_meta("Project Contract")
	doc = frappe.get_doc({k: v for k, v in candidate.items()
					   if k == "doctype" or meta.has_field(k)})
	# Wizard payloads can carry Select labels that don't match the doctype's
	# options (stale drafts, renamed choices) — coerce instead of failing
	# _validate_selects at insert. Known stale labels are aliased first.
	_aliases = {
		"contract_type": {"Turnkey": "Turnkey (EPC)"},
		"governing_standard": {
			"FIDIC 2017 Red Book (Building & Engineering Works)": "FIDIC 2017 Red Book (Building & Engineering)",
			"FIDIC 2017 Yellow Book (Plant & Design-Build)": "FIDIC 2017 Yellow Book (M&E Design-Build)",
			"NEC": "NEC4 ECC",
		},
	}
	for f in meta.fields:
		if f.fieldtype != "Select" or not f.options:
			continue
		val = doc.get(f.fieldname)
		if val in (None, ""):
			continue
		val = str(val).strip()
		val = _aliases.get(f.fieldname, {}).get(val, val)
		opts = {o.strip() for o in f.options.split("\n") if o.strip()}
		if val not in opts:
			val = "Other / Bespoke" if "Other / Bespoke" in opts else ("Other" if "Other" in opts else "")
		doc.set(f.fieldname, val)
	# boilerplate clauses → contract_terms child table
	if meta.has_field("contract_terms") and frappe.db.exists("DocType", "Project Contract Term"):
		from omnexa_projects_pm.wizard.contract_clauses import DEFAULT_CONTRACT_CLAUSES
		terms = cd.get("terms") or DEFAULT_CONTRACT_CLAUSES
		for i, tm in enumerate(terms, start=1):
			if not isinstance(tm, dict):
				continue
			title = (tm.get("clause_title") or "").strip()
			text = (tm.get("clause_text") or "").strip()
			if not title and not text:
				continue
			# child doctype requires both fields — derive the missing side
			# rather than failing the whole generation on a half-filled row
			group = (tm.get("clause_group") or "").strip() or "Other"
			valid = {o.strip() for o in
					 (frappe.get_meta("Project Contract Term").get_field("clause_group").options or "").split("\n")
					 if o.strip()}
			if valid and group not in valid:
				group = "Other"
			doc.append("contract_terms", {
				"clause_group": group,
				"clause_title": title or (text[:80] if text else f"Clause {i}"),
				"clause_text": text or title,
				"sort_order": cint(tm.get("sort_order")) or i,
			})
	_wizard_insert(doc)
	return doc


_PARTY_DOCTYPES = ("Customer", "Supplier", "Employee")


def _party_activity(party_name: str | None, company=None, branch=None) -> str | None:
	"""Activity of a party record (Customer/Supplier/Employee), if any.

	Static (is_system) activities express apps and can never be a
	document Activity. A dynamic party activity that is not yet assigned
	to the setup scope is provisioned onto it — the party itself proves
	the activity operates in that branch.
	"""
	if not party_name:
		return None
	for dt in _PARTY_DOCTYPES:
		if not frappe.db.exists(dt, party_name):
			continue
		act = frappe.db.get_value(dt, party_name, "activity")
		if not act or frappe.db.get_value("Activity", act, "is_system"):
			return None
		_ensure_branch_activity(act, company, branch)
		return act
	return None


def _ensure_branch_activity(activity: str, company=None, branch=None) -> None:
	"""Create an Active Branch Activity link when missing (dynamic only)."""
	if not activity or not branch or not frappe.db.exists("DocType", "Branch Activity"):
		return
	if frappe.db.get_value("Activity", activity, "is_system"):
		return
	if not company:
		company = frappe.db.get_value("Branch", branch, "company")
	if not company:
		return
	if frappe.db.exists("Branch Activity", {"branch": branch, "activity": activity}):
		return
	frappe.get_doc({
		"doctype": "Branch Activity",
		"company": company,
		"branch": branch,
		"activity": activity,
		"financial_mode": "branch_dependent",
		"status": "Active",
		"effective_from": today(),
	}).insert(ignore_permissions=True)


def _resolve_activity(setup, basics: dict) -> str | None:
	"""Resolve the project Activity coherently.

	Priority: the selected customer's Activity — authoritative, because
	Activity Coherence forbids linking a party of another Activity →
	explicit choice → deterministic Branch Activity of the setup branch →
	company-wide Branch Activity → first Active Activity.
	"""
	company, branch = setup.company, setup.branch
	try:
		from omnexa_core.omnexa_core.org_scope import allowed_activities
		allowed = allowed_activities()
	except Exception:
		allowed = None

	def _in_scope(act):
		return not allowed or not act or act in allowed

	customer = setup.customer or basics.get("customer")
	act = _party_activity(customer, company, branch)
	if act and _in_scope(act):
		return act
	for cand in (setup.activity, basics.get("activity")):
		if cand and _in_scope(cand) and _activity_assigned(cand, company, branch):
			return cand
	# Stale pick from a previous org context (or an explicit choice that does
	# not belong to this branch) — fall through and re-resolve coherently.
	selected = _selected_desk_activity()
	if selected and _in_scope(selected) and _activity_assigned(selected, company, branch):
		return selected
	filters = {"status": "Active"}
	if company:
		filters["company"] = company

	def _first_dynamic(rows):
		for r in rows:
			act = getattr(r, "activity", None)
			if act and _in_scope(act) and not frappe.db.get_value("Activity", act, "is_system"):
				return act
		return None

	if branch and frappe.db.exists("DocType", "Branch Activity"):
		rows = frappe.get_all(
			"Branch Activity",
			filters={**filters, "branch": branch},
			fields=["activity"],
			order_by="name",
			limit_page_length=10,
		)
		dyn = _first_dynamic(rows)
		if dyn:
			return dyn
	if frappe.db.exists("DocType", "Branch Activity"):
		rows = frappe.get_all(
			"Branch Activity",
			filters=filters,
			fields=["activity"],
			order_by="name",
			limit_page_length=10,
		)
		dyn = _first_dynamic(rows)
		if dyn:
			_ensure_branch_activity(dyn, company, branch)
			return dyn
	# Dynamic activities only — static (is_system=1) activities express apps
	# and stay inside Company/Branch settings.
	act_filters = {"status": "Active", "is_system": 0}
	if allowed:
		act_filters["name"] = ["in", allowed]
	rows = frappe.get_all(
		"Activity",
		filters=act_filters,
		fields=["name"],
		order_by="name",
		limit_page_length=1,
	)
	if rows:
		_ensure_branch_activity(rows[0].name, company, branch)
		return rows[0].name
	return None


def _selected_desk_activity() -> str | None:
	"""Activity picked in the desk top-bar filter, if any."""
	try:
		from omnexa_core.omnexa_core.session_context import get_view_context
		return (get_view_context().get("selected_activity") or "").strip() or None
	except Exception:
		return None


def _activity_assigned(activity: str, company: str | None, branch: str | None) -> bool:
	"""True when ``activity`` is a dynamic activity actively assigned to scope."""
	if not activity or frappe.db.get_value("Activity", activity, "is_system"):
		return False
	if not frappe.db.exists("DocType", "Branch Activity"):
		return frappe.db.exists("Activity", activity)
	filters = {"activity": activity, "status": "Active"}
	if branch:
		filters["branch"] = branch
	elif company:
		filters["company"] = company
	return bool(frappe.db.exists("Branch Activity", filters))


def sync_setup_activity(setup) -> str | None:
	"""Persist the coherently-resolved Activity onto the setup draft.

	Every generated document reads ``setup.activity`` — resolving once
	here guarantees Project, stages, tasks, stakeholders and budgets all
	share the customer's Activity instead of an arbitrary branch pick.
	"""
	payload = _payload(setup)
	basics = _fields(_section(payload, "basics"))
	activity = _resolve_activity(setup, basics)
	changed = False
	if activity and setup.activity != activity:
		setup.activity = activity
		changed = True
	if changed:
		setup.flags.ignore_permissions = True
		setup.save()
	return activity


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


def _create_stages(project_name: str, setup, payload: dict, pm_anchor: str | None = None) -> list[str]:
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
		_wizard_insert(doc)
		created.append(doc.name)
		_create_stage_deliverables(pm_anchor, setup, code, s, sd, ed, stage_name=doc.name)
		if not overrides.get(code, {}).get("end"):
			cursor = add_days(ed, 1)
	return created


def _create_stage_deliverables(contract_name: str | None, setup, stage_code: str, stage: dict, sd, ed, stage_name: str | None = None) -> int:
	"""Create PM Milestone rows under a stage and attach their tasks.

	Strict hierarchy: Stage → Milestone → Task.  A stage may declare
	``milestones: [{milestone_name, tasks: [...]}]``; otherwise its flat
	``tasks`` list is grouped under a single milestone named after the
	stage so every generated task is always milestone-anchored.
	"""
	if not contract_name or not frappe.db.exists("Project Contract", contract_name):
		return 0
	milestones = stage.get("milestones") or []
	flat_tasks = stage.get("tasks") or []
	if not milestones and flat_tasks:
		# Group flat stage tasks by their milestone_name — one PM Milestone
		# per distinct name, defaulting to the stage name itself.
		groups: dict[str, list] = {}
		order: list[str] = []
		default_ms = (stage.get("stage_name") or "").strip() or stage_code
		for t in flat_tasks:
			if not isinstance(t, dict):
				continue
			key = (t.get("milestone_name") or "").strip() or default_ms
			if key not in groups:
				groups[key] = []
				order.append(key)
			groups[key].append(t)
		milestones = [{"milestone_name": k, "tasks": groups[k]} for k in order]
	count = 0
	stage_cost = 0.0
	# Task weight_percent in the wizard is relative to its stage; PM WBS Task
	# validates a single global sibling pool (<=100%), so normalize to project
	# weight: stage% x task% / 100.
	stage_weight = flt(stage.get("weight_percent"))
	stage_days = max(1, (getdate(ed) - getdate(sd)).days + 1)
	# Distribute the stage window across milestones — weighted when the user
	# set milestone weights, evenly otherwise — so every level of the
	# Stage → Milestone → Task hierarchy carries real dates.
	ms_list = [m for m in milestones if isinstance(m, dict) and (m.get("milestone_name") or "").strip()]
	if not ms_list:
		# Fully automatic: an empty stage still gets one milestone + one
		# task named after the stage so the hierarchy is never hollow.
		fallback = (stage.get("stage_name") or "").strip() or stage_code
		ms_list = [{"milestone_name": fallback, "weight_percent": None,
		            "tasks": [{"task_name": fallback, "weight_percent": 100}]}]
	else:
		# Milestones without tasks get a single default task so every
		# milestone anchors at least one WBS task.
		for m in ms_list:
			mt = [t for t in (m.get("tasks") or []) if isinstance(t, dict) and (t.get("task_name") or "").strip()]
			if not mt:
				mt = [{"task_name": (m.get("milestone_name") or "").strip(), "weight_percent": 100}]
			m["tasks"] = mt
	ms_weight = sum(flt(m.get("weight_percent")) for m in ms_list)
	ms_cursor = getdate(sd)
	for m in ms_list:
		mname = (m.get("milestone_name") or "").strip()
		mtasks = m.get("tasks") or []
		mdays = max(1, round(stage_days * flt(m.get("weight_percent")) / ms_weight)) if ms_weight else max(1, round(stage_days / len(ms_list)))
		msd = min(ms_cursor, getdate(ed))
		med = min(getdate(ed), add_days(msd, mdays - 1))
		if med < msd:
			med = msd
		ms_cursor = add_days(med, 1)
		if not frappe.db.exists("DocType", "PM Milestone"):
			break
		ms_doc = frappe.get_doc({
			"doctype": "PM Milestone",
			"project": contract_name,
			"milestone_name": mname,
			"stage": stage_name,
			"planned_date": msd,
			"status": "Planned",
			"weight_percent": round(stage_weight * sum(flt(t.get("weight_percent")) for t in mtasks if isinstance(t, dict)) / 100, 4) or None,
			"planned_cost": sum(flt(t.get("planned_cost")) for t in mtasks if isinstance(t, dict)) or None,
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
		})
		_wizard_insert(ms_doc)
		count += _create_milestone_tasks(contract_name, setup, stage_code, ms_doc.name, mtasks, msd, med, stage_name=stage_name, stage_weight=stage_weight)
		stage_cost += sum(flt(t.get("planned_cost")) for t in mtasks if isinstance(t, dict))
	# roll task costs up to the stage so hierarchy totals stay consistent
	if stage_name and stage_cost:
		frappe.db.set_value("PM Project Stage", stage_name, "planned_cost", stage_cost, update_modified=False)
	return count


def _create_milestone_tasks(contract_name: str, setup, stage_code: str, milestone_name: str, tasks: list, sd, ed, stage_name: str | None = None, stage_weight: float = 0.0) -> int:
	"""Create PM WBS Task rows anchored to a milestone (and its stage)."""
	if not frappe.db.exists("DocType", "PM WBS Task"):
		return 0
	count = 0
	for t in tasks:
		if not isinstance(t, dict):
			continue
		name = (t.get("task_name") or "").strip()
		if not name:
			continue
		tdoc = frappe.get_doc({
			"doctype": "PM WBS Task",
			"project": contract_name,
			"task_name": name,
			"milestone": milestone_name,
			"stage": stage_name,
			"planned_start": sd,
			"planned_end": ed,
			"weight_percent": round(stage_weight * flt(t.get("weight_percent")) / 100, 4) or None,
			"progress_percent": 0,
			"status": "Planned",
			"sequence_no": cint(t.get("sequence_no")) or None,
			"reporting_tag": stage_code,
			"planned_cost": flt(t.get("planned_cost")) or None,
			"cost_category": t.get("cost_category") or None,
			"cost_code": t.get("cost_code") or None,
			"description": t.get("description"),
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
		})
		_wizard_insert(tdoc)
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

_PROFILE_FOR_PTYPE = {
	"Contractor": "Contractor Profile",
	"Subcontractor": "Subcontractor Profile",
	"Consultant": "Consultant Profile",
}


def _find_party_for(party_val: str) -> str | None:
	"""Resolve a Customer/Supplier/Employee/Party pick to its Party master."""
	if not party_val:
		return None
	if frappe.db.exists("Party", party_val):
		return party_val
	for link_field in ("customer", "supplier", "employee"):
		row = frappe.db.get_value(
			"Party",
			{link_field: party_val, "status": "Active"},
			"name",
		)
		if row:
			return row
	return None


def _find_profile(profile_dt: str, party_val: str) -> str | None:
	"""Find a trade profile by Party name or by linked supplier/customer."""
	if not frappe.db.exists("DocType", profile_dt):
		return None
	party_name = _find_party_for(party_val) or party_val
	for flt in ({"party": party_name}, {"linked_supplier": party_val}, {"linked_customer": party_val}):
		name = frappe.db.get_value(profile_dt, flt, "name")
		if name:
			return name
	return None


def _party_link_fields(party_val: str, ptype: str) -> dict:
	"""Map a wizard party pick to real Link fields on PM Stakeholder Register
	/ PM Resource Assignment (party master + typed party/profile links)."""
	out = {}
	if not party_val:
		return out
	ptype_l = (ptype or "").strip().lower()
	if frappe.db.exists("Customer", party_val):
		out["customer"] = party_val
	if frappe.db.exists("Supplier", party_val):
		out["supplier"] = party_val
	out["party"] = _find_party_for(party_val)
	profile_dt = _PROFILE_FOR_PTYPE.get((ptype or "").strip())
	if profile_dt:
		prof = _find_profile(profile_dt, party_val)
		if prof:
			out[profile_dt.lower().replace(" ", "_")] = prof
	# best-effort: fill whichever profile exists for this party
	for ptype_key, pdt in _PROFILE_FOR_PTYPE.items():
		field = pdt.lower().replace(" ", "_")
		if field not in out:
			prof = _find_profile(pdt, party_val)
			if prof:
				out[field] = prof
	return {k: v for k, v in out.items() if v}


def _iter_party_rows(parties: dict, suppliers: dict):
	"""Yield normalized party rows from the parties and suppliers steps."""
	for r in (parties.get("parties") or []):
		if isinstance(r, dict):
			yield r
	for r in ((suppliers or {}).get("suppliers") or []):
		if not isinstance(r, dict):
			continue
		ptype = (r.get("party_type") or "Supplier").strip() or "Supplier"
		yield {
			"party": r.get("party"),
			"party_type": ptype,
			"role": ptype,
			"scope": r.get("scope"),
			"scope_detail": r.get("scope_detail"),
			"duration_days": r.get("duration_days"),
			"cost": r.get("cost"),
		}


def _create_stakeholders(contract_name: str | None, setup, parties: dict, suppliers: dict | None = None) -> int:
	"""Register wizard parties/suppliers as PM Stakeholder Register rows.

	PM Stakeholder Register links to Project Contract — skip when the
	project has no contract anchor.
	"""
	if not contract_name or not frappe.db.exists("DocType", "PM Stakeholder Register"):
		return 0
	if not frappe.db.exists("Project Contract", contract_name):
		return 0
	count = 0
	for r in _iter_party_rows(parties or {}, suppliers or {}):
		party = (r.get("party") or r.get("stakeholder_name") or "").strip()
		if not party:
			continue
		ptype = (r.get("party_type") or "").strip()
		role = _PARTY_ROLE_MAP.get(ptype.lower(), "Other")
		organization = r.get("organization")
		dt = _PARTY_DOCTYPE.get(ptype)
		if dt and frappe.db.exists(dt, party):
			organization = organization or frappe.db.get_value(dt, party, _PARTY_NAME_FIELD[dt])
		elif frappe.db.exists("Party", party):
			# Subcontractor/Contractor Profile pickers return Party records
			organization = organization or frappe.db.get_value("Party", party, "party_name_en")
		contact = (r.get("contact") or "").strip()
		doc = frappe.get_doc({
			"doctype": "PM Stakeholder Register",
			"project": contract_name,
			"stakeholder_name": party,
			"organization": organization,
			"role": role,
			"engagement_strategy": " — ".join(p for p in [r.get("scope"), r.get("scope_detail")] if p) or r.get("role"),
			"contact_email": contact if "@" in contact else None,
			"contact_phone": None if "@" in contact else (contact or None),
			"status": "Active",
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
			**_party_link_fields(party, ptype),
		})
		_wizard_insert(doc)
		_ensure_trade_profile(setup, party, ptype)
		count += 1
	return count


def _ensure_trade_profile(setup, party: str, ptype: str) -> None:
	"""Auto-register subcontractor/contractor parties in the profile registry
	(Omnexa Customer Core) so construction workflows can pick them up."""
	profile_dt = {"Subcontractor": "Subcontractor Profile",
				  "Contractor": "Contractor Profile",
				  "Consultant": "Consultant Profile"}.get(ptype)
	if not profile_dt or not frappe.db.exists("DocType", profile_dt):
		return
	party_rec = party if frappe.db.exists("Party", party) else None
	linked_supplier = None
	if not party_rec and frappe.db.exists("Supplier", party):
		linked_supplier = party
		party_rec = frappe.db.get_value("Party", {"supplier": party}, "name")
	if not party_rec or frappe.db.exists(profile_dt, {"party": party_rec}):
		return
	prof = frappe.get_doc({
		"doctype": profile_dt,
		"party": party_rec,
		"linked_supplier": linked_supplier,
		"company": setup.company,
		"branch": setup.branch,
		"activity": setup.activity,
		"status": "Active",
	})
	_wizard_insert(prof)


def _create_risks(contract_name: str | None, setup, quality: dict) -> int:
	"""Materialize wizard risks as Risk Register rows (contract-bound)."""
	if not contract_name or not frappe.db.exists("DocType", "Risk Register"):
		return 0
	if not frappe.db.exists("Project Contract", contract_name):
		return 0
	rows = quality.get("risks") or []
	count = 0
	for r in rows:
		if not isinstance(r, dict):
			continue
		title = (r.get("risk_title") or r.get("title") or "").strip()
		if not title:
			continue
		doc = frappe.get_doc({
			"doctype": "Risk Register",
			"project": contract_name,
			"risk_title": title,
			"category": r.get("category"),
			"mitigation_plan": r.get("mitigation") or r.get("mitigation_plan"),
			"status": "Open",
			"risk_owner": setup.project_manager or frappe.session.user,
			"owner_user": setup.project_manager or frappe.session.user,
			"next_review_date": getdate(setup.end_date) if setup.end_date else add_days(today(), 30),
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
		})
		_wizard_insert(doc)
		count += 1
	return count


def _create_material_boq(contract_name: str | None, setup, materials: dict) -> int:
	"""Register wizard rows as BOQ contract items — one line per row.

	Each row becomes a BOQ Item carrying quantity, UOM, unit cost and
	selling price (the contract rate). Rows with an Item-master code also
	get a material_bom child entry; free-text work items (no item code)
	are still valid contract lines via item_description.
	"""
	if not contract_name or not frappe.db.exists("DocType", "BOQ Item"):
		return 0
	if not frappe.db.exists("Project Contract", contract_name):
		return 0
	rows = [r for r in (materials.get("materials") or []) if isinstance(r, dict)]
	rows = [r for r in rows if (r.get("item") or "").strip() or (r.get("purpose") or "").strip()]
	if not rows:
		return 0
	meta = frappe.get_meta("BOQ Item")
	fields = {f.fieldname for f in meta.fields}
	has_bom = frappe.db.exists("DocType", "BOQ Item Material")
	sell_total = 0.0
	count = 0
	for r in rows:
		qty = flt(r.get("qty")) or 1
		unit_cost = flt(r.get("unit_cost")) or None
		sell_rate = flt(r.get("unit_rate")) or unit_cost
		description = (r.get("purpose") or "").strip() or (r.get("item") or "").strip()
		candidate = {
			"doctype": "BOQ Item",
			"project_contract": contract_name,
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
			"section_name": "Contract Items",
			"item_description": description,
			"quantity": qty,
			"unit_of_measure": r.get("uom") or None,
			"status": "Draft",
		}
		if "unit_cost" in fields:
			candidate["unit_cost"] = unit_cost
		if "selling_price" in fields:
			candidate["selling_price"] = sell_rate
		if "planned_cost" in fields and unit_cost:
			candidate["planned_cost"] = qty * unit_cost
		doc = frappe.get_doc({k: v for k, v in candidate.items()
						   if k == "doctype" or k in fields})
		if has_bom and (r.get("item") or "").strip():
			uom = r.get("uom") or None
			if uom and not frappe.db.exists("UOM", uom):
				uom = None
			doc.append("material_bom", {
				"item_code": r.get("item"),
				"quantity": qty,
				"uom": uom,
				"rate": sell_rate or None,
				"amount": (qty * sell_rate) if sell_rate else None,
				"spec_description": r.get("purpose"),
			})
		_wizard_insert(doc)
		sell_total += qty * (sell_rate or 0)
		count += 1
	# contract items carry selling prices — when no contract value was
	# entered explicitly, derive it from the BOQ sell total.
	if sell_total and contract_name:
		cmeta = frappe.get_meta("Project Contract")
		if cmeta.has_field("contract_value") and not flt(frappe.db.get_value("Project Contract", contract_name, "contract_value")):
			frappe.db.set_value("Project Contract", contract_name, "contract_value", sell_total)
	return count


def _create_resource_assignments(contract_name: str | None, setup, workforce: dict,
								  suppliers: dict, materials: dict) -> int:
	"""Register wizard workforce/suppliers/materials as PM Resource Assignments.

	Each row carries real party/item/profile links (G-02).
	"""
	if not contract_name or not frappe.db.exists("DocType", "PM Resource Assignment"):
		return 0
	if not frappe.db.exists("Project Contract", contract_name):
		return 0
	meta = frappe.get_meta("PM Resource Assignment")
	fields = {f.fieldname for f in meta.fields}
	count = 0

	def _save(data):
		nonlocal count
		doc = frappe.get_doc({
			"doctype": "PM Resource Assignment",
			"project": contract_name,
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
			**{k: v for k, v in data.items() if v not in (None, "")},
		})
		_wizard_insert(doc)
		count += 1

	# Workforce members → Human resources
	for row in (workforce.get("internal_team") or workforce.get("members") or []):
		if not isinstance(row, dict):
			continue
		who = (row.get("user") or row.get("employee") or row.get("member")
			   or row.get("name") or "").strip()
		if not who:
			continue
		data = {"resource_type": "Human", "resource_label": who,
				"planned_hours": flt(row.get("hours")) or None,
				"from_date": row.get("from_date"), "to_date": row.get("to_date")}
		if frappe.db.exists("Employee", who):
			data["employee"] = who
		elif frappe.db.exists("User", who):
			data["user"] = who
		_save(data)

	# Parties/suppliers → typed resource rows with party links
	for r in _iter_party_rows({}, suppliers):
		party = (r.get("party") or "").strip()
		if not party:
			continue
		ptype = (r.get("party_type") or "Supplier").strip()
		rtype = {"Supplier": "Subcontractor", "Contractor": "Contractor",
				 "Subcontractor": "Subcontractor", "Consultant": "Consultant"}.get(ptype, "Service")
		notes = " — ".join(p for p in [
			r.get("scope"), r.get("scope_detail"),
			(f"{cint(r.get('duration_days'))} days" if cint(r.get("duration_days")) else None),
		] if p) or None
		data = {"resource_type": rtype, "resource_label": party,
				"cost_rate": flt(r.get("rate") or r.get("cost")) or None, "notes": notes}
		data.update(_party_link_fields(party, ptype))
		_save(data)

	# Materials → Material resource rows with item links
	for r in (materials.get("materials") or []):
		if not isinstance(r, dict):
			continue
		item = (r.get("item") or "").strip()
		if not item:
			continue
		data = {"resource_type": "Material", "resource_label": item,
				"planned_units": flt(r.get("qty")) or None,
				"unit_of_measure": r.get("uom"),
				"cost_rate": flt(r.get("unit_cost")) or None,
				"item": item if frappe.db.exists("Item", item) else None}
		_save(data)

	return count


def _create_document_log(contract_name: str | None, setup, documents: dict) -> int:
	"""Register wizard documents as PM Correspondence log entries."""
	if not contract_name or not frappe.db.exists("DocType", "PM Correspondence"):
		return 0
	if not frappe.db.exists("Project Contract", contract_name):
		return 0
	_type_map = {"contract": "Letter", "report": "Report", "letter": "Letter",
				 "email": "Email", "notice": "Notice", "minutes": "Meeting Minutes"}
	count = 0
	for r in (documents.get("documents") or []):
		if not isinstance(r, dict):
			continue
		title = (r.get("title") or r.get("document") or "").strip()
		if not title:
			continue
		doc_type = (r.get("doc_type") or "").strip()
		reference = (r.get("reference") or r.get("notes") or "").strip()
		file_url = (r.get("file_url") or "").strip()
		# files uploaded during the wizard are attached to PM Project Setup —
		# re-anchor them to the generated contract so they travel with it.
		if file_url and frappe.db.exists("File", {"file_url": file_url}):
			fname = frappe.db.get_value("File", {"file_url": file_url}, "name")
			frappe.db.set_value("File", fname, {
				"attached_to_doctype": "Project Contract",
				"attached_to_name": contract_name,
			}, update_modified=False)
		if file_url:
			reference = "\n".join(p for p in [reference, f"File: {file_url}"] if p)
		doc = frappe.get_doc({
			"doctype": "PM Correspondence",
			"naming_series": "CORR-.YYYY.-.#####",
			"project": contract_name,
			"subject": title,
			"body": "\n".join(p for p in [f"Type: {doc_type}" if doc_type else None, reference] if p) or None,
			"correspondence_type": _type_map.get(doc_type.lower(), "Other"),
			"direction": "Incoming",
			"status": "Received",
			"correspondence_date": today(),
			"company": setup.company,
			"branch": setup.branch,
			"activity": setup.activity,
		})
		_wizard_insert(doc)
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
		amount = flt(ln.get("planned_amount") or ln.get("amount") or ln.get("budget"))
		if not amount and flt(ln.get("qty")) and flt(ln.get("unit_cost")):
			amount = flt(ln.get("qty")) * flt(ln.get("unit_cost"))
		entry = {
			"description": ln.get("description") or ln.get("line_name") or ln.get("name") or ln.get("category") or "Line",
			"planned_amount": amount,
			"cost_category": ln.get("cost_category") or ln.get("category"),
			"cost_code": ln.get("cost_code"),
			"notes": ln.get("notes"),
		}
		entry = {k: v for k, v in entry.items() if k in pbl_fields and v not in (None, "")}
		if entry.get("planned_amount"):
			budget.append("lines", entry)
	if not budget.lines:
		return 0
	_wizard_insert(budget)
	return len(budget.lines or [])
