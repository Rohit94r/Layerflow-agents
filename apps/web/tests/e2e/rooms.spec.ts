import { expect, test, type Page } from "@playwright/test";

/**
 * Smoke test for the Aentazo rooms and the pages around them, against a real running stack (no browser-side data).
 * Works on an empty workspace: every page must render either its data or an honest empty state.
 */
const email = process.env.E2E_EMAIL ?? "admin@example.com";
const password = process.env.E2E_PASSWORD ?? "change-me-please";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("link", { name: "Home" }).first()).toBeVisible();
}

test("home shows the rooms first", async ({ page }) => {
  await login(page);
  await expect(page.getByRole("heading", { name: "Rooms", exact: true })).toBeVisible();
});

test("keyword map, leads and onboarding render", async ({ page }) => {
  await login(page);
  await page.goto("/keyword-map");
  await expect(page.getByRole("heading", { name: "Keyword map" })).toBeVisible();
  await page.goto("/leads");
  await expect(page.getByRole("heading", { name: "Leads", exact: true })).toBeVisible();
  await page.goto("/onboarding");
  await expect(page.getByRole("heading", { name: "Onboard a website" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Read the site" })).toBeVisible();
});
