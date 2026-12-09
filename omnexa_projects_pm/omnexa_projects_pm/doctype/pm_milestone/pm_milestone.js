// PM Milestone — strict hierarchy: Stage -> Milestone -> Task
// A milestone must belong to a project stage of the same contract.

frappe.ui.form.on("PM Milestone", {
	refresh(frm) {
		// Only stages bound to this milestone's contract are selectable.
		frm.set_query("stage", () => ({
			query: "omnexa_projects_pm.api.search_project_stages_for_link",
			filters: { project_contract: frm.doc.project },
		}));
		frm.set_df_property("stage", "reqd", 1);
	},

	validate(frm) {
		if (!frm.doc.stage) {
			frappe.throw(
				__("Stage is required — a milestone must belong to a project stage (Stage → Milestone → Task).")
			);
		}
	},
});
