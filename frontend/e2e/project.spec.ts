import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const screenshotDirectory = process.env.P08_SCREENSHOT_DIR ||
  fileURLToPath(new URL("../../docs/screenshots", import.meta.url));

/** Connects with a role key from the environment. Keys never appear in source or screenshots. */
async function connect(page: Page, key: string | undefined, label: string) {
  if (!key) throw new Error(`${label} is required for end-to-end testing`);
  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(key);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();
}

async function disconnect(page: Page) {
  await page.getByRole("button", { name: "Disconnect", exact: true }).click();
  await expect(page.getByLabel("API key", { exact: true })).toBeVisible();
}

test("pauses a refund for approval, resumes it after a decision, and documents the run", async ({ page }) => {
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));

  await connect(page, process.env.P08_REQUESTER_KEY, "P08_REQUESTER_KEY");
  await page.getByLabel("Amount", { exact: true }).fill("200.00");
  await page.getByLabel("Reason", { exact: true }).fill("Customer was charged twice for invoice 778.");
  await page.getByRole("button", { name: "Start workflow", exact: true }).click();
  await expect(page.locator(".status-pending_approval").first()).toBeVisible({ timeout: 15000 });
  await expect(page.locator(".flow")).toHaveAttribute("data-active-step", "Pending approval");
  await expect(page.locator(".mini-metrics")).toContainText("at approval");
  await expect(page.locator(".outcome-line")).toContainText("Paused at a durable interrupt");
  await page.screenshot({ path: join(screenshotDirectory, "workflow-pending.png"), fullPage: true });

  await page.getByLabel("Amount", { exact: true }).fill("12.50");
  await page.getByRole("button", { name: "Start workflow", exact: true }).click();
  await expect(page.locator(".outcome-line")).toContainText("Within the auto limit", { timeout: 15000 });
  await page.screenshot({ path: join(screenshotDirectory, "workflow-auto.png"), fullPage: true });

  await disconnect(page);
  await connect(page, process.env.P08_APPROVER_KEY, "P08_APPROVER_KEY");
  await expect(page.getByRole("heading", { name: "Approval Queue", exact: true })).toBeVisible();
  await expect(page.locator(".hit-card").first()).toContainText("200.00");
  await page.screenshot({ path: join(screenshotDirectory, "approval-queue.png"), fullPage: true });
  await page.getByRole("button", { name: "Approve", exact: true }).first().click();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0, { timeout: 15000 });

  await page.getByRole("button", { name: "Audit Trail", exact: true }).click();
  await expect(page.locator(".history-table")).toContainText("decision.recorded");
  await expect(page.locator(".history-table")).toContainText("ledger.post.committed");
  await page.screenshot({ path: join(screenshotDirectory, "audit-trail.png"), fullPage: true });

  await page.getByRole("button", { name: "Workflow Lab", exact: true }).click();
  await expect(page.locator(".status-completed").first()).toBeVisible({ timeout: 15000 });
  await page.screenshot({ path: join(screenshotDirectory, "workflow-completed.png"), fullPage: true });
  await disconnect(page);

  await connect(page, process.env.P08_REQUESTER_KEY, "P08_REQUESTER_KEY");
  await page.getByLabel("Amount", { exact: true }).fill("300.00");
  await page.getByRole("button", { name: "Start workflow", exact: true }).click();
  await expect(page.locator(".status-pending_approval").first()).toBeVisible({ timeout: 15000 });
  await disconnect(page);
  await connect(page, process.env.P08_APPROVER_KEY, "P08_APPROVER_KEY");
  await page.getByRole("button", { name: "Deny", exact: true }).first().click();
  await expect(page.getByRole("button", { name: "Deny", exact: true })).toHaveCount(0, { timeout: 15000 });
  await page.getByRole("button", { name: "Workflow Lab", exact: true }).click();
  await expect(page.locator(".status-denied").first()).toBeVisible({ timeout: 15000 });
  await page.screenshot({ path: join(screenshotDirectory, "workflow-denied.png"), fullPage: true });

  await page.getByRole("button", { name: "About this Project", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Pause for a human." })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "knowledge-base.png"), fullPage: true });
  await page.getByRole("button", { name: "Code Explained", exact: true }).click();
  await expect(page.locator(".source-code")).toContainText("def build_graph");
  await page.screenshot({ path: join(screenshotDirectory, "code-explained.png"), fullPage: true });
  await page.getByRole("button", { name: "Term Glossary", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Checkpoint", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "API Explorer", exact: true }).click();
  await expect(page.locator(".api-list")).toContainText("/api/v1/requests/{request_id}/approve");
  await page.getByRole("button", { name: "Show interactive Swagger" }).click();
  await expect(page.frameLocator("iframe").locator(".swagger-ui")).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "api-explorer.png"), fullPage: true });

  await page.getByRole("button", { name: "Check My Understanding", exact: true }).click();
  for (const track of ["About this Project", "Approvals & Interrupts", "Durability & Recovery", "Policy, Safety & Audit"]) {
    await page.locator(".tabs").getByRole("button", { name: track, exact: true }).click();
    await expect(page.locator(".question")).toHaveCount(7);
    const grade = page.getByRole("button", { name: "Check all 7 answers" });
    await expect(grade).toBeDisabled();
    for (let index = 0; index < 7; index += 1) {
      await page.locator("article.question").nth(index).getByRole("button").first().click();
    }
    await grade.click();
    await expect(page.getByRole("status")).toContainText("/ 7 correct");
  }
  await page.locator(".tabs").getByRole("button", { name: "About this Project", exact: true }).click();
  await page.screenshot({ path: join(screenshotDirectory, "understanding.png"), fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Approval Queue", exact: true }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: join(screenshotDirectory, "mobile.png"), fullPage: true });
  await page.setViewportSize({ width: 1440, height: 1100 });

  await disconnect(page);
  expect(failures).toEqual([]);
});
