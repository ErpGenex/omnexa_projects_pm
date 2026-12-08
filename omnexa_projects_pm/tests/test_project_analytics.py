# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt

"""Tests for project_analytics_api.get_project_analytics.

Verifies KPI math (budget/actual/EVM), status distributions, milestone
buckets, delayed-task detection and time-phased curve generation against
real PM WBS Task / PM Milestone records.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from omnexa_projects_pm.project_analytics_api import get_project_analytics


def _company_branch():
	# respect the test user's branch scope (enforce_branch_access doc_event)
	ub = frappe.defaults.get_user_default("omnexa_view_branch")
	if ub and ub not in ("", "__ALL__") and frappe.db.exists("Branch", ub):
		b = frappe.db.get_value("Branch", ub, ["name", "company"], as_dict=True)
		return b.company, b.name
	company = frappe.db.get_value("Company", {"status": "Active"}, "name") or frappe.db.get_value("Company", None, "name")
	branch = frappe.db.get_value("Branch", {"company": company, "status": "Active"}, "name") \
		or frappe.db.get_value("Branch", {"company": company}, "name") \
		or frappe.db.get_value("Branch", None, "name")
	return company, branch


def _make_contract():
	company, branch = _company_branch()
	customer = frappe.db.get_value("Customer", None, "name")
	if not customer:
		customer = frappe.get_doc({
			"doctype": "Customer",
			"customer_name": f"AN-TEST-CUST-{frappe.generate_hash(length=4)}",
		}).insert(ignore_permissions=True).name
	h = frappe.generate_hash(length=6)
	contract = frappe.get_doc({
		"doctype": "Project Contract",
		"contract_title": f"AN-TEST-{h}",
		"contract_type": "Lump Sum",
		"company": company,
		"branch": branch,
		"client": customer,
		"contract_value": 300000,
		"planned_start": str(today()),
		"planned_completion": str(add_days(today(), 90)),
	})
	for df in frappe.get_meta("Project Contract").fields:
		if df.reqd and df.fieldtype == "Link" and not contract.get(df.fieldname):
			val = {"Company": company, "Branch": branch, "Customer": customer,
				   "User": frappe.session.user}.get(df.options)
			if val:
				contract.set(df.fieldname, val)
	contract.insert(ignore_permissions=True)
	return contract.name, company, branch


def _make_task(contract, company, branch, **kw):
	defaults = {
		"doctype": "PM WBS Task",
		"project": contract,
		"task_name": kw.pop("task_name", f"T-{frappe.generate_hash(length=4)}"),
		"company": company,
		"branch": branch,
		"planned_start": str(today()),
		"planned_end": str(add_days(today(), 30)),
		"planned_cost": 10000,
		"actual_cost": 0,
		"progress_percent": 0,
		"weight_percent": 1,
		"cost_category": "Direct Material",
		"status": "Not Started",
	}
	defaults.update(kw)
	doc = frappe.get_doc(defaults)
	doc.insert(ignore_permissions=True)
	return doc.name


def _make_milestone(contract, company, branch, **kw):
	defaults = {
		"doctype": "PM Milestone",
		"project": contract,
		"milestone_name": kw.pop("milestone_name", f"M-{frappe.generate_hash(length=4)}"),
		"company": company,
		"branch": branch,
		"planned_date": str(add_days(today(), 10)),
		"status": "Planned",
		"weight_percent": 1,
	}
	defaults.update(kw)
	doc = frappe.get_doc(defaults)
	doc.insert(ignore_permissions=True)
	return doc.name


class TestProjectAnalytics(FrappeTestCase):
	def setUp(self):
		self.contract, self.company, self.branch = _make_contract()
		# 3 tasks: completed, in-progress, delayed
		self.t_done = _make_task(self.contract, self.company, self.branch,
								 task_name="Done", status="Completed", progress_percent=100,
								 planned_cost=10000, actual_cost=9500, actual_hours=40,
								 planned_hours=40, weight_percent=1)
		self.t_prog = _make_task(self.contract, self.company, self.branch,
								 task_name="Progress", status="In Progress", progress_percent=50,
								 planned_cost=20000, actual_cost=12000, actual_hours=20,
								 planned_hours=40, weight_percent=2)
		self.t_delay = _make_task(self.contract, self.company, self.branch,
								  task_name="Delayed", status="Delayed", progress_percent=10,
								  planned_cost=30000, actual_cost=3000,
								  planned_end=str(add_days(today(), -5)), weight_percent=3,
								  delay_reason="Test delay")
		# cancelled task must not count
		self.t_cancel = _make_task(self.contract, self.company, self.branch,
								   task_name="Cancelled", status="Cancelled", progress_percent=0,
								   planned_cost=99999, weight_percent=1)
		self.m_done = _make_milestone(self.contract, self.company, self.branch,
									  milestone_name="Achieved", status="Completed",
									  acceptance_criteria="Signed off",
									  actual_date=str(today()),
									  planned_date=str(add_days(today(), -2)))
		self.m_delay = _make_milestone(self.contract, self.company, self.branch,
									   milestone_name="Late", status="Planned",
									   planned_date=str(add_days(today(), -3)))

	def _analytics(self):
		return get_project_analytics(self.contract)

	def test_executive_kpis(self):
		r = self._analytics()
		e = r["executive"]
		self.assertEqual(e["tasks_total"], 3)  # cancelled excluded
		self.assertEqual(e["budget"], 60000)  # 10k+20k+30k
		self.assertEqual(e["actual_cost"], 24500)  # 9500+12000+3000
		self.assertGreaterEqual(e["milestones_total"], 2)  # rollup may add implicit milestone
		self.assertEqual(e["milestones_achieved"], 1)
		self.assertEqual(e["delayed_tasks"], 1)

	def test_evm_math(self):
		r = self._analytics()
		evm = r["executive"]["evm"]
		self.assertEqual(evm["bac"], 60000)
		self.assertEqual(evm["ac"], 24500)
		# EV = sum(planned_cost * progress/100) over live tasks
		expected_ev = 10000 * 1.0 + 20000 * 0.5 + 30000 * 0.10
		self.assertAlmostEqual(evm["ev"], expected_ev, places=2)
		self.assertAlmostEqual(evm["cpi"], evm["ev"] / evm["ac"], places=3)
		self.assertAlmostEqual(evm["cv"], evm["ev"] - evm["ac"], places=2)
		self.assertGreater(evm["eac"], 0)

	def test_status_distribution(self):
		dist = {d["status"]: d["count"] for d in self._analytics()["task_distribution"]}
		self.assertEqual(dist.get("Completed"), 1)
		self.assertEqual(dist.get("In Progress"), 1)
		self.assertEqual(dist.get("Delayed"), 1)
		self.assertNotIn("Cancelled", dist)

	def test_delayed_and_curves(self):
		r = self._analytics()
		self.assertEqual(len(r["delayed"]), 1)
		self.assertEqual(r["delayed"][0]["task"], "Delayed")
		self.assertGreater(r["delayed"][0]["delay_days"], 0)
		self.assertTrue(len(r["progress_curves"]["labels"]) >= 2)
		self.assertTrue(len(r["executive"]["evm"]["s_curve"]["labels"]) >= 2)
		self.assertEqual(len(r["executive"]["evm"]["s_curve"]["pv"]),
						 len(r["executive"]["evm"]["s_curve"]["labels"]))

	def test_milestone_buckets(self):
		ms = {m["milestone"]: m["bucket"] for m in self._analytics()["milestones"]}
		self.assertEqual(ms["Achieved"], "Achieved")
		self.assertEqual(ms["Late"], "Delayed")

	def test_cost_by_category(self):
		cats = self._analytics()["cost_by_category"]
		self.assertEqual(len(cats), 1)
		self.assertEqual(cats[0]["category"], "Direct Material")
		self.assertEqual(cats[0]["actual"], 24500)

	def test_no_contract_error(self):
		r = get_project_analytics("NO-SUCH-CONTRACT-XYZ")
		# nonexistent project resolves to no contract -> error payload, not crash
		self.assertTrue("error" in r or "contract" in r)
