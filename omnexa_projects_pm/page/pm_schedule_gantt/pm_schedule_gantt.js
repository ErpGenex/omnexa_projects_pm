// Copyright (c) 2026, Omnexa and contributors
// License: MIT

frappe.pages["pm_schedule_gantt"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("PM Schedule (Gantt)"),
		single_column: true,
	});

	const $body = $(page.body);
	const $toolbar = $(`<div class="pm-gantt-toolbar" style="margin-bottom:12px"></div>`).appendTo($body);
	const $chart = $(`<div class="pm-gantt-chart" style="position:relative"></div>`).appendTo($body);

	const ROW_H = 34;
	const LABEL_W = 260;

	const project_control = frappe.ui.form.make_control({
		parent: $toolbar,
		df: {
			fieldtype: "Link",
			options: "Project Contract",
			label: __("Project Contract"),
			fieldname: "project_filter",
			description: __("Leave empty to show all projects with schedule data."),
		},
		render_input: true,
	});
	project_control.$wrapper.appendTo($toolbar);
	project_control.refresh();
	if (frappe.route_options && frappe.route_options.project) {
		project_control.set_value(frappe.route_options.project);
	}

	page.set_primary_action(__("Load schedule"), () => load_schedule());
	page.set_secondary_action(__("Sync WBS from BOQ"), () => sync_wbs());
	$toolbar.append(
		`<button class="btn btn-default btn-sm" id="pm-gantt-baseline" style="margin-inline-start:8px">${__(
			"Capture Baseline"
		)}</button>`
	);
	$("#pm-gantt-baseline").on("click", capture_baseline);

	let last_items = [];

	function sync_wbs() {
		const project = project_control.get_value();
		if (!project) {
			frappe.msgprint(__("Select a Project Contract first."));
			return;
		}
		frappe.call({
			method: "omnexa_projects_pm.wbs_schedule.sync_wbs_from_boq",
			args: { project_contract: project, chain_dependencies: 1 },
			freeze: true,
			callback(r) {
				const m = r.message || {};
				frappe.show_alert({
					message: __("WBS synced: {0} task(s)", [m.tasks || 0]),
					indicator: "green",
				});
				load_schedule();
			},
		});
	}

	function capture_baseline() {
		const project = project_control.get_value();
		if (!project) {
			frappe.msgprint(__("Select a Project Contract first."));
			return;
		}
		frappe.call({
			method: "omnexa_projects_pm.api.capture_schedule_baseline",
			args: { project_contract: project },
			freeze: true,
			callback(r) {
				const m = r.message || {};
				frappe.show_alert({
					message: __("Baseline captured for {0} task(s)", [m.tasks || 0]),
					indicator: "green",
				});
				load_schedule();
			},
		});
	}

	function load_schedule() {
		const project = project_control.get_value();
		frappe.call({
			method: "omnexa_projects_pm.api.cpm_timeline_calendar",
			args: { project: project || "" },
			freeze: true,
			callback: (r) => {
				last_items = (r.message && r.message.items) || [];
				render_gantt(last_items);
			},
		});
	}

	function _pct(dateStr, t0, rangeDays) {
		return (frappe.datetime.get_diff(dateStr, t0) / rangeDays) * 100;
	}

	function _barDays(startStr, endStr) {
		return frappe.datetime.get_diff(endStr, startStr) + 1;
	}

	function render_gantt(items) {
		$chart.empty();
		$chart.find("svg.pm-gantt-links").remove();
		if (!items.length) {
			$chart.append(
				`<p class="text-muted">${__(
					"No timeline rows. Select a project and click Sync WBS from BOQ, or add PM WBS tasks with planned dates."
				)}</p>`
			);
			return;
		}

		// Effective window: union of CPM dates, planned dates and baselines.
		let t0 = null;
		let t1 = null;
		const _ext = (d) => {
			if (!d) return;
			if (!t0 || d < t0) t0 = d;
			if (!t1 || d > t1) t1 = d;
		};
		items.forEach((i) => {
			[i.start_date, i.end_date, i.planned_start, i.planned_end, i.baseline_start, i.baseline_end]
				.filter(Boolean)
				.forEach(_ext);
		});
		if (!t0) {
			$chart.append(
				`<p class="text-muted">${__(
					"Tasks have offsets but no calendar dates. Set planned dates or capture a baseline."
				)}</p>`
			);
			return;
		}
		const rangeDays = Math.max(1, frappe.datetime.get_diff(t1, t0) + 1);

		items.sort(
			(a, b) =>
				(a.project || "").localeCompare(b.project || "") ||
				(a.start_date || "").localeCompare(b.start_date || "") ||
				(a.id || "").localeCompare(b.id || "")
		);

		// Header: month ticks
		const $header = $(`<div style="display:flex;margin-bottom:4px"></div>`);
		$header.append(`<div style="width:${LABEL_W}px;flex-shrink:0"></div>`);
		const $ticks = $(`<div style="flex:1;position:relative;height:18px"></div>`).appendTo($header);
		const tickStep = Math.max(1, Math.ceil(rangeDays / 12));
		for (let off = 0; off <= rangeDays; off += tickStep) {
			const d = frappe.datetime.add_days(t0, off);
			$ticks.append(
				`<div class="small text-muted" style="position:absolute;left:${(off / rangeDays) * 100}%;transform:translateX(-50%)">${frappe.datetime.str_to_user(d)}</div>`
			);
		}
		$chart.append($header);

		const geom = {}; // id -> {top, leftPct, widthPct, trackEl, barEl}
		const links = [];

		items.forEach((item, idx) => {
			const row = $(`<div class="pm-gantt-row" data-task="${item.id}"></div>`).css({
				display: "flex",
				"align-items": "center",
				height: ROW_H + "px",
				"border-bottom": "1px solid var(--border-color)",
			});
			const sub = [item.project, item.status, item.float_days != null ? `F:${item.float_days}` : ""]
				.filter(Boolean)
				.join(" · ");
			const label = [
				`<div><strong>${frappe.utils.escape_html(item.title || item.id || "")}</strong></div>`,
				`<div class="small text-muted">${frappe.utils.escape_html(sub)}</div>`,
			]
				.join("");
			if (item.predecessors && item.predecessors.length) {
				label += `<div class="small text-muted">${frappe.utils.escape_html(
					item.predecessors
						.map((p) => `${p.type || "FS"}${p.lag ? `+${p.lag}d` : ""}`)
						.join(", ")
				)}</div>`;
			}
			row.append(
				$(`<div></div>`)
					.css({ width: LABEL_W + "px", "flex-shrink": 0, "padding-right": "10px", overflow: "hidden" })
					.html(label)
			);

			const track = $("<div></div>").css({
				flex: 1,
				position: "relative",
				height: "100%",
				background: "var(--control-bg)",
			});
			row.append(track);
			$chart.append(row);

			const top = 22 + idx * ROW_H; // below header + hint
			geom[item.id] = { top, trackEl: track, barEl: null, item };

			// Baseline bar (gray outline) — planned snapshot vs live CPM dates.
			if (item.baseline_start && item.baseline_end) {
				const bl = _pct(item.baseline_start, t0, rangeDays);
				const bw = Math.max(0.4, (_barDays(item.baseline_start, item.baseline_end) / rangeDays) * 100);
				track.append(
					$(`<div class="pm-gantt-baseline"></div>`)
						.css({
							position: "absolute",
							left: bl + "%",
							width: bw + "%",
							top: "4px",
							height: "10px",
							border: "1px dashed var(--gray-500)",
							"border-radius": "2px",
							"background-color": "transparent",
						})
						.attr("title", `${item.baseline_start} → ${item.baseline_end} (${__("baseline")})`)
				);
			}

			// Planned window (thin outline) when it differs from CPM bar.
			if (item.planned_start && item.planned_end) {
				const pl = _pct(item.planned_start, t0, rangeDays);
				const pw = Math.max(0.4, (_barDays(item.planned_start, item.planned_end) / rangeDays) * 100);
				track.append(
					$(`<div></div>`)
						.css({
							position: "absolute",
							left: pl + "%",
							width: pw + "%",
							top: "16px",
							height: "8px",
							border: "1px solid var(--gray-400)",
							"border-radius": "2px",
							"background-color": "transparent",
						})
				);
			}

			// Actual window markers.
			[item.actual_start, item.actual_end].forEach((d, k) => {
				if (!d) return;
				track.append(
					$(`<div></div>`)
						.css({
							position: "absolute",
							left: _pct(d, t0, rangeDays) + "%",
							top: k === 0 ? "18px" : "26px",
							width: "3px",
							height: "10px",
							background: "var(--green-500)",
						})
						.attr("title", `${k === 0 ? __("Actual start") : __("Actual end")}: ${d}`)
				);
			});

			// Main bar — CPM window with progress fill; draggable to reschedule.
			if (item.start_date && item.end_date) {
				const leftPct = _pct(item.start_date, t0, rangeDays);
				const widthPct = Math.max(0.4, (_barDays(item.start_date, item.end_date) / rangeDays) * 100);
				const color = item.is_critical ? "var(--red)" : "var(--blue-500)";
				const bar = $(`<div class="pm-gantt-bar"></div>`)
					.css({
						position: "absolute",
						left: leftPct + "%",
						width: widthPct + "%",
						top: "10px",
						height: "14px",
						background: color,
						opacity: 0.9,
						"border-radius": "3px",
						cursor: "grab",
						overflow: "hidden",
					})
					.attr(
						"title",
						`${item.start_date} → ${item.end_date} · ${__("Progress")}: ${item.progress ?? 0}% · ${__(
							"Float"
						)}: ${item.float_days ?? "-"} · ${__("drag to reschedule")}`
					);
				const prog = Math.min(100, Math.max(0, item.progress || 0));
				if (prog > 0) {
					bar.append(
						$(`<div></div>`).css({
							position: "absolute",
							left: 0,
							top: 0,
							bottom: 0,
							width: prog + "%",
							background: "rgba(0,0,0,0.28)",
						})
					);
				}
				track.append(bar);
				geom[item.id].barEl = bar;
				geom[item.id].leftPct = leftPct;
				geom[item.id].widthPct = widthPct;
				_make_draggable(bar, item, track, t0, rangeDays);
			}

			(item.predecessors || []).forEach((p) => {
				links.push({ from: p.task, to: item.id });
			});
		});

		_draw_links(links, geom);
	}

	function _make_draggable(bar, item, track, t0, rangeDays) {
		let drag = null;
		bar.on("mousedown", (ev) => {
			if (item.status === "Completed" || item.status === "Cancelled") return;
			ev.preventDefault();
			const trackW = track.width();
			drag = {
				x0: ev.pageX,
				trackW,
				moved: false,
			};
			$(document).on("mousemove.pm-gantt", (e) => {
				if (!drag) return;
				const dx = e.pageX - drag.x0;
				if (Math.abs(dx) > 4) drag.moved = true;
				const dayShift = Math.round((dx / drag.trackW) * rangeDays);
				const preview = frappe.datetime.add_days(item.start_date, dayShift);
				bar.css("outline", "2px dashed var(--blue-400)");
				bar.attr("data-preview", preview);
			});
			$(document).on("mouseup.pm-gantt", () => {
				$(document).off(".pm-gantt");
				if (!drag) return;
				const wasMoved = drag.moved;
				const preview = bar.attr("data-preview");
				bar.css("outline", "");
				bar.removeAttr("data-preview");
				drag = null;
				if (!wasMoved || !preview || preview === item.start_date) return;
				const days = _barDays(item.start_date, item.end_date);
				const new_end = frappe.datetime.add_days(preview, days - 1);
				frappe.confirm(
					__("Move {0} to {1} → {2}?", [item.title || item.id, preview, new_end]),
					() => {
						frappe.call({
							method: "omnexa_projects_pm.api.reschedule_wbs_task",
							args: { task: item.id, new_start: preview, new_end },
							freeze: true,
							callback() {
								frappe.show_alert({ message: __("Task rescheduled"), indicator: "green" });
								load_schedule();
							},
						});
					}
				);
			});
		});
	}

	function _draw_links(links, geom) {
		const svgNS = "http://www.w3.org/2000/svg";
		const chartRect = $chart[0].getBoundingClientRect();
		const svg = document.createElementNS(svgNS, "svg");
		svg.setAttribute("class", "pm-gantt-links");
		svg.style.cssText =
			"position:absolute;left:0;top:0;width:100%;height:100%;pointer-events:none;z-index:5";
		links.forEach((l) => {
			const a = geom[l.from];
			const b = geom[l.to];
			if (!a || !b || !a.barEl || !b.barEl) return;
			const ra = a.barEl[0].getBoundingClientRect();
			const rb = b.barEl[0].getBoundingClientRect();
			const x1 = ra.right - chartRect.left;
			const x2 = rb.left - chartRect.left;
			const y1 = ra.top + ra.height / 2 - chartRect.top;
			const y2 = rb.top + rb.height / 2 - chartRect.top;
			const path = document.createElementNS(svgNS, "path");
			const mid = (x1 + x2) / 2;
			path.setAttribute("d", `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`);
			path.setAttribute("fill", "none");
			path.setAttribute("stroke", "var(--gray-500)");
			path.setAttribute("stroke-width", "1.5");
			svg.appendChild(path);
		});
		$chart[0].appendChild(svg);
	}

	load_schedule();
};
