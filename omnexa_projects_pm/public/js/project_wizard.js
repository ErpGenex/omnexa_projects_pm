frappe.provide("omnexa_projects_pm");

/**
 * Generic Project Wizard — omnexa_projects_pm
 * Visual/UX pattern cloned from the Construction Project Wizard;
 * fully independent: targets core `Project` + `PM Project Stage`.
 */
omnexa_projects_pm.ProjectWizard = class ProjectWizard {
	constructor(page) {
		this.page = page;
		this.step = 1;
		this.total_steps = 14;
		this.setup_name = frappe.utils.get_query_params().setup || null;
		this.setup = null;
		this.payload = {};
		this.ctx = null;
		this.template = null;
		this._busy = false;
		this._wizard_loaded = false;
		this._save_seq = 0;
		this.step_icons = [
			"fa-clone", "fa-id-card", "fa-bullseye", "fa-sliders", "fa-users",
			"fa-tasks", "fa-user-md", "fa-truck", "fa-cubes", "fa-money",
			"fa-paperclip", "fa-calendar", "fa-shield", "fa-check-circle",
		];
		this.make_layout();
		this.render_loading_skeleton();
		this.load();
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
		return r.customer_name || r.supplier_name || r.employee_name || r.full_name
			|| r.company_name || r.branch_name || r.activity_name_en || r.activity_name_ar
			|| r.template_name || r.name || "";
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
	render_context_strip() {
		if (!this.context_strip) return;
		const s = this.setup || {};
		const lookups = (this.ctx && this.ctx.lookups) || {};
		const opts = (rows, cur) => (rows || []).map((r) =>
			`<option value="${r.name}" ${r.name === cur ? "selected" : ""}>${frappe.utils.escape_html(this.lookup_label(r))}</option>`).join("");
		this.context_strip.html(`
			<div class="wizard-context-bar">
				<div class="wizard-context-field">
					<label class="wizard-context-label">${this.t("Company")}</label>
					<select class="form-control ctx-company">${opts(lookups.companies, s.company)}</select>
				</div>
				<div class="wizard-context-field">
					<label class="wizard-context-label">${this.t("Branch")}</label>
					<select class="form-control ctx-branch">${opts(lookups.branches, s.branch)}</select>
				</div>
				<div class="wizard-context-field">
					<label class="wizard-context-label">${this.t("Activity")}</label>
					<select class="form-control ctx-activity"><option value="">—</option>${opts(lookups.activities, s.activity)}</select>
				</div>
				${s.name ? `<div class="wizard-context-chips"><span class="wizard-chip"><i class="fa fa-file-text-o"></i> <strong>${frappe.utils.escape_html(s.name)}</strong></span></div>` : ""}
			</div>`);
		this.context_strip.find(".ctx-company").on("change", (e) => {
			this.patch_setup({ company: e.target.value });
			this._fill_branches(e.target.value);
		});
		this.context_strip.find(".ctx-branch").on("change", (e) => this.patch_setup({ branch: e.target.value }));
		this.context_strip.find(".ctx-activity").on("change", (e) => this.patch_setup({ activity: e.target.value }));
	}

	_fill_branches(company) {
		// branches are company-scoped; refetch context is heavy — filter client side is not possible,
		// so keep the full list (Branch names are unique) — selection still validates server-side.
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
		if (fn) fn.call(this);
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
		// template field groups all render on the scope step (3), so only
		// enforce them once the user can actually see/fill them. Before
		// that, an unfilled required field must not block earlier steps.
		if (this.step < 3) return true;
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
		const cards = templates.map((t) => {
			const sel = this.template && this.template.name === t.name ? "selected" : "";
			const ptype = (t.profile && t.profile.project_type_label) || t.project_type || "";
			return `<div class="building-type-card ${sel}" data-tpl="${t.name}">
				<div class="card-title-en">${frappe.utils.escape_html(t.template_name || t.name)}</div>
				<div class="card-title-ar">${frappe.utils.escape_html(t.template_name_ar || "")}</div>
				<span class="badge badge-secondary">${frappe.utils.escape_html(this.t(ptype))}</span>
			</div>`;
		}).join("");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Choose a project template")}</h4>
				<p class="text-muted">${this.t("The template defines stages, required fields and optional sections.")}</p>
				<div class="building-type-grid">${cards}</div>
			</div>`);
		this.body.find(".building-type-card").on("click", (e) => {
			const name = $(e.currentTarget).data("tpl");
			this.select_template(name);
		});
	}

	select_template(name) {
		if (!this.setup_name) return this.ensure_setup(() => this.select_template(name));
		this.set_busy(true, this.t("Applying template..."));
		frappe.call({
			method: "omnexa_projects_pm.wizard.wizard_api.select_template",
			args: { setup_name: this.setup_name, template_name: name },
			callback: (r) => {
				this.set_busy(false);
				this.template = this.find_template(name);
				if (r.message && r.message.profile) {
					this.payload.template_profile = r.message.profile;
					this.payload.template_stages = this.payload.template_stages || [];
				}
				this.render_step();
			},
			error: (r) => { this.set_busy(false); frappe.msgprint({ message: this.server_error_message(r, ""), indicator: "red" }); },
		});
	}

	render_step2() {
		this._current_key = "basics";
		const f = this.fields_data("basics");
		const lookups = (this.ctx && this.ctx.lookups) || {};
		const s = this.setup || {};
		const linkOpts = (rows) => `<option value="">—</option>` + (rows || []).map((r) =>
			`<option value="${r.name}" ${r.name === f.__tmp ? "selected" : ""}>${frappe.utils.escape_html(this.lookup_label(r))}</option>`).join("");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Project identity")}</h4>
				<div class="wizard-form-grid">
					<div class="wizard-field"><label>${this.t("Project Name")} <span class="text-danger">*</span></label>
						<input type="text" class="form-control pf-input" data-field="project_name" value="${frappe.utils.escape_html(f.project_name || s.project_name || "")}"></div>
					<div class="wizard-field"><label>${this.t("Project Code")}</label>
						<input type="text" class="form-control pf-input" data-field="project_code" value="${frappe.utils.escape_html(f.project_code || s.project_code || "")}" readonly placeholder="${this.t("Auto-generated")}"></div>
					<div class="wizard-field"><label>${this.t("Priority")}</label>
						<select class="form-control pf-input" data-field="priority">
							${["", "Low", "Medium", "High", "Critical"].map((o) => `<option value="${o}" ${(f.priority || s.priority || "Medium") === o ? "selected" : ""}>${o || "—"}</option>`).join("")}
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
						<select class="form-control pf-input" data-field="customer">${linkOpts(lookups.customers)}</select></div>
					<div class="wizard-field"><label>${this.t("Project Manager")}</label>
						<select class="form-control pf-input" data-field="project_manager">${linkOpts(lookups.users)}</select></div>
					<div class="wizard-field"><label>${this.t("Cost Center")}</label>
						<select class="form-control pf-input" data-field="cost_center">${linkOpts(lookups.cost_centers)}</select></div>
				</div>
				<div class="wizard-field mt-3"><label>${this.t("Description")}</label>
					<textarea class="form-control pf-input" data-field="description" rows="3">${frappe.utils.escape_html(f.description || s.description || "")}</textarea></div>
			</div>`);
		// restore select values
		const map = { customer: f.customer || s.customer, project_manager: f.project_manager || s.project_manager, cost_center: f.cost_center };
		for (const [k, v] of Object.entries(map)) {
			if (v) this.body.find(`.pf-input[data-field="${k}"]`).val(v);
		}
		this.bind_profile_inputs("basics");
	}

	render_step3() {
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

	render_step4() {
		this._current_key = "specs";
		const f = this.fields_data("specs");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Specifications & requirements")}</h4>
				<div class="wizard-field"><textarea class="form-control pf-input" data-field="technical_specifications" rows="6" placeholder="${this.t("Technical specs, standards, constraints...")}">${frappe.utils.escape_html(f.technical_specifications || "")}</textarea></div>
			</div>`);
		this.bind_profile_inputs("specs");
	}

	render_step5() {
		this._current_key = "parties";
		const cols = [
			{ key: "party_type", label: "Type" },
			{ key: "party", label: "Party (Customer/Supplier/Employee)" },
			{ key: "role", label: "Role / Scope" },
			{ key: "contact", label: "Contact" },
		];
		const lookups = (this.ctx && this.ctx.lookups) || {};
		const data = this.section_data("parties");
		data.parties = Array.isArray(data.parties) ? data.parties : [];
		this.set_step_body(`
			${this.section_enabled("parties") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Related parties")}</h4>
				<p class="text-muted">${this.t("Clients, consultants, subcontractors, government entities — links to existing ERP records only.")}</p>
				${this.repeatable_table("parties", "parties", cols, data.parties)}
				<div class="wizard-form-grid mt-3">
					<div class="wizard-field"><label>${this.t("Notes")}</label>
						<textarea class="form-control pf-input" data-field="notes" rows="2">${frappe.utils.escape_html(this.fields_data("parties").notes || "")}</textarea></div>
				</div>
			</div>` : `<div class="alert alert-info">${this.t("No parties section for this template.")}</div>`}`);
		this.bind_repeatable("parties");
		this.bind_profile_inputs("parties");
	}

	render_step6() {
		this._current_key = "stages";
		const stages = this.payload.template_stages || [];
		const rows = stages.map((s) => `
			<tr>
				<td>${frappe.utils.escape_html(s.stage_code || "")}</td>
				<td>${frappe.utils.escape_html(this.t(s.stage_name || ""))}</td>
				<td>${frappe.utils.escape_html(s.stage_name_ar || "")}</td>
				<td>${frappe.utils.escape_html(s.stage_type || "")}</td>
				<td>${s.sequence_no ?? ""}</td>
				<td>${s.duration_days ?? ""}</td>
				<td>${s.weight_percent ?? ""}%</td>
			</tr>`).join("");
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Stages & tasks preview")}</h4>
				<p class="text-muted">${this.t("Stages are generated from the template when the project is created. Dates follow the schedule window.")}</p>
				<div class="table-responsive"><table class="table table-bordered table-sm">
					<thead><tr><th>${this.t("Code")}</th><th>${this.t("Name")}</th><th>${this.t("Name (AR)")}</th><th>${this.t("Type")}</th><th>${this.t("Seq")}</th><th>${this.t("Days")}</th><th>${this.t("Weight")}</th></tr></thead>
					<tbody>${rows || `<tr><td colspan="7" class="text-muted text-center">${this.t("No template stages — pick a template in step 1.")}</td></tr>`}</tbody>
				</table></div>
			</div>`);
	}

	render_step7() {
		this._current_key = "workforce";
		const cols = [
			{ key: "employee", label: "Employee / User" },
			{ key: "role_in_project", label: "Role" },
			{ key: "allocation_percent", label: "Allocation %" },
		];
		this.set_step_body(`
			${this.section_enabled("team") || this.section_enabled("resources") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Workforce & internal team")}</h4>
				<p class="text-muted">${this.t("Company employees assigned to the project team. Temporary labor and crews can be listed under Suppliers & Subcontractors.")}</p>
				${this.repeatable_table("workforce", "internal_team", cols)}
			</div>` : `<div class="alert alert-info">${this.t("No workforce section for this template.")}</div>`}`);
		this.bind_repeatable("workforce");
	}

	render_step8() {
		this._current_key = "suppliers";
		const cols = [
			{ key: "party_type", label: "Type" },
			{ key: "party", label: "Supplier / Subcontractor" },
			{ key: "scope", label: "Scope of work" },
		];
		this.set_step_body(`
			${this.section_enabled("parties") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Suppliers & subcontractors")}</h4>
				<p class="text-muted">${this.t("Optional — references existing Supplier records. Not required to create the project.")}</p>
				${this.repeatable_table("suppliers", "suppliers", cols)}
			</div>` : `<div class="alert alert-info">${this.t("No suppliers section for this template.")}</div>`}`);
		this.bind_repeatable("suppliers");
	}

	render_step9() {
		this._current_key = "materials";
		const cols = [
			{ key: "item", label: "Item / Material" },
			{ key: "qty", label: "Qty" },
			{ key: "uom", label: "UOM" },
			{ key: "purpose", label: "Purpose" },
		];
		this.set_step_body(`
			${this.section_enabled("materials") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Materials & equipment")}</h4>
				<p class="text-muted">${this.t("Planned materials and equipment — feeds procurement planning. Optional.")}</p>
				${this.repeatable_table("materials", "materials", cols)}
			</div>` : `<div class="alert alert-info">${this.t("No materials section for this template.")}</div>`}`);
		this.bind_repeatable("materials");
	}

	render_step10() {
		this._current_key = "budget";
		const f = this.fields_data("budget");
		const cols = [
			{ key: "description", label: "Description" },
			{ key: "cost_category", label: "Category" },
			{ key: "planned_amount", label: "Amount" },
		];
		this.set_step_body(`
			${this.section_enabled("budget_lines") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Budget lines")}</h4>
				<p class="text-muted">${this.t("Creates a draft Project Budget. Leave empty to use the summary budget only.")}</p>
				${this.repeatable_table("budget", "lines", cols)}
				<div class="wizard-form-grid mt-3">
					<div class="wizard-field"><label>${this.t("Total Budget")}</label>
						<input type="number" step="any" class="form-control pf-input" data-field="total_budget" value="${f.total_budget ?? this.setup?.budget ?? ""}"></div>
					<div class="wizard-field"><label>${this.t("Contingency %")}</label>
						<input type="number" step="any" class="form-control pf-input" data-field="contingency_percent" value="${f.contingency_percent ?? ""}"></div>
				</div>
			</div>` : `<div class="alert alert-info">${this.t("No budget section for this template.")}</div>`}`);
		this.bind_repeatable("budget");
		this.bind_profile_inputs("budget");
	}

	render_step11() {
		this._current_key = "documents";
		const cols = [
			{ key: "title", label: "Document" },
			{ key: "doc_type", label: "Type" },
			{ key: "reference", label: "Reference / Notes" },
		];
		this.set_step_body(`
			${this.section_enabled("documents") ? `
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Documents & attachments")}</h4>
				<p class="text-muted">${this.t("Register key documents (contracts, drawings, permits). Files themselves attach to the Project after creation.")}</p>
				${this.repeatable_table("documents", "documents", cols)}
			</div>` : `<div class="alert alert-info">${this.t("No documents section for this template.")}</div>`}`);
		this.bind_repeatable("documents");
	}

	render_step12() {
		this._current_key = "schedule";
		const f = this.fields_data("schedule");
		const s = this.setup || {};
		this.set_step_body(`
			<div class="wizard-section">
				<h4 class="section-title">${this.t("Schedule")}</h4>
				<div class="wizard-form-grid">
					<div class="wizard-field"><label>${this.t("Start Date")}</label>
						<input type="date" class="form-control pf-input" data-field="start_date" value="${f.start_date || s.start_date || ""}"></div>
					<div class="wizard-field"><label>${this.t("End Date")}</label>
						<input type="date" class="form-control pf-input" data-field="end_date" value="${f.end_date || s.end_date || ""}"></div>
					<div class="wizard-field"><label>${this.t("Working days / week")}</label>
						<input type="number" class="form-control pf-input" data-field="working_days_per_week" value="${f.working_days_per_week ?? ""}"></div>
				</div>
				<p class="text-muted mt-2">${this.t("Stage dates are distributed automatically across this window; milestones follow template durations.")}</p>
			</div>`);
		this.bind_profile_inputs("schedule");
	}

	render_step13() {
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

	render_step14() {
		this._current_key = "review";
		const s = this.setup || {};
		const basics = this.fields_data("basics") || {};
		const name = basics.project_name || s.project_name || "—";
		const tpl = this.template ? `${this.template.template_name || this.template.name} (${this.template.template_name_ar || ""})` : "—";
		const custName = basics.customer || s.customer || "";
		const mgrName = basics.project_manager || s.project_manager || "";
		const stages = (this.payload.template_stages || []).length;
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
