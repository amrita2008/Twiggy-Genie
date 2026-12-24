import { test, expect } from '@playwright/test';

test('home page loads', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveTitle(/twiggy/i);
});

test('login page renders', async ({ page }) => {
  await page.goto('/login');
  await expect(page.locator('input[type="email"], input[name="email"]')).toBeVisible();
});

test('signup page renders', async ({ page }) => {
  await page.goto('/signup');
  await expect(page.locator('input[type="email"], input[name="email"]')).toBeVisible();
});

test('protected route redirects to login', async ({ page }) => {
  await page.goto('/cart');
  // Should redirect to login or show login
  await expect(page).toHaveURL(/login/);
});

test('not found page renders', async ({ page }) => {
  await page.goto('/nonexistent-page-12345');
  await expect(page.locator('text=/not on the menu/i')).toBeVisible();
});

test('credits page loads', async ({ page }) => {
  await page.goto('/credits');
  await expect(page).toHaveURL(/credits/);
});