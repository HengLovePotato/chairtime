/** Regenerates docs/screenshots (run with --project=screenshots against fresh seed data). */
import { devices } from "@playwright/test";
import { expect, signIn, test } from "./fixtures";

const OUT = "../docs/screenshots";

test("capture README screenshots", async ({ page, browser }) => {
  await page.goto("/login/");
  await page.screenshot({ path: `${OUT}/login.png` });
  await signIn(page, "owner@chairtime.test");
  await page.addStyleTag({ content: ".now-line{display:none!important}" });
  await page.screenshot({ path: `${OUT}/day-sheet.png` });
  await page.locator("[data-appointment]").nth(4).click();
  await expect(page.locator("#panel [data-panel]")).toBeVisible();
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${OUT}/appointment-panel.png` });
  await page.keyboard.press("Escape");

  await page.goto("/book/");
  await page.getByLabel("Service").selectOption({ label: "Root colour · 1 h 30 min" });
  await page.locator("[data-slots] label").nth(3).click();
  await page.getByLabel("Find a client").fill("chloe");
  await page.getByText("Chloe Wong").click();
  await page.screenshot({ path: `${OUT}/new-booking.png` });

  for (const [path, file] of [
    ["/clients/", "clients"],
    ["/due-back/", "due-back"],
    ["/reports/", "reports"],
  ] as const) {
    await page.goto(path);
    await page.screenshot({ path: `${OUT}/${file}.png` });
  }

  const phone = await browser.newContext({ ...devices["iPhone 15"] });
  const mobile = await phone.newPage();
  await mobile.goto("/book-online/");
  await mobile.getByText("Skin fade", { exact: true }).click();
  await expect(mobile.locator("[data-slots] label").first()).toBeVisible();
  await mobile.locator("[data-slots] label").first().click();
  await mobile.screenshot({ path: `${OUT}/mobile-booking.png` });
  await phone.close();
});
