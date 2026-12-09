# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""E2E tests for the generic Project Wizard (omnexa_projects_pm).

Covers: template seeding, draft persistence, project generation for
multiple template types, optional-section behavior (no suppliers /
no workforce / no materials), and isolation from omnexa_construction.
"""

import json

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import today, add_days

from omnexa_projects_pm.wizard import wizard_api
from omnexa_projects_pm.wizard.template_engine import (
	GENERIC_TEMPLATES,
	PROFILE_ONLY,
	seed_generic_templates,
)


def _company_branch():
	company = frappe.db.get_value("Company", {"status": "Active"}, "name") or frappe.db.get_value("Company", None, "name")
	branch = frappe.db.get_value("Branch", {"company": company, "status": "Active"}, "name") \
		or frappe.db.get_value("Branch", {"company": company}, "name") \
		or frappe.db.get_value("Branch", None, "name")
	return company, branch


def _run_wizard(template_name, project_name, extra_payload=None, with_budget=False):
	"""Drive the wizard API end-to-end and return (setup_name, result)."""
	seed_generic_templates()  # FrappeTestCase rolls back — reseed per test
	company, branch = _company_branch()
	assert company and branch, "Need at least one Company and Branch"

	setup_name = wizard_api.create_setup()["name"]
	setup = frappe.get_doc("PM Project Setup", setup_name)

	# step 1 — template
	wizard_api.select_template(setup_name, template_name)
	setup.reload()

	# step 2 — basics
	basics = {
		"fields": {
			"project_name": project_name,
			"project_code": project_name,
			"priority": "Medium",
			"start_date": str(today()),
			"end_date": str(add_days(today(), 120)),
			"budget": 50000,
			"description": "Wizard E2E test project",
		}
	}
	wizard_api.save_wizard_step(setup_name, 2, json.dumps(basics))

	# org context on the setup record (mirrors context strip)
	setup = frappe.get_doc("PM Project Setup", setup_name)
	setup.company = company
	setup.branch = branch
	setup.save(ignore_permissions=True)

	# step 12 — schedule dates
	wizard_api.save_wizard_step(setup_name, 13, json.dumps({
		"fields": {"start_date": str(today()), "end_date": str(add_days(today(), 120))},
	}))

	if with_budget:
		wizard_api.save_wizard_step(setup_name, 11, json.dumps({
			"lines": [{"description": "Direct costs", "planned_amount": 50000,
					   "cost_category": "Direct Material"}],
			"fields": {"total_budget": 50000},
		}))

	if extra_payload:
		for step, data in extra_payload.items():
			wizard_api.save_wizard_step(setup_name, step, json.dumps(data))

	result = wizard_api.generate_project(setup_name)
	setup.reload()
	return setup_name, result, setup


class TestProjectWizardSeed(FrappeTestCase):
	def test_seed_creates_generic_templates(self):
		res = seed_generic_templates()
		for code in GENERIC_TEMPLATES:
			self.assertTrue(frappe.db.exists("PM Project Template", code), f"missing {code}")
		for code in PROFILE_ONLY:
			# only assert if the system template exists on this site
			if frappe.db.exists("PM Project Template", code):
				profile = frappe.db.get_value("PM Project Template", code, "wizard_profile")
				self.assertTrue(profile, f"{code} missing wizard_profile")

	def test_wizard_context_returns_templates_and_lookups(self):
		ctx = wizard_api.get_wizard_context()
		self.assertGreaterEqual(len(ctx["templates"]), len(GENERIC_TEMPLATES))
		self.assertEqual(len(ctx["steps"]), 15)
		self.assertIn("companies", ctx["lookups"])


class TestProjectWizardGenerate(FrappeTestCase):
	"""One generation per representative template family."""

	def _generate_and_verify(self, template, suffix):
		name = f"WIZ-E2E-{suffix}-{frappe.generate_hash(length=6)}"
		setup_name, result, setup = _run_wizard(template, name, with_budget=True)
		try:
			project = frappe.get_doc("Project", result["project"])
			self.assertEqual(project.project_name, name)
			self.assertTrue(project.applied_template)
			self.assertEqual(setup.status, "Completed")
			self.assertEqual(setup.result_project, project.name)
			self.assertGreater(result["stage_count"], 0)
			stages = frappe.get_all("PM Project Stage", filters={"project": project.name},
										fields=["name", "stage_code", "planned_start", "planned_end"])
			self.assertEqual(len(stages), result["stage_count"])
			budgets = frappe.get_all("Project Budget", filters={"project": project.name})
			self.assertTrue(budgets, "expected a draft Project Budget")
			return project.name
		finally:
			self._cleanup(setup_name, result.get("project"))

	def _cleanup(self, setup_name, project_name):
		if project_name:
			for dt, fld in (("PM Project Stage", "project"), ("Project Budget", "project")):
				for r in frappe.get_all(dt, filters={fld: project_name}, pluck="name"):
					frappe.delete_doc(dt, r, force=True, ignore_permissions=True)
		if project_name and frappe.db.exists("Project", project_name):
			frappe.delete_doc("Project", project_name, force=True, ignore_permissions=True)
		if frappe.db.exists("PM Project Setup", setup_name):
			frappe.delete_doc("PM Project Setup", setup_name, force=True, ignore_permissions=True)

	def test_generate_marble_template(self):
		if not frappe.db.exists("PM Project Template", "TPL-MARBLE"):
			self.skipTest("TPL-MARBLE not seeded on this site")
		self._generate_and_verify("TPL-MARBLE", "MARBLE")

	def test_generate_agriculture_template(self):
		self._generate_and_verify("TPL-AGRI", "AGRI")

	def test_generate_it_template(self):
		self._generate_and_verify("TPL-IT", "IT")

	def test_generate_manufacturing_template(self):
		self._generate_and_verify("TPL-MFG", "MFG")

	def test_generate_general_contracting_template(self):
		"""TPL-CONSTRUCTION via the generic wizard — no construction-app dependency."""
		if not frappe.db.exists("PM Project Template", "TPL-CONSTRUCTION"):
			self.skipTest("TPL-CONSTRUCTION not present")
		self._generate_and_verify("TPL-CONSTRUCTION", "GC")

	def test_generate_without_optional_sections(self):
		"""Project without suppliers/workforce/materials must still generate."""
		name = f"WIZ-E2E-MIN-{frappe.generate_hash(length=6)}"
		setup_name, result, setup = _run_wizard("TPL-SERVICES", name, with_budget=False)
		try:
			self.assertTrue(frappe.db.exists("Project", result["project"]))
			self.assertEqual(setup.status, "Completed")
		finally:
			self._cleanup(setup_name, result.get("project"))

	def test_template_specific_fields_stay_in_payload(self):
		"""Marble-only fields must not leak into a generic project."""
		name = f"WIZ-E2E-FIELDS-{frappe.generate_hash(length=6)}"
		seed_generic_templates()
		company, branch = _company_branch()
		setup_name = wizard_api.create_setup()["name"]
		wizard_api.select_template(setup_name, "TPL-MARBLE")
		wizard_api.save_wizard_step(setup_name, 4, json.dumps({
			"fields": {"marble_type": "Granite", "total_area_m2": 120.5},
		}))
		setup = frappe.get_doc("PM Project Setup", setup_name)
		setup.update({"company": company, "branch": branch, "project_name": name,
					  "project_code": name, "start_date": today()})
		setup.save(ignore_permissions=True)
		result = wizard_api.generate_project(setup_name)
		try:
			project = frappe.get_doc("Project", result["project"])
			meta = frappe.get_meta("Project")
			# marble fields are template data, not core Project columns
			self.assertFalse(meta.has_field("marble_type"))
			payload = json.loads(setup.payload) if isinstance(setup.payload, str) else setup.payload
			self.assertEqual(payload["scope"]["fields"]["marble_type"], "Granite")
		finally:
			self._cleanup(setup_name, result.get("project"))

	def test_double_generate_blocked(self):
		name = f"WIZ-E2E-DUP-{frappe.generate_hash(length=6)}"
		setup_name, result, setup = _run_wizard("TPL-CUSTOM", name)
		try:
			with self.assertRaises(frappe.ValidationError):
				wizard_api.generate_project(setup_name)
		finally:
			self._cleanup(setup_name, result.get("project"))


class TestProjectWizardContractAnchor(FrappeTestCase):
	"""PM documents anchor to Project Contract, not the core Project."""

	def _customer_for_branch(self, branch):
		acts = frappe.get_all(
			"Branch Activity",
			filters={"branch": branch, "status": "Active"},
			pluck="activity",
		)
		for act in acts:
			c = frappe.db.get_value("Customer", {"activity": act, "status": "Active"}, "name")
			if c:
				return c
		return frappe.db.get_value("Customer", {"status": "Active"}, "name")

	def _cleanup_contract(self, contract_name):
		if not contract_name:
			return
		for dt in ("PM WBS Task", "PM Stakeholder Register", "Risk Register",
				   "BOQ Item", "PM Correspondence"):
			for r in frappe.get_all(dt, filters={"project" if dt != "BOQ Item" else "project_contract": contract_name},
									 pluck="name"):
				frappe.delete_doc(dt, r, force=True, ignore_permissions=True)
		if frappe.db.exists("Project Contract", contract_name):
			frappe.delete_doc("Project Contract", contract_name, force=True, ignore_permissions=True)

	def test_generate_with_customer_creates_contract_and_pm_docs(self):
		seed_generic_templates()
		company, branch = _company_branch()
		customer = self._customer_for_branch(branch)
		if not customer:
			self.skipTest("no Customer available")
		item = frappe.db.get_value("Item", {"disabled": 0}, "name")

		name = f"WIZ-E2E-CTR-{frappe.generate_hash(length=6)}"
		setup_name = wizard_api.create_setup()["name"]
		wizard_api.select_template(setup_name, "TPL-SERVICES")
		wizard_api.save_wizard_step(setup_name, 2, json.dumps({
			"fields": {
				"project_name": name, "project_code": name,
				"customer": customer, "priority": "Medium",
				"start_date": str(today()), "end_date": str(add_days(today(), 90)),
				"budget": 25000,
			},
		}))
		setup = frappe.get_doc("PM Project Setup", setup_name)
		setup.company = company
		setup.branch = branch
		setup.save(ignore_permissions=True)

		extra = {
			7: {"stages": [{"stage_code": "ST-01", "stage_name": "Phase 1",
							"stage_type": "PHASE", "sequence_no": 1, "duration_days": 30,
							"tasks": [{"task_name": "Kickoff", "sequence_no": 1}]}]},
			6: {"parties": [{"party": customer, "party_type": "Customer"}]},
			9: {"suppliers": [{"party": "SUP-TEST", "party_type": "Subcontractor",
							   "scope": "Civil works"}]},
			10: {"materials": [{"item": item, "qty": 10, "uom": "Nos",
							   "purpose": "Test material"}] if item else []},
			12: {"documents": [{"title": "Contract", "doc_type": "Contract",
								"reference": "CNT-REF-1"}]},
			14: {"risks": [{"risk_title": "Delay risk", "category": "Schedule",
								"mitigation": "Buffer"}]},
		}
		for step, data in extra.items():
			wizard_api.save_wizard_step(setup_name, step, json.dumps(data))

		result = {}
		try:
			result = wizard_api.generate_project(setup_name)
			contract_name = result.get("contract")
			self.assertTrue(contract_name, "expected a Project Contract")
			contract = frappe.get_doc("Project Contract", contract_name)
			self.assertEqual(contract.project, result["project"])
			self.assertEqual(contract.client, customer)
			# activity coherence: contract inherits the project's resolved
			# (dynamic) activity; a static customer tag expresses the app
			# sector and does not constrain the operational activity.
			cust_act = frappe.db.get_value("Customer", customer, "activity")
			if cust_act and not frappe.db.get_value("Activity", cust_act, "is_system"):
				self.assertEqual(contract.activity, cust_act)
			else:
				self.assertEqual(contract.activity, frappe.db.get_value("Project", result["project"], "activity"))

			# PM docs anchored to the contract
			self.assertTrue(frappe.get_all("PM WBS Task", filters={"project": contract_name}))
			self.assertTrue(frappe.get_all("PM Stakeholder Register", filters={"project": contract_name}))
			self.assertTrue(frappe.get_all("Risk Register", filters={"project": contract_name}))
			self.assertTrue(frappe.get_all("PM Correspondence", filters={"project": contract_name}))
			if item:
				boq = frappe.get_all("BOQ Item", filters={"project_contract": contract_name})
				self.assertTrue(boq)
				self.assertTrue(frappe.get_all("BOQ Item Material",
												 filters={"parent": boq[0]["name"], "parenttype": "BOQ Item"}))
		finally:
			self._cleanup_contract(result.get("contract"))
			TestProjectWizardGenerate._cleanup(
				self, setup_name, result.get("project"))
