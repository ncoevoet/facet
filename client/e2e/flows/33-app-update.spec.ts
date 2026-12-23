import { createHash } from 'node:crypto';
import * as fs from 'node:fs';
import * as path from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';

// After a server upgrade the service worker kept serving the old build until the "new version"
// snackbar was clicked. The app now moves to the new build by itself, unless the user is busy.
//
// No second `ng build`: the worker tells builds apart by ngsw.json, so the flow marks the served
// index.html and updates its hash there, as a rebuild that changed the shell would. Both files are
// put back afterwards.
const DIST = path.resolve(__dirname, '..', '..', 'dist', 'client', 'browser');
const INDEX = path.join(DIST, 'index.html');
const MANIFEST = path.join(DIST, 'ngsw.json');
const MARKER = 'facet-e2e-build';
const WAITING = 'Facet will reload when you are done';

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

test('a new app build is applied without a click, and waits while the user is typing', async ({ page }) => {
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

    await test.step('3. With the cursor in the search field, build 3 waits and says so', async () => {
      await search.click();
      await search.pressSequentially('sunset');
      serveBuild(3, index, manifest);
      await showTab(page);
      await expect(page.getByText(WAITING)).toBeVisible({ timeout: 30_000 });
      // That nothing happens needs a wait: past one look at whether the page is idle (5 s).
      await page.waitForTimeout(6_500);
      expect(await shownBuild(page)).toBe('2');
      await expect(search).toHaveValue('sunset');
    });

    await test.step('4. Leaving the field lets the reload through; the applied search is kept', async () => {
      await expect(page).toHaveURL(/[?&]search=sunset/);
      await search.blur();
      await expect.poll(() => shownBuild(page), { timeout: 20_000 }).toBe('3');
      await expect(search).toHaveValue('sunset');
    });

    await test.step('5. Typed text nothing has used yet holds build 4 back, until it is gone', async () => {
      // The gallery applies its fields as they are typed, so the flow brings a plain note field.
      await page.evaluate(() => {
        const field = document.createElement('textarea');
        field.setAttribute('aria-label', 'e2e note');
        document.body.prepend(field);
      });
      const note = page.getByRole('textbox', { name: 'e2e note' });
      await note.pressSequentially('half a thought');
      await note.blur();
      serveBuild(4, index, manifest);
      await showTab(page);
      await expect(page.getByText(WAITING)).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(6_500);
      expect(await shownBuild(page)).toBe('3');
      await note.fill('');
      await note.blur();
      await expect.poll(() => shownBuild(page), { timeout: 20_000 }).toBe('4');
    });
  } finally {
    fs.writeFileSync(INDEX, index);
    fs.writeFileSync(MANIFEST, manifest);
  }
});
