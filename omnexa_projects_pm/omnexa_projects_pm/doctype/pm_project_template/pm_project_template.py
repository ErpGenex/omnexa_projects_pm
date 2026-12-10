# Copyright (c) 2026, Omnexa and contributors
# License: MIT. See license.txt
import frappe
from frappe import _
from frappe.model.document import Document


class PMProjectTemplate(Document):
	def validate(self):
		self.stage_count = len(self.stages or [])
		codes = [(r.stage_code or "").strip() for r in self.stages]
		if any(not c for c in codes):
			frappe.throw(_("Every stage requires a Stage Code."), title=_("Validation"))
		if len(codes) != len(set(codes)):
			frappe.throw(_("Duplicate Stage Code in template."), title=_("Validation"))
		seqs = [r.sequence_no for r in self.stages if r.sequence_no]
		if len(seqs) != len(set(seqs)):
			frappe.throw(_("Duplicate stage sequence number."), title=_("Validation"))
		code_set = set(codes)
		for r in self.stages:
			for dep in (r.depends_on_codes or "").split(","):
				dep = dep.strip()
				if dep and dep not in code_set:
					frappe.throw(
						_("Stage {0} depends on unknown stage code {1}.").format(r.stage_code, dep),
						title=_("Validation"),
					)
		if _has_cycle(self.stages):
			frappe.throw(_("Circular stage dependency detected."), title=_("Validation"))


def _has_cycle(rows):
	graph = {}
	for r in rows:
		graph[(r.stage_code or "").strip()] = [
			d.strip() for d in (r.depends_on_codes or "").split(",") if d.strip()
		]
	visited, stack = set(), set()

	def dfs(n):
		if n in stack:
			return True
		if n in visited:
			return False
		visited.add(n)
		stack.add(n)
		for d in graph.get(n, []):
			if dfs(d):
				return True
		stack.discard(n)
		return False

	return any(dfs(n) for n in graph)
