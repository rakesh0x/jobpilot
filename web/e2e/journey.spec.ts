import { expect, test as base, type Page } from "@playwright/test";

// Any crash or failed API call fails the test, even if the page still looks fine.
const test = base.extend<{ page: Page }>({
  page: async ({ page }, use) => {
    const problems: string[] = [];
    page.on("pageerror", (e) => problems.push(`crash: ${e.message}`));
    page.on("response", (r) => {
      if (r.url().includes("/api/") && r.status() >= 400) problems.push(`${r.status()} ${r.url()}`);
    });
    await use(page);
    expect(problems).toEqual([]);
  },
});

async function expectCleanText(page: Page) {
  await expect(page.locator(".animate-spin, [data-slot=skeleton]")).toHaveCount(0);
  expect(await page.locator("body").innerText()).not.toMatch(/undefined|NaN|\[object|Invalid Date/);
}

const RESUME = `Jane Doe
Profile text pasted from LinkedIn
Experience
Backend Engineer, Acme Corp, 2019-2024
Education
B.Tech Computer Science, State University, 2015-2019
Skills
Python, FastAPI, PostgreSQL`;

test("new user: sign up, onboard, find a job, track and apply", async ({ page }) => {
  await page.goto("/login/?mode=register");
  await page.getByLabel("Email").fill(`e2e-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("password123");
  await page.getByRole("button", { name: "Create account" }).click();

  // Onboarding: import, review and confirm, set preferences
  await page.waitForURL("**/onboarding/");
  await page.getByRole("button", { name: /Import LinkedIn data/ }).click();
  await page.getByPlaceholder(/Paste your LinkedIn/).fill(RESUME);
  await page.getByRole("button", { name: "Import", exact: true }).click();
  await expect(page.getByText("Imported. You can review it")).toBeVisible();
  await page.getByRole("button", { name: "Continue without a resume" }).click();
  await expect(page.getByLabel("Full name")).toHaveValue("Jane Doe");
  await expect(page.getByText("Backend Engineer at Acme Corp")).toBeVisible();
  await page.getByRole("button", { name: "Confirm all" }).click();
  await page.getByPlaceholder("Add a skill...").fill("Docker");
  await page.getByPlaceholder("Add a skill...").press("Enter");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByLabel("Target roles").fill("Backend Engineer");
  await page.getByLabel("Target roles").press("Enter");
  await page.getByLabel("Experience level").click();
  await page.getByRole("option", { name: "Mid" }).click();
  await page.getByRole("button", { name: "Find jobs" }).click();

  // Everything entered was really saved, and survives a reload
  await page.waitForURL("**/app/jobs/");
  await page.goto("/app/profile/");
  await expect(page.getByText("Docker")).toBeVisible();
  await expect(page.getByLabel("Remove Backend Engineer", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Experience level")).toContainText("Mid");
  await expect(page.getByText("count towards matching only after")).toHaveCount(0);

  // Feed -> detail -> save
  await page.goto("/app/jobs/");
  await page.locator("[data-job-card] h3 a").first().click();
  await expect(page.getByText("Score breakdown")).toBeVisible();
  await expectCleanText(page);
  await page.getByRole("button", { name: "Save job" }).click();
  await expect(page.getByRole("button", { name: "Unsave job" })).toBeVisible();
  await page.getByRole("button", { name: "Relevant", exact: true }).click();
  await expect(page.getByText("Thanks for the feedback")).toBeVisible();

  // Application: materials, download, status
  await page.getByRole("button", { name: "Prepare" }).click();
  await page.waitForURL("**/app/application/?id=*");
  await page.getByPlaceholder(/write your own/).first().fill("# Jane Doe\nBackend engineer");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Material saved")).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "DOCX" }).click();
  expect((await download).suggestedFilename()).toBe("resume.docx");
  await page.getByLabel("Status").click();
  await page.getByRole("option", { name: "Applied" }).click();
  await expect(page.getByText("→ Applied")).toBeVisible();
  await page.goto("/app/applications/");
  await expect(page.getByText("Applied", { exact: true }).first()).toBeVisible();
  await expectCleanText(page);

  // Settings persist
  await page.goto("/app/settings/");
  await page.getByLabel("Minimum score to show").fill("55");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Settings saved")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Minimum score to show")).toHaveValue("55");
});

test("seeded user: every page renders real data", async ({ page }) => {
  await page.goto("/login/");
  await page.getByLabel("Email").fill("demo@example.com");
  await page.getByLabel("Password").fill("demo1234");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/app/");
  await expect(page.getByText("Top matches")).toBeVisible();
  for (const path of ["/app/", "/app/jobs/", "/app/jobs/?saved=true", "/app/applications/", "/app/profile/", "/app/settings/"]) {
    await page.goto(path);
    await expect(page.locator("h1").last()).toBeVisible();
    await expectCleanText(page);
  }
});
