frappe.pages["pm-project-wizard"].on_page_load = function (wrapper) {
	frappe.require(
		[
			"/assets/omnexa_projects_pm/css/project_wizard.css",
			"/assets/omnexa_projects_pm/js/project_wizard_i18n.js",
			"/assets/omnexa_projects_pm/js/project_wizard.js",
		],
		() => {
			const page = frappe.ui.make_app_page({
				parent: wrapper,
				title: __("Project Wizard"),
				single_column: true,
			});
			new omnexa_projects_pm.ProjectWizard(page);
		}
	);
};
