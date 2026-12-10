// PM Milestone — strict hierarchy: Stage -> Milestone -> Task
// The stage is picked FIRST; the Project Contract (project) is derived
// server-side and shown read-only.

frappe.ui.form.on("PM Milestone", {
	refresh(frm) {
		// Stages are searchable across contracts (contract shown in description).
		frm.set_query("stage", () => ({
			query: "omnexa_projects_pm.api.search_project_stages_for_link",
			filters: { company: frm.doc.company || "" },
		}));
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
		if (!frm.doc.stage && !frm.doc.project) {
			frappe.throw(
				__("Select a Stage first — the Project Contract is derived from it.")
			);
		}
	},
});
