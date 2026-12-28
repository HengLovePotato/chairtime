import { daysAhead, expect, signIn, test } from "./fixtures";

test("reception books a returning client and runs the appointment", async ({ page }) => {
  await signIn(page, "desk@chairtime.test");
  await expect(page.locator("[data-day-grid]")).toBeVisible();

  await page.getByRole("link", { name: "New booking" }).first().click();
  await page.getByLabel("Service").selectOption({ label: "Men's cut · 30 min" });
  await page.getByLabel("Day").fill(daysAhead(3));
  await page.getByLabel("Day").dispatchEvent("change");
  await page.waitForLoadState("networkidle");
  const firstSlot = page.locator("[data-slots] label").first();
  await expect(firstSlot).toBeVisible();
  await firstSlot.click();
  await expect(page.locator("[data-summary]")).toContainText("now choose the client");

  await page.getByLabel("Find a client").fill("Ben Car");
  await page.getByText("Ben Carter").click();
  await page.getByLabel("Desk note (optional)").fill("Booked from the e2e journey");
  await page.getByRole("button", { name: "Book appointment" }).click();

  // Lands on the day sheet with the new appointment open in the side panel.
  const panel = page.locator("#panel");
  await expect(panel.getByRole("heading", { name: "Ben Carter" })).toBeVisible();
  await expect(panel).toContainText("Booked from the e2e journey");
  await expect(page.locator("#toasts")).toContainText("Booked Ben Carter");

  await panel.getByRole("button", { name: "Confirm" }).click();
  await expect(panel.locator("[data-status]").first()).toHaveText("Confirmed");
  await expect(page.locator("#toasts")).toContainText("Confirm: Ben Carter");

  await panel.getByText("Cancel appointment…").click();
  await panel.getByLabel("Reason (optional)").fill("Changed plans");
  await panel.getByRole("button", { name: "Confirm cancellation" }).click();
  await expect(panel.locator("[data-status]").first()).toHaveText("Cancelled");
  await panel.getByRole("button", { name: "Reinstate" }).click();
  await expect(panel.locator("[data-status]").first()).toHaveText("Booked");

  await page.keyboard.press("Escape");
  await expect(panel).not.toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(page).toHaveURL(/date=/);
});

test("client search, notes and due-back list", async ({ page }) => {
  await signIn(page, "desk@chairtime.test");
  await page.getByRole("link", { name: "Clients" }).first().click();
  await page.getByLabel("Search clients").fill("jason");
  await expect(page.locator("#client-table")).toContainText("Jason Ong");
  await expect(page.locator("#client-table")).toContainText("No-shows");
  await page.getByRole("link", { name: "Jason Ong" }).click();
  await expect(page.getByText("Flagged", { exact: true })).toBeVisible();
  await page.getByLabel("Notes").fill("Prefers a call the day before.");
  await page.getByRole("button", { name: "Save notes" }).click();
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();

  await page.getByRole("link", { name: "Due back" }).first().click();
  await expect(page.getByRole("heading", { name: "Due back" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Book" }).first()).toBeVisible();
});

test("stylists see the day but not the back office", async ({ page }) => {
  await signIn(page, "hafiz@chairtime.test");
  await expect(page.locator("[data-day-grid]")).toBeVisible();
  await expect(page.getByRole("link", { name: "New booking" })).toHaveCount(0);
  const res = await page.request.get("/team/");
  expect(res.status()).toBe(403);
});
