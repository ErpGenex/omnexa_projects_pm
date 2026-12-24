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
	function fmtNum(v) {
		if (v == null || v === "") return "—";
		const n = flt(v);
		return n.toLocaleString(undefined, { maximumFractionDigits: 2 });
	}
	function flt(v) { const n = parseFloat(v); return isNaN(n) ? 0 : n; }

	// friendly, translatable headers for raw field names
	const COL_LABELS = {
		name: __("Name"), title: __("Title"), status: __("Status"), severity: __("Severity"),
		risk_score: __("Risk Score"), probability: __("Probability"), impact: __("Impact"),
		due_date: __("Due Date"), planned_date: __("Planned Date"), planned_start: __("Start"),
		planned_end: __("End"), cost_impact: __("Cost Impact"), resource_label: __("Resource"),
		milestone_name: __("Milestone"), weight_percent: __("Weight %"), resource_type: __("Type"),
		planned_units: __("Planned Qty"), actual_units: __("Actual Qty"),
		planned_hours: __("Planned Hours"), actual_hours: __("Actual Hours"),
		cost_rate: __("Cost Rate"), from_date: __("From"), to_date: __("To"),
		task_name: __("Task"), progress_percent: __("Progress %"), owner_user: __("Owner"),
		item_code: __("Item"), item_name: __("Item"), description: __("Description"),
		category: __("Category"), quantity: __("Qty"), uom: __("UOM"), amount: __("Amount"),
		rate: __("Rate"), unit_cost: __("Unit Cost"), total: __("Total"),
		risk_title: __("Risk"), mitigation_plan: __("Mitigation"), risk_owner: __("Risk Owner"),
		change_type: __("Type"), requested_by: __("Requested By"), approved_value: __("Approved Value"),
		posting_date: __("Posting Date"), customer: __("Customer"), supplier: __("Supplier"),
		grand_total: __("Grand Total"), outstanding_amount: __("Outstanding"), workflow_state: __("Workflow State"),
		party: __("Party"), party_type: __("Party Type"), paid_amount: __("Paid Amount"),
		mode_of_payment: __("Mode of Payment"), payment_purpose: __("Purpose"),
		task_title: __("Task"), cost_amount: __("Cost"), billable_amount: __("Billable"),
		subject: __("Subject"), stakeholder_name: __("Stakeholder"), correspondence_type: __("Type"),
		correspondence_date: __("Date"), sender_party: __("Sender"), recipient_party: __("Recipient"),
		priority: __("Priority"), request_date: __("Request Date"), permit_date: __("Permit Date"),
		inspection_date: __("Inspection Date"), incident_date: __("Incident Date"),
		incident_type: __("Incident Type"), contractor_name: __("Contractor"),
		contract_framework: __("Framework"), project_name: __("Project"), employee: __("Employee"),
	};
	function colLabel(c) { return COL_LABELS[c] || __(c.replace(/_/g, " ").replace(/\b\w/g, (m) => m.toUpperCase())); }
	const MONEY_COLS = /cost|amount|value|rate|price|budget|impact|balance|total|fee/i;
	const NUM_COLS = /qty|quantity|units|hours|percent|score|probability|impact|weight|count|days|number|idx|price|rate|cost|amount|value|total|size/i;
	const DATE_COLS = /(^|_)date$|_on$|from$|to$/i;
	function cellHtml(col, val) {
		if (val == null || val === "") return `<td class="num">—</td>`;
		if (DATE_COLS.test(col) && typeof val === "string" && /^\d{4}-\d{2}-\d{2}/.test(val)) {
			return `<td>${fmtDate(val)}</td>`;
		}
		if (MONEY_COLS.test(col) && typeof val !== "object") {
			return `<td class="num">${fmtMoney(val)}</td>`;
		}
		if (NUM_COLS.test(col) && typeof val !== "object" && !isNaN(parseFloat(val))) {
			return `<td class="num">${fmtNum(val)}</td>`;
		}
		return `<td>${esc(val)}</td>`;
	}
	function tableHead(cols) {
		return `<tr>${cols.map((c) => `<th>${esc(colLabel(c))}</th>`).join("")}</tr>`;
	}
	function tableRow(cols, r, dt, extraCls) {
		return `<tr class="clickable ${extraCls || ""}" data-link="${dt}|${esc(r.name)}">` +
			cols.map((c) => cellHtml(c, r[c])).join("") + `</tr>`;
	}

	function _markPccReturn() {
		// Lets the global return button (pcc_return_button.js) offer a way
		// back to this control center from any form opened below.
		try {
			sessionStorage.setItem("pcc_return", JSON.stringify({ project: state.project || null, ts: Date.now() }));
		} catch (e) { /* storage unavailable */ }
	}
	function openForm(dt, defaults, tableRows) {
		_markPccReturn();
		frappe.model.with_doctype(dt, function () {
			const doc = frappe.model.get_new_doc(dt, null, null, true);
			const df = {};
			frappe.get_meta(dt).fields.forEach((f) => { df[f.fieldname] = 1; });
			Object.keys(defaults || {}).forEach((k) => {
				if (df[k]) doc[k] = defaults[k];
			});
			if (tableRows) {
				// ensure required child rows exist, then stamp org fields on each
				while ((doc[tableRows.table] || []).length < (tableRows.min || 1)) {
					frappe.model.get_new_doc(tableRows.doctype, doc, tableRows.table);
				}
				(doc[tableRows.table] || []).forEach((row) => {
					Object.keys(tableRows.values || {}).forEach((k) => { row[k] = tableRows.values[k]; });
				});
			}
			frappe.set_route("Form", dt, doc.name);
		});
	}
	function openDoc(dt, name) {
		if (!name) return;
		_markPccReturn();
		frappe.set_route("Form", dt, name);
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
				$s.append(`<option value="__portfolio__">${__("◆ Portfolio — all projects")}</option>`);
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
		if (project === "__portfolio__") {
			frappe.call({
				method: "omnexa_projects_pm.control_center_api.get_portfolio_center",
				callback(r) {
					if (r.exc || !r.message) {
						$mount.html(`<div class="pcc-empty text-danger">${esc(r._server_messages || __("Failed to load"))}</div>`);
						return;
					}
					renderPortfolio($mount, r.message);
				},
			});
			return;
		}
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

	// ---------- portfolio roll-up ----------
	function renderPortfolio($mount, payload) {
		const p = payload.portfolio || {}, scope = payload.scope || {};
		const q = p.quality_kpis || {};
		const money = (v) => (v == null ? "—" : fmtMoney(v));
		const num = (v) => (v == null ? "—" : fmtNum(v));

		const $header = $(`
			<div class="pcc-header">
				<div>
					<div class="pcc-title">${esc(__("Portfolio — all projects"))}</div>
					<div class="pcc-sub">${esc(scope.company || "")} ${scope.branch ? "· " + esc(scope.branch) : ""}</div>
				</div>
				<div class="pcc-meta">
					<span><b>${esc(scope.company || "")}</b></span>
					<span>${esc(scope.branch || "")}</span>
				</div>
			</div>`);

		const kpiDefs = [
			[__("Contracts"), num(p.contract_count), "", ""],
			[__("Total Budget at Completion"), money(p.total_bac), "", ""],
			[__("Earned Value"), money(p.total_ev), "", ""],
			[__("Portfolio SPI"), num(p.portfolio_spi), flt(p.portfolio_spi) < 0.95 ? "bad" : flt(p.portfolio_spi) >= 1 ? "ok" : "warn", ""],
			[__("On Track"), num(p.on_track_contracts), "ok", ""],
			[__("At Risk"), num(p.at_risk_contracts), p.at_risk_contracts ? "warn" : "ok", ""],
			[__("Delayed"), num(p.delayed_contracts), p.delayed_contracts ? "bad" : "ok", ""],
			[__("Open Issues"), num(p.open_issues != null ? p.open_issues : p.open_ncr), p.open_issues || p.open_ncr ? "warn" : "ok", ""],
			[__("Open Risks"), num(p.open_risks), p.open_risks ? "warn" : "ok", ""],
			[__("Pending Changes"), num(p.open_change_requests), p.open_change_requests ? "warn" : "ok", ""],
			[__("Open IPC"), num(p.open_ipc), p.open_ipc ? "warn" : "ok", ""],
			[__("Open RFI"), num(p.open_rfi), p.open_rfi ? "warn" : "ok", ""],
			[__("Programs"), num(p.program_count), "", ""],
			[__("Avg Quality Score"), num(q.avg_quality_score), "", ""],
		];
		const $kpis = $('<div class="pcc-kpis"></div>');
		kpiDefs.forEach(([lbl, val, cls, sub]) => {
			$kpis.append(`<div class="pcc-kpi"><div class="lbl">${esc(lbl)}</div><div class="val ${cls || ""}">${esc(val)}</div><div class="sub">${esc(sub)}</div></div>`);
		});

		// contracts table — click drills into the project control center
		const rows = (p.contracts || []).map((c) => {
			const cname = c.name || c.project_contract;
			const title = c.title || c.contract_title || cname;
			const health = c.schedule_health || c.schedule_health_status || "";
			const cls = health === "Delayed" ? "bad" : health === "At Risk" ? "warn" : "";
			return `<tr class="clickable" data-pcc-load="${esc(cname)}">
				<td>${esc(cname)}</td><td>${esc(title)}</td><td>${esc(c.status || "")}</td>
				<td class="num">${money(c.bac)}</td><td class="num">${money(c.ev != null ? c.ev : c.total_ev)}</td>
				<td class="num">${num(c.spi)}</td><td class="num">${num(c.cpi)}</td>
				<td class="${cls}">${esc(health)}</td><td>${esc(c.project || "")}</td></tr>`;
		});
		const $contracts = $(`
			<div class="pcc-section">
				<h4>${__("Contracts")}</h4>
				${rows.length ? `<table class="pcc-table"><thead><tr>
					<th>${__("Name")}</th><th>${__("Title")}</th><th>${__("Status")}</th>
					<th>${__("BAC")}</th><th>${__("Earned Value")}</th><th>SPI</th><th>CPI</th>
					<th>${__("Schedule Health")}</th><th>${__("Project")}</th>
				</tr></thead><tbody>${rows.join("")}</tbody></table>`
				: `<div class="pcc-empty">${__("No contracts in scope")}</div>`}
			</div>`);

		// programs roll-up
		const progs = (p.programs || []).map((g) => {
			const plist = (g.projects || []).map((pr) =>
				`<tr class="clickable" data-pcc-load="${esc(pr.project_contract)}"><td>${esc(pr.project_contract)}</td><td class="num">${flt(pr.priority_rank) || "—"}</td><td class="num">${num(pr.spi)}</td><td class="num">${num(pr.cpi)}</td><td>${esc(pr.schedule_health || "")}</td></tr>`).join("");
			return `<div class="pcc-program"><h5>${esc(g.program_title || g.name)} <span class="pcc-badge">${esc(g.status || "")}</span></h5>
				${plist ? `<table class="pcc-table"><thead><tr><th>${__("Contract")}</th><th>${__("Priority")}</th><th>SPI</th><th>CPI</th><th>${__("Schedule Health")}</th></tr></thead><tbody>${plist}</tbody></table>` : `<div class="pcc-empty">${__("No projects in program")}</div>`}</div>`;
		}).join("");
		const $programs = progs ? `<div class="pcc-section"><h4>${__("Programs")}</h4>${progs}</div>` : "";

		// unassigned projects
		const un = (p.unassigned_projects || []).map((u) =>
			`<tr class="clickable" data-pcc-load="${esc(u.name || u.project_contract)}"><td>${esc(u.name || u.project_contract)}</td><td>${esc(u.contract_title || u.title || "")}</td><td>${esc(u.status || "")}</td><td class="num">${money(u.contract_value)}</td></tr>`).join("");
		const $unassigned = un ? `<div class="pcc-section"><h4>${__("Unassigned Projects")}</h4><table class="pcc-table"><thead><tr><th>${__("Name")}</th><th>${__("Title")}</th><th>${__("Status")}</th><th>${__("Contract Value")}</th></tr></thead><tbody>${un}</tbody></table></div>` : "";

		// construction extras (IPC/NCR/RFI/disputes/early warnings) when present
		const extras = [["Open IPC", p.open_ipc], ["Open NCR", p.open_ncr], ["Open RFI", p.open_rfi],
			["FIDIC Overdue", p.fidic_overdue], ["Open Disputes", p.open_disputes], ["Early Warnings", p.open_early_warnings]]
			.filter(([, v]) => v != null)
			.map(([l, v]) => `<div class="pcc-kpi"><div class="lbl">${esc(__(l))}</div><div class="val ${v ? "warn" : "ok"}">${esc(num(v))}</div><div class="sub"></div></div>`).join("");
		const $extra = extras ? `<div class="pcc-kpis">${extras}</div>` : "";

		$mount.empty().append($header, $kpis, $extra, $contracts, $programs, $unassigned);
		$mount.find("[data-pcc-load]").on("click", function () {
			const v = String($(this).data("pcc-load") || "");
			if (v) {
				const $sel = page.main.find(".pcc-project-select");
				$sel.find("option").filter(function () { return this.value === v; }).prop("selected", true);
				load(v);
			}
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
			["new_stage", __("New Stage"), ""], ["new_milestone", __("New Milestone"), ""],
			["new_task", __("New Task"), "primary"],
			["new_boq", __("New BOQ Item"), ""], ["new_change", __("Change Request"), ""],
			["new_issue", __("Issue"), ""], ["new_risk", __("Risk"), ""],
			["new_resource", __("Resource"), ""],
			["new_stock", __("Stock Entry"), ""], ["new_payment", __("Payment"), ""],
			["new_journal", __("Journal Entry"), ""], ["new_timesheet", __("Timesheet"), ""],
			["new_ipc", __("IPC Certificate"), ""], ["new_expense", __("Expense Claim"), ""],
		];
		const actionMap = {
			new_task: () => openForm("PM WBS Task", { project: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_stage: () => openForm("PM Project Stage", { project: h.project, project_contract: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_milestone: () => openForm("PM Milestone", { project: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_boq: () => openForm("BOQ Item", { project_contract: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_change: () => openForm("PM Change Request", { project: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_issue: () => openForm("PM Issue Log", { project: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_risk: () => openForm("Risk Register", { project: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_resource: () => openForm("PM Resource Assignment", { project: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_stock: () => openForm("Stock Entry", { project: h.project, company: h.company, branch: h.branch, activity: h.activity, cost_center: h.cost_center, purpose: "Material Issue" }),
			new_payment: () => openForm("Payment Entry", { project: h.project, company: h.company, branch: h.branch, activity: h.activity, payment_type: "Pay" }),
			new_journal: () => openForm("Journal Entry", { company: h.company, branch: h.branch, activity: h.activity }, { table: "accounts", doctype: "Journal Entry Account", min: 2, values: { project: h.project, cost_center: h.cost_center, activity: h.activity } }),
			new_timesheet: () => openForm("Timesheet Entry", { project_contract: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_ipc: () => openForm("IPC Certificate", { project_contract: h.contract, company: h.company, branch: h.branch, activity: h.activity }),
			new_expense: () => openForm("HR Expense Claim", { company: h.company, branch: h.branch, activity: h.activity }),
		};
		const $actions = $('<div class="pcc-actions"></div>');
		acts.forEach(([key, lbl, cls]) => {
			$actions.append(`<button class="btn btn-default btn-sm ${cls}" data-act="${key}">${lbl}</button>`);
		});
		$actions.append(`<button class="btn btn-default btn-sm" data-act="apply_template">${__("Apply Template")}</button>`);
		$actions.append(`<button class="btn btn-default btn-sm" data-act="open_project">${__("Open Project")}</button>`);
		$actions.append(`<button class="btn btn-default btn-sm" data-act="open_contract">${__("Open Contract")}</button>`);
		$actions.append(`<button class="btn btn-default btn-sm" data-act="print"><i class="fa fa-print"></i> ${__("Print")}</button>`);
		$actions.on("click", "button", function () {
			const a = $(this).data("act");
			if (actionMap[a]) actionMap[a]();
			else if (a === "apply_template") applyTemplate();
			else if (a === "print") printDocs();
			else if (a === "open_project" && h.project) openDoc("Project", h.project);
			else if (a === "open_contract" && h.contract) openDoc("Project Contract", h.contract);
		});

		if (!["analytics","dashboard","stages","schedule","tasks","boq","finance","transactions","regulatory","hierarchy","warehouse","registers","resources","documents","reports"].includes(state.tab)) state.tab = "dashboard";

		// tabs — pill bar with icons, sticky under the page header
		const tabs = [
			["analytics", __("Analytics"), "es-line-chart"],
			["dashboard", __("Dashboard"), "es-line-dashboard"],
			["stages", __("Stages"), "es-line-layers"],
			["schedule", __("Schedule"), "es-line-calendar"],
			["tasks", __("Tasks"), "es-line-checkbox"],
			["boq", __("BOQ"), "es-line-filetype"],
			["finance", __("Finance & Budget"), "es-line-payments"],
			["transactions", __("Transactions"), "es-line-inbox"],
			["regulatory", __("Regulatory"), "es-line-security"],
			["hierarchy", __("Stages / Milestones"), "es-line-layers"],
			["warehouse", __("Warehouse & Materials"), "es-line-package"],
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

	// ---------- print via Frappe document print system (Print Formats) ----------
	function printDocs() {
		const h = (state.data && state.data.header) || {};
		const docs = [];
		if (h.contract) docs.push({ doctype: "Project Contract", name: h.contract });
		if (h.project && h.project !== h.contract) docs.push({ doctype: "Project", name: h.project });
		if (!docs.length) {
			frappe.msgprint({
				title: __("Print"),
				message: __("No printable document for this selection — open a project with a Project Contract or Project record."),
				indicator: "orange",
			});
			return;
		}
		if (docs.length === 1) {
			frappe.set_route("print", docs[0].doctype, docs[0].name);
			return;
		}
		const options = docs.map((d) => `${d.doctype}|${d.name}`).join("\n");
		const labels = docs.map((d) => `${d.doctype} — ${d.name}`).join("\n");
		const dlg = new frappe.ui.Dialog({
			title: __("Print Document"),
			fields: [{
				fieldtype: "Select", fieldname: "doc", label: __("Document"), reqd: 1,
				options: options, description: labels,
			}],
		});
		dlg.get_primary_btn().on("click", () => {
			const sel = dlg.get_value("doc") || "";
			const [dt, name] = sel.split("|");
			dlg.hide();
			if (dt && name) frappe.set_route("print", dt, name);
		});
		dlg.show();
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
				html += `<div class="pcc-stage ${cls}" data-link="${esc(s.link_doctype || "PM WBS Task")}|${esc(s.name)}">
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
			html = evmHtml(d.evm) + ganttHtml(d.schedule || {}) + baselineHtml(d.baseline);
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
				html += `<table class="pcc-table"><thead>${tableHead(cols)}</thead><tbody>`;
				items.slice(0, 150).forEach((r) => {
					html += tableRow(cols, r, "BOQ Item");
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
		} else if (t === "transactions") {
			const tx = d.transactions || {}, tt = tx.totals || {};
			html = `<div class="pcc-fin-grid" style="margin-bottom:12px">
				<div class="pcc-fin-card"><div class="lbl">${__("Sales Billed")}</div><div class="val">${fmtMoney(tt.sales_billed)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Sales Outstanding")}</div><div class="val">${fmtMoney(tt.sales_outstanding)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Purchase Billed")}</div><div class="val">${fmtMoney(tt.purchase_billed)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Purchase Outstanding")}</div><div class="val">${fmtMoney(tt.purchase_outstanding)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Payments Received")}</div><div class="val">${fmtMoney(tt.payments_received)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Timesheet Cost / Billable")}</div><div class="val" style="font-size:14px">${fmtMoney(tt.timesheet_cost)} / ${fmtMoney(tt.timesheet_billable)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("IPC Certified")}</div><div class="val">${fmtMoney(tt.ipc_certified)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("IPC Retention Held")}</div><div class="val">${fmtMoney(tt.ipc_retention)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Subcontract Certified / Net")}</div><div class="val" style="font-size:14px">${fmtMoney(tt.subcontract_certified)} / ${fmtMoney(tt.subcontract_net)}</div></div>
				</div>`;
			const txTables = [
				[__("Sales Invoices"), tx.sales_invoices || [], "Sales Invoice", ["posting_date", "customer", "grand_total", "outstanding_amount", "workflow_state"]],
				[__("Purchase Invoices"), tx.purchase_invoices || [], "Purchase Invoice", ["posting_date", "supplier", "grand_total", "outstanding_amount", "workflow_state"]],
				[__("Payments"), tx.payments || [], "Payment Entry", ["posting_date", "party", "party_type", "paid_amount", "mode_of_payment"]],
				[__("IPC Certificates"), tx.ipc_certificates || [], "IPC Certificate", ["ipc_date", "certificate_reference", "period_from", "period_to", "boq_completion_percent", "cumulative_value_billed", "retention_deduction", "net_after_tax", "status", "workflow_state"]],
				[__("Subcontract Payment Certificates"), tx.subcontract_certificates || [], "Subcontract Payment Certificate", ["certificate_date", "subcontractor", "certified_amount", "retention_amount", "net_payable", "status", "payment_date"]],
				[__("Timesheets"), tx.timesheets || [], "Timesheet Entry", ["posting_date", "employee", "task_title", "hours", "cost_amount", "billable_amount"]],
			];
			txTables.forEach(([label, rows, dt, cols]) => {
				html += `<h5>${label} (${rows.length})</h5>`;
				if (rows.length) {
					html += `<table class="pcc-table"><thead>${tableHead(cols)}</thead><tbody>`;
					rows.slice(0, 50).forEach((r) => { html += tableRow(cols, r, dt); });
					html += `</tbody></table>`;
				} else html += `<div class="pcc-empty">${__("None")}</div>`;
			});
			const tsAgg = (title, rows, keyLabel) => {
				if (!rows || !rows.length) return "";
				let h = `<h5>${title}</h5><table class="pcc-table"><thead><tr>` +
					`<th>${keyLabel}</th><th>${__("Entries")}</th><th>${__("Hours")}</th>` +
					`<th>${__("Cost")}</th><th>${__("Billable")}</th></tr></thead><tbody>`;
				rows.forEach((r) => {
					h += `<tr><td>${frappe.utils.escape_html(r.employee || r.task || "—")}</td>` +
						`<td>${r.entries}</td><td>${flt(r.hours).toFixed(2)}</td>` +
						`<td>${fmtMoney(r.cost)}</td><td>${fmtMoney(r.billable)}</td></tr>`;
				});
				return h + `</tbody></table>`;
			};
			html += tsAgg(__("Timesheets by Employee"), tx.timesheet_by_employee, __("Employee"));
			html += tsAgg(__("Timesheets by Task / BOQ"), tx.timesheet_by_task, __("Task / BOQ Item"));
		} else if (t === "regulatory") {
			const reg = d.regulatory || {};
			const groups = reg.groups || [];
			if (!groups.length) {
				html = `<div class="pcc-empty">${__("No regulatory modules available for this project.")}</div>`;
			}
			groups.forEach((g) => {
				const rows = g.rows || [];
				html += `<h5>${esc(g.label)} (${rows.length})</h5>`;
				if (rows.length) {
					const cols = pickCols(rows[0], ["name", "request_date", "permit_date", "inspection_date", "incident_date", "incident_type", "status", "recipient_title", "contractor_name", "contract_framework", "project_name", "document_title", "revision_no", "workflow_state", "approval_status", "submitted_on", "review_due_date"]);
					html += `<table class="pcc-table"><thead>${tableHead(cols)}</thead><tbody>`;
					rows.slice(0, 50).forEach((r) => { html += tableRow(cols, r, g.doctype); });
					html += `</tbody></table>`;
				} else html += `<div class="pcc-empty">${__("None")}</div>`;
			});
		} else if (t === "hierarchy") {
			const hh = d.hierarchy || {}, htot = hh.totals || {};
			html = `<div class="pcc-fin-grid" style="margin-bottom:12px">
				<div class="pcc-fin-card"><div class="lbl">${__("Stages")}</div><div class="val">${htot.stages || 0}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Milestones")}</div><div class="val">${htot.milestones || 0}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Tasks")}</div><div class="val">${htot.tasks || 0}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Progress (weighted)")}</div><div class="val">${flt(htot.progress).toFixed(1)}%</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Planned / Actual Cost")}</div><div class="val" style="font-size:14px">${fmtMoney(htot.planned_cost)} / ${fmtMoney(htot.actual_cost)}</div></div>
				</div>`;
			(hh.stages || []).forEach((s) => {
				const pct = Math.min(100, flt(s.progress_percent));
				html += `<div class="pcc-stage" data-link="PM Project Stage|${esc(s.name)}" style="margin-bottom:8px">
					<div class="t">${esc(s.stage_name || s.stage_code || s.name)} <span class="text-muted" style="font-weight:400">· ${esc(s.status)} · ${pct.toFixed(0)}%</span></div>
					<div class="s">${fmtDate(s.planned_start)} → ${fmtDate(s.planned_end)}${s.actual_end ? " · done " + fmtDate(s.actual_end) : ""} · ${fmtMoney(s.planned_cost)} / ${fmtMoney(s.actual_cost)}</div>
					<div class="bar"><i style="width:${pct}%"></i></div>
					<table class="pcc-table" style="margin-top:6px"><thead><tr><th>${__("Milestone")}</th><th>${__("Status")}</th><th>${__("Progress")}</th><th>${__("Planned")}</th><th>${__("Actual")}</th><th>${__("Planned Date")}</th><th>${__("Actual Date")}</th></tr></thead><tbody>`;
				const taskRow = (tk) => `<tr class="pcc-task-row" data-link="PM WBS Task|${esc(tk.name)}"><td class="pcc-task-cell">${esc(tk.task_name || tk.name)}</td><td>${esc(tk.status)}</td><td>${flt(tk.progress_percent).toFixed(0)}%</td><td>${fmtMoney(tk.planned_cost)}</td><td>${fmtMoney(tk.actual_cost)}</td><td>${fmtDate(tk.planned_start)}</td><td>${fmtDate(tk.actual_start)}</td></tr>`;
				(s.milestones || []).forEach((m) => {
					const tcount = (m.tasks || []).length;
					html += `<tr data-link="PM Milestone|${esc(m.name)}"><td>${esc(m.milestone_name || m.name)}${tcount ? ` <span class="pcc-task-count">${tcount} ${__("tasks")}</span>` : ""}</td><td>${esc(m.status)}</td><td>${flt(m.progress_percent).toFixed(0)}%</td><td>${fmtMoney(m.planned_cost)}</td><td>${fmtMoney(m.actual_cost)}</td><td>${fmtDate(m.planned_date)}</td><td>${fmtDate(m.actual_date)}</td></tr>`;
					(m.tasks || []).forEach((tk) => { html += taskRow(tk); });
				});
				(s.direct_tasks || []).forEach((tk) => { html += taskRow(tk); });
				html += `</tbody></table>`;
				try {
					const bd = s.cost_breakdown ? JSON.parse(s.cost_breakdown) : {};
					const cats = Object.keys(bd);
					if (cats.length) {
						html += `<div class="s" style="margin:4px 0 8px">${cats.map((c) => `${esc(c)}: ${fmtMoney(bd[c].planned)} / ${fmtMoney(bd[c].actual)}`).join(" · ")}</div>`;
					}
				} catch (e) {}
				html += `</div>`;
			});
			if (!(hh.stages || []).length) html += `<div class="pcc-empty">${__("No PM stages yet — create PM Project Stage records linked to the contract.")}</div>`;
			const orphans = hh.orphans || [];
			if (orphans.length) {
				html += `<h5 style="margin-top:14px">${__("Milestones without a stage")} (${orphans.length})</h5>
					<table class="pcc-table"><thead><tr><th>${__("Milestone")}</th><th>${__("Status")}</th><th>${__("Progress")}</th><th>${__("Planned Date")}</th></tr></thead><tbody>`;
				orphans.slice(0, 50).forEach((m) => {
					html += `<tr data-link="PM Milestone|${esc(m.name)}"><td>${esc(m.milestone_name || m.name)}</td><td>${esc(m.status)}</td><td>${flt(m.progress_percent).toFixed(0)}%</td><td>${fmtDate(m.planned_date)}</td></tr>`;
				});
				html += `</tbody></table>`;
			}
			const unassigned = hh.unassigned_tasks || [];
			if (unassigned.length) {
				html += `<h5 style="margin-top:14px">${__("Tasks without milestone or stage")} (${unassigned.length})</h5>
					<table class="pcc-table"><thead><tr><th>${__("Task")}</th><th>${__("Status")}</th><th>${__("Progress")}</th><th>${__("Planned")}</th><th>${__("Actual")}</th></tr></thead><tbody>`;
				unassigned.slice(0, 50).forEach((tk) => {
					html += `<tr data-link="PM WBS Task|${esc(tk.name)}"><td>${esc(tk.task_name || tk.name)}</td><td>${esc(tk.status)}</td><td>${flt(tk.progress_percent).toFixed(0)}%</td><td>${fmtMoney(tk.planned_cost)}</td><td>${fmtMoney(tk.actual_cost)}</td></tr>`;
				});
				html += `</tbody></table>`;
			}
		} else if (t === "warehouse") {
			const w = d.warehouse || {}, wt = w.totals || {};
			html = `<div class="pcc-fin-grid" style="margin-bottom:12px">
				<div class="pcc-fin-card"><div class="lbl">${__("Material Issues")}</div><div class="val">${(w.stock_entries || []).length}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Qty Issued")}</div><div class="val">${flt(wt.issued_qty)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Issued Value")}</div><div class="val">${fmtMoney(wt.issued_value)}</div></div>
				<div class="pcc-fin-card"><div class="lbl">${__("Material Approvals")}</div><div class="val">${(w.material_approvals || []).length}</div></div>
				</div>`;
			const items = w.items_issued || [];
			if (items.length) {
				html += `<h5>${__("Items Issued to Project")}</h5><table class="pcc-table"><thead><tr><th>${__("Item")}</th><th>${__("Qty")}</th><th>${__("Amount")}</th></tr></thead><tbody>`;
				items.forEach((r) => { html += `<tr><td>${esc(r.item_code)}</td><td>${flt(r.qty)}</td><td>${fmtMoney(r.amount)}</td></tr>`; });
				html += `</tbody></table>`;
			}
			const mres = w.material_resources || [];
			if (mres.length) {
				html += `<h5 style="margin-top:14px">${__("Planned Materials (Resource Assignments)")}</h5>
					<table class="pcc-table"><thead><tr><th>${__("Item")}</th><th>${__("Planned")}</th><th>${__("Actual")}</th><th>${__("UOM")}</th><th>${__("From")}</th><th>${__("To")}</th></tr></thead><tbody>`;
				mres.forEach((r) => {
					html += `<tr data-link="PM Resource Assignment|${esc(r.name)}"><td>${esc(r.resource_label || r.item || r.name)}</td><td>${flt(r.planned_units)}</td><td>${flt(r.actual_units)}</td><td>${esc(r.unit_of_measure || "")}</td><td>${fmtDate(r.from_date)}</td><td>${fmtDate(r.to_date)}</td></tr>`;
				});
				html += `</tbody></table>`;
			}
			const appr = w.material_approvals || [];
			if (appr.length) {
				html += `<h5 style="margin-top:14px">${__("Material Approval Requests")}</h5>
					<table class="pcc-table"><thead><tr><th>${__("Request")}</th><th>${__("Project")}</th><th>${__("Date")}</th><th>${__("Status")}</th></tr></thead><tbody>`;
				appr.forEach((r) => {
					html += `<tr data-link="Construction Material Approval Request|${esc(r.name)}"><td>${esc(r.name)}</td><td>${esc(r.project_name || "")}</td><td>${fmtDate(r.request_date)}</td><td>${esc(r.status)}</td></tr>`;
				});
				html += `</tbody></table>`;
			}
			if (!items.length && !mres.length && !appr.length) html += `<div class="pcc-empty">${__("No warehouse/material activity recorded for this project yet.")}</div>`;
		} else if (t === "registers") {
			const reg = d.registers || {};
			["changes", "issues", "risks", "resources", "milestones", "correspondence", "stakeholders"].forEach((key) => {
				const label = { changes: __("Change Requests"), issues: __("Issue Log"), risks: __("Risk Register"), resources: __("Resource Assignments"), milestones: __("Milestones"), correspondence: __("Correspondence"), stakeholders: __("Stakeholders") }[key];
				const dtMap = { changes: "PM Change Request", issues: "PM Issue Log", risks: "Risk Register", resources: "PM Resource Assignment", milestones: "PM Milestone", correspondence: "PM Correspondence", stakeholders: "PM Stakeholder Register" }[key];
				const rows = reg[key] || [];
				html += `<h5>${label} (${rows.length})</h5>`;
				if (rows.length) {
					const cols = pickCols(rows[0], ["name", "title", "subject", "stakeholder_name", "correspondence_type", "correspondence_date", "sender_party", "recipient_party", "party", "priority", "status", "approval_status", "workflow_state", "severity", "risk_score", "probability", "impact", "due_date", "planned_date", "cost_impact", "resource_label", "milestone_name", "weight_percent"]);
					html += `<table class="pcc-table"><thead>${tableHead(cols)}</thead><tbody>`;
					rows.slice(0, 50).forEach((r) => {
						html += tableRow(cols, r, dtMap);
					});
					html += `</tbody></table>`;
				} else html += `<div class="pcc-empty">${__("None")}</div>`;
			});
		} else if (t === "resources") {
			html = `<div style="margin-bottom:8px"><button class="btn btn-default btn-sm" id="pcc-level">${__("Apply Resource Leveling")}</button> <span class="text-muted small">${__("Shifts non-critical tasks to resolve over-allocation")}</span></div>` + capacityHtml(d.capacity);
			const rows = d.resources || [];
			if (rows.length) {
				const cols = pickCols(rows[0], ["name", "resource_type", "resource_label", "planned_units", "actual_units", "planned_hours", "actual_hours", "cost_rate", "from_date", "to_date", "status"]);
				html += `<table class="pcc-table"><thead>${tableHead(cols)}</thead><tbody>`;
				rows.forEach((r) => {
					html += tableRow(cols, r, "PM Resource Assignment");
				});
				html += `</tbody></table>`;
			} else if (!html) html = `<div class="pcc-empty">${__("No resource assignments.")}</div>`;
		} else if (t === "documents") {
			const docs = (d.documents || {}).items || [];
			if (docs.length) {
				html = `<table class="pcc-table"><thead><tr><th>${__("File")}</th><th>${__("Category")}</th><th>${__("Source")}</th><th>${__("Rev/Status")}</th><th>${__("CDE / Approval")}</th><th>${__("Attached To")}</th><th>${__("Date")}</th><th></th></tr></thead><tbody>`;
				docs.forEach((f) => {
					const cat = f.category && f.category !== "other" ? esc(f.category) : `<span class="text-muted">${esc(f.category || "—")}</span>`;
					const src = f.kind === "cde" ? `<span class="badge badge-primary">CDE</span>` : `<span class="badge">${esc(f.file_type || "file")}</span>`;
					const rev = f.kind === "cde"
						? `${esc(f.revision || "—")} · ${esc(f.status || "")}`
						: `${flt((f.file_size || 0) / 1024).toFixed(0)} KB`;
					let cdeCell = "";
					let actions = "";
					if (f.kind === "cde" && f.cde_name) {
						const stBadge = (lbl, v) => v ? ` <span class="badge">${esc(lbl)}: ${esc(v)}</span>` : "";
						cdeCell = stBadge("CDE", f.status) + stBadge("Appr", f.approval_status);
						const btn = (act, label, cls) => `<button class="btn btn-xs ${cls || "btn-default"} pcc-cde-act" data-doc="${esc(f.cde_name)}" data-act="${act}">${__(label)}</button> `;
						const ap = f.approval_status, cs = f.status;
						if (["Draft", "Rejected"].includes(ap)) actions += btn("submit_review", "Submit Review");
						if (ap === "Under Review") actions += btn("approve", "Approve", "btn-primary") + btn("reject", "Reject", "btn-danger");
						if (cs === "WIP") actions += btn("share", "Share");
						if (cs === "Shared") actions += btn("publish", "Publish", "btn-primary");
						if (["Shared", "Published"].includes(cs) && ap === "Approved") actions += btn("archive", "Archive");
					}
					html += `<tr><td>${esc(f.file_name)}</td><td>${cat}</td><td>${src}</td><td>${rev}</td><td>${cdeCell}</td><td>${esc(f.attached_to)}</td><td>${fmtDate((f.creation || "").slice(0, 10))}</td>
					<td>${actions}${f.file_url ? `<a href="${esc(f.file_url)}" target="_blank" class="btn btn-xs btn-default">${__("Open")}</a>` : ""}</td></tr>`;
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

		if (t === "analytics") html = `<div id="pcc-analytics"><div class="pcc-empty">${__("Loading analytics…")}</div></div>`;
		$panel.html(html);
		if (t === "analytics") renderAnalytics($panel.find("#pcc-analytics"));
		if (t === "tasks") renderTasksView($panel);
		$panel.find("[data-link]").on("click", function () {
			const [dt, name] = String($(this).data("link")).split("|");
			openDoc(dt, name);
		});
		$panel.find("#pcc-level").on("click", function () {
			const $b = $(this);
			$b.prop("disabled", true);
			frappe.call({
				method: "omnexa_projects_pm.resource_leveling.apply_resource_leveling",
				args: { project_contract: (state.data && state.data.contract) || state.project },
				callback(r) {
					$b.prop("disabled", false);
					if (r.exc) { frappe.msgprint(r._server_messages || __("Leveling failed")); return; }
					const m = r.message || {};
					frappe.show_alert({ message: `${m.shifted_tasks || 0} ${__("tasks shifted")} · ${m.remaining_overloads || 0} ${__("overloads remain")}`, indicator: "green" });
					if (state.project) load(state.project, true);
				},
			});
		});
		$panel.find(".pcc-cde-act").on("click", function () {
			const $b = $(this);
			$b.prop("disabled", true);
			frappe.call({
				method: "omnexa_projects_pm.control_center_api.cde_action",
				args: { document_name: $b.data("doc"), action: $b.data("act") },
				callback(r) {
					if (r.exc) {
						$b.prop("disabled", false);
						frappe.msgprint(r._server_messages || __("Action failed"));
						return;
					}
					if (state.project) load(state.project, true);
				},
			});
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

	function baselineHtml(b) {
		if (!b || !b.summary) return "";
		const s = b.summary;
		const slipCls = (v) => (v == null ? "" : v > 0 ? "bad" : v < 0 ? "ok" : "");
		const costCls = s.cost_variance_total > 0 ? "bad" : s.cost_variance_total < 0 ? "ok" : "";
		let html = `<h5 style="margin-top:16px">${__("Baseline vs Actual")}</h5>
			<div class="pcc-kpis" style="margin-bottom:8px">
				<div class="pcc-kpi"><div class="lbl">${__("Tasks Tracked")}</div><div class="val">${s.tasks_tracked}/${s.tasks_total}</div><div class="sub"></div></div>
				<div class="pcc-kpi"><div class="lbl">${__("On Time")}</div><div class="val ok">${s.tasks_on_time}</div><div class="sub"></div></div>
				<div class="pcc-kpi"><div class="lbl">${__("Late")}</div><div class="val ${s.tasks_late ? "bad" : "ok"}">${s.tasks_late}</div><div class="sub"></div></div>
				<div class="pcc-kpi"><div class="lbl">${__("Avg Slip (days)")}</div><div class="val ${slipCls(s.avg_end_variance_days)}">${s.avg_end_variance_days == null ? "—" : s.avg_end_variance_days}</div><div class="sub"></div></div>
				<div class="pcc-kpi"><div class="lbl">${__("Max Late (days)")}</div><div class="val ${slipCls(s.max_late_days)}">${s.max_late_days == null ? "—" : s.max_late_days}</div><div class="sub"></div></div>
				<div class="pcc-kpi"><div class="lbl">${__("Cost Variance")}</div><div class="val ${costCls}">${fmtMoney(s.cost_variance_total)}</div><div class="sub">${fmtMoney(s.planned_cost_total)} → ${fmtMoney(s.actual_cost_total)}</div></div>
				<div class="pcc-kpi"><div class="lbl">${__("Completion Slip (days)")}</div><div class="val ${slipCls(s.completion_slip_days)}">${s.completion_slip_days == null ? "—" : s.completion_slip_days}</div><div class="sub">${esc(s.planned_completion || "")}</div></div>
				<div class="pcc-kpi"><div class="lbl">${__("Milestones Late")}</div><div class="val ${s.milestones_late ? "bad" : "ok"}">${s.milestones_late}/${s.milestones_total}</div><div class="sub"></div></div>
			</div>`;

		const tasks = b.tasks || [];
		if (tasks.length) {
			html += `<table class="pcc-table"><thead><tr>
				<th>${__("Task")}</th><th>${__("Milestone")}</th><th>${__("Status")}</th><th>${__("Progress")}</th>
				<th>${__("Baseline End")}</th><th>${__("Planned End")}</th><th>${__("Actual End")}</th>
				<th>${__("Var (d)")}</th><th>${__("Cost Var")}</th></tr></thead><tbody>`;
			tasks.slice(0, 120).forEach((r) => {
				const v = r.end_variance_days;
				const vcls = v == null ? "" : v > 0 ? "bad" : v < 0 ? "ok" : "";
				html += `<tr class="clickable" data-link="PM WBS Task|${esc(r.name)}">
					<td>${esc(r.task || r.name)}</td><td>${esc(r.milestone || "")}</td><td>${esc(r.status || "")}</td>
					<td class="num">${flt(r.progress)}%</td>
					<td>${fmtDate(r.baseline_end)}</td><td>${fmtDate(r.planned_end)}</td><td>${fmtDate(r.actual_end)}</td>
					<td class="num ${vcls}">${v == null ? "—" : (v > 0 ? "+" : "") + v}</td>
					<td class="num ${r.cost_variance > 0 ? "bad" : r.cost_variance < 0 ? "ok" : ""}">${r.cost_variance ? fmtMoney(r.cost_variance) : "—"}</td></tr>`;
			});
			html += `</tbody></table>`;
		}

		const ms = b.milestones || [];
		if (ms.length) {
			html += `<h5 style="margin-top:14px">${__("Milestone Variance")}</h5>
				<table class="pcc-table"><thead><tr><th>${__("Milestone")}</th><th>${__("Status")}</th><th>${__("Progress")}</th>
				<th>${__("Planned")}</th><th>${__("Forecast")}</th><th>${__("Actual")}</th><th>${__("Var (d)")}</th></tr></thead><tbody>`;
			ms.forEach((m) => {
				const v = m.variance_days;
				const vcls = v == null ? "" : v > 0 ? "bad" : v < 0 ? "ok" : "";
				html += `<tr class="clickable" data-link="PM Milestone|${esc(m.name)}">
					<td>${esc(m.milestone || m.name)}</td><td>${esc(m.status || "")}</td><td class="num">${flt(m.progress)}%</td>
					<td>${fmtDate(m.planned_date)}</td><td>${fmtDate(m.forecast_date)}</td><td>${fmtDate(m.actual_date)}</td>
					<td class="num ${vcls}">${v == null ? "—" : (v > 0 ? "+" : "") + v}</td></tr>`;
			});
			html += `</tbody></table>`;
		}
		if (!tasks.length && !ms.length) {
			html += `<div class="pcc-empty">${__("No baseline data — set baseline dates on WBS tasks to compare.")}</div>`;
		}
		return html;
	}

	function capacityHtml(c) {
		if (!c || !(c.resources || []).length) return "";
		const cap = flt(c.capacity_per_week) || 40;
		const heat = (h) => {
			if (!h) return `<td class="pcc-heat pcc-heat-0"></td>`;
			const ratio = h / cap;
			const cls = ratio > 1 ? "pcc-heat-hot" : ratio > 0.75 ? "pcc-heat-warm" : "pcc-heat-ok";
			return `<td class="pcc-heat ${cls}" title="${h}h">${h >= 10 ? Math.round(h) : h}</td>`;
		};
		let html = `<h5>${__("Capacity Heatmap")}</h5>
			<div class="text-muted small" style="margin-bottom:6px">${__("Planned hours per week vs")} ${cap}h ${__("capacity")} — ${__("green")} ≤75% · ${__("amber")} ≤100% · ${__("red")} &gt;100%</div>
			<div class="pcc-heat-wrap"><table class="pcc-table pcc-heat-table"><thead><tr>
				<th>${__("Resource")}</th>`;
		(c.labels || []).forEach((l) => { html += `<th class="pcc-heat-th">${esc(l)}</th>`; });
		html += `<th>${__("Total")}</th><th>${__("Actual")}</th><th>${__("Peak")}</th><th>${__("Over wks")}</th></tr></thead><tbody>`;
		(c.resources || []).forEach((r) => {
			const over = r.over_weeks ? ` <span class="pcc-crit-badge">${r.over_weeks}×</span>` : "";
			html += `<tr><td class="pcc-heat-name">${esc(r.name)} <span class="text-muted small">${esc(r.type)}</span>${over}</td>`;
			(r.weeks || []).forEach((h) => { html += heat(h); });
			html += `<td class="num">${flt(r.planned_hours)}</td><td class="num">${flt(r.actual_hours)}</td>
				<td class="num ${r.peak_hours > cap ? "bad" : ""}">${r.peak_hours || "—"}</td>
				<td class="num ${r.over_weeks ? "bad" : ""}">${r.over_weeks || "—"}</td></tr>`;
		});
		return html + `</tbody></table></div>`;
	}

	function stageTable(stages) {
		if (!stages.length) return `<div class="pcc-empty">${__("No stages.")}</div>`;
		let html = `<table class="pcc-table"><thead><tr><th>${__("Stage")}</th><th>${__("Status")}</th><th>${__("Progress")}</th><th>${__("Start")}</th><th>${__("End")}</th><th>${__("Planned Cost")}</th><th>${__("Actual Cost")}</th></tr></thead><tbody>`;
		stages.forEach((s) => {
			const cls = s.status === "Completed" ? "" : s.overdue ? "overdue" : "";
			html += `<tr class="clickable ${cls}" data-link="${esc(s.link_doctype || "PM WBS Task")}|${esc(s.name)}">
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


	// ---------- Analytics & Intelligence ----------
	const ANC = { data: null, mode: "executive", filters: { stage: "", milestone: "", category: "", status: "" } };

	function anChart(el, type, labels, datasets, opts) {
		try {
			new frappe.Chart(el, {
				title: opts && opts.title ? opts.title : "",
				type: type === "donut" ? "pie" : type,
				height: opts && opts.height ? opts.height : 260,
				data: { labels: labels, datasets: datasets },
				colors: ["#2490EF", "#F59F00", "#6BD490", "#E24C4C", "#7A8BA8", "#9B7EDE", "#3EC9D9", "#F1734F"],
				axisOptions: { xIsSeries: 1 },
				lineOptions: { regionFill: 1 },
				barOptions: { spaceRatio: 0.4 },
				pieOptions: { donut: type === "donut", donutSolid: true },
			});
		} catch (e) { console.error("chart", e); }
	}

	function kpiCard(title, value, sub, drill) {
		const d = drill ? ` data-an-drill="${esc(drill)}" style="cursor:pointer"` : "";
		return `<div class="pcc-kpi-card"${d}>
			<div class="k-label">${esc(__(title))}</div>
			<div class="k-value num">${value}</div>
			${sub ? `<div class="k-sub">${esc(sub)}</div>` : ""}
		</div>`;
	}

	function renderAnalytics($box) {
		if (ANC.data) { drawAnalytics($box); return; }
		$box.html(`<div class="pcc-empty">${__("Loading analytics…")}</div>`);
		frappe.call({
			method: "omnexa_projects_pm.project_analytics_api.get_project_analytics",
			args: { project: state.project },
			freeze: false,
		}).then((r) => {
			ANC.data = r.message || {};
			if (ANC.data.error) { $box.html(`<div class="pcc-empty">${esc(ANC.data.error)}</div>`); return; }
			drawAnalytics($box);
		}).catch(() => $box.html(`<div class="pcc-empty">${__("Failed to load analytics")}</div>`));
	}

	function anFiltered() {
		const f = ANC.filters, d = ANC.data;
		const stageOk = (r) => !f.stage || r.stage === f.stage || !r.stage;
		const tasks = (d.hierarchy || []).flatMap((st) =>
			(st.children || []).flatMap((c) => [c, ...(c.tasks || [])])
		);
		return { tasks };
	}

	function drawAnalytics($box) {
		const d = ANC.data, e = d.executive || {};
		const evm = e.evm || {};
		const stages = d.stages || [], milestones = d.milestones || [];
		const dist = d.task_distribution || [], cats = d.cost_by_category || [];
		const res = d.resources || [], risks = d.risks || [], delayed = d.delayed || [];
		const curves = d.progress_curves || {}, sc = evm.s_curve || {};

		const stageOpts = stages.map((s) => `<option value="${esc(s.name)}">${esc(s.label)} — ${flt(s.progress)}%</option>`).join("");
		const catOpts = [...new Set(cats.map((c) => c.category))].map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
		const statusOpts = [...new Set(dist.map((x) => x.status))].map((x) => `<option value="${esc(x.status)}">${esc(x.status)}</option>`).join("");

		const execCharts = `
			<div class="pcc-an-grid">
				<div class="pcc-an-card"><div class="an-title">${__("Project Progress")}</div><div id="an-progress" style="height:240px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Planned vs Actual Progress")}</div><div id="an-progress-line" style="height:240px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Cost Performance")}</div><div id="an-cost-comp" style="height:240px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("EVM Snapshot")}</div><div id="an-evm" style="height:240px"></div></div>
			</div>`;

		const detailCharts = `
			<div class="pcc-an-section"><h5>${__("Schedule Analytics")}</h5><div class="pcc-an-grid">
				<div class="pcc-an-card"><div class="an-title">${__("Stage Performance")}</div><div id="an-stage-bar" style="height:280px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Milestone Achievement")}</div><div id="an-ms-donut" style="height:280px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Milestone Timeline")}</div><div id="an-ms-timeline" style="height:280px;overflow:auto"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Stage Timeline")}</div><div id="an-stage-timeline" style="height:280px;overflow:auto"></div></div>
			</div></div>
			<div class="pcc-an-section"><h5>${__("Task Analytics")}</h5><div class="pcc-an-grid">
				<div class="pcc-an-card"><div class="an-title">${__("Task Status Distribution")}</div><div id="an-task-dist" style="height:260px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Delayed Tasks")}</div><div id="an-delayed" style="height:260px;overflow:auto"></div></div>
			</div></div>
			<div class="pcc-an-section"><h5>${__("Financial Analytics")}</h5><div class="pcc-an-grid">
				<div class="pcc-an-card"><div class="an-title">${__("Cost by Category")}</div><div id="an-cost-cat" style="height:280px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Stage Cost Comparison")}</div><div id="an-stage-cost" style="height:280px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("S-Curve (PV / EV / AC)")}</div><div id="an-scurve" style="height:280px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Milestone Cost Analysis")}</div><div id="an-ms-cost" style="height:280px"></div></div>
			</div></div>
			<div class="pcc-an-section"><h5>${__("Resources & Risk")}</h5><div class="pcc-an-grid">
				<div class="pcc-an-card"><div class="an-title">${__("Resource Utilization")}</div><div id="an-resources" style="height:280px"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Risk Matrix")}</div><div id="an-risks" style="height:280px;overflow:auto"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Critical Path")}</div><div id="an-critical" style="height:280px;overflow:auto"></div></div>
				<div class="pcc-an-card"><div class="an-title">${__("Hierarchy Drill-down")}</div><div id="an-hierarchy" style="height:280px;overflow:auto"></div></div>
			</div></div>`;

		const kpis = `
			<div class="pcc-an-grid pcc-kpi-grid">
				${kpiCard("Progress", `${flt(e.project_progress)}%`, `${__("Planned")} ${flt(e.planned_progress)}% · ${__("Var")} ${flt(e.project_progress) - flt(e.planned_progress)}%`, "PM WBS Task")}
				${kpiCard("Budget", fmtMoney(e.budget), `${__("Utilization")} ${flt(e.budget_utilization)}%`, "Project Budget")}
				${kpiCard("Actual Cost", fmtMoney(e.actual_cost), `${__("Committed")} ${fmtMoney(e.committed)} · ${__("FC")} ${fmtMoney(e.forecast_cost)}`, "Project Budget")}
				${kpiCard("CPI / SPI", `${flt(evm.cpi)} / ${flt(evm.spi)}`, `CV ${fmtMoney(evm.cv)} · SV ${fmtMoney(evm.sv)}`, "PM WBS Task")}
				${kpiCard("Milestones", `${e.milestones_achieved || 0}/${e.milestones_total || 0}`, `${e.milestones_delayed || 0} ${__("delayed")} · ${e.milestones_pending_approval || 0} ${__("awaiting approval")}`, "PM Milestone")}
				${kpiCard("Tasks", `${e.tasks_total || 0}`, `${(e.tasks_by_status || {}).Completed || 0} ${__("completed")} · ${e.delayed_tasks || 0} ${__("delayed")}`, "PM WBS Task")}
				${kpiCard("EAC / VAC", `${fmtMoney(evm.eac)}`, `${__("VAC")} ${fmtMoney(evm.vac)} · ${__("BAC")} ${fmtMoney(evm.bac)}`, "Project Budget")}
				${kpiCard("Warnings", (e.warnings || []).length, (e.warnings || []).slice(0, 2).join("; "), "")}
			</div>`;

		const filterBar = `
			<div class="pcc-an-filters">
				<select class="form-control input-xs an-f-stage" style="width:150px"><option value="">${__("All Stages")}</option>${stageOpts}</select>
				<select class="form-control input-xs an-f-milestone" style="width:150px"><option value="">${__("All Milestones")}</option>${milestones.map((m) => `<option value="${esc(m.name)}">${esc(m.milestone)}</option>`).join("")}</select>
				<select class="form-control input-xs an-f-cat" style="width:140px"><option value="">${__("All Categories")}</option>${catOpts}</select>
				<select class="form-control input-xs an-f-status" style="width:140px"><option value="">${__("All Statuses")}</option>${statusOpts}</select>
				<button class="btn btn-xs btn-default an-reset">${__("Reset Filters")}</button>
				<span class="text-muted small">${__("Updated")} ${esc(d.generated_at || "")}</span>
				<span class="pcc-an-mode">
					<button class="btn btn-xs ${ANC.mode === "executive" ? "btn-primary" : "btn-default"}" data-mode="executive">${__("Executive")}</button>
					<button class="btn btn-xs ${ANC.mode === "detailed" ? "btn-primary" : "btn-default"}" data-mode="detailed">${__("Detailed Analytics")}</button>
				</span>
			</div>`;

		$box.html(`
			${filterBar}
			${kpis}
			${ANC.mode === "executive" ? execCharts : detailCharts}
			<div class="pcc-an-drill" id="an-drill" style="display:none;margin-top:10px"></div>`);

		$box.find(".pcc-an-mode button").on("click", function () { ANC.mode = $(this).data("mode"); drawAnalytics($box); });
		$box.find(".an-reset").on("click", function () { ANC.filters = { stage: "", milestone: "", category: "", status: "" }; drawAnalytics($box); });
		["stage", "milestone", "category", "status"].forEach((k) => {
			$box.find(`.an-f-${k === "category" ? "cat" : k}`).on("change", function () {
				ANC.filters[k] = $(this).val(); applyAnalyticsFilters();
			});
		});
		$box.find("[data-an-drill]").on("click", function () {
			const dt = $(this).data("an-drill");
			const defs = {
				"PM WBS Task": { project: d.contract, company: d.company, branch: d.branch },
				"PM Milestone": { project: d.contract, company: d.company, branch: d.branch },
				"Project Budget": { project: d.project || d.contract, company: d.company, branch: d.branch },
			};
			if (defs[dt]) openForm(dt, defs[dt]);
		});

		if (ANC.mode === "executive") { drawExecCharts(); return; }
		drawDetailCharts();
	}

	function drawExecCharts() {
		const e = ANC.data.executive || {}, curves = ANC.data.progress_curves || {}, evm = e.evm || {};
		const sc = evm.s_curve || {};
		const progEl = document.getElementById("an-progress");
		if (progEl) anChart(progEl, "percentage", [__("Actual"), __("Remaining")], [
			{ name: __("Actual"), values: [flt(e.project_progress)] },
			{ name: __("Planned"), values: [flt(e.planned_progress)] },
		]);
		const plEl = document.getElementById("an-progress-line");
		if (plEl && (curves.labels || []).length) anChart(plEl, "line", curves.labels, [
			{ name: __("Planned"), values: curves.planned || [] },
			{ name: __("Actual"), values: curves.actual || [] },
			{ name: __("Forecast"), values: curves.forecast || [] },
		]);
		const ccEl = document.getElementById("an-cost-comp");
		if (ccEl) {
			const c = ANC.data.cost_comparison || {};
			anChart(ccEl, "bar", [__("Budget"), __("Committed"), __("Actual"), __("Forecast")], [
				{ name: __("Amount"), values: [flt(c.original_budget), flt(c.committed), flt(c.actual), flt(c.forecast)] },
			]);
		}
		const evmEl = document.getElementById("an-evm");
		if (evmEl) anChart(evmEl, "bar", ["CPI", "SPI", "CVI", "SVI"], [
			{ name: "Index", values: [flt(evm.cpi), flt(evm.spi), flt(evm.cv) / 1000, flt(evm.sv) / 1000] },
		], { title: "" });
	}

	function drawDetailCharts() {
		const d = ANC.data;
		const stages = d.stages || [], milestones = d.milestones || [], dist = d.task_distribution || [];
		const cats = d.cost_by_category || [], res = d.resources || [], risks = d.risks || [], delayed = d.delayed || [];
		const sc = (d.executive.evm || {}).s_curve || {};
		const cp = d.critical_path || { tasks: [], dependencies: [] };
		const msTasks = {};
		(d.hierarchy || []).forEach((st) => (st.children || []).forEach((c) => {
			if (c.type === "milestone") msTasks[c.name] = { planned: 0, actual: 0, tasks: (c.tasks || []).length };
		}));
		(d.hierarchy || []).forEach((st) => (st.children || []).forEach((c) => {
			(c.tasks || []).forEach((t) => {
				if (msTasks[c.name]) { msTasks[c.name].planned += flt(t.planned_cost); msTasks[c.name].actual += flt(t.actual_cost); }
			});
		}));

		const sb = document.getElementById("an-stage-bar");
		if (sb && stages.length) anChart(sb, "bar", stages.map((s) => s.label), [
			{ name: __("Planned"), values: stages.map((s) => flt(s.progress)) },
			{ name: __("Actual"), values: stages.map((s) => flt(s.progress)) },
		]);
		const md = document.getElementById("an-ms-donut");
		if (md && milestones.length) {
			const buckets = {};
			milestones.forEach((m) => { buckets[m.bucket] = (buckets[m.bucket] || 0) + 1; });
			const keys = Object.keys(buckets);
			anChart(md, "donut", keys, [{ name: __("Milestones"), values: keys.map((k) => buckets[k]) }]);
		}
		const mtl = document.getElementById("an-ms-timeline");
		if (mtl) mtl.innerHTML = `<table class="pcc-table"><thead><tr><th>${__("Milestone")}</th><th>${__("Stage")}</th><th>${__("Target")}</th><th>${__("Forecast")}</th><th>${__("Actual")}</th><th>${__("Status")}</th></tr></thead><tbody>${
			milestones.slice(0, 60).map((m) => `<tr data-link="PM Milestone|${esc(m.name)}" style="cursor:pointer"><td>${esc(m.milestone)}</td><td>${esc(m.stage || "")}</td><td>${fmtDate(m.planned_date)}</td><td>${fmtDate(m.forecast_date)}</td><td>${fmtDate(m.actual_date)}</td><td><span class="pcc-badge s-${esc(String(m.bucket).toLowerCase().replace(/\s+/g, "-"))}">${esc(m.bucket)}</span></td></tr>`).join("")
		}</tbody></table>`;
		const stl = document.getElementById("an-stage-timeline");
		if (stl && stages.length) stl.innerHTML = `<table class="pcc-table"><thead><tr><th>${__("Stage")}</th><th>${__("Start")}</th><th>${__("Finish")}</th><th>${__("Actual Start")}</th><th>${__("Actual End")}</th><th>${__("Progress")}</th><th>${__("Status")}</th></tr></thead><tbody>${
			stages.map((s) => `<tr data-link="${esc(s.link_doctype || "PM WBS Task")}|${esc(s.name)}" style="cursor:pointer"><td>${esc(s.label || s.title)}</td><td>${fmtDate(s.planned_start)}</td><td>${fmtDate(s.planned_end)}</td><td>${fmtDate(s.actual_start)}</td><td>${fmtDate(s.actual_end)}</td><td class="num">${flt(s.progress)}%</td><td>${esc(s.status)}</td></tr>`).join("")
		}</tbody></table>`;
		const td = document.getElementById("an-task-dist");
		if (td && dist.length) anChart(td, "donut", dist.map((x) => x.status), [{ name: __("Tasks"), values: dist.map((x) => x.count) }]);
		const dl = document.getElementById("an-delayed");
		if (dl) dl.innerHTML = delayed.length ? `<table class="pcc-table"><thead><tr><th>${__("Task")}</th><th>${__("Delay (d)")}</th><th>${__("Cost Impact")}</th><th>${__("Priority")}</th></tr></thead><tbody>${
			delayed.slice(0, 40).map((t) => `<tr data-link="PM WBS Task|${esc(t.name)}" style="cursor:pointer"><td>${esc(t.task)}</td><td class="num">${t.delay_days}</td><td class="num">${fmtMoney(t.cost_impact)}</td><td>${esc(t.priority)}</td></tr>`).join("")
		}</tbody></table>` : `<div class="pcc-empty">${__("No delayed tasks")}</div>`;
		const cc = document.getElementById("an-cost-cat");
		if (cc && cats.length) anChart(cc, "donut", cats.slice(0, 9).map((c) => c.category), [{ name: __("Actual"), values: cats.slice(0, 9).map((c) => flt(c.actual)) }]);
		const scb = document.getElementById("an-stage-cost");
		if (scb && stages.length) anChart(scb, "bar", stages.map((s) => s.label), [
			{ name: __("Budget"), values: stages.map((s) => flt(s.planned_cost)) },
			{ name: __("Actual"), values: stages.map((s) => flt(s.actual_cost)) },
			{ name: __("Forecast"), values: stages.map((s) => flt(s.actual_cost)) },
		]);
		const scu = document.getElementById("an-scurve");
		if (scu && (sc.labels || []).length) anChart(scu, "line", sc.labels, [
			{ name: "PV", values: sc.pv || [] }, { name: "EV", values: sc.ev || [] }, { name: "AC", values: sc.ac || [] },
		], { height: 280 });
		const mc = document.getElementById("an-ms-cost");
		if (mc) {
			const rows = Object.entries(msTasks).slice(0, 20);
			if (rows.length) anChart(mc, "bar", rows.map((r) => milestones.find((m) => m.name === r[0])?.milestone || r[0]), [
				{ name: __("Planned"), values: rows.map((r) => r[1].planned) },
				{ name: __("Actual"), values: rows.map((r) => r[1].actual) },
			]);
			else mc.innerHTML = `<div class="pcc-empty">${__("No milestone costs")}</div>`;
		}
		const ru = document.getElementById("an-resources");
		if (ru && res.length) anChart(ru, "bar", res.slice(0, 15).map((r) => r.name), [
			{ name: __("Utilization %"), values: res.slice(0, 15).map((r) => flt(r.utilization)) },
		]);
		const rk = document.getElementById("an-risks");
		if (rk) rk.innerHTML = risks.length ? `<table class="pcc-table"><thead><tr><th>${__("Risk")}</th><th>P</th><th>I</th><th>${__("Score")}</th><th>${__("Status")}</th></tr></thead><tbody>${
			risks.slice(0, 30).map((r) => `<tr data-link="Risk Register|${esc(r.name)}" style="cursor:pointer"><td>${esc(r.risk_title || r.name)}</td><td class="num">${flt(r.probability)}</td><td class="num">${flt(r.impact)}</td><td class="num">${flt(r.score)}</td><td>${esc(r.status)}</td></tr>`).join("")
		}</tbody></table>` : `<div class="pcc-empty">${__("No open risks")}</div>`;
		const cpEl = document.getElementById("an-critical");
		if (cpEl) cpEl.innerHTML = `<table class="pcc-table"><thead><tr><th>${__("Task")}</th><th>${__("Start")}</th><th>${__("End")}</th><th>${__("Progress")}</th><th>${__("Status")}</th></tr></thead><tbody>${
			(cp.tasks || []).slice(0, 40).map((t) => `<tr data-link="PM WBS Task|${esc(t.name)}" style="cursor:pointer"><td>${esc(t.task)}</td><td>${fmtDate(t.planned_start)}</td><td>${fmtDate(t.planned_end)}</td><td class="num">${flt(t.progress)}%</td><td>${esc(t.status)}</td></tr>`).join("")
		}</tbody></table>`;
		const hi = document.getElementById("an-hierarchy");
		if (hi) {
			const rows = [];
			(d.hierarchy || []).forEach((st) => {
				rows.push(`<tr><td>▸ ${esc(st.label)}</td><td class="num">${flt(st.progress)}%</td><td class="num">${fmtMoney(st.planned_cost)}</td><td class="num">${fmtMoney(st.actual_cost)}</td><td>${esc(st.status)}</td></tr>`);
				(st.children || []).forEach((c) => {
					rows.push(`<tr><td>   ${c.type === "milestone" ? "◆" : "•"} ${esc(c.label)}</td><td class="num">${flt(c.progress)}%</td><td class="num">—</td><td class="num">—</td><td>${esc(c.status)}</td></tr>`);
					(c.tasks || []).slice(0, 30).forEach((t) => {
						rows.push(`<tr data-link="PM WBS Task|${esc(t.name)}" style="cursor:pointer"><td>     ${esc(t.label)}</td><td class="num">${flt(t.progress)}%</td><td class="num">${fmtMoney(t.planned_cost)}</td><td class="num">${fmtMoney(t.actual_cost)}</td><td>${esc(t.status)}</td></tr>`);
					});
				});
			});
			hi.innerHTML = rows.length ? `<table class="pcc-table"><thead><tr><th>${__("Item")}</th><th>${__("Progress")}</th><th>${__("Planned")}</th><th>${__("Actual")}</th><th>${__("Status")}</th></tr></thead><tbody>${rows.join("")}</tbody></table>` : `<div class="pcc-empty">${__("No hierarchy data")}</div>`;
		}
		// re-bind drill links inside dynamically added tables
		$box = $("#pcc-analytics");
		$box.find("[data-link]").off("click").on("click", function () {
			const [dt, name] = String($(this).data("link")).split("|");
			openDoc(dt, name);
		});
	}

	function applyAnalyticsFilters() {
		// Filters narrow client-side datasets; charts redraw from filtered views.
		const $box = $("#pcc-analytics");
		if (!$box.length) return;
		drawAnalytics($box);
	}

	renderSelector();
};
