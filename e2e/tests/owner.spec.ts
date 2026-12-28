import { expect, signIn, test } from "./fixtures";

test("owner reviews the report and the team", async ({ page }) => {
  await signIn(page, "owner@chairtime.test");
  await page.getByRole("link", { name: "Reports" }).first().click();
  await expect(page.getByRole("heading", { name: "Team report" })).toBeVisible();
  await page.getByRole("link", { name: "Last 7 days" }).click();
  await expect(page.getByRole("table").first()).toContainText("Priya Nair");

  await page.getByRole("link", { name: "Team & hours" }).first().click();
  await page.getByRole("link", { name: /Priya Nair/ }).click();
  await expect(page.getByRole("heading", { name: "Weekly hours" })).toBeVisible();
  await page.getByRole("button", { name: "Save hours" }).click();
  await expect(page.locator("#toasts")).toContainText("Updated Priya Nair's weekly hours");

  await page.getByRole("link", { name: "Services" }).first().click();
  await expect(page.getByRole("link", { name: "Keratin smoothing" })).toBeVisible();
  await page.getByRole("link", { name: "Settings" }).first().click();
  await expect(page.getByLabel("Timezone")).toHaveValue("Asia/Kuala_Lumpur");
});
