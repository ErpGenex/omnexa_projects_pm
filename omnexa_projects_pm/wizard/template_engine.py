# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Generic project template engine for the omnexa_projects_pm wizard.

Templates are DB-driven: ``PM Project Template`` + ``PM Template Stage``
rows provide stages/weights/durations, while the ``wizard_profile`` JSON
field on the template declares template-specific field groups and which
optional wizard sections apply. ``seed_generic_templates`` is idempotent
and safe to call on every wizard load — it only creates missing system
templates, so new servers self-provision.
"""

from __future__ import annotations

import json

import frappe
from frappe import _

# ---------------------------------------------------------------------------
# Wizard profiles (stored on PM Project Template.wizard_profile)
#
# Structure:
#   field_groups: [{key,title,fields:[{name,label,type,options?,reqd?}]}]
#   sections: {parties,resources,materials,budget_lines,schedule,risks,
#              documents,team}  -> which optional wizard sections render
# ---------------------------------------------------------------------------

def _f(name, label, ftype="Data", options=None, reqd=0):
	field = {"name": name, "label": label, "type": ftype, "reqd": reqd}
	if options:
		field["options"] = options
	return field


GENERIC_PROFILES: dict[str, dict] = {
	"TPL-MARBLE": {
		"project_type_label": "Marble & Granite",
		"field_groups": [
			{
				"key": "material",
				"title": "Material & Slabs",
				"fields": [
					_f("marble_type", "Marble / Granite Type", "Select", "Marble\nGranite\nQuartz\nOnyx\nTravertine"),
					_f("slab_thickness_mm", "Slab Thickness (mm)", "Int"),
					_f("slab_size", "Slab Size", "Data", None, 0),
					_f("finish_type", "Finish", "Select", "Polished\nHoned\nLeathered\nBrushed\nBush-hammered"),
					_f("color_origin", "Color / Origin", "Data"),
				],
			},
			{
				"key": "scope",
				"title": "Scope & Areas",
				"fields": [
					_f("total_area_m2", "Total Area (m²)", "Float"),
					_f("fabrication_area_m2", "Fabrication Area (m²)", "Float"),
					_f("installation_area_m2", "Installation Area (m²)", "Float"),
					_f("wastage_percent", "Expected Wastage %", "Float"),
					_f("edge_profile", "Edge Profile", "Select", "Eased\nBevel\nOgee\|Bullnose\nMitered"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 1, "materials": 1, "budget_lines": 1,
					 "schedule": 1, "risks": 1, "documents": 1, "team": 1},
	},
	"TPL-CONSTRUCTION": {
		"project_type_label": "General Contracting",
		"field_groups": [
			{
				"key": "site",
				"title": "Site & Drawings",
				"fields": [
					_f("site_area_m2", "Site Area (m²)", "Float"),
					_f("building_area_m2", "Built-up Area (m²)", "Float"),
					_f("floors", "Number of Floors", "Int"),
					_f("basement_levels", "Basement Levels", "Int"),
					_f("drawing_revision", "Current Drawing Revision", "Data"),
					_f("boq_reference", "BOQ Reference", "Data"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 1, "materials": 1, "budget_lines": 1,
					 "schedule": 1, "risks": 1, "documents": 1, "team": 1},
	},
	"TPL-FINISHING": {
		"project_type_label": "Interior Fit-Out",
		"field_groups": [
			{
				"key": "scope",
				"title": "Fit-Out Scope",
				"fields": [
					_f("area_m2", "Area (m²)", "Float"),
					_f("rooms_count", "Rooms / Zones", "Int"),
					_f("trade_packages", "Trade Packages", "Small Text",
					   "Civil\nMEP\nCeilings\nFlooring\nPainting\nJoinery"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 0, "materials": 1, "budget_lines": 1,
					 "schedule": 1, "risks": 1, "documents": 1, "team": 1},
	},
	"TPL-MEP": {
		"project_type_label": "MEP Works",
		"field_groups": [
			{
				"key": "systems",
				"title": "Building Systems",
				"fields": [
					_f("disciplines", "Disciplines", "Small Text",
					   "Mechanical\nElectrical\nPlumbing\nFire\nLV\nELV"),
					_f("system_capacity", "System Capacity", "Data"),
					_f("floor_coverage", "Floors Covered", "Data"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 1, "materials": 1, "budget_lines": 1,
					 "schedule": 1, "risks": 1, "documents": 1, "team": 1},
	},
	"TPL-AGRI": {
		"project_type_label": "Agriculture",
		"field_groups": [
			{
				"key": "farm",
				"title": "Farm Details",
				"fields": [
					_f("land_area_dunum", "Land Area (Dunum)", "Float"),
					_f("crop_type", "Crop / Product", "Data", None, 1),
					_f("season", "Season / Cycle", "Data"),
					_f("irrigation_type", "Irrigation", "Select", "Drip\nSprinkler\nFlood\nNone"),
					_f("expected_yield", "Expected Yield", "Data"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 1, "materials": 1, "budget_lines": 1,
					 "schedule": 1, "risks": 0, "documents": 1, "team": 1},
	},
	"TPL-MFG": {
		"project_type_label": "Manufacturing",
		"field_groups": [
			{
				"key": "production",
				"title": "Production Details",
				"fields": [
					_f("product_name", "Product", "Data", None, 1),
					_f("design_capacity", "Design Capacity", "Data"),
					_f("production_line", "Production Line", "Data"),
					_f("target_efficiency", "Target Efficiency %", "Float"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 1, "materials": 1, "budget_lines": 1,
					 "schedule": 1, "risks": 1, "documents": 1, "team": 1},
	},
	"TPL-IT": {
		"project_type_label": "IT & Software",
		"field_groups": [
			{
				"key": "delivery",
				"title": "Delivery Details",
				"fields": [
					_f("methodology", "Methodology", "Select", "Waterfall\nAgile\nHybrid"),
					_f("tech_stack", "Technology Stack", "Small Text"),
					_f("modules", "Modules / Scope", "Small Text"),
					_f("target_go_live", "Target Go-Live", "Date"),
					_f("release_version", "Release Version", "Data"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 0, "materials": 0, "budget_lines": 1,
					 "schedule": 1, "risks": 1, "documents": 1, "team": 1},
	},
	"TPL-SERVICES": {
		"project_type_label": "Professional Services",
		"field_groups": [
			{
				"key": "engagement",
				"title": "Engagement Details",
				"fields": [
					_f("service_type", "Service Type", "Data"),
					_f("deliverables", "Key Deliverables", "Small Text"),
					_f("sla", "SLA / Response Time", "Data"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 1, "materials": 0, "budget_lines": 1,
					 "schedule": 1, "risks": 0, "documents": 1, "team": 1},
	},
	"TPL-OM": {
		"project_type_label": "O&M / Facility",
		"field_groups": [
			{
				"key": "facility",
				"title": "Facility Details",
				"fields": [
					_f("facility_type", "Facility Type", "Data"),
					_f("asset_count", "Assets Covered", "Int"),
					_f("contract_term_months", "Contract Term (months)", "Int"),
					_f("kpi_targets", "KPI Targets", "Small Text"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 1, "materials": 1, "budget_lines": 1,
					 "schedule": 1, "risks": 1, "documents": 1, "team": 1},
	},
	"TPL-REALTY": {
		"project_type_label": "Real Estate",
		"field_groups": [
			{
				"key": "development",
				"title": "Development Details",
				"fields": [
					_f("units_count", "Units Count", "Int"),
					_f("typology", "Typology", "Select", "Residential\nCommercial\nMixed\nHospitality"),
					_f("land_area_m2", "Land Area (m²)", "Float"),
					_f("sales_target", "Sales Target Value", "Currency"),
				],
			},
		],
		"sections": {"parties": 1, "resources": 1, "materials": 1, "budget_lines": 1,
					 "schedule": 1, "risks": 1, "documents": 1, "team": 1},
	},
	"TPL-CUSTOM": {
		"project_type_label": "Custom",
		"field_groups": [],
		"sections": {"parties": 1, "resources": 1, "materials": 1, "budget_lines": 1,
					 "schedule": 1, "risks": 1, "documents": 1, "team": 1},
	},
}

# template_code -> (template_name, template_name_ar, project_type, stages)
# stages: (code, name, name_ar, type, seq, duration_days, weight, depends_on)
def _st(*rows):
	return [
		{"stage_code": c, "stage_name": n, "stage_name_ar": na, "stage_type": t,
		 "sequence_no": s, "duration_days": d, "weight_percent": w,
		 "depends_on_codes": dep}
		for c, n, na, t, s, d, w, dep in rows
	]


GENERIC_TEMPLATES: dict[str, dict] = {
	"TPL-MEP": {
		"template_name": "MEP Works", "template_name_ar": "أعمال الميكانيكا والكهرباء",
		"project_type": "MEP", "stages": _st(
			("ST-01", "Engineering & Shop Drawings", "التصميم والرسومات التنفيذية", "PHASE", 1, 20, 10, ""),
			("ST-02", "Approvals & Permits", "الاعتمادات والتصاريح", "TASK", 2, 10, 5, "ST-01"),
			("ST-03", "Procurement & Delivery", "التوريد والتسليم", "PHASE", 3, 30, 20, "ST-02"),
			("ST-04", "Installation - Electrical", "التركيب الكهربائي", "PHASE", 4, 40, 20, "ST-03"),
			("ST-05", "Installation - Mechanical", "التركيب الميكانيكي", "PHASE", 5, 40, 20, "ST-03"),
			("ST-06", "Testing & Commissioning", "الاختبارات والتشغيل", "PHASE", 6, 20, 15, "ST-04,ST-05"),
			("ST-07", "Handover & O&M Training", "التسليم وتدريب التشغيل", "MILESTONE", 7, 5, 10, "ST-06"),
		),
	},
	"TPL-AGRI": {
		"template_name": "Agriculture Project", "template_name_ar": "مشروع زراعي",
		"project_type": "Agriculture", "stages": _st(
			("ST-01", "Land Preparation", "تجهيز الأرض", "PHASE", 1, 15, 15, ""),
			("ST-02", "Irrigation Setup", "إنشاء نظام الري", "PHASE", 2, 20, 20, "ST-01"),
			("ST-03", "Planting / Sowing", "الزراعة", "PHASE", 3, 10, 15, "ST-02"),
			("ST-04", "Crop Maintenance", "العناية بالمحصول", "PHASE", 4, 120, 30, "ST-03"),
			("ST-05", "Harvest & Post-Harvest", "الحصاد وما بعده", "PHASE", 5, 20, 15, "ST-04"),
			("ST-06", "Sales & Settlement", "التسويق والتسوية", "MILESTONE", 6, 10, 5, "ST-05"),
		),
	},
	"TPL-MFG": {
		"template_name": "Manufacturing Project", "template_name_ar": "مشروع تصنيع",
		"project_type": "Manufacturing", "stages": _st(
			("ST-01", "Concept & Feasibility", "الدراسة والجدوى", "PHASE", 1, 30, 10, ""),
			("ST-02", "Detailed Design", "التصميم التفصيلي", "PHASE", 2, 45, 15, "ST-01"),
			("ST-03", "Equipment Procurement", "توريد المعدات", "PHASE", 3, 60, 25, "ST-02"),
			("ST-04", "Installation & Civil Works", "التركيب والأعمال المدنية", "PHASE", 4, 60, 25, "ST-03"),
			("ST-05", "Trial Production", "الإنتاج التجريبي", "PHASE", 5, 30, 15, "ST-04"),
			("ST-06", "Ramp-up & Handover", "التشغيل التدريجي والتسليم", "MILESTONE", 6, 15, 10, "ST-05"),
		),
	},
	"TPL-IT": {
		"template_name": "IT & Software Project", "template_name_ar": "مشروع تقنية وبرمجيات",
		"project_type": "IT & Software", "stages": _st(
			("ST-01", "Requirements & Analysis", "المتطلبات والتحليل", "PHASE", 1, 20, 10, ""),
			("ST-02", "Design & Architecture", "التصميم والمعمارية", "PHASE", 2, 25, 15, "ST-01"),
			("ST-03", "Development Sprints", "دورات التطوير", "PHASE", 3, 90, 40, "ST-02"),
			("ST-04", "Testing & QA", "الاختبارات وضمان الجودة", "PHASE", 4, 30, 20, "ST-03"),
			("ST-05", "UAT & Acceptance", "اختبار القبول", "PHASE", 5, 15, 10, "ST-04"),
			("ST-06", "Deployment & Release", "النشر والإصدار", "MILESTONE", 6, 10, 5, "ST-05"),
		),
	},
	"TPL-SERVICES": {
		"template_name": "Professional Services", "template_name_ar": "خدمات مهنية",
		"project_type": "Services", "stages": _st(
			("ST-01", "Discovery & Proposal", "الاستكشاف والعرض", "PHASE", 1, 10, 10, ""),
			("ST-02", "Mobilization", "التجهيز والبدء", "PHASE", 2, 5, 5, "ST-01"),
			("ST-03", "Service Delivery", "تقديم الخدمة", "PHASE", 3, 60, 60, "ST-02"),
			("ST-04", "Quality Review", "مراجعة الجودة", "PHASE", 4, 10, 15, "ST-03"),
			("ST-05", "Closure & Handover", "الإغلاق والتسليم", "MILESTONE", 5, 5, 10, "ST-04"),
		),
	},
	"TPL-OM": {
		"template_name": "O&M / Facility Services", "template_name_ar": "تشغيل وصيانة",
		"project_type": "O&M", "stages": _st(
			("ST-01", "Contract Award & Kickoff", "إرساء العقد والانطلاق", "PHASE", 1, 10, 5, ""),
			("ST-02", "Asset Survey & Baseline", "مسح الأصول والخط الأساس", "PHASE", 2, 20, 10, "ST-01"),
			("ST-03", "Planned Maintenance Cycle", "دورة الصيانة المخططة", "PHASE", 3, 300, 60, "ST-02"),
			("ST-04", "Breakdown Response", "الاستجابة للطوارئ", "PHASE", 4, 300, 20, "ST-03"),
			("ST-05", "Reporting & KPI Review", "التقارير ومراجعة المؤشرات", "PHASE", 5, 300, 5, "ST-03"),
		),
	},
	"TPL-REALTY": {
		"template_name": "Real Estate Development", "template_name_ar": "تطوير عقاري",
		"project_type": "Real Estate", "stages": _st(
			("ST-01", "Feasibility & Land Acquisition", "الجدوى وتملك الأرض", "PHASE", 1, 60, 10, ""),
			("ST-02", "Design & Approvals", "التصميم والتراخيص", "PHASE", 2, 90, 15, "ST-01"),
			("ST-03", "Infrastructure & Construction", "البنية التحتية والإنشاء", "PHASE", 3, 365, 50, "ST-02"),
			("ST-04", "Finishes & MEP", "التشطيبات والأنظمة", "PHASE", 4, 180, 20, "ST-03"),
			("ST-05", "Handover & Snagging", "التسليم والمعالجة", "PHASE", 5, 30, 5, "ST-04"),
		),
	},
	"TPL-CUSTOM": {
		"template_name": "Custom Project", "template_name_ar": "مشروع مخصص",
		"project_type": "Custom", "stages": _st(
			("ST-01", "Initiation", "البدء", "PHASE", 1, 10, 10, ""),
			("ST-02", "Planning", "التخطيط", "PHASE", 2, 15, 15, "ST-01"),
			("ST-03", "Execution", "التنفيذ", "PHASE", 3, 90, 60, "ST-02"),
			("ST-04", "Monitoring & Control", "المتابعة والضبط", "PHASE", 4, 90, 10, "ST-03"),
			("ST-05", "Closure", "الإغلاق", "MILESTONE", 5, 10, 5, "ST-04"),
		),
	},
}

# Existing system templates get profiles attached (stages already seeded).
PROFILE_ONLY = {
	"TPL-MARBLE": "Marble & Granite",
	"TPL-CONSTRUCTION": "General Contracting",
	"TPL-FINISHING": "Interior Fit-Out",
}


def get_template_profile(template_name: str | None) -> dict:
	"""Return parsed wizard_profile for a template ({} when absent)."""
	if not template_name or not frappe.db.exists("PM Project Template", template_name):
		return {}
	raw = frappe.db.get_value("PM Project Template", template_name, "wizard_profile")
	if not raw:
		return {}
	try:
		return json.loads(raw) if isinstance(raw, str) else (raw or {})
	except Exception:
		return {}


def _profile_differs(raw, profile: dict) -> bool:
	"""True when the stored wizard_profile JSON differs from the code profile.

	Stored profiles are refreshed so template fixes (e.g. field requirement
	changes) propagate to setups created before the fix.
	"""
	try:
		stored = json.loads(raw) if raw else None
	except Exception:
		stored = None
	if stored is None:
		return True
	return json.dumps(stored, sort_keys=True, ensure_ascii=False) != json.dumps(
		profile, sort_keys=True, ensure_ascii=False
	)


def seed_generic_templates() -> dict:
	"""Idempotently create/refresh system templates + wizard profiles."""
	created, updated = [], []

	# Core system templates (Construction / Marble / Finishing) live in
	# template_api._DEFAULT_TEMPLATES — ensure they exist on any server
	# before attaching wizard profiles below.
	try:
		from omnexa_projects_pm.template_api import seed_default_templates
		seed_default_templates()
	except Exception:
		frappe.log_error(frappe.get_traceback(), "PM Template: seed_default_templates failed")

	for code, profile in GENERIC_PROFILES.items():
		if code in PROFILE_ONLY:
			continue
		spec = GENERIC_TEMPLATES.get(code)
		if not spec:
			continue
		name = code
		if not frappe.db.exists("PM Project Template", name):
			doc = frappe.new_doc("PM Project Template")
			doc.template_code = code
			doc.template_name = spec["template_name"]
			doc.template_name_ar = spec["template_name_ar"]
			doc.project_type = spec["project_type"]
			doc.status = "Active"
			doc.is_system = 1
			doc.description = _("System template — generic project wizard")
			doc.wizard_profile = json.dumps(profile, ensure_ascii=False)
			for st in spec["stages"]:
				doc.append("stages", st)
			doc.insert(ignore_permissions=True)
			created.append(name)
		else:
			doc = frappe.get_doc("PM Project Template", name)
			changed = False
			if _profile_differs(doc.get("wizard_profile"), profile):
				doc.wizard_profile = json.dumps(profile, ensure_ascii=False)
				changed = True
			if changed:
				doc.save(ignore_permissions=True)
				updated.append(name)

	for code in PROFILE_ONLY:
		if not frappe.db.exists("PM Project Template", code):
			continue
		profile = GENERIC_PROFILES.get(code)
		if not profile:
			continue
		raw = frappe.db.get_value("PM Project Template", code, "wizard_profile")
		if _profile_differs(raw, profile):
			doc = frappe.get_doc("PM Project Template", code)
			doc.wizard_profile = json.dumps(profile, ensure_ascii=False)
			doc.save(ignore_permissions=True)
			updated.append(code)

	return {"created": created, "updated": updated}
