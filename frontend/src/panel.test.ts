import { beforeEach, describe, expect, it, vi } from "vitest";
import { closePanel, installPanel, openPanel } from "./panel";

describe("side panel", () => {
  let panel: HTMLDialogElement;

  beforeEach(() => {
    document.body.innerHTML = `<dialog id="panel"><div id="panel-body"><button data-close-panel>x</button></div></dialog>`;
    panel = document.getElementById("panel") as HTMLDialogElement;
    panel.showModal = vi.fn(() => {
      panel.setAttribute("open", "");
    });
    panel.close = vi.fn(() => {
      panel.removeAttribute("open");
    });
  });

  it("opens and closes idempotently", () => {
    openPanel();
    openPanel();
    expect(panel.showModal).toHaveBeenCalledOnce();
    closePanel();
    closePanel();
    expect(panel.close).toHaveBeenCalledOnce();
  });

  it("opens when htmx swaps into the panel body and closes on request", () => {
    installPanel();
    const body = document.getElementById("panel-body");
    document.body.dispatchEvent(new CustomEvent("htmx:afterSwap", { detail: { target: body } }));
    expect(panel.open).toBe(true);
    (document.querySelector("[data-close-panel]") as HTMLElement).click();
    expect(panel.open).toBe(false);
    openPanel();
    document.body.dispatchEvent(new CustomEvent("close-panel"));
    expect(panel.open).toBe(false);
  });

  it("ignores swaps elsewhere", () => {
    installPanel();
    document.body.dispatchEvent(
      new CustomEvent("htmx:afterSwap", { detail: { target: document.body } }),
    );
    expect(panel.open).toBe(false);
  });
});
