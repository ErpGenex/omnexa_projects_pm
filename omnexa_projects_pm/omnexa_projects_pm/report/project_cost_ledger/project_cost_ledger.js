// Copyright (c) 2026, Omnexa and contributors
// License: MIT. See license.txt

frappe.query_reports["Project Cost Ledger"] = {
	// Filters are defined in the Report document (from_date, to_date,
	// company, branch, activity, project, status).

	onload: function (report) {
		setup_project_cascade(report);
		apply_org_context_defaults(report);
	},

	after_datatable_render: function () {
		bind_row_actions();
		ensure_filter_buttons();
		var desc = document.querySelector(".unified-stats-panel .stats-description");
		if (desc) desc.textContent = __("Click to view project statistics and charts");
	},

	formatter: function (value, row, column, data, format_cell) {
		if (column.fieldname === "actions") {
			var p = frappe.utils.escape_html(row.project || "");
			return (
				'<div class="pcc-row-actions">' +
				'<button type="button" class="btn btn-xs btn-default" data-pact="view" data-pname="' + p + '">' + __("View") + "</button> " +
				'<button type="button" class="btn btn-xs btn-default" data-pact="edit" data-pname="' + p + '">' + __("Edit") + "</button> " +
				'<button type="button" class="btn btn-xs btn-danger" data-pact="del" data-pname="' + p + '">' + __("Delete") + "</button>" +
				"</div>"
			);
		}
		return format_cell ? format_cell(value, row, column, data) : value;
	},
};

function _filter_control(report, fieldname) {
	if (!report) return null;
	var dict = report.filters_dict || report.filters || {};
	var c = dict[fieldname];
	if (c && typeof c.get_value === "function") return c;
	if (c && c.df && typeof c.set_value === "function") return c;
	return null;
}

function _filter_value(report, fieldname) {
	var c = _filter_control(report, fieldname);
	if (!c) return null;
	try {
		return typeof c.get_value === "function" ? c.get_value() : c.value;
	} catch (e) {
		return null;
	}
}

function setup_project_cascade(report) {
	var attempts = 0;
	var try_setup = function () {
		attempts += 1;
		var project = _filter_control(report, "project");
		if (!project) {
			if (attempts < 30) setTimeout(try_setup, 400);
			return;
		}
		var df = project.df || project;
		df.get_query = function () {
			var filters = {};
			var company = _filter_value(report, "company");
			var branch = _filter_value(report, "branch");
			var activity = _filter_value(report, "activity");
			if (company) filters.company = company;
			if (branch) filters.branch = branch;
			if (activity) filters.activity = activity;
			return { filters: filters };
		};
	};
	try_setup();
}

function apply_org_context_defaults(report) {
	frappe.call({
		method: "omnexa_core.omnexa_core.session_context.get_view_context_for_desk",
		callback: function (r) {
			var ctx = r.message || {};
			var map = {
				company: ctx.company,
				branch: ctx.view_all_branches ? "" : ctx.branch,
				activity: ctx.selected_activity,
			};
			Object.keys(map).forEach(function (field) {
				var c = _filter_control(report, field);
				if (c && map[field] && !_filter_value(report, field)) {
					try {
						if (typeof c.set_value === "function") c.set_value(map[field]);
						else if (c.df && typeof c.df.set_value === "function") c.df.set_value(map[field]);
					} catch (e) {}
				}
			});
		},
	});
}

var _filter_btns_added = false;
function ensure_filter_buttons() {
	if (_filter_btns_added) return;
	var form = document.querySelector(".page-form, .filter-section, .standard-filter-section");
	if (!form) return;
	_filter_btns_added = true;
	var wrap = document.createElement("div");
	wrap.style.cssText = "margin-inline-start:auto;display:flex;gap:8px;align-items:flex-end;";
	wrap.innerHTML =
		'<button type="button" class="btn btn-primary btn-sm" id="pcc-load-data"><i class="fa fa-search"></i> ' + __("Load Data") + "</button>" +
		'<button type="button" class="btn btn-default btn-sm" id="pcc-reset-filters"><i class="fa fa-refresh"></i> ' + __("Reset") + "</button>";
	form.appendChild(wrap);
	wrap.querySelector("#pcc-load-data").addEventListener("click", function () {
		if (frappe.query_report && frappe.query_report.refresh) frappe.query_report.refresh();
	});
	wrap.querySelector("#pcc-reset-filters").addEventListener("click", function () {
		var rep = frappe.query_report;
		if (rep && rep.filters) {
			Object.keys(rep.filters).forEach(function (k) {
				var f = rep.filters[k];
				try {
					if (f && typeof f.set_input === "function") f.set_input("");
					else if (f && typeof f.set_value === "function") f.set_value("");
				} catch (e) {}
			});
		}
		document.querySelectorAll(".page-form [data-fieldname] input, .page-form [data-fieldname] select").forEach(function (el) {
			try { el.value = ""; } catch (e) {}
		});
		if (rep && rep.refresh) rep.refresh();
	});
}

var _actions_bound = false;
function bind_row_actions() {
	if (_actions_bound) return;
	_actions_bound = true;
	$(document).on("click", ".pcc-row-actions [data-pact]", function () {
		var name = $(this).attr("data-pname");
		var act = $(this).attr("data-pact");
		if (!name) return;
		if (act === "view" || act === "edit") {
			frappe.set_route("Form", "Project", name);
		} else if (act === "del") {
			frappe.confirm(
				__("Delete Project {0}? This cannot be undone.").replace("{0}", name),
				function () {
					frappe.call({
						method: "frappe.client.delete",
						args: { doctype: "Project", name: name },
						callback: function () {
							frappe.show_alert({ message: __("Deleted"), indicator: "green" });
							try {
								if (frappe.query_report && frappe.query_report.refresh) frappe.query_report.refresh();
								else window.location.reload();
							} catch (e) {
								window.location.reload();
							}
						},
						error: function () {
							frappe.msgprint(__("Could not delete this project."));
						},
					});
				}
			);
		}
	});
}
