import { expect, signIn, test } from "./fixtures";

test("public booking works on a phone", async ({ page }) => {
  await page.goto("/book-online/");
  await expect(page.getByRole("heading", { name: "Book an appointment" })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});

test("staff menu opens on a phone", async ({ page }) => {
  await signIn(page, "desk@chairtime.test");
  await page.getByText("Menu").click();
  await expect(page.getByRole("link", { name: "Clients" }).last()).toBeVisible();
});
