import { test, expect } from "@playwright/test";
for (const [user, title] of [
  ["customer1", "Your orders"],
  ["agent1", "Agent queue"],
  ["admin1", "Admin overview"],
]) {
  test(user, async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(user + "@example.com");
    await page.getByLabel("Password").fill(process.env.DEMO_PASSWORD!);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
    if (user === "customer1") {
      await expect(page.getByText("PACKING")).toBeVisible();
      if (process.env.CAPTURE)
        await page.screenshot({ path: "../docs/orders.png", fullPage: true });
      await page.getByText("NC-1001").click();
      await expect(page.getByText(/Canvas backpack/)).toBeVisible();
      await page.reload();
      await page.getByText("Support chat").click();
      await page.getByRole("button", { name: "New chat" }).click();
      await page.getByLabel("Message").fill("Where is NC-1001?");
      await page.getByText("Send", { exact: true }).click();
      await expect(page.getByText("AI ASSISTANT")).toBeVisible();
      await page.reload();
      await expect(page.getByText("AI ASSISTANT")).toBeVisible();
      await expect(page.getByText("NC-1001 is PACKING.")).toBeVisible();
      await page.setViewportSize({ width: 390, height: 844 });
      await expect
        .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
        .toBeLessThanOrEqual(390);
      if (process.env.CAPTURE)
        await page.screenshot({ path: "../docs/chat.png", fullPage: true });
      await page.getByText("Orders", { exact: true }).click();
      await expect(page.getByText("PACKING")).toBeVisible();
    }
    await page.getByText("Sign out").click();
    await expect(page.getByText("Welcome back")).toBeVisible();
  });
}
