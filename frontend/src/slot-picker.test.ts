import { beforeEach, describe, expect, it } from "vitest";
import userEvent from "@testing-library/user-event";
import { getByRole, getByText } from "@testing-library/dom";
import { installSlotPickers, summarise } from "./slot-picker";

function form(needsClient: boolean): HTMLFormElement {
  document.body.innerHTML = `
    <form data-slot-picker ${needsClient ? 'data-needs-client="1"' : ""}>
      <label><input type="radio" name="slot" value="a" data-label="Mon 11 Jan · 10:00"> 10:00</label>
      <label><input type="radio" name="client" value="7"> Chris</label>
      <input name="new_first_name" aria-label="New first name">
      <p data-summary></p>
      <button data-submit disabled>Book</button>
    </form>`;
  return document.querySelector("form") as HTMLFormElement;
}

describe("slot picker", () => {
  beforeEach(() => {
    document.body.innerHTML = "";
  });

  it("needs a time first", () => {
    expect(summarise(form(true))).toEqual({ ready: false, text: "Pick a time to continue." });
  });

  it("enables the button once a time and a client are chosen", async () => {
    const f = form(true);
    installSlotPickers();
    const user = userEvent.setup();
    const button = getByRole(f, "button", { name: "Book" });
    await user.click(getByText(f, "10:00"));
    expect(button).toBeDisabled();
    expect(f.querySelector("[data-summary]")?.textContent).toBe(
      "Mon 11 Jan · 10:00 — now choose the client.",
    );
    await user.click(getByText(f, "Chris"));
    expect(button).toBeEnabled();
    expect(f.querySelector("[data-summary]")?.textContent).toBe("Mon 11 Jan · 10:00");
  });

  it("accepts a typed new client instead of a match", async () => {
    const f = form(true);
    installSlotPickers();
    const user = userEvent.setup();
    await user.click(getByText(f, "10:00"));
    await user.type(getByRole(f, "textbox", { name: "New first name" }), "Nina");
    expect(getByRole(f, "button", { name: "Book" })).toBeEnabled();
  });

  it("doesn't ask for a client on forms that don't need one", () => {
    const f = form(false);
    (f.querySelector('input[name="slot"]') as HTMLInputElement).checked = true;
    expect(summarise(f).ready).toBe(true);
  });
});
