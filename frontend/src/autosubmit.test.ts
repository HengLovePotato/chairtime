import { describe, expect, it, vi } from "vitest";
import { installAutoSubmit } from "./autosubmit";

describe("auto-submit", () => {
  it("submits marked forms when a field changes, and leaves others alone", () => {
    document.body.innerHTML = `
      <form data-autosubmit id="a"><input type="date" name="date"></form>
      <form id="b"><input type="date" name="date"></form>`;
    const [a, b] = Array.from(document.querySelectorAll("form"));
    if (!a || !b) throw new Error("forms missing");
    a.requestSubmit = vi.fn();
    b.requestSubmit = vi.fn();
    installAutoSubmit();
    a.querySelector("input")?.dispatchEvent(new Event("change", { bubbles: true }));
    b.querySelector("input")?.dispatchEvent(new Event("change", { bubbles: true }));
    expect(a.requestSubmit).toHaveBeenCalledOnce();
    expect(b.requestSubmit).not.toHaveBeenCalled();
  });
});
