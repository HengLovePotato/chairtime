import "./styles.css";
import htmx from "htmx.org";
import { installAutoSubmit } from "./autosubmit";
import { installNowLines } from "./now-line";
import { installPanel } from "./panel";
import { installShortcuts } from "./shortcuts";
import { installSlotPickers } from "./slot-picker";
import { installToasts } from "./toasts";

declare global {
  interface Window {
    htmx: typeof htmx;
  }
}

window.htmx = htmx;
htmx.config.defaultSwapStyle = "innerHTML";
htmx.config.historyCacheSize = 0; // pages carry live data; always refetch on back
htmx.config.allowEval = false; // no inline hx-on/js: expressions, friendlier to a strict CSP

function start(): void {
  installToasts();
  installPanel();
  installShortcuts();
  installNowLines();
  installSlotPickers();
  installAutoSubmit();
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
