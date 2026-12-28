import { daysAhead, expect, test } from "./fixtures";

test("a client books online, moves and cancels with the private link", async ({ page }) => {
  await page.goto("/book-online/");
  await page.getByLabel("Day").fill(daysAhead(5));
  await page.getByLabel("Day").dispatchEvent("change");
  await page.getByText("Blow-dry", { exact: true }).click();
  await page.waitForLoadState("networkidle");
  const slot = page.locator("[data-slots] label").first();
  await expect(slot).toBeVisible();
  await slot.click();
  await page.getByLabel("First name").fill("Robin");
  await page.getByLabel("Email").fill(`robin.${Date.now()}@example.com`);
  await page.getByLabel("Phone").fill("+60 12-345 6789");
  await page.getByRole("button", { name: "Confirm booking" }).click();

  await expect(page.getByText("You're booked, Robin!")).toBeVisible();
  await page.getByRole("link", { name: "Change time" }).click();
  await page.waitForLoadState("networkidle");
  const later = page.locator("[data-slots] label").nth(2);
  await expect(later).toBeVisible();
  await later.click();
  await page.getByRole("button", { name: "Move my appointment" }).click();
  await expect(page.locator("#toasts")).toContainText("Moved to");

  await page.getByText("Cancel appointment").click();
  await page.getByRole("button", { name: "Yes, cancel it" }).click();
  await expect(page.getByText("This appointment is cancelled.")).toBeVisible();
});
