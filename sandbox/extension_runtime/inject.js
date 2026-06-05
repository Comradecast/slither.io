(function() {
    "use strict";

    const RUNTIME_KEY = "__SLITHER_ZOOM_BASELINE__";
    const ZOOM_STORAGE_KEY = "slither_zoom_baseline_level";
    const PANEL_STORAGE_KEY = "slither_zoom_baseline_panel_visible";
    const VERSION = "2026-06-05-extension-zoom-baseline";
    const DEFAULT_ZOOM = 0.9;
    const MIN_ZOOM = 0.25;
    const MAX_ZOOM = 2.5;
    const ZOOM_STEP = 0.05;

    if (window[RUNTIME_KEY] && typeof window[RUNTIME_KEY].dispose === "function") {
        window[RUNTIME_KEY].dispose();
    }

    const runtime = {
        disposed: false,
        listeners: [],
        originalOef: typeof window.oef === "function" ? window.oef : null,
        panel: null,
        dispose() {
            this.disposed = true;
            this.listeners.forEach(({ target, type, handler, options }) => {
                target.removeEventListener(type, handler, options);
            });
            this.listeners = [];
            if (this.originalOef && window.oef && window.oef.__slitherZoomWrapped === true) {
                window.oef = this.originalOef;
            }
            if (this.panel && this.panel.parentNode) {
                this.panel.parentNode.removeChild(this.panel);
            }
            this.panel = null;
        },
    };
    window[RUNTIME_KEY] = runtime;

    function finiteNumber(value) {
        const number = Number(value);
        return Number.isFinite(number) ? number : null;
    }

    function clamp(value, min, max) {
        return Math.max(min, Math.min(max, value));
    }

    function loadZoom() {
        try {
            const stored = finiteNumber(localStorage.getItem(ZOOM_STORAGE_KEY));
            return stored === null ? DEFAULT_ZOOM : clamp(stored, MIN_ZOOM, MAX_ZOOM);
        } catch (_error) {
            return DEFAULT_ZOOM;
        }
    }

    function saveZoom() {
        try {
            localStorage.setItem(ZOOM_STORAGE_KEY, String(customZoom));
        } catch (_error) {
            // Ignore storage failures in private windows or locked-down browsers.
        }
    }

    function loadPanelVisible() {
        try {
            return localStorage.getItem(PANEL_STORAGE_KEY) !== "false";
        } catch (_error) {
            return true;
        }
    }

    function savePanelVisible(visible) {
        try {
            localStorage.setItem(PANEL_STORAGE_KEY, visible ? "true" : "false");
        } catch (_error) {
            // Ignore storage failures.
        }
    }

    function addRuntimeListener(target, type, handler, options) {
        target.addEventListener(type, handler, options);
        runtime.listeners.push({ target, type, handler, options });
    }

    let customZoom = loadZoom();
    let panelVisible = loadPanelVisible();

    function setZoom(value) {
        customZoom = clamp(value, MIN_ZOOM, MAX_ZOOM);
        saveZoom();
        applyZoom();
        updatePanel();
    }

    function applyZoom() {
        window.gsc = customZoom;
        window.true_gsc = customZoom;
    }

    function wrapRenderFrame() {
        const original = runtime.originalOef;
        if (typeof original !== "function") return;

        const wrapped = function() {
            if (!runtime.disposed) {
                applyZoom();
            }
            const result = original.apply(this, arguments);
            if (!runtime.disposed) {
                window.true_gsc = customZoom;
            }
            return result;
        };
        wrapped.__slitherZoomWrapped = true;
        window.oef = wrapped;
    }

    function isEditableTarget(target) {
        if (!target || !target.tagName) return false;
        const tag = String(target.tagName).toLowerCase();
        return tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable === true;
    }

    function onWheel(event) {
        if (runtime.disposed || isEditableTarget(event.target)) return;
        event.preventDefault();
        const direction = event.deltaY > 0 ? -1 : 1;
        setZoom(customZoom + direction * ZOOM_STEP);
    }

    function onKeyDown(event) {
        if (runtime.disposed || event.repeat || isEditableTarget(event.target)) return;
        if (event.key === "[" || event.key === "-") {
            event.preventDefault();
            event.stopPropagation();
            setZoom(customZoom - ZOOM_STEP);
        } else if (event.key === "]" || event.key === "=") {
            event.preventDefault();
            event.stopPropagation();
            setZoom(customZoom + ZOOM_STEP);
        } else if (event.key === "0") {
            event.preventDefault();
            event.stopPropagation();
            setZoom(DEFAULT_ZOOM);
        } else if (event.key.toLowerCase() === "z" && event.shiftKey) {
            event.preventDefault();
            event.stopPropagation();
            panelVisible = !panelVisible;
            savePanelVisible(panelVisible);
            updatePanel();
        }
    }

    function createPanel() {
        const panel = document.createElement("div");
        panel.id = "slither-zoom-baseline-panel";
        panel.style.cssText = [
            "position:fixed",
            "top:12px",
            "right:12px",
            "z-index:2147483647",
            "font:12px/1.4 Arial,sans-serif",
            "color:#dff",
            "background:rgba(0,0,0,0.72)",
            "border:1px solid rgba(0,255,204,0.55)",
            "border-radius:6px",
            "padding:8px 10px",
            "box-shadow:0 2px 12px rgba(0,0,0,0.35)",
            "pointer-events:none",
            "min-width:118px",
        ].join(";");
        document.documentElement.appendChild(panel);
        runtime.panel = panel;
        updatePanel();
    }

    function updatePanel() {
        if (!runtime.panel) return;
        runtime.panel.style.display = panelVisible ? "block" : "none";
        runtime.panel.innerHTML = [
            "<strong>Slither Zoom</strong>",
            "<br>",
            "Zoom: " + customZoom.toFixed(2) + "x",
            "<br>",
            "<span style=\"color:#9dd\">Wheel, [, ], 0</span>",
        ].join("");
    }

    function start() {
        applyZoom();
        wrapRenderFrame();
        addRuntimeListener(window, "wheel", onWheel, { passive: false });
        addRuntimeListener(window, "keydown", onKeyDown, true);
        addRuntimeListener(document, "keydown", onKeyDown, true);
        createPanel();
        console.log("Slither zoom baseline loaded", {
            version: VERSION,
            defaultZoom: DEFAULT_ZOOM,
            minZoom: MIN_ZOOM,
            maxZoom: MAX_ZOOM,
        });
    }

    start();
})();
