/* Project Control Center — per-project command view (no sidebar). */
frappe.pages["project-control-center"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Project Control Center"),
		single_column: true,
	});
	page.main.addClass("pcc-wrap");

	const state = { data: null, project: null, tab: "dashboard", taskView: "table", allTasks: null, cal: null };

	function routeProject() {
		const r = frappe.get_route() || [];
		// /app/project-control-center/<name> or ?project=<name>
		if (r[1]) return decodeURIComponent(r[1]);
		const q = frappe.utils.get_url_arg("project");
		return q || null;
	}

	function esc(s) {
		return String(s == null ? "" : s)
			.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
	}
	function fmtDate(d) { return d ? frappe.datetime.str_to_user(d) : "—"; }
	function fmtMoney(v) {
		if (v == null || v === "") return "—";
		return flt(v).toLocaleString(undefined, { maximumFractionDigits: 2 });
	}
	function flt(v) { const n = parseFloat(v); return isNaN(n) ? 0 : n; }

	function openForm(dt, defaults) {
		frappe.route_options = defaults || {};
		frappe.set_route("Form", dt);
	}
	function openDoc(dt, name) {
		if (name) frappe.set_route("Form", dt, name);
	}

	// ---------- selector ----------
	function renderSelector() {
		page.main.find(".pcc-selector").remove();
		const $sel = $(`
			<div class="pcc-selector">
				<label class="small text-muted">${__("Project / Contract")}</label>
				<select class="form-control input-sm pcc-project-select"><option value="">${__("Loading…")}</option></select>
				<button class="btn btn-default btn-sm pcc-refresh">${__("Refresh")}</button>
			</div>`);
		page.main.prepend($sel);
		frappe.call({
			method: "omnexa_projects_pm.control_center_api.get_project_picker",
			callback(r) {
				const items = (r.message && r.message.items) || [];
				const $s = $sel.find("select").empty();
				$s.append(`<option value="">${__("— Select —")}</option>`);
				items.forEach((it) => {
					$s.append(`<option value="${esc(it.name)}" data-kind="${it.kind}">${esc(it.label)}</option>`);
				});
				const pre = routeProject();
				if (pre && items.some((i) => i.name === pre)) {
					$s.val(pre);
					load(pre);
				} else if (items.length) {
					$s.val(items[0].name);
					load(items[0].name);
				}
			},
			error() {
				$sel.find("select").html(`<option value="">${__("No projects")}</option>`);
			},
		});
		$sel.on("change", ".pcc-project-select", function () {
			const v = $(this).val();
			if (v) load(v);
		});
		$sel.on("click", ".pcc-refresh", function () {
			const v = $sel.find("select").val();
			if (v) load(v, true);
		});
	}

	// ---------- load ----------
	function load(project, silent) {
		state.project = project;
		if (!silent) page.main.find(".pcc-body").remove();
		const $mount = $(`<div class="pcc-body"><div class="pcc-empty">${__("Loading control center…")}</div></div>`);
		page.main.append($mount);
		frappe.call({
			method: "omnexa_projects_pm.control_center_api.get_control_center",
			args: { project },
			callback(r) {
				if (r.exc) {
					$mount.html(`<div class="pcc-empty text-danger">${esc(r._server_messages || __("Failed to load"))}</div>`);
					return;
				}
				state.data = r.message;
				renderAll($mount);
			},
		});
	}

	// ---------- render ----------
	function renderAll($mount) {
		const d = state.data, h = d.header || {}, k = d.kpis || {};
		const contractValue = flt((h.contract_info && h.contract_info.revised_contract_value)
			|| (h.contract_info && h.contract_info.contract_value) || h.contract_value);
		const budgetVal = flt(h.approved_budget || h.budget || (d.finance || {}).approved_budget);
		const actual = flt((d.finance || {}).gl_actuals);
		const remaining = budgetVal ? budgetVal - actual : null;
		const progress = flt(h.progress || k.progress);

		const $header = $(`
			<div class="pcc-header">
				<div>
					<div class="pcc-title">${esc(h.project_name || h.contract_title || state.project)}</div>
					<div class="pcc-sub">${esc(h.project_code || "")} ${h.contract ? "· " + esc(h.contract) : ""}</div>
				</div>
				<div class="pcc-meta">
					<span><b>${esc(h.company_label || "")}</b></span>
					<span>${esc(h.branch_label || "")}</span>
					<span>${esc(h.activity_label || "")}</span>
					<span>${esc(h.project_manager_label || "")}</span>
					<span>${fmtDate(h.start_date)} → ${fmtDate(h.end_date)}${h.days_remaining != null ? ` (${h.days_remaining}d)` : ""}</span>
				</div>
				<span class="pcc-badge">${esc(h.status || h.contract_info && h.contract_info.status || "")}</span>
				${h.priority ? `<span class="pcc-badge">${esc(h.priority)}</span>` : ""}
			</div>`);

		const kpiDefs = [
			[__("Progress"), progress + "%", progress >= 100 ? "ok" : progress > 0 ? "" : "warn", `${k.tasks_done || 0}/${k.tasks_total || 0} tasks`],
			[__("Contract Value"), fmtMoney(contractValue), "", h.contract ? __("contract") : ""],
			[__("Approved Budget"), fmtMoney(budgetVal), "", ""],
			[__("Actual Cost (GL)"), fmtMoney(actual), actual > budgetVal && budgetVal ? "bad" : "", h.cost_center || ""],
			[__("Budget Remaining"), remaining == null ? "—" : fmtMoney(remaining), remaining != null && remaining < 0 ? "bad" : "ok", ""],
			[__("Days Remaining"), h.days_remaining != null ? h.days_remaining : "—", h.days_remaining != null && h.days_remaining < 0 ? "bad" : "", fmtDate(h.end_date)],
			[__("Overdue Tasks"), k.tasks_overdue || 0, k.tasks_overdue ? "bad" : "ok", `${k.tasks_open || 0} open`],
			[__("Open Issues"), k.issues_open || 0, k.issues_open ? "warn" : "ok", ""],
			[__("Open Risks"), k.risks_open || 0, k.risks_open ? "warn" : "ok", ""],
			[__("Pending Changes"), k.changes_pending || 0, k.changes_pending ? "warn" : "ok", ""],
			[__("BOQ Items"), k.boq_items || 0, "", ""],
			[__("Documents"), k.docs || 0, "", ""],
		];
		const $kpis = $('<div class="pcc-kpis"></div>');
		kpiDefs.forEach(([lbl, val, cls, sub]) => {
			$kpis.append(`<div class="pcc-kpi"><div class="lbl">${esc(lbl)}</div><div class="val ${cls || ""}">${esc(val)}</div><div class="sub">${esc(sub)}</div></div>`);
		});

		// quick actions
		const L = (d.links || {});
		const acts = [
			["new_task", __("New Task"), "primary"], ["new_stage", __("New Stage"), ""],
			["new_boq", __("New BOQ Item"), ""], ["new_change", __("Change Request"), ""],
			["new_issue", __("Issue"), ""], ["new_risk", __("Risk"), ""],
			["new_resource", __("Resource"), ""],
		];
		const actionMap = {
			new_task: () => openForm("PM WBS Task", { project: h.contract, company: h.company, branch: h.branch }),
			new_stage: () => openForm("PM WBS Task", { project: h.contract, company: h.company, branch: h.branch }),
			new_boq: () => openForm("BOQ Item", { project_contract: h.contract, company: h.company, branch: h.branch }),
			new_change: () => openForm("PM Change Request", { project: h.contract, company: h.company, branch: h.branch }),
			new_issue: () => openForm("PM Issue Log", { project: h.contract, company: h.company, branch: h.branch }),
			new_risk: () => openForm("Risk Register", { project: h.contract, company: h.company, branch: h.branch }),
			new_resource: () => openForm("PM Resource Assignment", { project: h.contract, company: h.company, branch: h.branch }),
		};
		const $actions = $('<div class="pcc-actions"></div>');
		acts.forEach(([key, lbl, cls]) => {
			$actions.append(`<button class="btn btn-default btn-sm ${cls}" data-act="${key}">${lbl}</button>`);
		});
		$actions.append(`<button class="btn btn-default btn-sm" data-act="apply_template">${__("Apply Template")}</button>`);
		$actions.append(`<button class="btn btn-default btn-sm" data-act="open_project">${__("Open Project")}</button>`);
		$actions.append(`<button class="btn btn-default btn-sm" data-act="open_contract">${__("Open Contract")}</button>`);
		$actions.on("click", "button", function () {
			const a = $(this).data("act");
			if (actionMap[a]) actionMap[a]();
			else if (a === "apply_template") applyTemplate();
			else if (a === "open_project" && h.project) openDoc("Project", h.project);
			else if (a === "open_contract" && h.contract) openDoc("Project Contract", h.contract);
		});

		if (!["dashboard","stages","schedule","tasks","boq","finance","registers","resources","documents","reports"].includes(state.tab)) state.tab = "dashboard";

		// tabs — pill bar with icons, sticky under the page header
		const tabs = [
			["dashboard", __("Dashboard"), "es-line-dashboard"],
			["stages", __("Stages"), "es-line-layers"],
			["schedule", __("Schedule"), "es-line-calendar"],
			["tasks", __("Tasks"), "es-line-checkbox"],
			["boq", __("BOQ"), "es-line-filetype"],
			["finance", __("Finance & Budget"), "es-line-payments"],
			["registers", __("Registers"), "es-line-notes"],
			["resources", __("Resources"), "es-line-people"],
			["documents", __("Documents"), "es-line-attachment"],
			["reports", __("Reports"), "es-line-reports"],
		];
		const $tabs = $('<div class="pcc-tabbar"><div class="pcc-tab-scroll"></div></div>');
		const $tabScroll = $tabs.find(".pcc-tab-scroll");
		tabs.forEach(([key, lbl, icon], i) => {
			$tabScroll.append(`<button type="button" class="pcc-tab ${state.tab === key || (i === 0 && !state.tab) ? "active" : ""}" data-tab="${key}">
				${frappe.utils.icon(icon, "sm")}<span>${lbl}</span></button>`);
		});
		$tabs.on("click", ".pcc-tab", function () {
			state.tab = String($(this).data("tab"));
			$tabScroll.find(".pcc-tab").removeClass("active");
			$(this).addClass("active");
			renderPanel(state.$panel);
		});

		const $panel = $('<div class="pcc-panel"></div>');
		state.$panel = $panel;

		$mount.empty().append($header, $kpis, $actions, $tabs, $panel);
		renderPanel($panel);
	}

	function applyTemplate() {
		const contract = (state.data.header || {}).contract;
		if (!contract) {
			frappe.msgprint({ title: __("No contract"), message: __("Select a project that has a Project Contract."), indicator: "orange" });
			return;
		}
		const activity = (state.data.header || {}).activity;
		frappe.call({
			method: "omnexa_projects_pm.template_api.list_project_templates",
			args: { activity: activity || "" },
			callback(r) {
				const items = (r.message && r.message.items) || [];
				if (!items.length) {
					frappe.msgprint({ title: __("No templates"), message: __("No active project templates found."), indicator: "orange" });
					return;
				}
				const fields = [{
					fieldtype: "Select", fieldname: "template", label: __("Template"), reqd: 1,
					options: items.map((t) => `${t.name}|${t.template_name}`).join("\n"),
					description: items.map((t) => `${t.name}: ${t.template_name}`).join("\n"),
				}];
				frappe.prompt(
					fields,
					(data) => {
						const tpl = (data.template || "").split("|")[0];
						frappe.call({
							method: "omnexa_projects_pm.template_api.apply_project_template",
							args: { project_contract: contract, template: tpl },
							freeze: true,
							freeze_message: __("Applying template…"),
							callback(res) {
								if (res.exc) return;
								const m = res.message || {};
								frappe.show_alert({ message: __(`Created ${m.count} stages`), indicator: "green" });
								load(state.project, true);
							},
						});
					},
					__("Apply Project Template"),
					__("Apply")
				);
			},
		});
	}

	// ---------- panels ----------
	function renderPanel($panel) {
		const d = state.data, h = d.header || {}, k = d.kpis || {};
		const t = state.tab;
		let html = "";

		if (t === "dashboard") {
			html += `<h5>${__("Project Stages")}</h5><div class="pcc-stage-flow">`;
			(d.stages || []).forEach((s) => {
				const cls = s.status === "Completed" ? "done" : s.overdue ? "overdue" : (s.progress > 0 ? "active" : "");
				html += `<div class="pcc-stage ${cls}" data-link="PM WBS Task|${esc(s.name)}">
					<div class="t">${esc(s.title)}</div>
					<div class="s">${esc(s.status)} · ${flt(s.progress)}% · ${fmtDate(s.planned_start)}→${fmtDate(s.planned_end)}</div>
					<div class="bar"><i style="width:${Math.min(100, flt(s.progress))}%"></i></div>
				</div>`;
			});
			html += `</div>`;
			if (!(d.stages || []).length) html += `<div class="pcc-empty">${__("No stages yet — create WBS tasks with no parent to define stages.")}</div>`;

			html += `<div class="pcc-two-col" style="margin-top:14px">`;
			html += `<div><h5>${__("Latest Tasks")}</h5>${taskTable(d.tasks || [], 8)}</div>`;
			html += `<div><h5>${__("Alerts")}</h5>${alertsHtml(d.alerts || [])}</div></div>`;

			html += `<h5 style="margin-top:14px">${__("Project Details")}</h5>
				<table class="pcc-table"><tbody>
				<tr><td>${__("Code")}</td><td>${esc(h.project_code || "—")}</td><td>${__("Type")}</td><td>${esc(h.project_type || "—")}</td></tr>
				<tr><td>${__("Customer")}</td><td>${esc(h.customer_label || "—")}</td><td>${__("PO / Contract Ref")}</td><td>${esc(h.customer_po_number || h.customer_contract || "—")}</td></tr>
				<tr><td>${__("Cost Center")}</td><td>${esc(h.cost_center || "—")}</td><td>${__("Currency")}</td><td>${esc(h.currency || "—")}</td></tr>
				<tr><td>${__("Workflow")}</td><td>${esc(h.workflow_state || "—")}</td><td>${__("Contract")}</td><td>${esc(h.contract || "—")}</td></tr>
				</tbody></table>`;
		} else if (t === "stages") {
			html = stageTable(d.stages || []);
		} else if (t === "schedule") {
			html = evmHtml(d.evm) + ganttHtml(d.schedule || {});
		} else if (t === "tasks") {
			html = `<div class="pcc-view-switch">
				<button class="btn btn-xs ${state.taskView === "table" ? "btn-primary" : "btn-default"}" data-view="table">${__("Table")}</button>
				<button class="btn btn-xs ${state.taskView === "board" ? "btn-primary" : "btn-default"}" data-view="board">${__("Board")}</button>
				<button class="btn btn-xs ${state.taskView === "calendar" ? "btn-primary" : "btn-default"}" data-view="calendar">${__("Calendar")}</button>
			</div><div id="pcc-tasks-body"></div>`;
		} else if (t === "boq") {
			const b = d.boq || {}, s = b.summary || {};
			html = `<div class="pcc-fin-grid" style="margin-bottom:10px">
				<div class="pcc-fin-card"><div class="lbl">${__("Items")}</div><div class="val">${s.count || 0}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Contract Value")}</div><div class="val">${fmtMoney(s.value)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Executed Qty")}</div><div class="val">${fmtMoney(s.executed)}</div></div></div>`;
			const items = b.items || [];
			if (items.length) {
				const cols = Object.keys(items[0]).filter((c) => !c.startsWith("_"));
				html += `<table class="pcc-table"><thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>`;
				items.slice(0, 150).forEach((r) => {
					html += `<tr class="clickable" data-link="BOQ Item|${esc(r.name)}">` + cols.map((c) => `<td>${esc(r[c] == null ? "" : r[c])}</td>`).join("") + `</tr>`;
				});
				html += `</tbody></table>`;
			} else html += `<div class="pcc-empty">${__("No BOQ items for this contract yet.")}</div>`;
		} else if (t === "finance") {
			const f = d.finance || {}, bud = d.budget || {}, bt = bud.totals || {};
			const cv = flt((h.contract_info && (h.contract_info.revised_contract_value || h.contract_info.contract_value)) || h.contract_value);
			html = `<div class="pcc-fin-grid">
				<div class="pcc-fin-card"><div class="lbl">${__("Contract Value")}</div><div class="val">${fmtMoney(cv)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("GL Actuals (Cost Center)")}</div><div class="val">${fmtMoney(f.gl_actuals)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Approved Budget")}</div><div class="val">${fmtMoney(f.approved_budget)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Budget Planned (Docs)")}</div><div class="val">${fmtMoney(bt.lines_planned || bt.planned)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Retention Held")}</div><div class="val">${fmtMoney(h.contract_info && h.contract_info.retention_held_to_date)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Cost Center")}</div><div class="val" style="font-size:13px">${esc(f.cost_center || "—")}</div></div>
				</div>`;
			if (f.kpi_snapshot) {
				const s = f.kpi_snapshot;
				html += `<h5 style="margin-top:14px">${__("Latest EVM Snapshot")} (${fmtDate(s.snapshot_date)})</h5>
					<table class="pcc-table"><tbody>
					<tr><td>BAC</td><td>${fmtMoney(s.bac)}</td><td>PV</td><td>${fmtMoney(s.pv)}</td><td>EV</td><td>${fmtMoney(s.ev)}</td><td>AC</td><td>${fmtMoney(s.ac)}</td></tr>
					<tr><td>SPI</td><td>${flt(s.spi).toFixed(2)}</td><td>CPI</td><td>${flt(s.cpi).toFixed(2)}</td><td>EAC</td><td>${fmtMoney(s.estimate_at_completion)}</td><td></td><td></td></tr>
					</tbody></table>`;
			}
			html += `<p class="text-muted small" style="margin-top:10px">${__("Actuals are posted Journal Entries on the project cost center. Budgets are managed in Project Budget documents.")}</p>`;
		} else if (t === "registers") {
			const reg = d.registers || {};
			["changes", "issues", "risks", "resources", "milestones"].forEach((key) => {
				const label = { changes: __("Change Requests"), issues: __("Issue Log"), risks: __("Risk Register"), resources: __("Resource Assignments"), milestones: __("Milestones") }[key];
				const dtMap = { changes: "PM Change Request", issues: "PM Issue Log", risks: "Risk Register", resources: "PM Resource Assignment", milestones: "PM Milestone" }[key];
				const rows = reg[key] || [];
				html += `<h5>${label} (${rows.length})</h5>`;
				if (rows.length) {
					const cols = pickCols(rows[0], ["name", "title", "status", "severity", "risk_score", "probability", "impact", "due_date", "planned_date", "cost_impact", "resource_label", "milestone_name", "weight_percent"]);
					html += `<table class="pcc-table"><thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>`;
					rows.slice(0, 50).forEach((r) => {
						html += `<tr class="clickable" data-link="${dtMap}|${esc(r.name)}">` + cols.map((c) => `<td>${esc(r[c] == null ? "" : r[c])}</td>`).join("") + `</tr>`;
					});
					html += `</tbody></table>`;
				} else html += `<div class="pcc-empty">${__("None")}</div>`;
			});
		} else if (t === "resources") {
			const rows = d.resources || [];
			if (rows.length) {
				const cols = pickCols(rows[0], ["name", "resource_type", "resource_label", "planned_units", "actual_units", "planned_hours", "actual_hours", "cost_rate", "from_date", "to_date", "status"]);
				html = `<table class="pcc-table"><thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>`;
				rows.forEach((r) => {
					html += `<tr class="clickable" data-link="PM Resource Assignment|${esc(r.name)}">` + cols.map((c) => `<td>${esc(r[c] == null ? "" : r[c])}</td>`).join("") + `</tr>`;
				});
				html += `</tbody></table>`;
			} else html = `<div class="pcc-empty">${__("No resource assignments.")}</div>`;
		} else if (t === "documents") {
			const docs = (d.documents || {}).items || [];
			if (docs.length) {
				html = `<table class="pcc-table"><thead><tr><th>${__("File")}</th><th>${__("Category")}</th><th>${__("Source")}</th><th>${__("Rev/Status")}</th><th>${__("Attached To")}</th><th>${__("Date")}</th><th></th></tr></thead><tbody>`;
				docs.forEach((f) => {
					const cat = f.category && f.category !== "other" ? esc(f.category) : `<span class="text-muted">${esc(f.category || "—")}</span>`;
					const src = f.kind === "cde" ? `<span class="badge badge-primary">CDE</span>` : `<span class="badge">${esc(f.file_type || "file")}</span>`;
					const rev = f.kind === "cde"
						? `${esc(f.revision || "—")} · ${esc(f.status || "")}`
						: `${flt((f.file_size || 0) / 1024).toFixed(0)} KB`;
					html += `<tr><td>${esc(f.file_name)}</td><td>${cat}</td><td>${src}</td><td>${rev}</td><td>${esc(f.attached_to)}</td><td>${fmtDate((f.creation || "").slice(0, 10))}</td>
					<td>${f.file_url ? `<a href="${esc(f.file_url)}" target="_blank" class="btn btn-xs btn-default">${__("Open")}</a>` : ""}</td></tr>`;
				});
				html += `</tbody></table>`;
			} else html = `<div class="pcc-empty">${__("No documents attached to this project or its contract.")}</div>`;
		} else if (t === "reports") {
			// Script Reports live under /app/query-report/<name>; pages under /app/<page>
			const qr = (n) => `/app/query-report/${encodeURIComponent(n)}`;
			const links = [
				["Project Cost Ledger", qr("Project Cost Ledger")],
				["PM KPI Snapshot Summary", qr("PM KPI Snapshot Summary")],
				["PM Milestone Summary", qr("PM Milestone Summary")],
				["PM Issue Log Summary", qr("PM Issue Log Summary")],
				["PM Risk Register Summary", qr("PM Risk Register Summary")],
				["PM Change Request Register", qr("PM Change Request Register")],
				["PM Resource Loading", qr("PM Resource Loading")],
				["PM Quality QHSE Summary", qr("PM Quality QHSE Summary")],
				["Portfolio Dashboard", "/app/pm-portfolio-dashboard"],
				["Schedule Gantt", "/app/pm_schedule_gantt"],
			];
			html = `<div class="pcc-links">`;
			links.forEach(([label, route]) => {
				html += `<a class="btn btn-default btn-sm" href="${esc(route)}">${esc(__(label))}</a>`;
			});
			html += `</div><p class="text-muted small" style="margin-top:10px">${__("Reports run against live project data; use filters for company/branch/activity where supported.")}</p>`;
		}

		$panel.html(html);
		if (t === "tasks") renderTasksView($panel);
		$panel.find("[data-link]").on("click", function () {
			const [dt, name] = String($(this).data("link")).split("|");
			openDoc(dt, name);
		});
	}

	function pickCols(row, prefer) {
		const keys = Object.keys(row).filter((c) => !c.startsWith("_"));
		const chosen = prefer.filter((c) => keys.includes(c));
		const rest = keys.filter((c) => !chosen.includes(c) && !["name", "owner", "creation", "modified", "modified_by", "docstatus", "idx", "parent", "parentfield", "parenttype", "doctype"].includes(c));
		return chosen.concat(rest.slice(0, Math.max(0, 8 - chosen.length)));
	}

	function taskTable(tasks, limit) {
		if (!tasks.length) return `<div class="pcc-empty">${__("No tasks.")}</div>`;
		const rows = tasks.slice(0, limit);
		let html = `<table class="pcc-table"><thead><tr><th>${__("Task")}</th><th>${__("Status")}</th><th>${__("Progress")}</th><th>${__("Planned End")}</th><th>${__("Owner")}</th></tr></thead><tbody>`;
		rows.forEach((t) => {
			const od = t.planned_end && frappe.datetime.str_to_user(t.planned_end) < frappe.datetime.str_to_user(frappe.datetime.get_today()) && !["Completed", "Cancelled"].includes(t.status);
			html += `<tr class="clickable ${od ? "overdue" : ""}" data-link="PM WBS Task|${esc(t.name)}">
				<td>${esc(t.task_name)}</td><td>${esc(t.status)}</td><td>${flt(t.progress_percent)}%</td>
				<td>${fmtDate(t.planned_end)}</td><td>${esc(t.owner_user || "")}</td></tr>`;
		});
		return html + `</tbody></table>`;
	}

	const BOARD_LANES = [
		{ key: "todo", label: __("To Do"), statuses: ["Draft", "Planned", "Ready"] },
		{ key: "progress", label: __("In Progress"), statuses: ["In Progress"] },
		{ key: "review", label: __("In Review"), statuses: ["Under Review", "Approved"] },
		{ key: "done", label: __("Done"), statuses: ["Completed"] },
		{ key: "blocked", label: __("Blocked"), statuses: ["On Hold", "Delayed", "Cancelled"] },
	];
	const STATUS_OPTIONS = ["Draft", "Planned", "Ready", "In Progress", "Under Review", "Approved", "Completed", "On Hold", "Delayed", "Cancelled"];

	function taskCard(t) {
		const overdue = t.planned_end && frappe.datetime.str_to_user(t.planned_end) < frappe.datetime.str_to_user(frappe.datetime.get_today()) && !["Completed", "Cancelled"].includes(t.status);
		return `<div class="pcc-task-card ${overdue ? "overdue" : ""}" data-link="PM WBS Task|${esc(t.name)}">
			<div class="pcc-task-card-title">${esc(t.task_name)}</div>
			<div class="pcc-task-card-meta">
				<span class="pcc-task-status s-${String(t.status || "").replace(/\s+/g, "-").toLowerCase()}">${esc(t.status)}</span>
				${t.planned_end ? `<span class="text-muted">${fmtDate(t.planned_end)}</span>` : ""}
			</div>
			<div class="pcc-progress"><div class="pcc-progress-bar" style="width:${flt(t.progress_percent)}%"></div></div>
			<select class="pcc-task-move form-control input-xs" data-task="${esc(t.name)}">
				${STATUS_OPTIONS.map((s) => `<option value="${s}" ${s === t.status ? "selected" : ""}>${__(s)}</option>`).join("")}
			</select>
		</div>`;
	}

	function taskBoard(tasks) {
		return `<div class="pcc-board">` + BOARD_LANES.map((lane) => {
			const items = tasks.filter((t) => lane.statuses.includes(t.status));
			return `<div class="pcc-board-col">
				<div class="pcc-board-col-head">${lane.label} <span class="badge">${items.length}</span></div>
				<div class="pcc-board-col-body">${items.map(taskCard).join("") || `<div class="pcc-empty small">—</div>`}</div>
			</div>`;
		}).join("") + `</div>`;
	}

	function taskCalendar(tasks, year, month) {
		const first = new Date(year, month, 1);
		const startDow = first.getDay();
		const daysInMonth = new Date(year, month + 1, 0).getDate();
		const monthPrefix = `${year}-${String(month + 1).padStart(2, "0")}`;
		const monthStart = `${monthPrefix}-01`;
		const monthEnd = `${monthPrefix}-${String(daysInMonth).padStart(2, "0")}`;
		const byDate = {};
		tasks.forEach((t) => {
			if (!t.planned_end) return;
			const s = t.planned_start ? frappe.datetime.str_to_user(t.planned_start) : null;
			const e = frappe.datetime.str_to_user(t.planned_end);
			const from = s && s > monthStart ? s : monthStart;
			const to = e < monthEnd ? e : monthEnd;
			if (from > monthEnd || to < monthStart) return;
			let d = from;
			while (d <= to) {
				const isStart = d === (s || e);
				const isEnd = d === e;
				const spanCls = isStart && isEnd ? "" : isStart ? " span-start" : isEnd ? " span-end" : " span-mid";
				(byDate[d] = byDate[d] || []).push({ t, isStart, spanCls });
				d = frappe.datetime.add_days(d, 1);
			}
		});
		const todayStr = frappe.datetime.get_today();
		let cells = "";
		for (let i = 0; i < startDow; i++) cells += `<td class="pcc-cal-out"></td>`;
		for (let day = 1; day <= daysInMonth; day++) {
			const ds = `${monthPrefix}-${String(day).padStart(2, "0")}`;
			const items = (byDate[ds] || []).slice(0, 3);
			cells += `<td class="pcc-cal-day ${ds === todayStr ? "today" : ""}">
				<div class="pcc-cal-num">${day}</div>
				${items.map((it) => {
					const t = it.t;
					const label = it.isStart ? t.task_name : (it.spanCls === " span-end" ? "…" : "");
					return `<div class="pcc-cal-task s-${String(t.status || "").replace(/\s+/g, "-").toLowerCase()}${it.spanCls}" data-link="PM WBS Task|${esc(t.name)}" title="${esc(t.task_name)} (${fmtDate(t.planned_start)} → ${fmtDate(t.planned_end)})">${esc(label)}</div>`;
				}).join("")}
				${(byDate[ds] || []).length > 3 ? `<div class="text-muted small">+${byDate[ds].length - 3}</div>` : ""}
			</td>`;
		}
		const prev = new Date(year, month - 1, 1);
		const next = new Date(year, month + 1, 1);
		return `<div class="pcc-cal-nav">
			<button class="btn btn-xs btn-default" data-cal="prev">${__("‹ Prev")}</button>
			<b>${frappe.datetime.month_year ? "" : ""}${first.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</b>
			<button class="btn btn-xs btn-default" data-cal="next">${__("Next ›")}</button>
			<button class="btn btn-xs btn-default" data-cal="today">${__("Today")}</button>
		</div>
		<table class="pcc-cal"><thead><tr>${["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((d) => `<th>${__(d)}</th>`).join("")}</tr></thead>
		<tbody><tr>${cells}</tr></tbody></table>`;
	}

	function renderTasksView($panel) {
		const $body = $panel.find("#pcc-tasks-body");
		if (state.taskView === "table") {
			$body.html(taskTable(state.data.tasks || [], 100));
			return;
		}
		if (!state.allTasks) {
			$body.html(`<div class="pcc-empty">${__("Loading…")}</div>`);
			const contract = state.data.contract;
			if (!contract) { $body.html(`<div class="pcc-empty">${__("No contract.")}</div>`); return; }
			frappe.call({
				method: "omnexa_projects_pm.control_center_api.get_project_tasks",
				args: { project_contract: contract },
				callback: (r) => {
					state.allTasks = (r.message && r.message.tasks) || [];
					renderTasksView($panel);
				},
			});
			return;
		}
		if (state.taskView === "board") {
			$body.html(taskBoard(state.allTasks));
		} else {
			const now = state.cal || { y: new Date().getFullYear(), m: new Date().getMonth() };
			$body.html(taskCalendar(state.allTasks, now.y, now.m));
		}
	}

	function evmHtml(evm) {
		if (!evm) return `<div class="pcc-empty">${__("EVM unavailable for this contract.")}</div>`;
		const card = (lbl, val, cls) => `<div class="pcc-fin-card"><div class="lbl">${lbl}</div><div class="val ${cls || ""}">${val}</div></div>`;
		const schHealth = evm.schedule_health_status || "";
		const costHealth = evm.cost_health_status || "";
		const schedPct = flt(evm.pv) ? (flt(evm.ev) / flt(evm.pv) * 100).toFixed(1) + "%" : "—";
		return `<div class="pcc-fin-grid" style="margin-bottom:12px">
			${card(__("BAC"), fmtMoney(evm.bac))}
			${card(__("PV"), fmtMoney(evm.pv))}
			${card(__("EV"), fmtMoney(evm.ev))}
			${card(__("AC"), fmtMoney(evm.ac))}
			${card(__("CPI"), flt(evm.cpi).toFixed(2), flt(evm.cpi) >= 1 ? "" : "text-danger")}
			${card(__("SPI"), flt(evm.spi).toFixed(2), flt(evm.spi) >= 1 ? "" : "text-danger")}
			${card(__("SV"), fmtMoney(evm.schedule_variance), flt(evm.schedule_variance) < 0 ? "text-danger" : "")}
			${card(__("CV"), fmtMoney(evm.cost_variance), flt(evm.cost_variance) < 0 ? "text-danger" : "")}
			${card(__("EAC"), fmtMoney(evm.estimate_at_completion))}
			${card(__("VAC"), fmtMoney(evm.variance_at_completion))}
			${card(__("Schedule"), schedPct)}
			${card(__("Schedule Health"), esc(schHealth), schHealth === "On Track" ? "" : "text-warning")}
			${card(__("Cost Health"), esc(costHealth), costHealth === "On Budget" ? "" : "text-warning")}
		</div>`;
	}

	function ganttHtml(sched) {
		const tasks = (sched && sched.tasks) || [];
		if (!tasks.length) return `<div class="pcc-empty">${__("No scheduled tasks.")}</div>`;
		const dated = tasks.filter((t) => t.planned_start && t.planned_end);
		if (!dated.length) return `<div class="pcc-empty">${__("Tasks have no planned dates.")}</div>`;
		const min = frappe.datetime.str_to_user(dated.reduce((a, b) => (a.planned_start < b.planned_start ? a : b)).planned_start);
		const maxD = dated.reduce((a, b) => (a.planned_end > b.planned_end ? a : b));
		const max = frappe.datetime.str_to_user(maxD.planned_end);
		const span = Math.max((new Date(max) - new Date(min)) / 86400000, 1);
		const todayStr = frappe.datetime.get_today();
		const todayPos = Math.min(100, Math.max(0, ((new Date(todayStr) - new Date(min)) / 86400000 / span) * 100));
		let html = `<div class="pcc-gantt">
			<div class="pcc-gantt-head"><span></span><span class="pcc-gantt-track">
				<span class="pcc-gantt-today" style="left:${todayPos}%" title="${__("Today")}"></span></span></div>`;
		tasks.forEach((t) => {
			if (!t.planned_start || !t.planned_end) {
				html += `<div class="pcc-gantt-row"><div class="pcc-gantt-label" data-link="PM WBS Task|${esc(t.name)}">${esc(t.task_name)} <span class="text-muted small">${esc(t.status)}</span></div><div class="pcc-gantt-track"></div></div>`;
				return;
			}
			const s = frappe.datetime.str_to_user(t.planned_start);
			const e = frappe.datetime.str_to_user(t.planned_end);
			const left = Math.max(0, ((new Date(s) - new Date(min)) / 86400000 / span) * 100);
			const width = Math.max(1.5, Math.min(100 - left, ((new Date(e) - new Date(s)) / 86400000 / span) * 100 + 0.8));
			const crit = t.is_critical ? " crit" : "";
			html += `<div class="pcc-gantt-row">
				<div class="pcc-gantt-label" data-link="PM WBS Task|${esc(t.name)}" title="${esc(t.task_name)}">${esc(t.task_name)}${t.is_critical ? ` <span class="pcc-crit-badge">CP</span>` : ""}</div>
				<div class="pcc-gantt-track">
					<div class="pcc-gantt-bar${crit}" style="left:${left}%;width:${width}%">
						<div class="pcc-gantt-fill" style="width:${Math.min(100, flt(t.progress_percent))}%"></div>
					</div>
					<span class="pcc-gantt-today" style="left:${todayPos}%"></span>
				</div>
			</div>`;
		});
		return html + `</div>
			<div class="text-muted small" style="margin-top:6px">${__("Red bars = critical path (CPM). Bar fill = progress. Vertical line = today.")}</div>`;
	}

	function stageTable(stages) {
		if (!stages.length) return `<div class="pcc-empty">${__("No stages.")}</div>`;
		let html = `<table class="pcc-table"><thead><tr><th>${__("Stage")}</th><th>${__("Status")}</th><th>${__("Progress")}</th><th>${__("Start")}</th><th>${__("End")}</th><th>${__("Planned Cost")}</th><th>${__("Actual Cost")}</th></tr></thead><tbody>`;
		stages.forEach((s) => {
			const cls = s.status === "Completed" ? "" : s.overdue ? "overdue" : "";
			html += `<tr class="clickable ${cls}" data-link="PM WBS Task|${esc(s.name)}">
				<td>${esc(s.title)}</td><td>${esc(s.status)}</td><td>${flt(s.progress)}%</td>
				<td>${fmtDate(s.planned_start)}</td><td>${fmtDate(s.planned_end)}</td>
				<td>${fmtMoney(s.planned_cost)}</td><td>${fmtMoney(s.actual_cost)}</td></tr>`;
		});
		return html + `</tbody></table>`;
	}

	function alertsHtml(alerts) {
		if (!alerts.length) return `<div class="pcc-empty">${__("No alerts.")}</div>`;
		return alerts.map((a) => `
			<div class="pcc-alert ${esc(a.severity)}">
				<div style="flex:1"><b>${esc(a.title)}</b><div class="text-muted small">${esc(a.detail || "")}</div></div>
				${a.link_doctype ? `<button class="btn btn-xs btn-default" data-goto="${esc(a.link_doctype)}|${esc(a.link_name)}">${__("Open")}</button>` : ""}
			</div>`).join("");
	}

	page.main.on("click", "[data-goto]", function () {
		const [dt, name] = String($(this).data("goto")).split("|");
		openDoc(dt, name);
	});

	page.main.on("click", ".pcc-view-switch [data-view]", function () {
		state.taskView = String($(this).data("view"));
		if (state.taskView === "table") {
			renderPanel(state.$panel);
		} else {
			renderPanel(state.$panel);
		}
	});

	page.main.on("click", "[data-cal]", function () {
		const act = String($(this).data("cal"));
		const now = new Date();
		let c = state.cal || { y: now.getFullYear(), m: now.getMonth() };
		if (act === "prev") { c = new Date(c.y, c.m - 1, 1); }
		else if (act === "next") { c = new Date(c.y, c.m + 1, 1); }
		else { c = now; }
		state.cal = { y: c.getFullYear(), m: c.getMonth() };
		renderPanel(state.$panel);
	});

	page.main.on("change", ".pcc-task-move", function (e) {
		e.stopPropagation();
		const name = String($(this).data("task"));
		const status = $(this).val();
		frappe.call({
			method: "frappe.client.set_value",
			args: { doctype: "PM WBS Task", name: name, fieldname: "status", value: status },
			callback: () => {
				frappe.show_alert({ message: __("Status updated"), indicator: "green" });
				state.allTasks = null;
				renderPanel(state.$panel);
			},
		});
	});

	renderSelector();
};
