import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushInitialMessages, installToasts, normaliseLevel, showToast } from "./toasts";

describe("toasts", () => {
  beforeEach(() => {
    document.body.innerHTML = '<div id="toasts"></div>';
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("maps Django and unknown levels", () => {
    expect(normaliseLevel("warning")).toBe("error");
    expect(normaliseLevel("success")).toBe("success");
    expect(normaliseLevel(undefined)).toBe("info");
    expect(normaliseLevel("debug")).toBe("info");
  });

  it("shows a status toast that disappears", () => {
    const toast = showToast({ message: "Saved", level: "success" });
    expect(toast.getAttribute("role")).toBe("status");
    expect(document.getElementById("toasts")?.textContent).toBe("Saved");
    vi.advanceTimersByTime(5000);
    expect(document.getElementById("toasts")?.children).toHaveLength(0);
  });

  it("uses role=alert for errors and creates the container if missing", () => {
    document.body.innerHTML = "";
    const toast = showToast({ message: "Nope", level: "error" }, document, 0);
    expect(toast.getAttribute("role")).toBe("alert");
    expect(document.getElementById("toasts")).not.toBeNull();
  });

  it("flushes server-rendered messages once and ignores bad JSON", () => {
    const box = document.getElementById("toasts") as HTMLElement;
    box.dataset.messages = JSON.stringify([{ message: "Booked", level: "success" }, { nope: 1 }]);
    expect(flushInitialMessages()).toBe(1);
    expect(flushInitialMessages()).toBe(0);
    box.dataset.messages = "{not json";
    expect(flushInitialMessages()).toBe(0);
  });

  it("listens for the htmx 'toast' event", () => {
    installToasts();
    document.body.dispatchEvent(
      new CustomEvent("toast", { detail: { message: "From HX-Trigger" } }),
    );
    expect(document.body.textContent).toContain("From HX-Trigger");
  });
});
