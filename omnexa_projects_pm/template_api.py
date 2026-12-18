# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Project template engine — apply PM Project Template stages to a contract."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import add_days, getdate, today


@frappe.whitelist()
def list_project_templates(activity: str | None = None):
	rows = frappe.get_all(
		"PM Project Template",
		filters={"status": "Active"},
		fields=["name", "template_code", "template_name", "template_name_ar", "project_type", "activity"],
		order_by="template_name",
	)
	if activity:
		rows = [r for r in rows if not r.activity or r.activity == activity]
	return {"items": rows}


def _base_dates(contract_name: str):
	c = frappe.db.get_value(
		"Project Contract", contract_name,
		["planned_start", "planned_completion", "project", "company", "branch"], as_dict=True)
	start = c.planned_start or today()
	end = c.planned_completion
	if (not end or getdate(end) <= getdate(start)) and c.project and frappe.db.exists("Project", c.project):
		end = frappe.db.get_value("Project", c.project, "end_date") or add_days(getdate(start), 365)
	if not end:
		end = add_days(getdate(start), 365)
	return getdate(start), getdate(end), c


@frappe.whitelist()
def apply_project_template(project_contract: str, template: str, force: int = 0):
	frappe.has_permission("Project Contract", "write", throw=True)
	if not frappe.db.exists("Project Contract", project_contract):
		frappe.throw(_("Project Contract {0} not found.").format(project_contract))
	if not frappe.db.exists("PM Project Template", template):
		frappe.throw(_("Template {0} not found.").format(template))
	tpl = frappe.get_doc("PM Project Template", template)
	if tpl.status != "Active":
		frappe.throw(_("Template {0} is not Active.").format(template))
	if not tpl.stages:
		frappe.throw(_("Template {0} has no stages.").format(template))

	existing = frappe.db.count("PM WBS Task", {"project": project_contract})
	if existing and not force:
		frappe.throw(
			_("Contract already has {0} WBS tasks. Pass force=1 to append template stages.").format(existing),
			title=_("Validation"),
		)

	start, end, contract = _base_dates(project_contract)
	span = max((end - start).days, 1)

	rows = sorted(tpl.stages, key=lambda r: (r.sequence_no or 0, r.stage_code or ""))
	total_days = sum(max(int(r.duration_days or 1), 1) for r in rows) or 1
	cursor = start
	created = []
	name_by_code = {}

	for r in rows:
		days = max(int(r.duration_days or 1), 1)
		share = span * days / total_days
		alloc = max(1, round(share)) if share >= 1 else days
		s = cursor
		e = min(add_days(s, max(alloc, 1) - 1), end)
		desc_parts = []
		if r.start_requirements:
			desc_parts.append("Start: " + r.start_requirements)
		if r.closing_conditions:
			desc_parts.append("Close: " + r.closing_conditions)
		if r.required_approval:
			desc_parts.append("Requires approval to close.")
		if r.description:
			desc_parts.append(r.description)
		doc = frappe.get_doc({
			"doctype": "PM WBS Task",
			"project": project_contract,
			"task_name": r.stage_name_ar or r.stage_name,
			"deliverable_summary": "\n".join(desc_parts),
			"sequence_no": r.sequence_no or 0,
			"planned_start": s,
			"planned_end": e,
			"weight_percent": r.weight_percent or 0,
			"status": "Planned",
			"progress_percent": 0,
			"company": contract.company,
			"branch": contract.branch,
		})
		doc.insert()
		name_by_code[r.stage_code] = doc.name
		created.append({"code": r.stage_code, "task": doc.name, "start": str(s), "end": str(e)})
		cursor = add_days(e, 1)
		if cursor > end:
			cursor = end

	# wire dependencies via the task's child table
	for r in rows:
		deps = [d.strip() for d in (r.depends_on_codes or "").split(",") if d.strip()]
		if not deps or r.stage_code not in name_by_code:
			continue
		task_doc = frappe.get_doc("PM WBS Task", name_by_code[r.stage_code])
		for dep in deps:
			if dep in name_by_code:
				task_doc.append("dependencies", {
					"depends_on_task": name_by_code[dep],
					"dependency_type": "FS",
					"lag_days": 0,
				})
		if task_doc.get("dependencies"):
			task_doc.save()

	# record template on the Project master
	if contract.project and frappe.db.exists("Project", contract.project):
		frappe.db.set_value("Project", contract.project, "applied_template", template, update_modified=False)

	frappe.db.commit()
	return {"created": created, "count": len(created), "template": template, "contract": project_contract}


_DEFAULT_TEMPLATES = [
	{
		"template_code": "TPL-CONSTRUCTION", "template_name": "Construction Works",
		"template_name_ar": "أعمال مقاولات", "project_type": "Construction", "is_system": 1,
		"stages": [
			("ST-01", "Project Study", "دراسة المشروع", 1, "PHASE", 30, 5, ""),
			("ST-02", "Design", "التصميم", 2, "PHASE", 60, 10, "ST-01"),
			("ST-03", "Mobilization", "التجهيز", 3, "PHASE", 15, 5, "ST-02"),
			("ST-04", "Excavation", "الحفر", 4, "PHASE", 45, 15, "ST-03"),
			("ST-05", "Foundations", "الأساسات", 5, "PHASE", 60, 20, "ST-04"),
			("ST-06", "Structural Works", "الهيكل الإنشائي", 6, "PHASE", 120, 20, "ST-05"),
			("ST-07", "MEP Works", "الأعمال الكهربية والميكانيكية", 7, "PHASE", 90, 10, "ST-06"),
			("ST-08", "Finishing", "التشطيبات", 8, "PHASE", 75, 10, "ST-07"),
			("ST-09", "Testing & Handover", "الاختبارات والتسليم", 9, "PHASE", 30, 5, "ST-08"),
		],
	},
	{
		"template_code": "TPL-MARBLE", "template_name": "Marble Supply & Install",
		"template_name_ar": "توريد وتركيب رخام", "project_type": "Marble Supply & Install", "is_system": 1,
		"stages": [
			("ST-01", "Order Study", "دراسة الطلب", 1, "PHASE", 7, 5, ""),
			("ST-02", "Site Survey", "المعاينة", 2, "PHASE", 5, 5, "ST-01"),
			("ST-03", "Measurements", "القياسات", 3, "TASK", 5, 5, "ST-02"),
			("ST-04", "Pricing & Approval", "التسعير واعتماد العميل", 4, "TASK", 5, 5, "ST-03"),
			("ST-05", "Raw Material Purchase", "شراء الخامات", 5, "PHASE", 15, 10, "ST-04"),
			("ST-06", "Blocks / Slabs Receipt", "استلام البلوكات أو الألواح", 6, "TASK", 5, 5, "ST-05"),
			("ST-07", "Fabrication", "التصنيع", 7, "PHASE", 30, 15, "ST-06"),
			("ST-08", "Cutting", "القص", 8, "TASK", 10, 10, "ST-07"),
			("ST-09", "Shaping", "التشكيل", 9, "TASK", 10, 10, "ST-08"),
			("ST-10", "Polishing", "التلميع", 10, "TASK", 15, 10, "ST-09"),
			("ST-11", "Quality Check", "الفحص", 11, "TASK", 5, 5, "ST-10"),
			("ST-12", "Packing", "التعبئة", 12, "TASK", 3, 3, "ST-11"),
			("ST-13", "Transport", "النقل", 13, "TASK", 3, 2, "ST-12"),
			("ST-14", "Installation", "التركيب", 14, "PHASE", 20, 10, "ST-13"),
			("ST-15", "Final Handover", "الاستلام النهائي", 15, "MILESTONE", 3, 5, "ST-14"),
		],
	},
	{
		"template_code": "TPL-FINISHING", "template_name": "Interior Finishing",
		"template_name_ar": "أعمال تشطيب", "project_type": "Interior Finishing", "is_system": 1,
		"stages": [
			("ST-01", "Site Survey", "المعاينة", 1, "TASK", 5, 5, ""),
			("ST-02", "Design Approval", "التصميم واعتماده", 2, "PHASE", 15, 10, "ST-01"),
			("ST-03", "Materials Approval", "اعتماد الخامات", 3, "TASK", 10, 10, "ST-02"),
			("ST-04", "Preparation", "التجهيز", 4, "PHASE", 10, 10, "ST-03"),
			("ST-05", "Civil Works", "الأعمال المدنية", 5, "PHASE", 30, 15, "ST-04"),
			("ST-06", "Electrical", "الكهرباء", 6, "PHASE", 25, 15, "ST-05"),
			("ST-07", "Plumbing", "السباكة", 7, "PHASE", 25, 15, "ST-06"),
			("ST-08", "Ceilings", "الأسقف", 8, "PHASE", 20, 10, "ST-07"),
			("ST-09", "Flooring", "الأرضيات", 9, "PHASE", 20, 10, "ST-08"),
			("ST-10", "Painting", "الدهانات", 10, "PHASE", 20, 10, "ST-09"),
			("ST-11", "Fixtures", "التركيبات", 11, "PHASE", 15, 10, "ST-10"),
			("ST-12", "Handover", "التسليم", 12, "MILESTONE", 5, 5, "ST-11"),
		],
	},
]


def _normalize_weights(raw):
	"""Scale stage weights so they sum to <= 100 (sibling validation cap)."""
	total = sum(raw) or 1
	if total <= 100:
		return list(raw)
	out = [max(0, round(w * 100 / total)) for w in raw[:-1]]
	out.append(max(0, 100 - sum(out)))
	return out


@frappe.whitelist()
def seed_default_templates() -> dict:
	"""Idempotent: create the 3 system templates if missing."""
	created = []
	for t in _DEFAULT_TEMPLATES:
		if frappe.db.exists("PM Project Template", t["template_code"]):
			continue
		doc = frappe.get_doc({
			"doctype": "PM Project Template",
			"template_code": t["template_code"],
			"template_name": t["template_name"],
			"template_name_ar": t["template_name_ar"],
			"project_type": t["project_type"],
			"is_system": t["is_system"],
			"status": "Active",
			"description": "System template — editable copy recommended",
		})
		weights = _normalize_weights([s[6] for s in t["stages"]])
		for (code, name, name_ar, seq, stype, dur, _w, deps), weight in zip(t["stages"], weights):
			doc.append("stages", {
				"stage_code": code, "stage_name": name, "stage_name_ar": name_ar,
				"sequence_no": seq, "stage_type": stype, "duration_days": dur,
				"weight_percent": weight, "depends_on_codes": deps,
				"required_approval": 1 if seq == len(t["stages"]) else 0,
			})
		doc.insert(ignore_permissions=True)
		created.append(doc.name)
	frappe.db.commit()
	return {"created": created, "total": frappe.db.count("PM Project Template")}


@frappe.whitelist()
def fix_template_weights() -> dict:
	"""One-off: normalize weight_percent on already-seeded system templates."""
	fixed = {}
	for t in _DEFAULT_TEMPLATES:
		if not frappe.db.exists("PM Project Template", t["template_code"]):
			continue
		rows = frappe.get_all(
			"PM Template Stage",
			filters={"parent": t["template_code"], "parenttype": "PM Project Template"},
			fields=["name", "weight_percent"],
			order_by="sequence_no",
		)
		if not rows:
			continue
		raw = [float(r.weight_percent or 0) for r in rows]
		norm = _normalize_weights(raw)
		for r, w in zip(rows, norm):
			if abs((r.weight_percent or 0) - w) > 0.001:
				frappe.db.set_value("PM Template Stage", r.name, "weight_percent", w, update_modified=False)
		fixed[t["template_code"]] = {"before": raw, "after": norm}
	frappe.db.commit()
	return fixed


@frappe.whitelist()
def debug_child_dict() -> dict:
	d = frappe.get_doc({
		"doctype": "PM Project Template",
		"template_code": "DBGX", "template_name": "dbg", "status": "Active",
	})
	d.append("stages", {"stage_code": "S1", "stage_name": "s1", "sequence_no": 1,
	                  "stage_type": "PHASE", "duration_days": 10})
	child = d.stages[0]
	return {
		"child_doctype": child.doctype,
		"child_keys": sorted(child.get_valid_dict().keys()),
		"child_meta_fields": [f.fieldname for f in child.meta.fields],
	}


@frappe.whitelist()
def audit_ghost_fields() -> dict:
	"""DocFields present in meta but missing as table columns (ghost fields)."""
	out = {}
	for dt in frappe.get_all("DocType", filters={"module": "Omnexa Projects PM"}, pluck="name"):
		meta = frappe.get_meta(dt)
		if meta.istable or meta.custom:
			continue
		try:
			cols = {r[0] for r in frappe.db.sql("SHOW COLUMNS FROM `tab%s`" % dt, as_list=True)}
		except Exception:
			continue
		ghost = [f.fieldname for f in meta.fields
		         if f.fieldtype not in ("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Fold", "Table", "Table MultiSelect")
		         and f.fieldname not in cols]
		if ghost:
			out[dt] = ghost
	return out


# ---------------------------------------------------------------------------
# Template management (wizard "Manage Templates" + doctype list parity)
# ---------------------------------------------------------------------------

_STAGE_FIELDS = [
	"stage_code", "stage_name", "stage_name_ar", "sequence_no", "stage_type",
	"duration_days", "weight_percent", "depends_on_codes", "start_requirements",
	"closing_conditions", "required_approval", "description",
]

_TEMPLATE_FIELDS = [
	"template_code", "template_name", "template_name_ar", "project_type",
	"activity", "status", "is_system", "description", "wizard_profile",
]


def _check_template_perm(ptype: str):
	if not frappe.has_permission("PM Project Template", ptype):
		frappe.throw(_("Not permitted: {0} on PM Project Template").format(ptype), frappe.PermissionError)


@frappe.whitelist()
def get_project_template(template_name: str) -> dict:
	"""Full template detail incl. stage rows — for the wizard editor."""
	_check_template_perm("read")
	if not frappe.db.exists("PM Project Template", template_name):
		frappe.throw(_("Template {0} not found.").format(template_name), title=_("Template"))
	doc = frappe.get_doc("PM Project Template", template_name)
	out = {f: doc.get(f) for f in _TEMPLATE_FIELDS}
	out["name"] = doc.name
	out["stages"] = [
		{k: s.get(k) for k in _STAGE_FIELDS} for s in (doc.stages or [])
	]
	return out


@frappe.whitelist(methods=["POST"])
def save_project_template(payload: str | dict | None = None, **kw) -> dict:
	"""Create or update a PM Project Template (header + stages).

	``payload`` may be a JSON string or dict:
	{name?, template_code, template_name, ..., stages: [{...}]}
	Stages are replaced wholesale — send the full desired list.
	"""
	import json as _json

	data = frappe.parse_json(payload) if isinstance(payload, str) else (payload or kw)
	if not isinstance(data, dict):
		frappe.throw(_("Invalid template payload."), title=_("Template"))

	name = (data.get("name") or "").strip()
	existing = bool(name) and frappe.db.exists("PM Project Template", name)
	_check_template_perm("write" if existing else "create")

	doc = frappe.get_doc("PM Project Template", name) if existing else frappe.new_doc("PM Project Template")
	for f in _TEMPLATE_FIELDS:
		if f in data:
			setattr(doc, f, data.get(f))
	if not doc.template_name:
		frappe.throw(_("Template Name is required."), title=_("Template"))
	if not doc.template_code:
		doc.template_code = doc.name or ("TPL-" + frappe.generate_hash(length=6).upper())

	# replace stages wholesale
	doc.set("stages", [])
	for row in data.get("stages") or []:
		if not isinstance(row, dict):
			continue
		entry = {k: row.get(k) for k in _STAGE_FIELDS if k in row}
		if not (entry.get("stage_name") or entry.get("stage_code")):
			continue
		doc.append("stages", entry)

	doc.save(ignore_permissions=True)
	frappe.db.commit()
	return {"name": doc.name, "created": not existing, "stages": len(doc.stages or [])}


@frappe.whitelist(methods=["POST"])
def delete_project_template(template_name: str) -> dict:
	_check_template_perm("delete")
	if not frappe.db.exists("PM Project Template", template_name):
		frappe.throw(_("Template {0} not found.").format(template_name), title=_("Template"))
	doc = frappe.get_doc("PM Project Template", template_name)
	if doc.is_system:
		frappe.throw(
			_("System templates cannot be deleted — set status to Archived instead."),
			title=_("Template"),
		)
	doc.delete(ignore_permissions=True)
	frappe.db.commit()
	return {"deleted": template_name}
