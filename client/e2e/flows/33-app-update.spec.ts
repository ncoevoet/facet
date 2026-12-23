import { createHash } from 'node:crypto';
import * as fs from 'node:fs';
import * as path from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';

// After a server upgrade the service worker kept serving the old build until the "new version"
// snackbar was clicked. The app now moves to the new build by itself while nobody has touched the
// page, and otherwise at the next change of page through the main menu.
//
// No second `ng build`: the worker tells builds apart by ngsw.json, so the flow marks the served
// index.html and updates its hash there, as a rebuild that changed the shell would. Both files are
// put back afterwards.
const DIST = path.resolve(__dirname, '..', '..', 'dist', 'client', 'browser');
const INDEX = path.join(DIST, 'index.html');
const MANIFEST = path.join(DIST, 'ngsw.json');
const MARKER = 'facet-e2e-build';

/** Serve "build N": the original shell with a marker, and a manifest whose hash agrees with it. */
function serveBuild(n: number, index: Buffer, manifest: Buffer): void {
  const html = index.toString('utf8').replace('<head>', `<head><meta name="${MARKER}" content="${n}">`);
  const ngsw = JSON.parse(manifest.toString('utf8'));
  ngsw.hashTable['/index.html'] = createHash('sha1').update(html).digest('hex');
  fs.writeFileSync(INDEX, html);
  fs.writeFileSync(MANIFEST, JSON.stringify(ngsw, null, 2));
}

/** The build on screen; null for the original one and while the page reloads. */
const shownBuild = (page: Page) => page.evaluate((marker) =>
  document.querySelector(`meta[name="${marker}"]`)?.getAttribute('content') ?? null, MARKER).catch(() => null);

/** What the app sees when its tab is shown again: it asks the worker for a newer build. */
const showTab = (page: Page) => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));

test('a new app build is applied without a click, and never under a page in use', async ({ page }) => {
  test.setTimeout(120_000);
  const index = fs.readFileSync(INDEX);
  const manifest = fs.readFileSync(MANIFEST);
  const photo = page.getByRole('button', { name: 'IMG_0001_agy_1.jpg', exact: true });
  try {
    await test.step('1. Load build 1 and let the service worker take the page and store the build', async () => {
      await page.goto('/');
      await expect(photo).toBeVisible();
      // It stores the shell last of all: replacing the file before that would break build 1 itself.
      await expect.poll(() => page.evaluate(async () =>
        !!navigator.serviceWorker.controller && !!await caches.match('/index.html')), { timeout: 45_000 }).toBe(true);
      // The worker tells only the pages it served about a new build, and the first visit came from the server.
      await page.reload();
      await expect(photo).toBeVisible();
      expect(await shownBuild(page)).toBeNull();
    });

    await test.step('2. Build 2 is deployed and the tab shown again: the page moves to it by itself', async () => {
      serveBuild(2, index, manifest);
      // Again until it lands: the check made at startup may still run, and it saw build 1.
      await expect.poll(async () => {
        await showTab(page).catch(() => undefined);
        return shownBuild(page);
      }, { timeout: 30_000 }).toBe('2');
      await expect(photo).toBeVisible();
    });

    const search = page.getByRole('searchbox', { name: /^Search/ });
    const reloadButton = page.getByRole('button', { name: 'A new version is available. Reload' });
    const menu = page.getByRole('navigation', { name: 'Navigation' });

    await test.step('3. The page is in use: build 3 waits, and the header offers the reload', async () => {
      await search.click();
      await search.pressSequentially('IMG');
      await search.blur();
      serveBuild(3, index, manifest);
      await showTab(page);
      await expect(reloadButton).toBeVisible({ timeout: 30_000 });
      await showTab(page);
      // That nothing happens needs a wait.
      await page.waitForTimeout(3_000);
      expect(await shownBuild(page)).toBe('2');
      await expect(search).toHaveValue('IMG');
    });

    const content = page.locator('app-gallery mat-sidenav-content').first();
    const scrollTop = () => content.evaluate((el) => el.scrollTop);

    await test.step('4. A gallery left scrolled down keeps its place: the menu does not reload', async () => {
      // The snackbar goes by itself; it holds the reload back while it is on screen.
      await expect(page.locator('mat-snack-bar-container')).toHaveCount(0, { timeout: 25_000 });
      await expect(reloadButton).toBeVisible();
      await page.setViewportSize({ width: 1280, height: 420 });
      await content.hover();
      await page.mouse.wheel(0, 300);
      await expect.poll(scrollTop).toBeGreaterThan(100);
      await menu.getByRole('link', { name: 'Albums' }).click();
      await expect(page).toHaveURL(/\/albums/);
      await page.waitForTimeout(3_000);
      expect(await shownBuild(page)).toBe('2');
      await menu.getByRole('link', { name: 'Gallery' }).click();
      await expect.poll(scrollTop).toBeGreaterThan(100);
    });

    await test.step('5. From the top of the gallery, going to another page applies it', async () => {
      await content.hover();
      await page.mouse.wheel(0, -2_000);
      await expect.poll(scrollTop).toBe(0);
      await menu.getByRole('link', { name: 'Albums' }).click();
      await expect.poll(() => shownBuild(page), { timeout: 20_000 }).toBe('3');
      await expect(page).toHaveURL(/\/albums/);
      await expect(reloadButton).toHaveCount(0);
    });

    await test.step('6. The header button applies build 4 at once', async () => {
      await page.locator('main').click({ position: { x: 5, y: 5 } });
      serveBuild(4, index, manifest);
      await showTab(page);
      await reloadButton.click({ timeout: 30_000 });
      await expect.poll(() => shownBuild(page), { timeout: 20_000 }).toBe('4');
    });
  } finally {
    fs.writeFileSync(INDEX, index);
    fs.writeFileSync(MANIFEST, manifest);
  }
});
