# Copyright (c) 2026, Omnexa
"""Permission-matrix tests: role gates on PCC APIs and PM approvals."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from omnexa_projects_pm import control_center_api
from omnexa_projects_pm.pm_approvals import user_can_approve_pm


def _roles(*roles):
	return patch.object(frappe, "get_roles", return_value=list(roles))


class TestPccViewerGate(FrappeTestCase):
	"""Every PCC whitelisted endpoint must reject users outside the viewer set."""

	def setUp(self):
		self._prev = frappe.session.user
		frappe.set_user("staff@test.local")

	def tearDown(self):
		frappe.set_user(self._prev)

	def test_denies_user_with_no_pm_roles(self):
		with _roles("Customer"):
			with self.assertRaises(frappe.PermissionError):
				control_center_api.get_project_picker()
			with self.assertRaises(frappe.PermissionError):
				control_center_api.get_control_center("__any__")
			with self.assertRaises(frappe.PermissionError):
				control_center_api.get_portfolio_center()
			with self.assertRaises(frappe.PermissionError):
				control_center_api.get_project_tasks("__any__")

	def test_allows_pm_and_finance_roles(self):
		for role in ("Projects Manager", "Project Manager", "Projects User",
		             "Accounts Manager", "Accounts User", "Purchase Manager",
		             "Sales User", "Stock User", "System Manager"):
			with _roles(role):
				# must not raise PermissionError (data may be empty, that's fine)
				try:
					control_center_api.get_project_picker()
				except frappe.PermissionError:
					self.fail(f"{role} wrongly denied PCC access")
				except Exception:
					pass

	def test_administrator_bypass(self):
		frappe.set_user("Administrator")
		control_center_api.get_project_picker()


class TestApproverMatrix(FrappeTestCase):
	"""user_can_approve_pm must match the documented approver role set."""

	APPROVER = {"System Manager", "Projects Manager", "Project Manager",
	            "Accounts Manager", "Purchase Manager"}
	NON_APPROVER = {"Projects User", "Accounts User", "Sales User",
	                "Customer", "Supplier", "Patient Portal User"}

	def test_approver_roles(self):
		for role in self.APPROVER:
			with _roles(role):
				self.assertTrue(user_can_approve_pm(f"u-{role}@test"), role)

	def test_non_approver_roles(self):
		for role in self.NON_APPROVER:
			with _roles(role):
				self.assertFalse(user_can_approve_pm(f"u-{role}@test"), role)

	def test_administrator_guest_and_empty(self):
		self.assertTrue(user_can_approve_pm("Administrator"))
		with _roles("System Manager"):
			self.assertFalse(user_can_approve_pm("Guest"))
			# empty user falls back to session user — Administrator in tests
			self.assertTrue(user_can_approve_pm(""))


class TestCdeActionGuards(FrappeTestCase):
	def test_unknown_document_rejected(self):
		with self.assertRaises(frappe.DoesNotExistError):
			control_center_api.cde_action("CDE-NOPE-000", "approve")

	def test_invalid_action_rejected(self):
		name = frappe.db.get_value("Construction CDE Document", {}, "name")
		if not name:
			self.skipTest("no CDE documents on site")
		with self.assertRaises(frappe.ValidationError):
			control_center_api.cde_action(name, "bogus_action")
