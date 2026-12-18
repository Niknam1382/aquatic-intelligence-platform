// Small, CSP-compatible frontend bundle: HTMX for partial updates and the
// Alpine.js CSP build for local UI state. No inline scripts or eval.
import htmx from "htmx.org";
import Alpine from "@alpinejs/csp";

// HTMX injects a <style> block for indicator classes by default. The shell
// uses its own CSP-safe CSS, so disable the injected style element.
htmx.config.includeIndicatorStyles = false;
window.htmx = htmx;

Alpine.data("notice", () => ({
  visible: true,
  dismiss() {
    this.visible = false;
  },
}));

window.Alpine = Alpine;
Alpine.start();
