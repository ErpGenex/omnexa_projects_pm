// PM WBS Task — strict hierarchy: Stage -> Milestone -> Task
// The milestone is picked FIRST; the Project Contract (project) and stage
// are derived server-side and shown read-only. Sub-tasks that already have
// a parent_task inherit the anchor from their parent.

frappe.ui.form.on("PM WBS Task", {
	refresh(frm) {
		// Milestones are searchable across contracts (contract shown in description).
		frm.set_query("milestone", () => ({
			query: "omnexa_projects_pm.api.search_milestones_for_contract",
		}));
		// Stage choices span all contracts as a secondary anchor.
		frm.set_query("stage", () => ({
			query: "omnexa_projects_pm.api.search_project_stages_for_link",
			filters: { company: frm.doc.company || "" },
		}));
		frm.set_df_property("milestone", "reqd", frm.doc.parent_task ? 0 : 1);
	},

	milestone(frm) {
		_sync_from_milestone(frm);
	},

	parent_task(frm) {
		if (!frm.doc.parent_task) return;
		frappe.db.get_value("PM WBS Task", frm.doc.parent_task, ["project", "milestone", "stage", "company", "branch", "activity"])
			.then((r) => {
				if (!r) return;
				const p = r.message || r;
				if (p.project) frm.set_value("project", p.project);
				if (p.milestone && !frm.doc.milestone) frm.set_value("milestone", p.milestone);
				if (p.stage) frm.set_value("stage", p.stage);
				if (p.company) frm.set_value("company", p.company);
				if (p.branch) frm.set_value("branch", p.branch);
				if (p.activity) frm.set_value("activity", p.activity);
			});
	},

	stage(frm) {
		if (!frm.doc.stage) return;
		frappe.call({
			method: "omnexa_projects_pm.api.get_stage_context",
			args: { stage_name: frm.doc.stage },
			callback(r) {
				const ctx = r.message || {};
				if (ctx.project_contract) frm.set_value("project", ctx.project_contract);
				if (ctx.company) frm.set_value("company", ctx.company);
				if (ctx.branch) frm.set_value("branch", ctx.branch);
				if (ctx.activity) frm.set_value("activity", ctx.activity);
			},
		});
	},

	validate(frm) {
		if (!frm.doc.milestone && !frm.doc.stage && !frm.doc.parent_task && !frm.doc.project) {
			frappe.throw(
				__("Select a Milestone (or Stage / Parent Task) first — the Project Contract is derived from it.")
			);
		}
	},
});

function _sync_from_milestone(frm) {
	if (!frm.doc.milestone) return;
	frappe.db.get_value("PM Milestone", frm.doc.milestone, ["project", "stage", "company", "branch", "activity"])
		.then((r) => {
			if (!r) return;
			const m = r.message || r;
			if (m.project) frm.set_value("project", m.project);
			if (m.stage) frm.set_value("stage", m.stage);
			if (m.company) frm.set_value("company", m.company);
			if (m.branch) frm.set_value("branch", m.branch);
			if (m.activity) frm.set_value("activity", m.activity);
		});
}
