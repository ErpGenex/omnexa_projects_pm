# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt
from frappe.model.document import Document


class PMSettings(Document):
	def validate(self):
		if self.default_alert_days is not None and self.default_alert_days < 0:
			self.default_alert_days = 0
