import { beforeEach, describe, expect, it, vi } from "vitest";
import { installShortcuts, isTyping, keyToShortcut, runShortcut } from "./shortcuts";

describe("keyboard shortcuts", () => {
  beforeEach(() => {
    document.body.innerHTML = `
      <a href="#" data-shortcut="prev">prev</a><a href="#" data-shortcut="next">next</a>
      <input data-shortcut="search" /><textarea></textarea>
      <dialog id="panel"></dialog>`;
  });

  it("maps keys to shortcuts", () => {
    expect(keyToShortcut({ key: "ArrowLeft" })).toBe("prev");
    expect(keyToShortcut({ key: "ArrowRight" })).toBe("next");
    expect(keyToShortcut({ key: "T" })).toBe("today");
    expect(keyToShortcut({ key: "n" })).toBe("new");
    expect(keyToShortcut({ key: "/" })).toBe("search");
    expect(keyToShortcut({ key: "Escape" })).toBe("close");
    expect(keyToShortcut({ key: "x" })).toBeNull();
  });

  it("ignores keys while typing or with modifiers, except Escape", () => {
    const textarea = document.querySelector("textarea");
    expect(isTyping(textarea)).toBe(true);
    expect(keyToShortcut({ key: "ArrowLeft", target: textarea })).toBeNull();
    expect(keyToShortcut({ key: "Escape", target: textarea })).toBe("close");
    expect(keyToShortcut({ key: "n", metaKey: true })).toBeNull();
  });

  it("clicks links and focuses inputs", () => {
    const prev = document.querySelector<HTMLAnchorElement>('[data-shortcut="prev"]');
    const clicked = vi.fn((e: Event) => {
      e.preventDefault();
    });
    prev?.addEventListener("click", clicked);
    expect(runShortcut("prev")).toBe(true);
    expect(clicked).toHaveBeenCalledOnce();
    expect(runShortcut("search")).toBe(true);
    expect(document.activeElement).toBe(document.querySelector("input"));
    expect(runShortcut("new")).toBe(false);
  });

  it("closes an open panel on Escape", () => {
    const panel = document.getElementById("panel") as HTMLDialogElement;
    panel.setAttribute("open", "");
    panel.close = vi.fn(() => {
      panel.removeAttribute("open");
    });
    installShortcuts();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(panel.close).toHaveBeenCalled();
    expect(runShortcut("close")).toBe(false);
  });
});
