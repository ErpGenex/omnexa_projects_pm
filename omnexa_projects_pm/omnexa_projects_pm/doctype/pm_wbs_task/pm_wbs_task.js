// PM WBS Task — strict hierarchy: Stage -> Milestone -> Task
// A task must belong to a milestone of the same contract (sub-tasks that
// already have a parent_task inherit the anchor from their parent).

frappe.ui.form.on("PM WBS Task", {
	refresh(frm) {
		// Milestones are scoped to this task's contract only.
		frm.set_query("milestone", () => ({
			query: "omnexa_projects_pm.api.search_milestones_for_contract",
			filters: { project_contract: frm.doc.project },
		}));
		// Stage choices are likewise restricted to the contract's stages.
		frm.set_query("stage", () => ({
			query: "omnexa_projects_pm.api.search_project_stages_for_link",
			filters: { project_contract: frm.doc.project },
		}));
		frm.set_df_property("milestone", "reqd", frm.doc.parent_task ? 0 : 1);
	},

	parent_task(frm) {
		frm.set_df_property("milestone", "reqd", frm.doc.parent_task ? 0 : 1);
	},

	validate(frm) {
		if (!frm.doc.milestone && !frm.doc.parent_task) {
			frappe.throw(
				__("Milestone is required — every task must belong to a milestone (Stage → Milestone → Task).")
			);
		}
	},
});
