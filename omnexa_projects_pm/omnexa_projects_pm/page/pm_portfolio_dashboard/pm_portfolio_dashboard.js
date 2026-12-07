frappe.pages["pm-portfolio-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("PM Portfolio Dashboard"),
		single_column: true,
	});

	const $root = $(`
		<div class="pm-portfolio-page">
			<div class="row mb-3 align-items-center">
				<div class="col-md-4 company-field"></div>
				<div class="col-md-4 branch-field"></div>
				<div class="col-md-4 text-right">
					<div class="btn-group pm-zoom-group" role="group">
						<button class="btn btn-default btn-zoom-out" title="${__("Zoom out")}">A−</button>
						<button class="btn btn-default btn-zoom-reset" title="${__("Reset zoom")}">100%</button>
						<button class="btn btn-default btn-zoom-in" title="${__("Zoom in")}">A+</button>
					</div>
					<button class="btn btn-default btn-print ml-2"><i class="fa fa-print"></i> ${__("Print")}</button>
					<button class="btn btn-primary btn-refresh ml-2">${__("Refresh")}</button>
				</div>
			</div>
			<div class="pm-portfolio-zoom">
				<div class="kpi-row row mb-4"></div>
				<div class="compliance-row mb-3"></div>
				<div class="contracts-table"></div>
			</div>
		</div>
	`).appendTo(page.main);

	let zoomLevel = 1;
	function applyZoom() {
		$root.find(".pm-portfolio-zoom").css("zoom", zoomLevel);
		$root.find(".btn-zoom-reset").text(Math.round(zoomLevel * 100) + "%");
	}
	$root.find(".btn-zoom-in").on("click", () => { zoomLevel = Math.min(2, +(zoomLevel + 0.1).toFixed(2)); applyZoom(); });
	$root.find(".btn-zoom-out").on("click", () => { zoomLevel = Math.max(0.5, +(zoomLevel - 0.1).toFixed(2)); applyZoom(); });
	$root.find(".btn-zoom-reset").on("click", () => { zoomLevel = 1; applyZoom(); });
	$root.find(".btn-print").on("click", printDashboard);

	const company = frappe.ui.form.make_control({
		parent: $root.find(".company-field"),
		df: { fieldtype: "Link", options: "Company", label: __("Company"), reqd: 1 },
		render_input: true,
	});
	{ const _sc = window.omnexa_core && omnexa_core.view_scope ? omnexa_core.view_scope.get() : {}; if (_sc.company) { company.set_value(_sc.company); company.df.read_only = 1; company.refresh(); } }
	const branch = frappe.ui.form.make_control({
		parent: $root.find(".branch-field"),
		df: { fieldtype: "Link", options: "Branch", label: __("Branch") },
		render_input: true,
	});
	{ const _sc = window.omnexa_core && omnexa_core.view_scope ? omnexa_core.view_scope.get() : {}; const _b = _sc.branch || ""; if (_b) { branch.set_value(_b); branch.df.read_only = 1; branch.refresh(); } }

	frappe.call({
		method: "omnexa_projects_pm.portfolio_api.get_default_company",
		freeze: false,
		callback(r) {
			const name = r.message && r.message.company;
			if (name) {
				company.set_value(name);
				load();
			}
		},
	});

	function load() {
		const c = company.get_value();
		if (!c) return;
		frappe.call({
			method: "omnexa_projects_pm.portfolio_api.get_portfolio_dashboard",
			args: { company: c, branch: branch.get_value() },
			freeze: true,
			callback(r) {
				render(r.message || {});
			},
		});
		frappe.call({
			method: "omnexa_projects_pm.pm_compliance.get_pm_compliance_score",
			callback(r) {
				const d = r.message || {};
				$root.find(".compliance-row").html(
					`<p class="text-muted">${__("PM Compliance (ISO 21500 / PMBOK)")}: <b>${d.weighted_score || 0} / 5.00</b></p>`
				);
			},
		});
	}

	function printDashboard() {
		const companyName = company.get_value() || "";
		const branchName = branch.get_value() || "";
		const stamp = frappe.datetime.str_to_user(frappe.datetime.get_datetime_as_string());
		const content = $root.find(".pm-portfolio-zoom").html() || "";
		const win = window.open("", "_blank", "width=960,height=720");
		if (!win) {
			frappe.msgprint({ title: __("Print"), message: __("Popup blocked — please allow popups to print."), indicator: "orange" });
			return;
		}
		win.document.write(`<!doctype html><html><head><meta charset="utf-8">
<title>${frappe.utils.escape_html(__("PM Portfolio Dashboard"))}</title>
<style>
	* { box-sizing: border-box; }
	body { font-family: "Segoe UI", Tahoma, Arial, sans-serif; color: #1a1a1a; margin: 24px; font-size: 12px; }
	.doc-head { border-bottom: 3px solid #0f2744; padding-bottom: 10px; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: flex-end; }
	.doc-head h1 { font-size: 20px; margin: 0; color: #0f2744; }
	.doc-head .meta { text-align: right; font-size: 11px; color: #555; }
	.kpi-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px !important; }
	.kpi-row > div { flex: 1 1 12%; min-width: 90px; }
	.card { border-radius: 8px; padding: 10px; text-align: center; color: #fff !important; }
	.card h4 { margin: 0; font-size: 20px; }
	.card small { font-size: 10px; text-transform: uppercase; letter-spacing: .04em; }
	.bg-primary { background: #0f2744 !important; } .bg-success { background: #198754 !important; }
	.bg-info { background: #0dcaf0 !important; } .bg-warning { background: #ffc107 !important; color: #212529 !important; }
	.bg-danger { background: #dc3545 !important; } .bg-secondary { background: #6c757d !important; }
	.compliance-row p { margin: 6px 0; }
	table { width: 100%; border-collapse: collapse; margin-top: 8px; }
	th, td { border: 1px solid #ccc; padding: 5px 8px; text-align: left; font-size: 11px; }
	th { background: #f1f3f5; }
	a { color: #0b5ed7; text-decoration: none; }
	@media print { body { margin: 12mm; } .doc-head { page-break-after: avoid; } }
</style></head><body>
<div class="doc-head">
	<h1>${frappe.utils.escape_html(__("PM Portfolio Dashboard"))}</h1>
	<div class="meta">
		<div><b>${frappe.utils.escape_html(__("Company"))}:</b> ${frappe.utils.escape_html(companyName)}</div>
		<div><b>${frappe.utils.escape_html(__("Branch"))}:</b> ${frappe.utils.escape_html(branchName || "—")}</div>
		<div><b>${frappe.utils.escape_html("Printed")}:</b> ${frappe.utils.escape_html(stamp)}</div>
	</div>
</div>
<div class="doc-body">${content}</div>
<script>window.onload = function () { setTimeout(function () { window.print(); }, 300); }<\/script>
</body></html>`);
		win.document.close();
	}

	function render(data) {
		const cards = [
			[data.contract_count, __("Projects"), "primary"],
			[data.portfolio_spi, __("Portfolio SPI"), "success"],
			[data.on_track_contracts, __("On Track"), "info"],
			[data.at_risk_contracts, __("At Risk"), "warning"],
			[data.delayed_contracts, __("Delayed"), "danger"],
			[data.open_change_requests, __("Open Changes"), "secondary"],
		];
		let html = "";
		cards.forEach(([val, label, color]) => {
			html += `<div class="col-md-2"><div class="card bg-${color} text-white p-3 text-center"><h4>${val ?? 0}</h4><small>${label}</small></div></div>`;
		});
		$root.find(".kpi-row").html(html);

		const rows = data.contracts || [];
		let tbl = `<table class="table table-bordered table-sm"><thead><tr>
			<th>${__("Project")}</th><th>${__("Status")}</th><th>${__("BAC")}</th>
			<th>SPI</th><th>CPI</th><th>${__("Schedule")}</th><th>${__("Cost")}</th></tr></thead><tbody>`;
		rows.forEach((row) => {
			tbl += `<tr>
				<td><a href="/app/project-contract/${row.name}">${frappe.utils.escape_html(row.title || row.name)}</a></td>
				<td>${row.status || ""}</td>
				<td>${frappe.format(row.bac || 0, { fieldtype: "Currency" })}</td>
				<td>${row.spi ?? ""}</td>
				<td>${row.cpi ?? ""}</td>
				<td>${row.schedule_health || ""}</td>
				<td>${row.cost_health || ""}</td>
			</tr>`;
		});
		tbl += "</tbody></table>";
		$root.find(".contracts-table").html(tbl);
	}

	$root.find(".btn-refresh").on("click", load);
	company.$input.on("change", load);
	branch.$input.on("change", load);
};
