// Copyright (c) 2026, Omnexa and contributors
// License: MIT. See license.txt

/* ── Report-specific visual identity (matches reference palette) ── */
var REPORT_SLUG = "egx-report-project-cost-ledger";

function ensure_report_extras() {
	if (!document.body.classList.contains(REPORT_SLUG)) return;

	if (!document.getElementById("pcl-palette-style")) {
		var st = document.createElement("style");
		st.id = "pcl-palette-style";
		st.textContent = [
			"body." + REPORT_SLUG + " .page-head .title-text { color: #14213D !important; font-weight: 700; }",
			"body." + REPORT_SLUG + " .page-head .indicator { color: #0756D8 !important; }",
			"body." + REPORT_SLUG + " .unified-breadcrumbs, body." + REPORT_SLUG + " .unified-breadcrumbs a { color: #4a6fa5 !important; }",
			"body." + REPORT_SLUG + " .dt-cell.project { color: #0756D8 !important; font-weight: 600; }",
			"body." + REPORT_SLUG + " .pcc-act { border: none; background: transparent; padding: 2px 5px; cursor: pointer; font-size: 13px; line-height: 1; border-radius: 4px; }",
			"body." + REPORT_SLUG + " .pcc-act-view, body." + REPORT_SLUG + " .pcc-act-edit { color: #0756D8; }",
			"body." + REPORT_SLUG + " .pcc-act-del { color: #d64545; }",
			"body." + REPORT_SLUG + " .pcc-act:hover { background: #E8F0FE; }",
			"body." + REPORT_SLUG + " .toolbar-right .btn { font-weight: 600; }",
			"body." + REPORT_SLUG + " .unified-table-toolbar { background: #FFFFFF; border: 1px solid #D8E5F8; border-radius: 8px; padding: 8px 12px; }",
		].join("\n");
		document.head.appendChild(st);
	}

	// subtitle under page title
	var title = document.querySelector(".page-head .title-text");
	if (title && title.textContent.trim() === "Project Cost Ledger" && !document.getElementById("pcl-subtitle")) {
		var sub = document.createElement("div");
		sub.id = "pcl-subtitle";
		sub.textContent = "Track and analyze project costs with detailed breakdowns";
		sub.style.cssText = "color:#5b7290;font-size:13px;font-weight:400;margin-top:2px;";
		title.parentNode.appendChild(sub);
	}

	// breadcrumb: Home > Projects > Project Cost Ledger
	var crumbs = document.querySelector(".unified-breadcrumbs");
	if (crumbs && !crumbs.querySelector(".pcl-crumbs-fixed") && !crumbs.querySelector("a[href*='/projects']")) {
		var a = document.createElement("a");
		a.href = "/app/project";
		a.textContent = "Projects";
		a.className = "pcl-crumbs-fixed";
		crumbs.insertBefore(document.createTextNode(" › "), crumbs.lastChild);
		crumbs.appendChild(a);
	}

	ensure_export_buttons();
}

function get_report_filter_values() {
	var vals = {};
	var report = frappe.query_report;
	if (!report || !report.filters) return vals;
	report.filters.forEach(function (f) {
		if (f && f.df && f.get_value) {
			vals[f.df.fieldname] = f.get_value();
		}
	});
	return vals;
}

function excel_export() {
	var vals = get_report_filter_values();
	var f = document.createElement("form");
	f.method = "POST";
	f.action = "/api/method/frappe.desk.query_report.export_query";
	var fields = {
		report_name: "Project Cost Ledger",
		file_format_type: "Excel",
		filters: JSON.stringify(vals),
		applied_filters: JSON.stringify(vals),
		include_filters: "1",
	};
	Object.keys(fields).forEach(function (k) {
		var i = document.createElement("input");
		i.type = "hidden"; i.name = k; i.value = fields[k];
		f.appendChild(i);
	});
	document.body.appendChild(f);
	f.submit();
	f.remove();
}

function ensure_export_buttons() {
	var toolbar = document.querySelector(".unified-table-toolbar .toolbar-right");
	if (!toolbar || document.getElementById("pcl-excel-btn")) return;

	var excel = document.createElement("button");
	excel.type = "button"; excel.id = "pcl-excel-btn";
	excel.className = "btn btn-default btn-xs";
	excel.innerHTML = '<i class="fa fa-file-excel-o" style="color:#1e9e50"></i> Excel';
	excel.onclick = excel_export;

	var pdf = document.createElement("button");
	pdf.type = "button"; pdf.id = "pcl-pdf-btn";
	pdf.className = "btn btn-default btn-xs";
	pdf.innerHTML = '<i class="fa fa-file-pdf-o" style="color:#c0392b"></i> PDF';
	pdf.onclick = function () { window.print(); };

	var more = document.createElement("div");
	more.className = "btn-group pcl-more";
	more.innerHTML =
		'<button type="button" class="btn btn-default btn-xs dropdown-toggle" data-toggle="dropdown">' +
		'<i class="fa fa-ellipsis-v"></i> <span class="caret"></span></button>' +
		'<ul class="dropdown-menu dropdown-menu-right">' +
		'<li><a href="#" data-pmore="refresh"><i class="fa fa-refresh"></i> ' + __("Refresh") + '</a></li>' +
		'<li><a href="#" data-pmore="clear"><i class="fa fa-eraser"></i> ' + __("Clear Filters") + '</a></li>' +
		'<li><a href="#" data-pmore="details"><i class="fa fa-info-circle"></i> ' + __("Report Details") + '</a></li>' +
		'</ul>';

	toolbar.insertBefore(more, toolbar.firstChild);
	toolbar.insertBefore(pdf, toolbar.firstChild);
	toolbar.insertBefore(excel, toolbar.firstChild);

	more.addEventListener("click", function (e) {
		var a = e.target.closest("[data-pmore]");
		if (!a) return;
		e.preventDefault();
		var act = a.getAttribute("data-pmore");
		if (act === "refresh") frappe.query_report.refresh();
		else if (act === "clear") {
			frappe.query_report.filters.forEach(function (f) {
				if (f && f.df && f.set_value) f.set_value("");
			});
			frappe.query_report.refresh();
		} else if (act === "details") {
			frappe.msgprint({
				title: __("Project Cost Ledger"),
				message: __("Financial report: planned budget, actual cost, committed (draft), budget variance, actual revenue and gross profit per project, respecting Company → Branch → Activity context."),
			});
		}
	});
}

frappe.query_reports["Project Cost Ledger"] = {
	// Filters are defined in the Report document (from_date, to_date,
	// company, branch, activity, project, status).

	onload: function (report) {
		setup_org_cascade(report);
		apply_org_context_defaults(report);
	},

	after_datatable_render: function () {
		bind_row_actions();
		ensure_filter_buttons();
		ensure_report_extras();
		var desc = document.querySelector(".unified-stats-panel .stats-description");
		if (desc) desc.textContent = __("Click to view project statistics and charts");
	},

	formatter: function (value, row, column, data, format_cell) {
		if (column.fieldname === "actions") {
			var p = frappe.utils.escape_html(row.project || "");
			return (
				'<div class="pcc-row-actions">' +
				'<button type="button" class="pcc-act pcc-act-view" data-pact="view" data-pname="' + p + '" title="' + __("View") + '"><i class="fa fa-eye"></i></button>' +
				'<button type="button" class="pcc-act pcc-act-edit" data-pact="edit" data-pname="' + p + '" title="' + __("Edit") + '"><i class="fa fa-pencil"></i></button>' +
				'<button type="button" class="pcc-act pcc-act-del" data-pact="del" data-pname="' + p + '" title="' + __("Delete") + '"><i class="fa fa-trash"></i></button>' +
				"</div>"
			);
		}
		return format_cell ? format_cell(value, row, column, data) : value;
	},
};

function _filter_control(report, fieldname) {
	if (!report) return null;
	var dict = report.filters_dict || {};
	var c = dict[fieldname];
	if (c && typeof c.get_value === "function") return c;
	if (c && c.df && typeof c.set_value === "function") return c;
	// frappe.query_report.filters is an ARRAY of controls on this build
	if (Array.isArray(report.filters)) {
		for (var i = 0; i < report.filters.length; i++) {
			var f = report.filters[i];
			if (f && f.df && f.df.fieldname === fieldname) return f;
		}
		return null;
	}
	c = (report.filters || {})[fieldname];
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

function _set_filter(report, fieldname, value) {
	var c = _filter_control(report, fieldname);
	if (!c) return;
	try {
		if (typeof c.set_value === "function") c.set_value(value);
		else if (c.df && typeof c.df.set_value === "function") c.df.set_value(value);
		else if (c.$input) c.$input.val(value).trigger("change");
	} catch (e) {}
}

function _on_filter_change(report, fieldname, handler) {
	var c = _filter_control(report, fieldname);
	if (!c || !c.$input) return;
	var $inp = $(c.$input);
	if ($inp.data("pcl-cascade-bound")) return;
	$inp.data("pcl-cascade-bound", true);
	$inp.on("change", function () { handler(_filter_value(report, fieldname)); });
}

function setup_org_cascade(report) {
	var attempts = 0;
	var try_setup = function () {
		attempts += 1;
		var company = _filter_control(report, "company");
		var branch = _filter_control(report, "branch");
		var activity = _filter_control(report, "activity");
		var project = _filter_control(report, "project");
		if (!company || !branch || !activity || !project) {
			if (attempts < 30) setTimeout(try_setup, 400);
			return;
		}

		// Branch options restricted to the selected Company (Branch.company)
		var branch_df = branch.df || branch;
		branch_df.get_query = function () {
			var filters = {};
			var company_v = _filter_value(report, "company");
			if (company_v) filters.company = company_v;
			return { filters: filters };
		};

		// Activity options restricted via Branch Activity scope.
		// Top-level keys are extended into the link-search call args.
		var activity_df = activity.df || activity;
		activity_df.get_query = function () {
			return {
				query: "omnexa_core.omnexa_core.session_context.search_activities_for_link",
				company: _filter_value(report, "company") || "",
				branch: _filter_value(report, "branch") || "",
			};
		};

		// Project options restricted to full org context
		var project_df = project.df || project;
		project_df.get_query = function () {
			var filters = {};
			var company_v = _filter_value(report, "company");
			var branch_v = _filter_value(report, "branch");
			var activity_v = _filter_value(report, "activity");
			if (company_v) filters.company = company_v;
			if (branch_v) filters.branch = branch_v;
			if (activity_v) filters.activity = activity_v;
			return { filters: filters };
		};

		// Company change → clear Branch, Activity, Project
		_on_filter_change(report, "company", function () {
			_set_filter(report, "branch", "");
			_set_filter(report, "activity", "");
			_set_filter(report, "project", "");
		});
		// Branch change → clear Activity, Project
		_on_filter_change(report, "branch", function () {
			_set_filter(report, "activity", "");
			_set_filter(report, "project", "");
		});
		// Activity change → clear Project
		_on_filter_change(report, "activity", function () {
			_set_filter(report, "project", "");
		});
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
