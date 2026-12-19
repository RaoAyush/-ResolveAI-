import { test, expect, Page } from "@playwright/test";
async function signin(page: Page, name: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(name + "@example.com");
  await page.getByLabel("Password").fill(process.env.DEMO_PASSWORD!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Sign out")).toBeVisible();
}
test("policy, confirmation, takeover and simulated execution", async ({
  page,
  browser,
}) => {
  test.setTimeout(60000);
  await signin(page, "customer1");
  await page.getByText("Support chat").click();
  await page.getByRole("button", { name: "New chat" }).click();
  const send = async (text: string) => {
    await page.getByLabel("Message").fill(text);
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page.getByLabel("Message")).toHaveValue("");
  };
  await send("What is the return policy?");
  await expect(
    page.locator("summary").filter({ hasText: "Returns and refunds" }),
  ).toBeVisible();
  await send("Delivery note NC-1001: Leave at reception");
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByText(/Simulation receipt/)).toBeVisible();
  await send("Refund NC-1003");
  await expect(page.getByText("Open ticket →")).toBeVisible();
  if (process.env.CAPTURE)
    await page.screenshot({ path: "../docs/proposal.png", fullPage: true });
  await page.getByText("Open ticket →").click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^T-/);
  const ref = await page.getByRole("heading", { level: 1 }).innerText();
  const agent = await browser.newPage({ baseURL: "http://localhost:5173" });
  await signin(agent, "agent1");
  await agent
    .locator("article")
    .filter({ hasText: ref })
    .getByText("Claim")
    .click();
  await agent.getByText("Take over").click();
  await expect(agent.getByText("Release chat")).toBeVisible();
  await agent.getByLabel("Decision reason").fill("Eligible delivery");
  await agent.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(agent.getByText("Execute simulation")).toBeVisible();
  if (process.env.CAPTURE)
    await agent.screenshot({ path: "../docs/agent.png", fullPage: true });
  await agent.getByText("Execute simulation").click();
  await expect(agent.getByText(/Simulation receipt/)).toBeVisible();
  await agent.getByLabel("Reply", { exact: true }).fill("Simulation complete");
  await agent.getByText("Send reply").click();
  await expect(page.getByText("Simulation complete")).toBeVisible({
    timeout: 10000,
  });
  await agent.close();
});
test("publish policy and run evaluation", async ({ page }) => {
  await signin(page, "admin1");
  await page.getByText("policies", { exact: true }).click();
  await page.getByLabel("Policy title").fill("Gift options");
  await page
    .getByLabel("Policy file")
    .setInputFiles({
      name: "gift.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("Gift wrapping uses paper."),
    });
  await page.getByText("Upload draft").click();
  const row = page
    .locator("article")
    .filter({ hasText: "Gift options" })
    .first();
  await expect(row).toContainText("DRAFT");
  page.once("dialog", (d) => d.accept());
  await row.getByText("publish", { exact: true }).click();
  await expect(row).toContainText("ACTIVE");
  if (process.env.CAPTURE)
    await page.screenshot({ path: "../docs/admin.png", fullPage: true });
  await page.getByText("evaluation", { exact: true }).click();
  const pending = page.waitForResponse(
    (r) =>
      r.url().endsWith("evaluation/runs") && r.request().method() === "POST",
  );
  await page.getByText("Run evaluation").click();
  const rid = (await (await pending).json()).id;
  await expect
    .poll(
      async () =>
        await page.locator("article").first().getAttribute("data-run"),
      { timeout: 12000 },
    )
    .toBe(rid);
  await expect(page.locator("article").first()).toContainText("COMPLETE", {
    timeout: 20000,
  });
});
