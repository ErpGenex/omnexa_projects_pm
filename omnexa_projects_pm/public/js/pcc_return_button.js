// Project Control Center — floating "back" button on Form views.
// project_control_center.js marks sessionStorage.pcc_return whenever it
// opens a document; this script (app_include_js, desk-wide) shows a
// return button while that marker is fresh.
(function () {
	"use strict";

	var BTN_ID = "pcc-return-btn";
	var STORAGE_KEY = "pcc_return";
	var TTL_MS = 4 * 60 * 60 * 1000; // marker expires after 4h

	function readMarker() {
		try {
			var raw = sessionStorage.getItem(STORAGE_KEY);
			if (!raw) return null;
			var m = JSON.parse(raw);
			if (!m || !m.project || !m.ts || Date.now() - m.ts > TTL_MS) {
				sessionStorage.removeItem(STORAGE_KEY);
				return null;
			}
			return m;
		} catch (e) {
			return null;
		}
	}

	function isFormRoute() {
		var r = frappe.get_route ? frappe.get_route() : null;
		return !!(r && r[0] === "Form");
	}

	function removeButton() {
		var el = document.getElementById(BTN_ID);
		if (el) el.remove();
	}

	function ensureButton(project) {
		if (!isFormRoute()) { removeButton(); return; }
		var marker = readMarker();
		if (!marker) { removeButton(); return; }

		var el = document.getElementById(BTN_ID);
		if (!el) {
			el = document.createElement("button");
			el.id = BTN_ID;
			el.type = "button";
			el.className = "btn btn-sm btn-primary";
			el.style.cssText =
				"position:fixed;bottom:18px;inset-inline-start:18px;z-index:10000;" +
				"border-radius:20px;box-shadow:0 4px 14px rgba(0,0,0,.25);padding:8px 16px;";
			el.innerHTML = '<i class="fa fa-tachometer"></i> ' +
				(window.__ ? __("Back to Control Center") : "Back to Control Center");
			el.addEventListener("click", function () {
				try { sessionStorage.removeItem(STORAGE_KEY); } catch (e) {}
				window.location.href = "/app/project-control-center?project=" +
					encodeURIComponent(marker.project);
			});
			document.body.appendChild(el);
		} else {
			el.title = marker.project;
		}
	}

	function refresh() { ensureButton(); }

	$(document).ready(function () {
		// stamp `ts` once — the marker is written by the control-center page
		// without a timestamp; add it lazily here if missing.
		try {
			var raw = sessionStorage.getItem(STORAGE_KEY);
			if (raw) {
				var m = JSON.parse(raw);
				if (m && m.project && !m.ts) {
					m.ts = Date.now();
					sessionStorage.setItem(STORAGE_KEY, JSON.stringify(m));
				}
			}
		} catch (e) {}

		refresh();
		if (frappe.router && frappe.router.on) {
			frappe.router.on("change", refresh);
		}
	});
})();
