frappe.provide("omnexa_projects_pm");

// Frappe 15 removed frappe.utils.cint — polyfill so every row handler works.
if (!frappe.utils.cint) {
	frappe.utils.cint = function (v) { return parseInt(v, 10) || 0; };
}

/**
 * Generic Project Wizard — omnexa_projects_pm
 * Visual/UX pattern cloned from the Construction Project Wizard;
 * fully independent: targets core `Project` + `PM Project Stage`.
 */
omnexa_projects_pm.ProjectWizard = class ProjectWizard {
	constructor(page) {
		this.page = page;
		this.step = 1;
		this.total_steps = 15;
		this.setup_name = frappe.utils.get_query_params().setup || null;
		this.setup = null;
		this.payload = {};
		this.ctx = null;
		this.template = null;
		this._busy = false;
		this._wizard_loaded = false;
		this._save_seq = 0;
		this.step_icons = [
			"fa-clone", "fa-id-card", "fa-file-text", "fa-bullseye", "fa-sliders", "fa-users",
			"fa-tasks", "fa-user-md", "fa-truck", "fa-cubes", "fa-money",
			"fa-paperclip", "fa-calendar", "fa-shield", "fa-check-circle",
		];
		this.make_layout();
		this.can_delete = this._can_delete();
		this._apply_delete_lock();
		this.render_loading_skeleton();
		this._bind_error_trap();
		this.load();
	}

	// Accountants (finance users without a manager/PM role) must not be able
	// to delete anything inside the wizard. Destructive actions stay limited
	// to manager/admin/PM roles — same convention as the Accounting workspace.
	_can_delete() {
		const DELETE_ROLES = [
			"System Manager", "Administrator", "Company Admin",
			"Accounts Manager", "Finance Manager", "Project Manager",
			"Projects Manager", "Projects User", "PM User",
			"Construction Commercial Manager", "Engineering Manager",
			"HR Manager",
		];
		const roles = frappe.user_roles
			|| (frappe.boot && frappe.boot.user && frappe.boot.user.roles)
			|| [];
		return DELETE_ROLES.some((r) => roles.indexOf(r) !== -1);
	}

	// Hide every delete/trash control for non-privileged users. All wizard
	// delete buttons carry .btn-danger (or a *-del class); the rule is
	// descendant-scoped so it also covers rows added dynamically later.
	_apply_delete_lock() {
		if (this.can_delete) return;
		if (!document.getElementById("pm-wizard-no-delete-css")) {
			const st = document.createElement("style");
			st.id = "pm-wizard-no-delete-css";
			st.textContent =
				".pm-wizard.wz-no-delete .btn-danger{display:none!important;}" +
				".pm-wizard.wz-no-delete button[class$='-del']{display:none!important;}";
			document.head.appendChild(st);
		}
		this.wrapper.addClass("wz-no-delete");
	}

	// report uncaught client errors to Error Log — silent JS failures are
	// otherwise invisible to support.
	_bind_error_trap() {
		if (this._error_trap_bound) return;
		this._error_trap_bound = true;
		window.addEventListener("error", (e) => {
			try {
				frappe.call({
					method: "omnexa_projects_pm.wizard.wizard_api.log_js_error",
					args: {
						step: this.step || 0,
						message: String((e && e.message) || ""),
						stack: String((e && e.error && e.error.stack) || "").slice(0, 3000),
					},
				});
			} catch (err) { /* never break the page for telemetry */ }
		});
	}

	// ── i18n helper (falls back to key) ──────────────────────────────────
	t(key) {
		const dict = (window.omnexa_projects_pm && omnexa_projects_pm.i18n_dict) || {};
		const lang = (frappe.boot && frappe.boot.lang) || "en";
		return dict[lang] && dict[lang][key] ? dict[lang][key] : key;
	}

	money(v) {
		const cur = this.setup && this.setup.currency;
		try { return format_currency(v, cur); } catch (e) { return v; }
	}

	server_error_message(r, fallback) {
		if (r && typeof r.message === "string" && r.message.trim()) return r.message;
		if (r && r._server_messages) {
			try {
				for (const row of JSON.parse(r._server_messages)) {
					const p = typeof row === "string" ? JSON.parse(row) : row;
					if (p && p.message) return p.message;
				}
			} catch (e) { /* ignore */ }
		}
		return fallback;
	}

	lookup_label(r) {
		if (!r) return "";
		const base = r.customer_name || r.supplier_name || r.employee_name || r.full_name
			|| r.party_name_en || r.company_name || r.branch_name || r.activity_name_en || r.activity_name_ar
			|| r.template_name || r.name || "";
		// Counterparties display as "Name — Code" so the raw document ID
		// (autoname hash) never shows in pickers.  customer_code/supplier_code
		// series are shared across companies (CUST-000001 exists under both
		// MH-CUST-* and SM-CUST-*), so the unique docname is shown instead —
		// it is itself a readable per-company code (MH-CUST-000007).
		const code = r.customer_code || r.supplier_code || "";
		// prefer the docname when it is itself a readable series code
		// (MH-CUST-000007); fall back to the shared code otherwise.
		const uid = code ? ((r.name && r.name.includes("-")) ? r.name : code) : "";
		return uid ? `${base} — ${uid}` : base;
	}

	lookup_label_for(key, name) {
		if (!name) return "";
		const rows = ((this.ctx && this.ctx.lookups) || {})[key] || [];
		const hit = rows.find((r) => r.name === name);
		return hit ? this.lookup_label(hit) : name;
	}

	render_loading_skeleton() {
		this.body.html(`<div class="wizard-loading"><div class="wz-spinner"></div>
			<p class="text-muted mb-0">${this.t("Loading wizard...")}</p></div>`);
	}

	step_meta(n) {
		const steps = this.ctx && this.ctx.steps ? this.ctx.steps : [];
		const meta = steps[n - 1] || {};
		return { icon: this.step_icons[n - 1] || "fa-circle", title: meta.title || `Step ${n}` };
	}

	set_step_body(html, opts = {}) {
		const meta = this.step_meta(this.step);
		this.body.html(`
			<div class="wizard-step-card">
				<div class="wizard-step-card-head">
					<h3><i class="fa ${meta.icon} text-muted mr-2"></i> ${this.t(meta.title)}</h3>
				</div>
				<div class="wizard-step-card-body">${html}</div>
			</div>`);
	}

	// ── layout ───────────────────────────────────────────────────────────
	make_layout() {
		this.wrapper = $(`<div class="pm-wizard"></div>`).appendTo(this.page.main);
		const lang = (frappe.boot && frappe.boot.lang) || "en";
		this.wrapper.toggleClass("wizard-rtl", lang === "ar").attr("dir", lang === "ar" ? "rtl" : "ltr");
		this.wrapper.append(`
			<div class="wizard-hero">
				<div class="wizard-hero-text">
					<h2 class="wizard-hero-title">${this.t("Project Wizard")}</h2>
					<p class="wizard-hero-sub">${this.t("Guided setup for any project — template-driven")}</p>
					<span class="hero-draft wizard-hero-draft" style="display:none"></span>
				</div>
			</div>`);
		this.context_strip = $(`<div class="wizard-context-strip"></div>`).appendTo(this.wrapper);
		this.steps_bar = $(`<div class="wizard-progress"><div class="wizard-progress-track"></div></div>`).appendTo(this.wrapper);
		this.progress_track = this.steps_bar.find(".wizard-progress-track");
		this.body = $(`<div class="wizard-body"></div>`).appendTo(this.wrapper);
		this.footer_bar = $(`
			<div class="wizard-footer-bar">
				<div class="footer-left">
					<button type="button" class="btn btn-default btn-lg wizard-btn-prev">${this.t("Previous")}</button>
				</div>
				<div class="footer-step-hint"></div>
				<div class="footer-right">
					<button type="button" class="btn btn-primary btn-lg wizard-btn-next">${this.t("Next")} →</button>
					<button type="button" class="btn btn-success btn-lg wizard-btn-generate">${this.t("Generate Project")}</button>
				</div>
			</div>`).appendTo(this.wrapper);
		this.$footer_hint = this.footer_bar.find(".footer-step-hint");
		this.$btn_prev = this.footer_bar.find(".wizard-btn-prev");
		this.$btn_next = this.footer_bar.find(".wizard-btn-next");
		this.$btn_generate = this.footer_bar.find(".wizard-btn-generate");
		this.$btn_prev.on("click", () => this.prev());
		this.$btn_next.on("click", () => this.next());
		this.$btn_generate.on("click", () => this.generate());
		this.btn_save = this.page.add_inner_button(this.t("Save Draft"), () => this.save_draft(), this.t("Actions"));
		if (this.page.btn_primary) this.page.btn_primary.hide();
	}

	// ── data loading ─────────────────────────────────────────────────────
	load() {
		this.set_busy(true, this.t("Loading wizard..."));
		frappe.call({
			method: "omnexa_projects_pm.wizard.wizard_api.get_wizard_context",
			args: { setup_name: this.setup_name || null },
			callback: (r) => this.handle_load(r),
			error: (r) => { this.set_busy(false); this.render_load_error(r); },
		});
	}

	handle_load(r) {
		this.set_busy(false);
		const p = r.message;
		if (!p) { this.render_load_error(r); return; }
		this.ctx = p;
		this.payload = p.payload || {};
		this.setup = p.setup || null;
		if (this.setup) {
			this.setup_name = this.setup.name;
			this.step = Math.min(this.total_steps, Math.max(1, cint(this.setup.wizard_step) || 1));
			if (this.setup.template) this.template = this.find_template(this.setup.template);
			const draft = this.wrapper.find(".wizard-hero-draft");
			if (draft) draft.text(this.setup_name).show();
		}
		this.render_context_strip();
		this.render_steps_bar();
		this._wizard_loaded = true;
		this._clear_incompatible_links();
		this.render_step();
	}

	find_template(name) {
		return (this.ctx.templates || []).find((t) => t.name === name) || null;
	}

	render_load_error(r) {
		this.set_step_body(`
			<div class="alert alert-danger">
				${this.t("Could not load the wizard.")} ${this.server_error_message(r, "")}
			</div>
			<button class="btn btn-default" onclick="location.reload()">${this.t("Retry")}</button>`);
	}

	set_busy(busy, msg) {
		this._busy = busy;
		if (msg) frappe.show_alert({ message: msg, indicator: "blue" });
		if (this.$btn_next) this.$btn_next.prop("disabled", busy);
		if (this.$btn_prev) this.$btn_prev.prop("disabled", busy);
		if (this.$btn_generate) this.$btn_generate.prop("disabled", busy);
	}

	// ── context strip (company/branch/activity) ──────────────────────────
	_branch_rows(co) {
		const lookups = (this.ctx && this.ctx.lookups) || {};
		co = co !== undefined ? co : this._current_company();
		return (lookups.branches || []).filter((r) => !co || !r.company || r.company === co);
	}

	_activity_rows(br) {
		const lookups = (this.ctx && this.ctx.lookups) || {};
		br = br !== undefined ? br : this._current_branch();
		const assigned = new Set(
			(lookups.branch_activities || [])
				.filter((r) => !br || r.branch === br)
				.map((r) => r.activity)
		);
		// branch with no assignments → unmanaged → all activities allowed
		const brHasAny = (lookups.branch_activities || []).some((r) => r.branch === br);
		return (lookups.activities || []).filter((r) =>
			!br || !brHasAny || assigned.has(r.name));
	}

	render_context_strip() {
		if (!this.context_strip) return;
		const s = this.setup || {};
		const opts = (rows, cur) => (rows || []).map((r) =>
			`<option value="${r.name}" ${r.name === cur ? "selected" : ""}>${frappe.utils.escape_html(this.lookup_label(r))}</option>`).join("");
		this.context_strip.html(`
			<div class="wizard-context-bar">
				<div class="wizard-context-field">
					<label class="wizard-context-label">${this.t("Company")}</label>
					<select class="form-control ctx-company">${opts((this.ctx.lookups || {}).companies, s.company)}</select>
				</div>
				<div class="wizard-context-field">
					<label class="wizard-context-label">${this.t("Branch")}</label>
					<select class="form-control ctx-branch"><option value="">—</option>${opts(this._branch_rows(s.company), s.branch)}</select>
				</div>
				<div class="wizard-context-field">
					<label class="wizard-context-label">${this.t("Activity")}</label>
					<select class="form-control ctx-activity"><option value="">—</option>${opts(this._activity_rows(s.branch), s.activity)}</select>
				</div>
				${s.name ? `<div class="wizard-context-chips"><span class="wizard-chip"><i class="fa fa-file-text-o"></i> <strong>${frappe.utils.escape_html(s.name)}</strong></span></div>` : ""}
			</div>`);
		this.context_strip.find(".ctx-company").on("change", (e) => {
			const co = e.target.value;
			const br = this._current_branch();
			const brOk = this._branch_rows().some((r) => r.name === br);
			this.patch_setup({ company: co, branch: brOk ? br : "" });
			this.render_context_strip();
			this._clear_incompatible_links();
			if (this._wizard_loaded) this.render_step();
		});
		this.context_strip.find(".ctx-branch").on("change", (e) => {
			this.patch_setup({ branch: e.target.value });
			this.render_context_strip();
			this._clear_incompatible_links();
			if (this._wizard_loaded) this.render_step();
		});
		this.context_strip.find(".ctx-activity").on("change", (e) => {
			this.patch_setup({ activity: e.target.value });
			this._clear_incompatible_links();
			if (this._wizard_loaded) this.render_step();
		});
	}

	// drop link selections that contradict the chosen company/branch/activity
	_clear_incompatible_links() {
		const lookups = (this.ctx && this.ctx.lookups) || {};
		const act = this._current_activity();
		const br = this._current_branch();
		const co = this._current_company();
		const ok = (key, name) => {
			if (!name) return true;
			const row = (lookups[key] || []).find((r) => r.name === name);
			if (!row) return true;
			// same coherence the backend enforces: dynamic-activity tags must
			// match; counterparties must also belong to the selected company.
			if (!this._activity_tag_ok(row.activity, act)) return false;
			if ((this._is_counterparty_key(key) || key === "cost_centers") && row.company && co && row.company !== co) return false;
			return true;
		};
		const basics = this.fields_data("basics");
		let basicsChanged = false;
		if (basics.customer && !ok("customers", basics.customer)) { basics.customer = ""; basicsChanged = true; }
		if (basics.cost_center && !ok("cost_centers", basics.cost_center)) { basics.cost_center = ""; basicsChanged = true; }
		if (this.setup && this.setup.customer && !ok("customers", this.setup.customer)) {
			this.setup.customer = "";
			basicsChanged = true;
			this.patch_setup({ customer: "" });
		}
		const clearRow = (sec, list, field, key) => {
			const data = this.section_data(sec);
			(data[list] || []).forEach((r) => {
				if (r && r[field] && !ok(key, r[field])) r[field] = "";
			});
		};
		// parties may hold customers/suppliers/employees — check by party_type
		const pdata = this.section_data("parties");
		(pdata.parties || []).forEach((r) => {
			if (!r || !r.party) return;
			const key = {
				Customer: "customers", Supplier: "suppliers", Employee: "employees",
				Subcontractor: "subcontractors", Contractor: "contractors",
				Consultant: "suppliers", Government: "suppliers",
			}[r.party_type];
			if (key && !ok(key, r.party)) r.party = "";
		});
		clearRow("suppliers", "suppliers", "party", "suppliers");
		clearRow("workforce", "internal_team", "employee", "employees");
		clearRow("materials", "materials", "item", "items");
		if (basicsChanged) this.render_step();
	}

	patch_setup(fields) {
		Object.assign(this.setup || (this.setup = {}), fields);
		if (!this.setup_name) return;
		frappe.call({
			method: "omnexa_projects_pm.wizard.wizard_api.save_wizard_step",
			args: {
				setup_name: this.setup_name,
				step: this.step,
				data: JSON.stringify({ fields }),
			},
		});
	}

	// ── steps bar ────────────────────────────────────────────────────────
	render_steps_bar() {
		this.progress_track.empty();
		const steps = (this.ctx && this.ctx.steps) || [];
		steps.forEach((s, i) => {
			const n = i + 1;
			let cls = "wizard-step-item";
			if (n === this.step) cls += " is-active";
			else if (n < this.step) cls += " is-done";
			const $item = $(`<div class="${cls}" data-step="${n}" title="${frappe.utils.escape_html(s.title)}">
				<div class="step-dot">${n < this.step ? '<i class="fa fa-check"></i>' : `<i class="fa ${this.step_icons[i] || "fa-circle"}"></i>`}</div>
				<span class="step-label">${frappe.utils.escape_html(this.t(s.title))}</span>
			</div>`);
			if (n < this.step) $item.on("click", () => this.go_to_step(n));
			this.progress_track.append($item);
		});
		if (this.$footer_hint) {
			const meta = this.step_meta(this.step);
			this.$footer_hint.text(`${this.t("Step")} ${this.step}/${this.total_steps} — ${this.t(meta.title)}`);
		}
	}

	go_to_step(n) {
		if (n < 1 || n > this.total_steps || n >= this.step || this._busy) return;
		this.step = n;
		this.render_step();
	}

	// ── navigation ───────────────────────────────────────────────────────
	next() {
		if (this.step >= this.total_steps) return;
		if (!this.validate_current_step()) return;
		this.save_current_step(() => {
			this.step += 1;
			this.render_step();
			this.scroll_top();
		});
	}

	prev() {
		if (this.step <= 1 || this._busy) return;
		this.save_current_step(() => {
			this.step -= 1;
			this.render_step();
			this.scroll_top();
		});
	}

	scroll_top() {
		const top = this.wrapper.offset().top - 60;
		$("html, body").animate({ scrollTop: Math.max(0, top) }, 160);
	}

	// ── step dispatch ────────────────────────────────────────────────────
	render_step() {
		this.render_steps_bar();
		this.update_footer();
		const fn = this["render_step" + this.step];
		if (!fn) return;
		try {
			fn.call(this);
		} catch (err) {
			console.error("[ProjectWizard] render_step" + this.step + " failed:", err);
			try {
				frappe.call({
					method: "omnexa_projects_pm.wizard.wizard_api.log_js_error",
					args: {
						step: this.step,
						message: "render_step" + this.step + ": " + String(err && err.message || err),
						stack: String(err && err.stack || "").slice(0, 3000),
					},
				});
			} catch (e2) { /* ignore */ }
			this.set_step_body(`
				<div class="alert alert-danger">
					${this.t("Could not render this step.")} ${frappe.utils.escape_html(String(err && err.message || err))}
				</div>`);
		}
	}

	update_footer() {
		const is_last = this.step === this.total_steps;
		this.$btn_generate.toggle(is_last);
		this.$btn_next.toggle(!is_last);
		this.$btn_prev.prop("disabled", this.step === 1 || this._busy);
	}

	validate_current_step() {
		// per-step lightweight validation
		const key = (this.ctx.steps[this.step - 1] || {}).key;
		const data = this.collect_step_data(key);
		const fields = data.fields || {};
		if (this.step === 1) {
			if (!this.template) {
				frappe.msgprint({ title: this.t("Wizard"), message: this.t("Please choose a project template."), indicator: "orange" });
				return false;
			}
		}
		if (this.step === 2) {
			if (!fields.project_name) {
				frappe.msgprint({ title: this.t("Wizard"), message: this.t("Project name is required."), indicator: "orange" });
				return false;
			}
		}
		// required fields declared by the active template profile —
		// template field groups all render on the scope step (4), so only
		// enforce them once the user can actually see/fill them. Before
		// that, an unfilled required field must not block earlier steps.
		if (this.step < 4) return true;
		const merged = {};
		for (const k of Object.keys(this.payload || {})) {
			const f = this.payload[k] && this.payload[k].fields;
			if (f && typeof f === "object") Object.assign(merged, f);
		}
		Object.assign(merged, fields);
		const profile = this.template && this.template.profile ? this.template.profile : {};
		for (const g of profile.field_groups || []) {
			for (const f of g.fields || []) {
				if (f.reqd && (merged[f.name] === undefined || merged[f.name] === null || merged[f.name] === "")) {
					frappe.msgprint({ title: this.t("Wizard"), message: `${this.t(f.label)} — ${this.t("is required")}`, indicator: "orange" });
					return false;
				}
			}
		}
		return true;
	}

	// ── generic helpers ──────────────────────────────────────────────────
	section_data(key) {
		return (this.payload[key] = this.payload[key] || {});
	}

	fields_data(key) {
		const s = this.section_data(key);
		s.fields = s.fields || {};
		return s.fields;
	}

	collect_step_data(key) {
		return this.payload[key] || {};
	}

	field_input(f, value) {
		const id = `pf-${f.name}`;
		const req = f.reqd ? "required" : "";
		const label = this.t(f.label);
		let input = "";
		switch (f.type) {
			case "Select": {
				const opts = (f.options || "").split("\n").filter(Boolean);
				input = `<select class="form-control pf-input" data-field="${f.name}" ${req}>
					<option value="">—</option>${opts.map((o) =>
						`<option value="${frappe.utils.escape_html(o)}" ${o === value ? "selected" : ""}>${frappe.utils.escape_html(this.t(o))}</option>`).join("")}</select>`;
				break;
			}
			case "Int":
			case "Float":
				input = `<input type="number" step="any" class="form-control pf-input" data-field="${f.name}" value="${value ?? ""}" ${req}>`;
				break;
			case "Currency":
				input = `<input type="number" step="any" class="form-control pf-input" data-field="${f.name}" value="${value ?? ""}" ${req}>`;
				break;
			case "Date":
				input = `<input type="date" class="form-control pf-input" data-field="${f.name}" value="${value ?? ""}" ${req}>`;
				break;
			case "Check":
				return `<div class="checkbox"><label><input type="checkbox" class="pf-input" data-field="${f.name}" ${value ? "checked" : ""}> ${label}</label></div>`;
			case "Small Text":
			case "Text":
				input = `<textarea class="form-control pf-input" data-field="${f.name}" rows="3" ${req}>${frappe.utils.escape_html(value || "")}</textarea>`;
				break;
			case "Link": {
				const opts = (f.options || "").split("\n").filter(Boolean);
				input = `<select class="form-control pf-input" data-field="${f.name}" ${req}>
					<option value="">—</option>${opts.map((o) =>
						`<option value="${frappe.utils.escape_html(o)}" ${o === value ? "selected" : ""}>${frappe.utils.escape_html(o)}</option>`).join("")}</select>`;
				break;
			}
			default:
				input = `<input type="text" class="form-control pf-input" data-field="${f.name}" value="${frappe.utils.escape_html(value || "")}" ${req}>`;
		}
		return `<div class="wizard-field"><label>${label}${f.reqd ? ' <span class="text-danger">*</span>' : ""}</label>${input}</div>`;
	}

	render_field_groups(keys) {
		const profile = (this.template && this.template.profile) || {};
		const groups = (profile.field_groups || []).filter((g) => keys.includes(g.key));
		if (!groups.length) return "";
		return groups.map((g) => `
			<div class="wizard-section">
				<h4 class="section-title">${this.t(g.title)}</h4>
				<div class="wizard-form-grid">
					${(g.fields || []).map((f) => this.field_input(f, this.fields_data(this._current_key)[f.name])).join("")}
				</div>
			</div>`).join("");
	}

	bind_profile_inputs(stepKey) {
		this.body.find(".pf-input").on("input change", (e) => {
			const $el = $(e.target);
			const name = $el.data("field");
			let v = $el.is(":checkbox") ? ($el.is(":checked") ? 1 : 0) : $el.val();
			this.fields_data(stepKey)[name] = v;
		});
	}

	repeatable_table(stepKey, listKey, columns, rows) {
		const data = this.section_data(stepKey);
		data[listKey] = Array.isArray(data[listKey]) ? data[listKey] : [];
		const head = columns.map((c) => `<th>${this.t(c.label)}</th>`).join("") + `<th></th>`;
		const bodyRows = data[listKey].map((r, i) => `
			<tr>
				${columns.map((c) => `<td><input class="form-control rt-input" data-list="${listKey}" data-idx="${i}" data-col="${c.key}" value="${frappe.utils.escape_html(r[c.key] ?? "")}"></td>`).join("")}
				<td><button type="button" class="btn btn-xs btn-danger rt-del" data-list="${listKey}" data-idx="${i}"><i class="fa fa-trash"></i></button></td>
			</tr>`).join("");
		return `
			<div class="wizard-section">
				<div class="d-flex justify-between align-items-center mb-2">
					<h4 class="section-title mb-0">${this.t(listKey.replace(/_/g, " "))}</h4>
					<button type="button" class="btn btn-xs btn-primary rt-add" data-list="${listKey}"><i class="fa fa-plus"></i> ${this.t("Add row")}</button>
				</div>
				<div class="table-responsive"><table class="table table-bordered table-sm">
					<thead><tr>${head}</tr></thead><tbody>${bodyRows || `<tr><td colspan="${columns.length + 1}" class="text-muted text-center">${this.t("No rows")}</td></tr>`}</tbody>
				</table></div>
			</div>`;
	}

	bind_repeatable(stepKey) {
		this.body.find(".rt-add").on("click", (e) => {
			const list = $(e.currentTarget).data("list");
			const data = this.section_data(stepKey);
			data[list] = data[list] || [];
			data[list].push({});
			this.render_step();
		});
		this.body.find(".rt-del").on("click", (e) => {
			const $b = $(e.currentTarget);
			const data = this.section_data(stepKey);
			(data[$b.data("list")] || []).splice(frappe.utils.cint($b.data("idx")), 1);
			this.render_step();
		});
		this.body.find(".rt-input").on("input", (e) => {
			const $el = $(e.target);
			const data = this.section_data(stepKey);
			const list = $el.data("list");
			const idx = frappe.utils.cint($el.data("idx"));
			const col = $el.data("col");
			data[list] = data[list] || [];
			data[list][idx] = data[list][idx] || {};
			data[list][idx][col] = $el.val();
		});
	}

	// ── section visibility from template profile ─────────────────────────
	section_enabled(key) {
		const profile = (this.template && this.template.profile) || {};
		const sections = profile.sections || {};
		// default: everything enabled when no profile
		if (!Object.keys(sections).length) return true;
		return !!sections[key];
	}

	// ══ STEP RENDERERS ═══════════════════════════════════════════════════
	render_step1() {
		this._current_key = "template";
		const templates = (this.ctx && this.ctx.templates) || [];
		const ar = String((frappe.boot && frappe.boot.lang) || "en").toLowerCase().startsWith("ar");
		const cards = templates.map((t) => {
			const sel = this.template && this.template.name === t.name ? "selected" : "";
			const ptype = (t.profile && t.profile.project_type_label) || t.project_type || "";
			const title = ar ? (t.template_name_ar || t.template_name || t.name) : (t.template_name || t.template_name_ar || t.name);
			const sub = ar ? (t.template_name && t.template_name !== title ? t.template_name : "") : (t.template_name_ar && t.template_name_ar !== title ? t.template_name_ar : "");
			return `<div class="building-type-card ${sel}" data-tpl="${t.name}">
				<div class="card-title-en">${frappe.utils.escape_html(title)}</div>
				${sub ? `<div class="card-title-ar" style="opacity:.65;font-size:11px">${frappe.utils.escape_html(sub)}</div>` : ""}
				<span class="badge badge-secondary">${frappe.utils.escape_html(this.t(ptype))}</span>
				<button class="btn btn-xs btn-default tpl-edit-btn" data-tpl-edit="${t.name}" style="margin-top:6px">${this.t("Manage")}</button>
			</div>`;
		}).join("");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Choose a project template")}</h4>
				<p class="text-muted">${this.t("The template defines stages, required fields and optional sections.")}</p>
				<p><button class="btn btn-sm btn-primary" id="tpl-new-btn">${this.t("+ New Template")}</button></p>
				<div class="tpl-progress" style="display:none">
					<div class="tpl-progress-bar"></div>
					<span class="tpl-progress-label"></span>
				</div>
				<div class="building-type-grid">${cards}</div>
			</div>`);
		this.body.find(".building-type-card").on("click", (e) => {
			if ($(e.target).closest(".tpl-edit-btn").length) return;
			const name = $(e.currentTarget).data("tpl");
			this.select_template(name);
		});
		this.body.find(".tpl-edit-btn").on("click", (e) => {
			e.stopPropagation();
			this.open_template_editor($(e.currentTarget).data("tpl-edit"));
		});
		this.body.find("#tpl-new-btn").on("click", () => this.open_template_editor(null));
	}

	// ── template manager (view / edit / create) ──────────────────────────
	open_template_editor(name) {
		const build = (data) => this._render_template_dialog(data || {});
		if (!name) return build({ stages: [] });
		frappe.call({
			method: "omnexa_projects_pm.template_api.get_project_template",
			args: { template_name: name },
			callback: (r) => build(r.message || {}),
			error: (r) => frappe.msgprint({ message: this.server_error_message(r, this.t("Template not found.")), indicator: "red" }),
		});
	}

	_render_template_dialog(tpl) {
		const stages = Array.isArray(tpl.stages) ? tpl.stages : [];
		const esc = frappe.utils.escape_html;
		const stageTypes = ["PHASE", "MILESTONE", "TASK"];
		const typeOpts = (cur) => stageTypes.map((t) =>
			`<option value="${t}" ${t === cur ? "selected" : ""}>${t}</option>`).join("");
		const t = this.t.bind(this);

		const stageRows = () => stages.map((s, i) => `
			<tr>
				<td><input class="form-control input-xs tpl-st-code" value="${esc(s.stage_code || "")}"></td>
				<td><input class="form-control input-xs tpl-st-name" value="${esc(s.stage_name || "")}"></td>
				<td><input class="form-control input-xs tpl-st-namear" value="${esc(s.stage_name_ar || "")}"></td>
				<td><select class="form-control input-xs tpl-st-type">${typeOpts(s.stage_type || "PHASE")}</select></td>
				<td><input class="form-control input-xs tpl-st-seq" type="number" value="${s.sequence_no ?? i + 1}"></td>
				<td><input class="form-control input-xs tpl-st-dur" type="number" value="${s.duration_days ?? ""}"></td>
				<td><input class="form-control input-xs tpl-st-w" type="number" step="0.01" value="${s.weight_percent ?? ""}"></td>
				<td><input class="form-control input-xs tpl-st-deps" value="${esc(s.depends_on_codes || "")}" placeholder="ST-01,ST-02"></td>
				<td><button class="btn btn-xs btn-danger tpl-st-del" type="button">×</button></td>
			</tr>`).join("");

		const d = new frappe.ui.Dialog({
			title: tpl.name ? t("Manage Template") + ": " + esc(tpl.template_name || tpl.name) : t("New Template"),
			size: "extra-large",
		});

		d.$body.html(`
			<div class="row">
				<div class="col-md-2"><label>${t("Code")}</label><input id="tplf_code" class="form-control" value="${esc(tpl.template_code || "")}"></div>
				<div class="col-md-4"><label>${t("Name (EN)")}</label><input id="tplf_name" class="form-control" value="${esc(tpl.template_name || "")}"></div>
				<div class="col-md-4"><label>${t("Name (AR)")}</label><input id="tplf_namear" class="form-control" value="${esc(tpl.template_name_ar || "")}"></div>
				<div class="col-md-2"><label>${t("Type")}</label><input id="tplf_type" class="form-control" value="${esc(tpl.project_type || "")}"></div>
			</div>
			<div class="row" style="margin-top:8px">
				<div class="col-md-3"><label>${t("Status")}</label>
					<select id="tplf_status" class="form-control">
						${["Active", "Archived"].map((s) => `<option ${s === (tpl.status || "Active") ? "selected" : ""}>${s}</option>`).join("")}
					</select></div>
				<div class="col-md-6"><label>${t("Description")}</label><input id="tplf_desc" class="form-control" value="${esc(tpl.description || "")}"></div>
				<div class="col-md-3"><label>${t("Wizard Profile (JSON)")}</label><input id="tplf_profile" class="form-control" value="${esc(tpl.wizard_profile || "")}" placeholder='{"sections":{...}}'></div>
			</div>
			<div style="margin-top:12px">
				<div class="flex justify-between" style="margin-bottom:6px">
					<b>${t("Stages")}</b>
					<button class="btn btn-xs btn-default" id="tpl-st-add" type="button">${t("+ Add Stage")}</button>
				</div>
				<div style="max-height:320px;overflow:auto">
				<table class="table table-bordered table-condensed" style="font-size:11px">
					<thead><tr>
						<th>${t("Code")}</th><th>${t("Name EN")}</th><th>${t("Name AR")}</th>
						<th>${t("Type")}</th><th>#</th><th>${t("Days")}</th><th>%</th><th>${t("Depends On")}</th><th></th>
					</tr></thead>
					<tbody id="tpl-st-body">${stageRows()}</tbody>
				</table>
				</div>
			</div>`);

		d.$body.on("click", "#tpl-st-add", () => {
			const i = d.$body.find("#tpl-st-body tr").length;
			d.$body.find("#tpl-st-body").append(`
				<tr>
					<td><input class="form-control input-xs tpl-st-code" value="ST-${String(i + 1).padStart(2, "0")}"></td>
					<td><input class="form-control input-xs tpl-st-name"></td>
					<td><input class="form-control input-xs tpl-st-namear"></td>
					<td><select class="form-control input-xs tpl-st-type">${typeOpts("PHASE")}</select></td>
					<td><input class="form-control input-xs tpl-st-seq" type="number" value="${i + 1}"></td>
					<td><input class="form-control input-xs tpl-st-dur" type="number"></td>
					<td><input class="form-control input-xs tpl-st-w" type="number" step="0.01"></td>
					<td><input class="form-control input-xs tpl-st-deps"></td>
					<td><button class="btn btn-xs btn-danger tpl-st-del" type="button">×</button></td>
				</tr>`);
		});
		d.$body.on("click", ".tpl-st-del", (e) => {
			$(e.currentTarget).closest("tr").remove();
		});

		d.set_primary_action(t("Save Template"), () => {
			const rows = [];
			d.$body.find("#tpl-st-body tr").each((_, tr) => {
				const $tr = $(tr);
				rows.push({
					stage_code: $tr.find(".tpl-st-code").val(),
					stage_name: $tr.find(".tpl-st-name").val(),
					stage_name_ar: $tr.find(".tpl-st-namear").val(),
					stage_type: $tr.find(".tpl-st-type").val(),
					sequence_no: cint($tr.find(".tpl-st-seq").val()) || null,
					duration_days: cint($tr.find(".tpl-st-dur").val()) || null,
					weight_percent: flt($tr.find(".tpl-st-w").val()) || null,
					depends_on_codes: $tr.find(".tpl-st-deps").val(),
				});
			});
			const payload = {
				name: tpl.name || null,
				template_code: d.$body.find("#tplf_code").val(),
				template_name: d.$body.find("#tplf_name").val(),
				template_name_ar: d.$body.find("#tplf_namear").val(),
				project_type: d.$body.find("#tplf_type").val(),
				status: d.$body.find("#tplf_status").val(),
				description: d.$body.find("#tplf_desc").val(),
				wizard_profile: d.$body.find("#tplf_profile").val(),
				stages: rows,
			};
			frappe.call({
				method: "omnexa_projects_pm.template_api.save_project_template",
				args: { payload: JSON.stringify(payload) },
				freeze: true,
				freeze_message: t("Saving template..."),
				callback: () => {
					frappe.show_alert({ message: t("Template saved"), indicator: "green" });
					d.hide();
					this.load();
				},
				error: (r) => frappe.msgprint({ message: this.server_error_message(r, t("Save failed.")), indicator: "red" }),
			});
		});
		d.show();
	}

	select_template(name) {
		if (!this.setup_name) return this.ensure_setup(() => this.select_template(name));
		this.set_busy(true, this.t("Applying template..."));
		this._tpl_progress(true, this.t("Loading template…"));
		frappe.call({
			method: "omnexa_projects_pm.wizard.wizard_api.select_template",
			args: { setup_name: this.setup_name, template_name: name },
			callback: (r) => {
				this.set_busy(false);
				this._tpl_progress(false);
				this.template = this.find_template(name);
				if (r.message && r.message.profile) {
					this.payload.template_profile = r.message.profile;
				}
				if (r.message && Array.isArray(r.message.template_stages)) {
					this.payload.template_stages = r.message.template_stages;
				}
				// template changed → drop any edited stage list so it re-seeds
				const sd = this.section_data("stages");
				sd.stages = null;
				this.render_step();
			},
			error: (r) => { this.set_busy(false); this._tpl_progress(false); frappe.msgprint({ message: this.server_error_message(r, ""), indicator: "red" }); },
		});
	}

	// animated indeterminate-ish progress bar while a template applies
	_tpl_progress(show, label) {
		const $bar = this.body.find(".tpl-progress");
		if (!this._tpl_timer) this._tpl_timer = null;
		if (this._tpl_timer) { clearInterval(this._tpl_timer); this._tpl_timer = null; }
		if (!show) {
			$bar.find(".tpl-progress-bar").css("width", "100%")
				.delay(250).fadeOut(300, () => $bar.hide());
			return;
		}
		$bar.show().find(".tpl-progress-bar").css("width", "8%");
		$bar.find(".tpl-progress-label").text(label || this.t("Loading template…"));
		let pct = 8;
		this._tpl_timer = setInterval(() => {
			pct = Math.min(92, pct + Math.max(1, Math.round((92 - pct) / 6)));
			$bar.find(".tpl-progress-bar").css("width", pct + "%");
		}, 350);
	}

	render_step2() {
		this._current_key = "basics";
		const f = this.fields_data("basics");
		const lookups = (this.ctx && this.ctx.lookups) || {};
		const s = this.setup || {};
		const LINK_MAP = { customer: "customers", project_manager: "users", cost_center: "cost_centers" };
		const linkOpts = (field) => `<option value="">—</option>` + this._lookup_options(LINK_MAP[field], f[field] || s[field]);
		const orgOpts = (rows, cur, blank) =>
			(blank === false ? "" : `<option value="">—</option>`) +
			(rows || []).map((r) =>
				`<option value="${r.name}" ${r.name === cur ? "selected" : ""}>${frappe.utils.escape_html(this.lookup_label(r))}</option>`).join("");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Organization")}</h4>
				<p class="text-muted">${this.t("Defaults to the selection in the top bar — change here or there, both stay in sync.")}</p>
				<div class="wizard-form-grid">
					<div class="wizard-field"><label>${this.t("Company")} <span class="text-danger">*</span></label>
						<select class="form-control org-company">${orgOpts(lookups.companies, s.company, false)}</select></div>
					<div class="wizard-field"><label>${this.t("Branch")} <span class="text-danger">*</span></label>
						<select class="form-control org-branch">${orgOpts(this._branch_rows(s.company), s.branch)}</select></div>
					<div class="wizard-field"><label>${this.t("Activity")}</label>
						<select class="form-control org-activity">${orgOpts(this._activity_rows(s.branch), s.activity)}</select></div>
				</div>
			</div>
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Project identity")}</h4>
				<div class="wizard-form-grid">
					<div class="wizard-field"><label>${this.t("Project Name")} <span class="text-danger">*</span></label>
						<input type="text" class="form-control pf-input" data-field="project_name" value="${frappe.utils.escape_html(f.project_name || s.project_name || "")}"></div>
					<div class="wizard-field"><label>${this.t("Project Code")}</label>
						<input type="text" class="form-control pf-input" data-field="project_code" value="${frappe.utils.escape_html(f.project_code || s.project_code || "")}" readonly placeholder="${this.t("Auto-generated")}"></div>
					<div class="wizard-field"><label>${this.t("Priority")}</label>
						<select class="form-control pf-input" data-field="priority">
							${["", "Low", "Medium", "High", "Critical"].map((o) => `<option value="${o}" ${(f.priority || s.priority || "Medium") === o ? "selected" : ""}>${o ? this.t(o) : "—"}</option>`).join("")}
						</select></div>
					<div class="wizard-field"><label>${this.t("Currency")}</label>
						<select class="form-control pf-input" data-field="currency">
							<option value="">—</option>${(lookups.currencies || []).map((c) => `<option value="${c.name}" ${(f.currency || s.currency) === c.name ? "selected" : ""}>${c.name}</option>`).join("")}
						</select></div>
					<div class="wizard-field"><label>${this.t("Start Date")}</label>
						<input type="date" class="form-control pf-input" data-field="start_date" value="${f.start_date || s.start_date || ""}"></div>
					<div class="wizard-field"><label>${this.t("End Date")}</label>
						<input type="date" class="form-control pf-input" data-field="end_date" value="${f.end_date || s.end_date || ""}"></div>
					<div class="wizard-field"><label>${this.t("Budget")}</label>
						<input type="number" step="any" class="form-control pf-input" data-field="budget" value="${f.budget ?? s.budget ?? ""}"></div>
					<div class="wizard-field"><label>${this.t("Customer / Owner")}</label>
						<select class="form-control pf-input" data-field="customer">${linkOpts("customer")}</select></div>
					<div class="wizard-field"><label>${this.t("Project Manager")}</label>
						<select class="form-control pf-input" data-field="project_manager">${linkOpts("project_manager")}</select></div>
					<div class="wizard-field"><label>${this.t("Cost Center")}</label>
						<select class="form-control pf-input" data-field="cost_center">${linkOpts("cost_center")}</select></div>
				</div>
				<div class="wizard-field mt-3"><label>${this.t("Description")}</label>
					<textarea class="form-control pf-input" data-field="description" rows="3">${frappe.utils.escape_html(f.description || s.description || "")}</textarea></div>
			</div>
		`);
		// restore select values
		const map = { customer: f.customer || s.customer, project_manager: f.project_manager || s.project_manager, cost_center: f.cost_center };
		for (const [k, v] of Object.entries(map)) {
			if (v) this.body.find(`.pf-input[data-field="${k}"]`).val(v);
		}
		this.bind_profile_inputs("basics");
		// organization selects — two-way sync with the top context strip
		const orgSync = (field) => (e) => {
			const v = e.target.value;
			if (field === "company") {
				const br = this._current_branch();
				const brOk = this._branch_rows().some((r) => r.name === br);
				this.patch_setup({ company: v, branch: brOk ? br : "" });
			} else {
				this.patch_setup({ [field]: v });
			}
			this.render_context_strip();
			this._clear_incompatible_links();
			this.render_step();
		};
		this.body.find(".org-company").on("change", orgSync("company"));
		this.body.find(".org-branch").on("change", orgSync("branch"));
		this.body.find(".org-activity").on("change", orgSync("activity"));
		// auto-adopt the customer's activity when none is selected — the
		// customer dropdown is already activity-filtered, so this only
		// fires while the activity field is still empty
		this.body.find('.pf-input[data-field="customer"]').on("change", (e) => {
			const name = e.target.value;
			if (!name || this._current_activity()) return;
			const row = (lookups.customers || []).find((r) => r.name === name);
			if (row && row.activity && this._activity_rows().some((a) => a.name === row.activity)) {
				this.patch_setup({ activity: row.activity });
				this.render_context_strip();
				const $orgAct = this.body.find(".org-activity");
				if ($orgAct.length) $orgAct.val(row.activity);
				frappe.show_alert({ message: `${this.t("Activity")} → ${row.activity}`, indicator: "blue" });
			}
		});
	}

	render_step3() {
		this._current_key = "contract";
		const c = this.section_data("contract");
		c.terms = Array.isArray(c.terms) ? c.terms : [];
		if (!c.terms.length && this.ctx && Array.isArray(this.ctx.default_clauses) && this.ctx.default_clauses.length) {
			c.terms = JSON.parse(JSON.stringify(this.ctx.default_clauses));
		}
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Contract & terms")}</h4>
				<p class="text-muted">${this.t("Applied to the Project Contract created on generation — payment, penalties, governing standard and boilerplate clauses.")}</p>
				<div class="wizard-form-grid">
					<div class="wizard-field"><label>${this.t("Contract Type")}</label>
						<select class="form-control ct-input" data-field="contract_type">
							${["", "Lump Sum", "Unit Price", "Cost Plus", "Turnkey (EPC)"].map((o) => `<option value="${o}" ${(c.contract_type || "") === o ? "selected" : ""}>${o ? this.t(o) : "—"}</option>`).join("")}</select></div>
					<div class="wizard-field"><label>${this.t("Governing Standard")}</label>
						<select class="form-control ct-input" data-field="governing_standard">
							<option value="">—</option>${["FIDIC 2017 Red Book (Building & Engineering)", "FIDIC 2017 Yellow Book (M&E Design-Build)", "FIDIC 2017 Silver Book (EPC/Turnkey)", "FIDIC 1999 Suite (Red/Yellow/Silver)", "NEC4 ECC", "AIA / ConsensusDocs", "Other / Bespoke"].map((o) => `<option value="${frappe.utils.escape_html(o)}" ${(c.governing_standard || "") === o ? "selected" : ""}>${frappe.utils.escape_html(this.t(o))}</option>`).join("")}</select></div>
					<div class="wizard-field"><label>${this.t("Retention %")}</label>
						<input type="number" step="any" class="form-control ct-input" data-field="retention_percent" value="${c.retention_percent ?? ""}"></div>
					<div class="wizard-field"><label>${this.t("Advance Payment")}</label>
						<input type="number" step="any" class="form-control ct-input" data-field="advance_payment" value="${c.advance_payment ?? ""}"></div>
					<div class="wizard-field"><label>${this.t("LD per day")}</label>
						<input type="number" step="any" class="form-control ct-input" data-field="liquidated_damages_per_day" value="${c.liquidated_damages_per_day ?? ""}"></div>
					<div class="wizard-field"><label>${this.t("LD cap %")}</label>
						<input type="number" step="any" class="form-control ct-input" data-field="liquidated_damages_cap_percent" value="${c.liquidated_damages_cap_percent ?? ""}"></div>
					<div class="wizard-field"><label>${this.t("Defects liability (months)")}</label>
						<input type="number" class="form-control ct-input" data-field="defects_liability_months" value="${c.defects_liability_months ?? ""}"></div>
					<div class="wizard-field"><label>${this.t("Performance security %")}</label>
						<input type="number" step="any" class="form-control ct-input" data-field="performance_security_percent" value="${c.performance_security_percent ?? ""}"></div>
				</div>
				<div class="wizard-form-grid mt-2">
					<div class="wizard-field span-2"><label>${this.t("Payment terms")}</label>
						<textarea class="form-control ct-input" data-field="payment_terms" rows="2">${frappe.utils.escape_html(c.payment_terms || "")}</textarea></div>
					<div class="wizard-field span-2"><label>${this.t("Penalty clause")}</label>
						<textarea class="form-control ct-input" data-field="penalty_clause" rows="2">${frappe.utils.escape_html(c.penalty_clause || "")}</textarea></div>
					<div class="wizard-field span-2"><label>${this.t("Contract clause reference")}</label>
						<textarea class="form-control ct-input" data-field="contract_clause_reference" rows="2">${frappe.utils.escape_html(c.contract_clause_reference || "")}</textarea></div>
					<div class="wizard-field span-2"><label>${this.t("Insurance summary")}</label>
						<textarea class="form-control ct-input" data-field="insurance_summary" rows="2">${frappe.utils.escape_html(c.insurance_summary || "")}</textarea></div>
				</div>
				<div class="mt-2">
					<div class="d-flex justify-between align-items-center mb-1">
						<small class="text-muted">${this.t("Contract boilerplate clauses")} — ${this.t("20 standard clauses pre-loaded; edit, delete or add your own")}</small>
						<button type="button" class="btn btn-xs btn-default wz-ct-add"><i class="fa fa-plus"></i> ${this.t("Add clause")}</button>
					</div>
					${(c.terms || []).map((tm, ti) => `
					<div class="d-flex mb-1" style="gap:6px">
						<select class="form-control ct-term" data-idx="${ti}" data-col="clause_group" style="width:150px">
							${["", "Scope", "BOQ & Schedule", "Payment & IPC", "Retention & Advance", "Liquidated Damages", "Insurance & Bonds", "Quality & Approvals", "Handover", "Variations", "Other"].map((o) => `<option value="${o}" ${(tm.clause_group || "") === o ? "selected" : ""}>${o ? this.t(o) : "—"}</option>`).join("")}</select>
						<input type="text" class="form-control ct-term" data-idx="${ti}" data-col="clause_title" value="${frappe.utils.escape_html(tm.clause_title || "")}" placeholder="${this.t("Clause title")}" style="width:220px">
						<input type="text" class="form-control ct-term" data-idx="${ti}" data-col="clause_text" value="${frappe.utils.escape_html(tm.clause_text || "")}" placeholder="${this.t("Clause text")}">
						<button type="button" class="btn btn-xs btn-danger wz-ct-del" data-idx="${ti}"><i class="fa fa-trash"></i></button>
					</div>`).join("")}
				</div>
			</div>`);
		const cdata = () => this.section_data("contract");
		this.body.find(".ct-input").on("input change", (e) => {
			const $el = $(e.target);
			cdata()[$el.data("field")] = $el.val();
		});
		this.body.find(".ct-term").on("input change", (e) => {
			const $el = $(e.target);
			const tm = (cdata().terms || [])[frappe.utils.cint($el.data("idx"))];
			if (tm) tm[$el.data("col")] = $el.val();
		});
		this.body.find(".wz-ct-add").on("click", () => {
			cdata().terms = cdata().terms || [];
			cdata().terms.push({ clause_group: "Scope", clause_title: "", clause_text: "" });
			this.render_step();
		});
		this.body.find(".wz-ct-del").on("click", (e) => {
			cdata().terms.splice(frappe.utils.cint($(e.currentTarget).data("idx")), 1);
			this.render_step();
		});
	}


	render_step4() {
		this._current_key = "scope";
		const f = this.fields_data("scope");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Scope of work")}</h4>
				<div class="wizard-field"><textarea class="form-control pf-input" data-field="scope_text" rows="5" placeholder="${this.t("Describe the project scope...")}">${frappe.utils.escape_html(f.scope_text || "")}</textarea></div>
			</div>
			${this.render_field_groups(["site", "scope", "farm", "production", "delivery", "engagement", "facility", "development", "systems", "material"])}`);
		this.bind_profile_inputs("scope");
	}

	render_step5() {
		this._current_key = "specs";
		const f = this.fields_data("specs");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Specifications & requirements")}</h4>
				<div class="wizard-field"><textarea class="form-control pf-input" data-field="technical_specifications" rows="6" placeholder="${this.t("Technical specs, standards, constraints...")}">${frappe.utils.escape_html(f.technical_specifications || "")}</textarea></div>
			</div>`);
		this.bind_profile_inputs("specs");
	}

	// ── lookup-backed select helpers ─────────────────────────────────────
	_current_company() { return this.context_strip ? this.context_strip.find(".ctx-company").val() : ""; }
	_current_branch() { return this.context_strip ? this.context_strip.find(".ctx-branch").val() : ""; }
	_current_activity() { return this.context_strip ? this.context_strip.find(".ctx-activity").val() : ""; }

	// a lookup row is selectable only when its activity tag matches the
	// activity chosen in the context strip (untagged rows stay shared).
	// Rows tagged with a static (is_system) activity are treated as shared:
	// static activities express apps, not selectable business scopes, and
	// such tags must not hide counterparties behind an unrelated dynamic
	// activity (e.g. customers tagged "engineering_consulting" under SIM-A5).
	// Activity-coherence rule (mirrors omnexa_core.activity_coherence):
	// a master tagged with a *dynamic* activity must match the document
	// activity; untagged and static-activity masters stay shared.
	_activity_tag_ok(tag, act) {
		if (!act || !tag || tag === act) return true;
		const dynamic = (((this.ctx || {}).lookups || {}).activities || [])
			.some((a) => a.name === tag);
		return !dynamic;
	}

	_row_context_ok(r) {
		return this._activity_tag_ok(r && r.activity, this._current_activity());
	}

	// Counterparty masters are company-scoped — hide rows owned by another
	// company once one is selected in the context strip.
	_is_counterparty_key(key) {
		return ["customers", "suppliers", "subcontractors", "contractors", "consultants"]
			.indexOf(key) !== -1;
	}

	_company_scope_ok(key, r) {
		const scoped = this._is_counterparty_key(key) || key === "cost_centers";
		if (!scoped || !r || !r.company) return true;
		const co = this._current_company();
		return !co || r.company === co;
	}

	_lookup_options(key, cur) {
		const scopeOk = (r) => this._row_context_ok(r) && this._company_scope_ok(key, r);
		const rows = (((this.ctx && this.ctx.lookups) || {})[key] || []).filter(scopeOk);
		return rows.map((r) =>
			`<option value="${r.name}" ${r.name === cur ? "selected" : ""}>${frappe.utils.escape_html(this.lookup_label(r))}</option>`).join("");
	}

	_select_options(values, cur) {
		return (values || []).map((o) =>
			`<option value="${frappe.utils.escape_html(o)}" ${o === cur ? "selected" : ""}>${frappe.utils.escape_html(this.t(o))}</option>`).join("");
	}

	// dependent party picker: link-type → select from lookups, else free text
	_party_picker_html(row, idx, cssPrefix) {
		const ptype = row.party_type || "";
		const linkMap = {
			Customer: "customers", Supplier: "suppliers", Employee: "employees",
			Subcontractor: "subcontractors", Contractor: "contractors",
			Consultant: "suppliers", Government: "suppliers",
		};
		const lkey = linkMap[ptype];
		if (lkey) {
			// subcontractor/contractor profiles may be empty — merge with suppliers
			const mergeKeys = (lkey === "subcontractors" || lkey === "contractors")
				? [lkey, "suppliers"] : [lkey];
			const seen = new Set();
			const opts = [];
			mergeKeys.forEach((k) => {
				(((this.ctx && this.ctx.lookups) || {})[k] || [])
					.filter((r) => this._row_context_ok(r) && this._company_scope_ok(k, r))
					.forEach((r) => {
						if (seen.has(r.name)) return;
						seen.add(r.name);
						opts.push(`<option value="${r.name}" ${r.name === row.party ? "selected" : ""}>${frappe.utils.escape_html(this.lookup_label(r))}</option>`);
					});
			});
			return `<select class="form-control ${cssPrefix}-party" data-idx="${idx}">
				<option value="">—</option>${opts.join("")}</select>`;
		}
		return `<input type="text" class="form-control ${cssPrefix}-party" data-idx="${idx}" value="${frappe.utils.escape_html(row.party || "")}">`;
	}

	bind_party_picker(stepKey, listKey, cssPrefix, extraCols, defaultRow) {
		const data = this.section_data(stepKey);
		const rows = data[listKey] || [];
		this.body.find(`.${cssPrefix}-del`).on("click", (e) => {
			rows.splice(frappe.utils.cint($(e.currentTarget).data("idx")), 1);
			this.render_step();
		});
		this.body.find(`.${cssPrefix}-add`).on("click", () => {
			rows.push(defaultRow || {});
			this.render_step();
		});
		this.body.find(`.${cssPrefix}-type`).on("change", (e) => {
			const i = frappe.utils.cint($(e.target).data("idx"));
			rows[i] = rows[i] || {};
			rows[i].party_type = $(e.target).val();
			rows[i].party = "";
			this.render_step();
		});
		this.body.find(`.${cssPrefix}-party`).on("input change", (e) => {
			const i = frappe.utils.cint($(e.target).data("idx"));
			rows[i] = rows[i] || {};
			rows[i].party = $(e.target).val();
		});
		(extraCols || []).forEach(([col, css]) => {
			this.body.find(`.${css}`).on("input", (e) => {
				const i = frappe.utils.cint($(e.target).data("idx"));
				rows[i] = rows[i] || {};
				rows[i][col] = $(e.target).val();
			});
		});
	}

	render_step6() {
		this._current_key = "parties";
		const PARTY_TYPES = ["Customer", "Supplier", "Employee", "Consultant", "Contractor", "Subcontractor", "Government", "Other"];
		const data = this.section_data("parties");
		data.parties = Array.isArray(data.parties) ? data.parties : [];
		// auto-fetch: seed the chosen customer as first party once
		const basics = this.fields_data("basics") || {};
		const cust = basics.customer || (this.setup && this.setup.customer);
		if (cust && !data._customer_seeded && !data.parties.some((r) => r && r.party === cust)) {
			data.parties.unshift({ party_type: "Customer", party: cust, role: "Client" });
			data._customer_seeded = 1;
		}
		const bodyRows = data.parties.map((r, i) => `
			<tr>
				<td><select class="form-control pt-type" data-idx="${i}">
					<option value="">—</option>${this._select_options(PARTY_TYPES, r.party_type)}</select></td>
				<td>${this._party_picker_html(r, i, "pt")}</td>
				<td><input type="text" class="form-control pt-c" data-idx="${i}" data-col="role" value="${frappe.utils.escape_html(r.role || "")}"></td>
				<td><input type="text" class="form-control pt-c" data-idx="${i}" data-col="contact" value="${frappe.utils.escape_html(r.contact || "")}"></td>
				<td><button type="button" class="btn btn-xs btn-danger pt-del" data-idx="${i}"><i class="fa fa-trash"></i></button></td>
			</tr>`).join("");
		this.set_step_body(`
			${this.section_enabled("parties") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Customer & parties")}</h4>
				<p class="text-muted">${this.t("Pick existing customers, suppliers or employees — records are fetched automatically.")}</p>
				<div class="table-responsive"><table class="table table-bordered table-sm">
					<thead><tr><th>${this.t("Type")}</th><th>${this.t("Party")}</th><th>${this.t("Role / Scope")}</th><th>${this.t("Contact")}</th><th></th></tr></thead>
					<tbody>${bodyRows || `<tr><td colspan="5" class="text-muted text-center">${this.t("No parties — click Add row.")}</td></tr>`}</tbody>
				</table></div>
				<button type="button" class="btn btn-xs btn-primary pt-add"><i class="fa fa-plus"></i> ${this.t("Add row")}</button>
				<div class="wizard-form-grid mt-3">
					<div class="wizard-field"><label>${this.t("Notes")}</label>
						<textarea class="form-control pf-input" data-field="notes" rows="2">${frappe.utils.escape_html(this.fields_data("parties").notes || "")}</textarea></div>
				</div>
			</div>` : `<div class="alert alert-info">${this.t("No parties section for this template.")}</div>`}`);
		this.bind_party_picker("parties", "parties", "pt", [["role", "pt-c"], ["contact", "pt-c"]], { party_type: "Customer" });
		this.bind_profile_inputs("parties");
	}

	// ── step 7: editable stages → milestones → tasks ─────────────────────
	_ensure_wizard_stages() {
		const data = this.section_data("stages");
		if (!Array.isArray(data.stages)) {
			data.stages = JSON.parse(JSON.stringify(this.payload.template_stages || []));
		}
		// normalize every stage to the Stage → Milestone → Task model:
		// legacy flat `tasks` (with optional milestone_name) are grouped
		// into milestone buckets once, then `tasks` is cleared so the
		// backend never double-counts them.
		data.stages.forEach((s) => this._normalize_stage(s));
		return data.stages;
	}

	_normalize_stage(s) {
		if (!s || typeof s !== "object") return;
		if (!Array.isArray(s.milestones)) s.milestones = [];
		const flat = Array.isArray(s.tasks) ? s.tasks.filter((t) => t && t.task_name) : [];
		if (flat.length) {
			const fallback = (s.stage_name || "").trim() || s.stage_code || this.t("Milestone");
			flat.forEach((t) => {
				const key = (t.milestone_name || "").trim() || fallback;
				let m = s.milestones.find((x) => (x.milestone_name || "").trim() === key);
				if (!m) {
					m = { milestone_name: key, weight_percent: null, tasks: [] };
					s.milestones.push(m);
				}
				m.tasks.push({ task_name: t.task_name, weight_percent: t.weight_percent ?? null, planned_cost: t.planned_cost ?? null });
			});
		}
		s.tasks = [];
		s.milestones.forEach((m) => { if (m && !Array.isArray(m.tasks)) m.tasks = []; });
	}

	_next_stage_code(stages) {
		let max = 0;
		(stages || []).forEach((s) => {
			const m = /^ST-(\d+)$/i.exec(s.stage_code || "");
			if (m) max = Math.max(max, parseInt(m[1], 10));
		});
		return `ST-${String(max + 1).padStart(2, "0")}`;
	}

	render_step7() {
		this._current_key = "stages";
		const stages = this._ensure_wizard_stages();
		const esc = frappe.utils.escape_html;
		const stageCards = stages.map((s, i) => {
			const msCards = (s.milestones || []).map((m, mi) => {
				const taskRows = (m.tasks || []).map((t, j) => `
					<tr>
						<td><input type="text" class="form-control wz-task-name" data-s="${i}" data-m="${mi}" data-t="${j}" data-col="task_name" value="${esc(t.task_name || "")}" placeholder="${esc(this.t("Task name"))}"></td>
						<td style="width:110px"><input type="number" step="any" class="form-control wz-task-num" data-s="${i}" data-m="${mi}" data-t="${j}" data-col="weight_percent" value="${t.weight_percent ?? ""}" placeholder="%"></td>
						<td style="width:130px"><input type="number" step="any" class="form-control wz-task-cost" data-s="${i}" data-m="${mi}" data-t="${j}" data-col="planned_cost" value="${t.planned_cost ?? ""}" placeholder="${esc(this.t("Cost"))}"></td>
						<td style="width:40px"><button type="button" class="btn btn-xs btn-danger wz-task-del" data-s="${i}" data-m="${mi}" data-t="${j}"><i class="fa fa-trash"></i></button></td>
					</tr>`).join("");
				return `
				<div class="wz-milestone-card">
					<div class="d-flex align-items-center mb-1" style="gap:6px">
						<i class="fa fa-flag text-muted"></i>
						<input type="text" class="form-control input-sm wz-ms-name" data-s="${i}" data-m="${mi}" value="${esc(m.milestone_name || "")}" placeholder="${esc(this.t("Milestone name"))}" style="max-width:320px">
						<input type="number" step="any" class="form-control input-sm wz-ms-num" data-s="${i}" data-m="${mi}" data-col="weight_percent" value="${m.weight_percent ?? ""}" placeholder="%" style="width:80px" title="${esc(this.t("Weight %"))}">
						<button type="button" class="btn btn-xs btn-danger wz-ms-del" data-s="${i}" data-m="${mi}"><i class="fa fa-trash"></i></button>
					</div>
					<table class="table table-bordered table-sm" style="margin-bottom:4px">
						<tbody>${taskRows || `<tr><td class="text-muted text-center" colspan="4">${esc(this.t("No tasks"))}</td></tr>`}</tbody>
					</table>
					<button type="button" class="btn btn-xs btn-default wz-task-add" data-s="${i}" data-m="${mi}"><i class="fa fa-plus"></i> ${esc(this.t("Add task"))}</button>
				</div>`;
			}).join("");
			return `
			<div class="wizard-section wz-stage-card">
				<div class="d-flex justify-between align-items-center mb-2">
					<strong><span class="badge badge-secondary">${esc(s.stage_code || "")}</span> ${esc(this.t("Stage"))} ${i + 1}</strong>
					<button type="button" class="btn btn-xs btn-danger wz-stage-del" data-s="${i}"><i class="fa fa-trash"></i> ${esc(this.t("Delete stage"))}</button>
				</div>
				<div class="wizard-form-grid">
					<div class="wizard-field"><label>${esc(this.t("Name (EN)"))}</label>
						<input type="text" class="form-control wz-stage-in" data-s="${i}" data-col="stage_name" value="${esc(s.stage_name || "")}"></div>
					<div class="wizard-field"><label>${esc(this.t("Name (AR)"))}</label>
						<input type="text" class="form-control wz-stage-in" data-s="${i}" data-col="stage_name_ar" value="${esc(s.stage_name_ar || "")}" dir="rtl"></div>
					<div class="wizard-field"><label>${esc(this.t("Type"))}</label>
						<select class="form-control wz-stage-in" data-s="${i}" data-col="stage_type">
							${this._select_options(["PHASE", "MILESTONE", "TASK"], s.stage_type)}</select></div>
					<div class="wizard-field"><label>${esc(this.t("Seq"))}</label>
						<input type="number" class="form-control wz-stage-in" data-s="${i}" data-col="sequence_no" value="${s.sequence_no ?? i + 1}"></div>
					<div class="wizard-field"><label>${esc(this.t("Days"))}</label>
						<input type="number" class="form-control wz-stage-in" data-s="${i}" data-col="duration_days" value="${s.duration_days ?? ""}"></div>
					<div class="wizard-field"><label>${esc(this.t("Weight %"))}</label>
						<input type="number" step="any" class="form-control wz-stage-in" data-s="${i}" data-col="weight_percent" value="${s.weight_percent ?? ""}"></div>
					<div class="wizard-field span-2"><label>${esc(this.t("Depends on (codes)"))}</label>
						<input type="text" class="form-control wz-stage-in" data-s="${i}" data-col="depends_on_codes" value="${esc(s.depends_on_codes || "")}" placeholder="ST-01,ST-02"></div>
				</div>
				<div class="mt-2">
					<div class="d-flex justify-between align-items-center mb-1">
						<small class="text-muted">${esc(this.t("Milestones in this stage"))}</small>
						<button type="button" class="btn btn-xs btn-primary wz-ms-add" data-s="${i}"><i class="fa fa-plus"></i> ${esc(this.t("Add milestone"))}</button>
					</div>
					${msCards || `<div class="text-muted" style="font-size:12px">${esc(this.t("No milestones — add one, or tasks will group under the stage name."))}</div>`}
				</div>
			</div>`;
		}).join("");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${esc(this.t("Stages → Milestones → Tasks"))}</h4>
				<p class="text-muted">${esc(this.t("Strict hierarchy: each stage holds milestones, each milestone holds tasks. Dates and costs roll up automatically."))}</p>
				${stageCards || `<div class="alert alert-info">${esc(this.t("No stages — add one below or pick a template in step 1."))}</div>`}
				<button type="button" class="btn btn-primary btn-sm wz-stage-add"><i class="fa fa-plus"></i> ${esc(this.t("Add stage"))}</button>
			</div>`);
		this.bind_stage_editor(stages);
	}

	bind_stage_editor(stages) {
		const numCols = ["sequence_no", "duration_days", "weight_percent"];
		this.body.find(".wz-stage-in").on("input change", (e) => {
			const $el = $(e.target);
			const s = stages[frappe.utils.cint($el.data("s"))];
			if (!s) return;
			const col = $el.data("col");
			s[col] = (numCols.includes(col) && $el.val() !== "") ? parseFloat($el.val()) : ($el.val() === "" && numCols.includes(col) ? null : $el.val());
		});
		const milestoneOf = (el) => {
			const $el = $(el);
			const s = stages[frappe.utils.cint($el.data("s"))];
			const m = s && s.milestones ? s.milestones[frappe.utils.cint($el.data("m"))] : null;
			return { s, m };
		};
		this.body.find(".wz-ms-name").on("input", (e) => {
			const { m } = milestoneOf(e.target);
			if (m) m.milestone_name = $(e.target).val();
		});
		this.body.find(".wz-ms-num").on("input change", (e) => {
			const { m } = milestoneOf(e.target);
			if (m) m.weight_percent = $(e.target).val() === "" ? null : parseFloat($(e.target).val());
		});
		this.body.find(".wz-task-name,.wz-task-num,.wz-task-cost").on("input", (e) => {
			const $el = $(e.target);
			const { m } = milestoneOf($el);
			if (!m) return;
			const t = m.tasks[frappe.utils.cint($el.data("t"))];
			if (!t) return;
			const col = $el.data("col");
			t[col] = ["weight_percent", "planned_cost"].includes(col)
				? ($el.val() === "" ? null : parseFloat($el.val())) : $el.val();
		});
		this.body.find(".wz-task-add").on("click", (e) => {
			const { m } = milestoneOf(e.currentTarget);
			if (!m) return;
			m.tasks.push({ task_name: "", weight_percent: null, planned_cost: null });
			this.render_step();
		});
		this.body.find(".wz-task-del").on("click", (e) => {
			const $b = $(e.currentTarget);
			const { m } = milestoneOf($b);
			if (m && m.tasks) m.tasks.splice(frappe.utils.cint($b.data("t")), 1);
			this.render_step();
		});
		this.body.find(".wz-ms-del").on("click", (e) => {
			const $b = $(e.currentTarget);
			const s = stages[frappe.utils.cint($b.data("s"))];
			if (s && s.milestones) s.milestones.splice(frappe.utils.cint($b.data("m")), 1);
			this.render_step();
		});
		this.body.find(".wz-ms-add").on("click", (e) => {
			const s = stages[frappe.utils.cint($(e.currentTarget).data("s"))];
			if (!s) return;
			s.milestones = s.milestones || [];
			s.milestones.push({ milestone_name: "", weight_percent: null, tasks: [] });
			this.render_step();
		});
		this.body.find(".wz-stage-del").on("click", (e) => {
			stages.splice(frappe.utils.cint($(e.currentTarget).data("s")), 1);
			this.render_step();
		});
		this.body.find(".wz-stage-add").on("click", () => {
			const seq = stages.reduce((m, s) => Math.max(m, frappe.utils.cint(s.sequence_no) || 0), 0) + 1;
			const ns = {
				stage_code: this._next_stage_code(stages),
				stage_name: "", stage_name_ar: "", stage_type: "TASK",
				sequence_no: seq, duration_days: 10, weight_percent: 0,
				depends_on_codes: "", milestones: [],
			};
			this._normalize_stage(ns);
			stages.push(ns);
			this.render_step();
		});
	}

	render_step8() {
		this._current_key = "workforce";
		const data = this.section_data("workforce");
		data.internal_team = Array.isArray(data.internal_team) ? data.internal_team : [];
		const lookups = (this.ctx && this.ctx.lookups) || {};
		void lookups;
		const bodyRows = data.internal_team.map((r, i) => `
			<tr>
				<td><select class="form-control wf-member" data-idx="${i}">
					<option value="">—</option>
					<optgroup label="${frappe.utils.escape_html(this.t("Employees"))}">${this._lookup_options("employees", r.employee || r.member)}</optgroup>
					<optgroup label="${frappe.utils.escape_html(this.t("Users"))}">${this._lookup_options("users", r.employee || r.member)}</optgroup>
				</select></td>
				<td><input type="text" class="form-control wf-c" list="wf-roles" data-idx="${i}" data-col="role_in_project" value="${frappe.utils.escape_html(r.role_in_project || "")}" placeholder="${frappe.utils.escape_html(this.t("Role"))}"></td>
				<td style="width:110px"><input type="number" step="any" class="form-control wf-c" data-idx="${i}" data-col="allocation_percent" value="${r.allocation_percent ?? ""}"></td>
				<td style="width:40px"><button type="button" class="btn btn-xs btn-danger wf-del" data-idx="${i}"><i class="fa fa-trash"></i></button></td>
			</tr>`).join("");
		const roleOpts = ["Project Manager", "Project Engineer", "Site Engineer", "Supervisor", "QS / Quantity Surveyor", "Accountant", "HSE Officer", "Admin", "Member"];
		this.set_step_body(`
			${this.section_enabled("team") || this.section_enabled("resources") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Workforce & internal team")}</h4>
				<p class="text-muted">${this.t("Employees are fetched automatically — pick from existing records. Temporary labor and crews go under Suppliers & Subcontractors.")}</p>
				<div class="table-responsive"><table class="table table-bordered table-sm">
					<thead><tr><th>${this.t("Employee / User")}</th><th>${this.t("Role")}</th><th>${this.t("Allocation %")}</th><th></th></tr></thead>
					<tbody>${bodyRows || `<tr><td colspan="4" class="text-muted text-center">${this.t("No team members — click Add row.")}</td></tr>`}</tbody>
				</table></div>
				<datalist id="wf-roles">${roleOpts.map((o) => `<option value="${o}">`).join("")}</datalist>
				<button type="button" class="btn btn-xs btn-primary wf-add"><i class="fa fa-plus"></i> ${this.t("Add row")}</button>
			</div>` : `<div class="alert alert-info">${this.t("No workforce section for this template.")}</div>`}`);
		const rows = data.internal_team;
		this.body.find(".wf-add").on("click", () => { rows.push({}); this.render_step(); });
		this.body.find(".wf-del").on("click", (e) => { rows.splice(frappe.utils.cint($(e.currentTarget).data("idx")), 1); this.render_step(); });
		this.body.find(".wf-member").on("change", (e) => {
			const i = frappe.utils.cint($(e.target).data("idx"));
			rows[i] = rows[i] || {};
			rows[i].employee = $(e.target).val();
		});
		this.body.find(".wf-c").on("input", (e) => {
			const $el = $(e.target);
			const i = frappe.utils.cint($el.data("idx"));
			rows[i] = rows[i] || {};
			rows[i][$el.data("col")] = $el.data("col") === "allocation_percent" && $el.val() !== ""
				? parseFloat($el.val()) : $el.val();
		});
	}

	render_step9() {
		this._current_key = "suppliers";
		const data = this.section_data("suppliers");
		data.suppliers = Array.isArray(data.suppliers) ? data.suppliers : [];
		const SUPPLIER_TYPES = ["Supplier", "Subcontractor", "Consultant", "Other"];
		const bodyRows = data.suppliers.map((r, i) => `
			<tr>
				<td><select class="form-control sp-type" data-idx="${i}">
					<option value="">—</option>${this._select_options(SUPPLIER_TYPES, r.party_type)}</select></td>
				<td>${this._party_picker_html(r, i, "sp")}</td>
				<td><input type="text" class="form-control sp-c" data-idx="${i}" data-col="scope" value="${frappe.utils.escape_html(r.scope || "")}" placeholder="${frappe.utils.escape_html(this.t("Scope of work"))}"></td>
				<td><input type="text" class="form-control sp-c" data-idx="${i}" data-col="scope_detail" value="${frappe.utils.escape_html(r.scope_detail || "")}" placeholder="${frappe.utils.escape_html(this.t("Details"))}"></td>
				<td style="width:90px"><input type="number" step="any" class="form-control sp-c" data-idx="${i}" data-col="duration_days" value="${r.duration_days ?? ""}" placeholder="${this.t("Days")}"></td>
				<td style="width:120px"><input type="number" step="any" class="form-control sp-c" data-idx="${i}" data-col="cost" value="${r.cost ?? ""}" placeholder="${this.t("Est. cost")}"></td>
				<td style="width:40px"><button type="button" class="btn btn-xs btn-danger sp-del" data-idx="${i}"><i class="fa fa-trash"></i></button></td>
			</tr>`).join("");
		const spTotal = data.suppliers.reduce((a, r) => a + (parseFloat(r.cost) || 0), 0);
		this.set_step_body(`
			${this.section_enabled("parties") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Suppliers & subcontractors")}</h4>
				<p class="text-muted">${this.t("Suppliers are fetched automatically from existing records. Optional — not required to create the project. Costs roll up into the budget automatically.")}</p>
				<div class="table-responsive"><table class="table table-bordered table-sm">
					<thead><tr><th>${this.t("Type")}</th><th>${this.t("Supplier / Subcontractor")}</th><th>${this.t("Scope of work")}</th><th>${this.t("Details")}</th><th>${this.t("Days")}</th><th>${this.t("Est. cost")}</th><th></th></tr></thead>
					<tbody>${bodyRows || `<tr><td colspan="7" class="text-muted text-center">${this.t("No suppliers — click Add row.")}</td></tr>`}</tbody>
					${data.suppliers.length ? `<tfoot><tr><th colspan="5" class="text-right">${this.t("Total")}</th><th>${this.money(spTotal)}</th><th></th></tr></tfoot>` : ""}
				</table></div>
				<button type="button" class="btn btn-xs btn-primary sp-add"><i class="fa fa-plus"></i> ${this.t("Add row")}</button>
			</div>` : `<div class="alert alert-info">${this.t("No suppliers section for this template.")}</div>`}`);
		const rows = data.suppliers;
		this.body.find(".sp-add").on("click", () => { rows.push({ party_type: "Supplier" }); this.render_step(); });
		this.body.find(".sp-del").on("click", (e) => { rows.splice(frappe.utils.cint($(e.currentTarget).data("idx")), 1); this.render_step(); });
		this.body.find(".sp-type").on("change", (e) => {
			const i = frappe.utils.cint($(e.target).data("idx"));
			rows[i] = rows[i] || {};
			rows[i].party_type = $(e.target).val();
			rows[i].party = "";
			this.render_step();
		});
		this.body.find(".sp-party").on("input change", (e) => {
			const i = frappe.utils.cint($(e.target).data("idx"));
			rows[i] = rows[i] || {};
			rows[i].party = $(e.target).val();
		});
		this.body.find(".sp-c").on("input change", (e) => {
			const $el = $(e.target);
			const i = frappe.utils.cint($el.data("idx"));
			rows[i] = rows[i] || {};
			const col = $el.data("col");
			rows[i][col] = ["duration_days", "cost"].includes(col) && $el.val() !== "" ? parseFloat($el.val()) : $el.val();
		});
	}

	render_step10() {
		this._current_key = "materials";
		const data = this.section_data("materials");
		data.materials = Array.isArray(data.materials) ? data.materials : [];
		const uomOpts = (cur) => `<option value="">—</option>` + (((this.ctx || {}).lookups || {}).uoms || [])
			.map((u) => `<option value="${frappe.utils.escape_html(u.name)}" ${u.name === cur ? "selected" : ""}>${frappe.utils.escape_html(u.name)}</option>`).join("");
		const rowAmount = (r) => (parseFloat(r.qty) || 0) * (parseFloat(r.unit_cost) || parseFloat(r.unit_rate) || 0);
		const bodyRows = data.materials.map((r, i) => `
			<tr>
				<td><select class="form-control mt-item" data-idx="${i}">
					<option value="">—</option>${this._lookup_options("items", r.item)}</select></td>
				<td style="width:100px"><input type="number" step="any" class="form-control mt-c" data-idx="${i}" data-col="qty" value="${r.qty ?? ""}"></td>
				<td style="width:100px"><select class="form-control mt-c" data-idx="${i}" data-col="uom">${uomOpts(r.uom)}</select></td>
				<td style="width:120px"><input type="number" step="any" class="form-control mt-c" data-idx="${i}" data-col="unit_cost" value="${r.unit_cost ?? ""}" placeholder="${this.t("Unit cost")}"></td>
				<td style="width:120px"><input type="number" step="any" class="form-control mt-c" data-idx="${i}" data-col="unit_rate" value="${r.unit_rate ?? ""}" placeholder="${this.t("Sell rate")}"></td>
				<td style="width:120px" class="text-right mt-amt">${this.money(rowAmount(r))}</td>
				<td><input type="text" class="form-control mt-c" data-idx="${i}" data-col="purpose" value="${frappe.utils.escape_html(r.purpose || "")}"></td>
				<td style="width:40px"><button type="button" class="btn btn-xs btn-danger mt-del" data-idx="${i}"><i class="fa fa-trash"></i></button></td>
			</tr>`).join("");
		const matTotal = data.materials.reduce((a, r) => a + rowAmount(r), 0);
		this.set_step_body(`
			${this.section_enabled("materials") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Materials & equipment")}</h4>
				<p class="text-muted">${this.t("Each row becomes a contract item (BOQ line) with quantity and selling price. Item is optional — describe the work/material in Purpose.")}</p>
				<div class="table-responsive"><table class="table table-bordered table-sm">
					<thead><tr><th>${this.t("Item / Material")}</th><th>${this.t("Qty")}</th><th>${this.t("UOM")}</th><th>${this.t("Unit cost")}</th><th>${this.t("Sell rate")}</th><th>${this.t("Amount")}</th><th>${this.t("Purpose")}</th><th></th></tr></thead>
					<tbody>${bodyRows || `<tr><td colspan="8" class="text-muted text-center">${this.t("No rows")}</td></tr>`}</tbody>
					${data.materials.length ? `<tfoot><tr><th colspan="5" class="text-right">${this.t("Total")}</th><th class="mt-total">${this.money(matTotal)}</th><th colspan="2"></th></tr></tfoot>` : ""}
				</table></div>
				<button type="button" class="btn btn-xs btn-primary mt-add"><i class="fa fa-plus"></i> ${this.t("Add row")}</button>
			</div>` : `<div class="alert alert-info">${this.t("No materials section for this template.")}</div>`}`);
		const rows = data.materials;
		const lookups = (this.ctx && this.ctx.lookups) || {};
		const refreshTotals = () => {
			let total = 0;
			rows.forEach((r, i) => {
				const amt = rowAmount(r);
				total += amt;
				this.body.find(".mt-amt").eq(i).text(this.money(amt));
			});
			this.body.find(".mt-total").text(this.money(total));
		};
		this.body.find(".mt-add").on("click", () => { rows.push({}); this.render_step(); });
		this.body.find(".mt-del").on("click", (e) => { rows.splice(frappe.utils.cint($(e.currentTarget).data("idx")), 1); this.render_step(); });
		this.body.find(".mt-item").on("change", (e) => {
			const i = frappe.utils.cint($(e.target).data("idx"));
			rows[i] = rows[i] || {};
			rows[i].item = $(e.target).val();
			const it = (lookups.items || []).find((r) => r.name === rows[i].item);
			if (!it) return;
			if (it.stock_uom && !rows[i].uom) {
				rows[i].uom = it.stock_uom;
				this.body.find(`.mt-c[data-idx="${i}"][data-col="uom"]`).val(it.stock_uom);
			}
			const rate = parseFloat(it.standard_buying_rate) || parseFloat(it.standard_selling_rate) || 0;
			if (rate && !rows[i].unit_cost) {
				rows[i].unit_cost = rate;
				this.body.find(`.mt-c[data-idx="${i}"][data-col="unit_cost"]`).val(rate);
			}
			if (it.standard_selling_rate && !rows[i].unit_rate) {
				rows[i].unit_rate = parseFloat(it.standard_selling_rate);
				this.body.find(`.mt-c[data-idx="${i}"][data-col="unit_rate"]`).val(it.standard_selling_rate);
			}
			refreshTotals();
		});
		this.body.find(".mt-c").on("input change", (e) => {
			const $el = $(e.target);
			const i = frappe.utils.cint($el.data("idx"));
			rows[i] = rows[i] || {};
			const col = $el.data("col");
			rows[i][col] = ["qty", "unit_cost", "unit_rate"].includes(col) && $el.val() !== "" ? parseFloat($el.val()) : $el.val();
			refreshTotals();
		});
	}

	_budget_categories() {
		return ["Direct Material", "Direct Labor", "Subcontractors", "Equipment & Machinery",
			"Site Overheads", "Professional Fees", "Permits & Approvals", "Contingency", "Other"];
	}

	// aggregate cost lines from materials / suppliers / stage tasks so the
	// budget writes itself — the user only reviews and adjusts.
	_auto_budget_lines() {
		const lines = [];
		const mats = (((this.section_data("materials") || {}).materials) || []).filter((r) => r && (r.item || r.purpose));
		const matCost = mats.reduce((a, r) => a + (parseFloat(r.qty) || 0) * (parseFloat(r.unit_cost) || parseFloat(r.unit_rate) || 0), 0);
		const matQty = mats.reduce((a, r) => a + (parseFloat(r.qty) || 0), 0);
		if (matCost) lines.push({ description: this.t("Materials & equipment"), cost_category: "Direct Material", qty: matQty || null, unit_cost: null, planned_amount: matCost });
		const sups = (((this.section_data("suppliers") || {}).suppliers) || []).filter((r) => r && r.party);
		const supCost = sups.reduce((a, r) => a + (parseFloat(r.cost) || 0), 0);
		if (supCost) lines.push({ description: this.t("Subcontractors & suppliers"), cost_category: "Subcontractors", planned_amount: supCost });
		const stages = this._ensure_wizard_stages();
		let taskCost = 0;
		stages.forEach((s) => (s.milestones || []).forEach((m) => (m.tasks || []).forEach((t) => { taskCost += parseFloat(t.planned_cost) || 0; })));
		if (taskCost) lines.push({ description: this.t("Project execution (tasks)"), cost_category: "Direct Labor", planned_amount: taskCost });
		const team = (((this.section_data("workforce") || {}).internal_team) || []).length;
		if (team && !taskCost) lines.push({ description: this.t("Internal team"), cost_category: "Direct Labor", planned_amount: null });
		return lines;
	}

	render_step11() {
		this._current_key = "budget";
		const f = this.fields_data("budget");
		const data = this.section_data("budget");
		data.lines = Array.isArray(data.lines) ? data.lines : [];
		const cats = this._budget_categories();
		const catOpts = (cur) => `<option value="">—</option>` + cats.map((c) =>
			`<option value="${c}" ${c === cur ? "selected" : ""}>${this.t(c)}</option>`).join("");
		const lineAmount = (r) => {
			const q = parseFloat(r.qty), u = parseFloat(r.unit_cost);
			if (!isNaN(q) && !isNaN(u) && q && u) return q * u;
			return parseFloat(r.planned_amount) || 0;
		};
		const bodyRows = data.lines.map((r, i) => `
			<tr>
				<td><input type="text" class="form-control bg-c" data-idx="${i}" data-col="description" value="${frappe.utils.escape_html(r.description || "")}"></td>
				<td style="width:170px"><select class="form-control bg-c" data-idx="${i}" data-col="cost_category">${catOpts(r.cost_category)}</select></td>
				<td style="width:90px"><input type="number" step="any" class="form-control bg-c" data-idx="${i}" data-col="qty" value="${r.qty ?? ""}"></td>
				<td style="width:120px"><input type="number" step="any" class="form-control bg-c" data-idx="${i}" data-col="unit_cost" value="${r.unit_cost ?? ""}"></td>
				<td style="width:130px" class="text-right bg-amt">${this.money(lineAmount(r))}</td>
				<td style="width:40px"><button type="button" class="btn btn-xs btn-danger bg-del" data-idx="${i}"><i class="fa fa-trash"></i></button></td>
			</tr>`).join("");
		const linesTotal = data.lines.reduce((a, r) => a + lineAmount(r), 0);
		const contingency = parseFloat(f.contingency_percent) || 0;
		const grandTotal = linesTotal * (1 + contingency / 100);
		this.set_step_body(`
			${this.section_enabled("budget_lines") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Budget lines")}</h4>
				<p class="text-muted">${this.t("Amount = Qty × Unit cost when both are set, otherwise the planned amount. Use Auto-fill to pull costs from materials, suppliers and tasks.")}</p>
				<p><button type="button" class="btn btn-sm btn-default" id="bg-autofill"><i class="fa fa-magic"></i> ${this.t("Auto-fill from project data")}</button></p>
				<div class="table-responsive"><table class="table table-bordered table-sm">
					<thead><tr><th>${this.t("Description")}</th><th>${this.t("Category")}</th><th>${this.t("Qty")}</th><th>${this.t("Unit cost")}</th><th>${this.t("Amount")}</th><th></th></tr></thead>
					<tbody>${bodyRows || `<tr><td colspan="6" class="text-muted text-center">${this.t("No lines — auto-fill or add manually.")}</td></tr>`}</tbody>
					${data.lines.length ? `<tfoot>
						<tr><th colspan="4" class="text-right">${this.t("Lines total")}</th><th class="bg-lines-total">${this.money(linesTotal)}</th><th></th></tr>
						<tr><th colspan="4" class="text-right">${this.t("With contingency")} (${contingency}%)</th><th class="bg-grand-total"><strong>${this.money(grandTotal)}</strong></th><th></th></tr>
					</tfoot>` : ""}
				</table></div>
				<button type="button" class="btn btn-xs btn-primary bg-add"><i class="fa fa-plus"></i> ${this.t("Add line")}</button>
				<div class="wizard-form-grid mt-3">
					<div class="wizard-field"><label>${this.t("Total Budget")}</label>
						<input type="number" step="any" class="form-control pf-input" id="bg-total" data-field="total_budget" value="${f.total_budget ?? this.setup?.budget ?? ""}"></div>
					<div class="wizard-field"><label>${this.t("Contingency %")}</label>
						<input type="number" step="any" class="form-control pf-input" id="bg-contingency" data-field="contingency_percent" value="${f.contingency_percent ?? ""}"></div>
				</div>
				<small class="text-muted">${this.t("Total Budget auto-fills from the lines + contingency — override only if needed.")}</small>
			</div>` : `<div class="alert alert-info">${this.t("No budget section for this template.")}</div>`}`);
		const rows = data.lines;
		const syncAmounts = () => {
			rows.forEach((r, i) => {
				r.planned_amount = lineAmount(r) || null;
				this.body.find(".bg-amt").eq(i).text(this.money(lineAmount(r)));
			});
			const lt = rows.reduce((a, r) => a + lineAmount(r), 0);
			const c = parseFloat(this.body.find("#bg-contingency").val()) || 0;
			this.body.find(".bg-lines-total").text(this.money(lt));
			this.body.find(".bg-grand-total").html(`<strong>${this.money(lt * (1 + c / 100))}</strong>`);
			const tf = this.body.find("#bg-total");
			if (tf.length && !tf.data("touched")) tf.val(lt * (1 + c / 100));
		};
		this.body.find("#bg-autofill").on("click", () => {
			const auto = this._auto_budget_lines();
			if (!auto.length) { frappe.show_alert({ message: this.t("No cost data found in materials, suppliers or tasks."), indicator: "orange" }); return; }
			data.lines = auto.concat(data.lines.filter((r) => r && (r.description || r.planned_amount)));
			this.render_step();
			frappe.show_alert({ message: `${this.t("Budget lines generated")}: ${auto.length}`, indicator: "green" });
		});
		this.body.find(".bg-add").on("click", () => { rows.push({ cost_category: "Other" }); this.render_step(); });
		this.body.find(".bg-del").on("click", (e) => { rows.splice(frappe.utils.cint($(e.currentTarget).data("idx")), 1); this.render_step(); });
		this.body.find(".bg-c").on("input change", (e) => {
			const $el = $(e.target);
			const i = frappe.utils.cint($el.data("idx"));
			rows[i] = rows[i] || {};
			const col = $el.data("col");
			rows[i][col] = ["qty", "unit_cost"].includes(col) && $el.val() !== "" ? parseFloat($el.val()) : $el.val();
			syncAmounts();
		});
		this.body.find("#bg-total").on("input", () => this.body.find("#bg-total").data("touched", 1));
		this.body.find("#bg-contingency").on("input change", syncAmounts);
		this.bind_profile_inputs("budget");
	}

	_default_documents() {
		return [
			{ title: "Contract Agreement", doc_type: "Contract", reference: "Signed contract — main agreement" },
			{ title: "Bill of Quantities (BOQ)", doc_type: "Report", reference: "Priced BOQ approved by client" },
			{ title: "Technical Specifications", doc_type: "Report", reference: "Specs & standards governing the works" },
			{ title: "Architectural Drawings", doc_type: "Drawing", reference: "Latest revision set" },
			{ title: "Structural / MEP Drawings", doc_type: "Drawing", reference: "Latest revision set" },
			{ title: "Permits & Approvals", doc_type: "Permit", reference: "Building permit, NOC, municipality approvals" },
			{ title: "Insurance Certificates", doc_type: "Report", reference: "CAR / All-risk / Third-party policies" },
			{ title: "HSE Plan", doc_type: "Report", reference: "Health, safety & environment management plan" },
			{ title: "Handover Protocol", doc_type: "Report", reference: "Defects liability & taking-over certificate" },
		];
	}

	render_step12() {
		this._current_key = "documents";
		const data = this.section_data("documents");
		data.documents = Array.isArray(data.documents) ? data.documents : [];
		// auto-seed the standard document checklist once — user edits/deletes freely
		if (!data._seeded && !data.documents.length) {
			data.documents = this._default_documents();
			data._seeded = 1;
		}
		const DOC_TYPES = ["Contract", "Drawing", "Permit", "Report", "Letter", "Email", "Minutes", "Other"];
		const typeOpts = (cur) => `<option value="">—</option>` + DOC_TYPES.map((o) =>
			`<option value="${o}" ${o === cur ? "selected" : ""}>${this.t(o)}</option>`).join("");
		const esc = frappe.utils.escape_html;
		const bodyRows = data.documents.map((r, i) => `
			<tr>
				<td><input type="text" class="form-control dc-c" data-idx="${i}" data-col="title" value="${esc(r.title || "")}"></td>
				<td style="width:130px"><select class="form-control dc-c" data-idx="${i}" data-col="doc_type">${typeOpts(r.doc_type)}</select></td>
				<td><input type="text" class="form-control dc-c" data-idx="${i}" data-col="reference" value="${esc(r.reference || "")}" placeholder="${esc(this.t("Reference / Notes"))}"></td>
				<td style="width:170px">
					${r.file_url
						? `<a href="${esc(r.file_url)}" target="_blank" class="dc-file"><i class="fa fa-paperclip"></i> ${esc(r.file_name || "Attached")}</a>`
						: `<button type="button" class="btn btn-xs btn-default dc-upload" data-idx="${i}"><i class="fa fa-upload"></i> ${esc(this.t("Upload"))}</button>`}
				</td>
				<td style="width:40px"><button type="button" class="btn btn-xs btn-danger dc-del" data-idx="${i}"><i class="fa fa-trash"></i></button></td>
			</tr>`).join("");
		this.set_step_body(`
			${this.section_enabled("documents") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Documents & attachments")}</h4>
				<p class="text-muted">${this.t("Standard project documents are pre-listed — attach files now or add your own rows. Files attach to the generated project automatically.")}</p>
				<div class="table-responsive"><table class="table table-bordered table-sm">
					<thead><tr><th>${this.t("Document")}</th><th>${this.t("Type")}</th><th>${this.t("Reference / Notes")}</th><th>${this.t("File")}</th><th></th></tr></thead>
					<tbody>${bodyRows || `<tr><td colspan="5" class="text-muted text-center">${this.t("No documents")}</td></tr>`}</tbody>
				</table></div>
				<button type="button" class="btn btn-xs btn-primary dc-add"><i class="fa fa-plus"></i> ${this.t("Add document")}</button>
			</div>` : `<div class="alert alert-info">${this.t("No documents section for this template.")}</div>`}`);
		const rows = data.documents;
		this.body.find(".dc-add").on("click", () => { rows.push({ doc_type: "Report" }); this.render_step(); });
		this.body.find(".dc-del").on("click", (e) => { rows.splice(frappe.utils.cint($(e.currentTarget).data("idx")), 1); this.render_step(); });
		this.body.find(".dc-c").on("input change", (e) => {
			const $el = $(e.target);
			const i = frappe.utils.cint($el.data("idx"));
			rows[i] = rows[i] || {};
			rows[i][$el.data("col")] = $el.val();
		});
		this.body.find(".dc-upload").on("click", (e) => this._upload_document(e.currentTarget));
	}

	_upload_document(btn) {
		const idx = frappe.utils.cint($(btn).data("idx"));
		const rows = (this.section_data("documents").documents) || [];
		const row = rows[idx];
		if (!row || !this.setup_name) return;
		const input = document.createElement("input");
		input.type = "file";
		input.onchange = () => {
			const file = input.files && input.files[0];
			if (!file) return;
			frappe.show_alert({ message: this.t("Uploading..."), indicator: "blue" });
			const fd = new FormData();
			fd.append("file", file);
			fd.append("doctype", "PM Project Setup");
			fd.append("docname", this.setup_name);
			fd.append("is_private", "0");
			fd.append("folder", "Home/Attachments");
			fetch("/api/method/frappe.handler.upload_file", {
				method: "POST",
				headers: { "X-Frappe-CSRF-Token": frappe.csrf_token || "" },
				body: fd,
				credentials: "same-origin",
			}).then((res) => res.json()).then((r) => {
				const msg = r && r.message;
				const fileUrl = msg && (msg.file_url || (msg.message && msg.message.file_url));
				if (fileUrl) {
					row.file_url = fileUrl;
					row.file_name = file.name || fileUrl.split("/").pop();
					frappe.show_alert({ message: this.t("File attached"), indicator: "green" });
					this.render_step();
				} else {
					frappe.msgprint({ message: this.server_error_message(r, this.t("Upload failed.")), indicator: "red" });
				}
			}).catch(() => frappe.msgprint({ message: this.t("Upload failed."), indicator: "red" }));
		};
		input.click();
	}

	// mirror of project_bundle._create_stages date distribution — used for
	// the live schedule preview (stages sequential, milestones/tasks inherit).
	_compute_schedule() {
		const f = this.fields_data("schedule");
		const s = this.setup || {};
		const stages = this._ensure_wizard_stages()
			.slice()
			.sort((a, b) => (parseInt(a.sequence_no) || 0) - (parseInt(b.sequence_no) || 0));
		if (!stages.length) return { rows: [], start: null, end: null };
		const startStr = f.start_date || s.start_date;
		const start = startStr ? new Date(startStr + "T00:00:00") : new Date();
		const endStr = f.end_date || s.end_date;
		const end = endStr ? new Date(endStr + "T00:00:00") : null;
		const spanDays = end ? Math.max(1, Math.round((end - start) / 86400000) + 1)
			: stages.reduce((a, x) => a + Math.max(1, parseInt(x.duration_days) || 1), 0);
		const totalWeight = stages.reduce((a, x) => a + (parseFloat(x.weight_percent) || 0), 0) || 100;
		const cursor = new Date(start);
		const rows = [];
		stages.forEach((st) => {
			const days = Math.max(1, parseInt(st.duration_days) || Math.max(1, Math.round(spanDays * (parseFloat(st.weight_percent) || 0) / totalWeight)) || 1);
			const sd = new Date(cursor);
			const ed = new Date(cursor);
			ed.setDate(ed.getDate() + days - 1);
			cursor.setDate(cursor.getDate() + days);
			// milestones split the stage window evenly (weighted if set)
			const ms = (st.milestones || []).filter((m) => m && (m.milestone_name || "").trim());
			const msWeight = ms.reduce((a, m) => a + (parseFloat(m.weight_percent) || 0), 0);
			let mcur = new Date(sd);
			const mrows = ms.map((m) => {
				const mdays = msWeight
					? Math.max(1, Math.round(days * (parseFloat(m.weight_percent) || 0) / msWeight))
					: Math.max(1, Math.round(days / ms.length));
				const msd = new Date(mcur);
				const med = new Date(mcur);
				med.setDate(med.getDate() + mdays - 1);
				if (med > ed) med.setTime(ed.getTime());
				mcur = new Date(med);
				mcur.setDate(mcur.getDate() + 1);
				return { name: m.milestone_name, tasks: (m.tasks || []).filter((t) => t && t.task_name).length, start: msd, end: med };
			});
			rows.push({ stage: st, start: sd, end: ed, days, milestones: mrows });
		});
		return { rows, start, end: rows.length ? rows[rows.length - 1].end : null, totalDays: spanDays };
	}

	_fmt_d(d) { return d ? frappe.datetime.obj_to_user(d) : "—"; }

	render_step13() {
		this._current_key = "schedule";
		const f = this.fields_data("schedule");
		const s = this.setup || {};
		const sched = this._compute_schedule();
		const totalDays = sched.totalDays || 0;
		const projectStart = sched.start;
		const projectEnd = sched.end;
		const esc = frappe.utils.escape_html;
		const pct = (d) => {
			if (!projectStart || !projectEnd || !d) return 0;
			const span = Math.max(1, (projectEnd - projectStart) / 86400000);
			return Math.max(0, Math.min(100, Math.round(((d - projectStart) / 86400000) / span * 100)));
		};
		const bar = (st, en, cls) => {
			const l = pct(st), r = 100 - pct(en);
			return `<div class="wz-gantt-bar ${cls}" style="left:${l}%;width:${Math.max(1, 100 - l - r)}%"></div>`;
		};
		const timelineRows = sched.rows.map((r) => {
			const msRows = r.milestones.map((m) => `
				<tr class="wz-ms-row">
					<td class="text-muted" style="padding-right:20px">└ ${esc(m.name)} <small>(${m.tasks} ${esc(this.t("tasks"))})</small></td>
					<td>${this._fmt_d(m.start)} → ${this._fmt_d(m.end)}</td>
					<td></td>
				</tr>`).join("");
			return `
			<tr>
				<td><strong>${esc(r.stage.stage_name || r.stage.stage_code || "")}</strong> <small class="text-muted">${esc(r.stage.stage_code || "")}</small></td>
				<td>${this._fmt_d(r.start)} → ${this._fmt_d(r.end)} <small class="text-muted">(${r.days}d)</small></td>
				<td class="wz-gantt"><div class="wz-gantt-track">${bar(r.start, r.end, "wz-gantt-stage")}</div></td>
			</tr>${msRows}`;
		}).join("");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Schedule")}</h4>
				<p class="text-muted">${this.t("Dates are computed automatically: stages run sequentially, milestones and tasks inherit their stage window. Set start/end to bound the whole project.")}</p>
				<div class="wizard-form-grid">
					<div class="wizard-field"><label>${this.t("Start Date")}</label>
						<input type="date" class="form-control pf-input" data-field="start_date" value="${f.start_date || s.start_date || ""}"></div>
					<div class="wizard-field"><label>${this.t("End Date")} <small class="text-muted">(${this.t("auto if empty")})</small></label>
						<input type="date" class="form-control pf-input" data-field="end_date" value="${f.end_date || s.end_date || ""}"></div>
					<div class="wizard-field"><label>${this.t("Working days / week")}</label>
						<input type="number" class="form-control pf-input" data-field="working_days_per_week" value="${f.working_days_per_week ?? ""}"></div>
				</div>
				${sched.rows.length ? `
				<div class="mt-3">
					<div class="d-flex justify-between mb-1">
						<strong>${this.t("Auto schedule preview")}</strong>
						<span class="text-muted">${this._fmt_d(projectStart)} → ${this._fmt_d(projectEnd)} · ${totalDays} ${this.t("days")}</span>
					</div>
					<div class="table-responsive"><table class="table table-sm" style="font-size:12px">
						<thead><tr><th>${this.t("Stage / Milestone")}</th><th>${this.t("Dates")}</th><th style="width:30%"></th></tr></thead>
						<tbody>${timelineRows}</tbody>
					</table></div>
				</div>` : `<div class="alert alert-info mt-2">${this.t("No stages yet — pick a template in step 1 or add stages in step 7.")}</div>`}
			</div>`);
		this.bind_profile_inputs("schedule");
	}

	render_step14() {
		this._current_key = "quality";
		const cols = [
			{ key: "risk_title", label: "Risk / Issue" },
			{ key: "category", label: "Category" },
			{ key: "mitigation", label: "Mitigation" },
		];
		const f = this.fields_data("quality");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Quality & risks")}</h4>
				<div class="wizard-form-grid">
					<div class="wizard-field span-2"><label>${this.t("Quality requirements / standards")}</label>
						<textarea class="form-control pf-input" data-field="quality_requirements" rows="3">${frappe.utils.escape_html(f.quality_requirements || "")}</textarea></div>
				</div>
				${this.section_enabled("risks") ? this.repeatable_table("quality", "risks", cols) : ""}
			</div>`);
		this.bind_repeatable("quality");
		this.bind_profile_inputs("quality");
	}

	render_step15() {
		this._current_key = "review";
		const s = this.setup || {};
		const basics = this.fields_data("basics") || {};
		const name = basics.project_name || s.project_name || "—";
		const tpl = this.template ? `${this.template.template_name || this.template.name} (${this.template.template_name_ar || ""})` : "—";
		const custName = basics.customer || s.customer || "";
		const mgrName = basics.project_manager || s.project_manager || "";
		const wStages = this._ensure_wizard_stages();
		const stages = wStages.length || (this.payload.template_stages || []).length;
		const msCount = wStages.reduce((a, s) => a + ((s.milestones || []).length), 0);
		const taskCount = wStages.reduce((a, s) => a + (s.milestones || []).reduce((b, m) => b + ((m.tasks || []).filter((t) => t && t.task_name).length), 0), 0);
		const budgetLines = ((this.section_data("budget").lines) || []).length;
		const team = ((this.section_data("workforce").internal_team) || []).length;
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Review & generate")}</h4>
				<div class="wizard-review-grid">
					<div class="review-item"><span class="review-label">${this.t("Project")}</span><span class="review-value">${frappe.utils.escape_html(name)}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Template")}</span><span class="review-value">${frappe.utils.escape_html(tpl)}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Company")}</span><span class="review-value">${frappe.utils.escape_html(this.lookup_label_for("companies", s.company) || "—")}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Branch")}</span><span class="review-value">${frappe.utils.escape_html(this.lookup_label_for("branches", s.branch) || "—")}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Customer")}</span><span class="review-value">${frappe.utils.escape_html(this.lookup_label_for("customers", custName) || "—")}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Project Manager")}</span><span class="review-value">${frappe.utils.escape_html(this.lookup_label_for("users", mgrName) || "—")}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Budget")}</span><span class="review-value">${this.money(basics.budget ?? s.budget ?? 0)}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Stages")}</span><span class="review-value">${stages}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Milestones")}</span><span class="review-value">${msCount}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Tasks")}</span><span class="review-value">${taskCount}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Budget lines")}</span><span class="review-value">${budgetLines}</span></div>
					<div class="review-item"><span class="review-label">${this.t("Team members")}</span><span class="review-value">${team}</span></div>
				</div>
				<div class="alert alert-info mt-3">
					<i class="fa fa-info-circle"></i> ${this.t("Generating creates a Project, its stages/tasks, a draft budget and the project team. Template changes later will NOT affect this project.")}
				</div>
			</div>`);
	}

	// ── persistence ──────────────────────────────────────────────────────
	ensure_setup(cb) {
		frappe.call({
			method: "omnexa_projects_pm.wizard.wizard_api.create_setup",
			callback: (r) => {
				this.setup_name = r.message.name;
				this.setup = { name: this.setup_name };
				const url = new URL(window.location.href);
				url.searchParams.set("setup", this.setup_name);
				window.history.replaceState({}, "", url);
				cb && cb();
			},
			error: (r) => frappe.msgprint({ message: this.server_error_message(r, ""), indicator: "red" }),
		});
	}

	save_current_step(cb) {
		if (!this.setup_name) {
			this.ensure_setup(() => this.save_current_step(cb));
			return;
		}
		const key = (this.ctx.steps[this.step - 1] || {}).key;
		const data = this.collect_step_data(key);
		// promote schedule dates back to basics-level fields for the backend
		if (key === "schedule") {
			const f = this.fields_data("schedule");
			data.fields = data.fields || {};
			if (f.start_date) data.fields.start_date = f.start_date;
			if (f.end_date) data.fields.end_date = f.end_date;
		}
		if (key === "basics" || key === "schedule") {
			data.fields = Object.assign({}, data.fields || {}, this.fields_data(key));
		}
		this.set_busy(true);
		frappe.call({
			method: "omnexa_projects_pm.wizard.wizard_api.save_wizard_step",
			args: { setup_name: this.setup_name, step: this.step, data: JSON.stringify(data) },
			callback: () => { this.set_busy(false); cb && cb(); },
			error: (r) => { this.set_busy(false); frappe.msgprint({ message: this.server_error_message(r, ""), indicator: "red" }); },
		});
	}

	save_draft() {
		this.save_current_step(() => frappe.show_alert({ message: this.t("Draft saved"), indicator: "green" }));
	}

	generate() {
		if (!this.setup_name) { this.ensure_setup(() => this.generate()); return; }
		// persist the review-step payload first so nothing is lost
		this.save_current_step(() => this._do_generate());
	}

	_do_generate() {
		frappe.confirm(
			this.t("Generate the project now? This creates the Project, stages, budget and team."),
			() => {
				this.set_busy(true, this.t("Generating project..."));
				frappe.call({
					method: "omnexa_projects_pm.wizard.wizard_api.generate_project",
					args: { setup_name: this.setup_name },
					freeze: true,
					callback: (r) => {
						this.set_busy(false);
						const res = r.message || {};
						frappe.show_alert({ message: `${this.t("Project created")}: ${res.project || ""}`, indicator: "green" });
						if (res.project) {
							window.location.href = `/app/project-control-center?project=${encodeURIComponent(res.project)}`;
						}
					},
					error: (r) => { this.set_busy(false); frappe.msgprint({ message: this.server_error_message(r, this.t("Could not generate the project.")), indicator: "red" }); },
				});
			}
		);
	}
};
