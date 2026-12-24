import type { Locator, Page } from '@playwright/test';
import { test, expect, folderUrl } from '../fixtures';

// The gallery's header stays on screen while the photos scroll under it. Using it must not move the photos,
// and must not take the filters of the address away.

const content = (page: Page) => page.locator('app-gallery mat-sidenav-content');
const header = (page: Page) => page.locator('header[data-collection-header]');

/** The time a menu takes to open or to close, and what it still does to the page then. */
const settled = (page: Page) => page.waitForTimeout(300);

/** Click where the user sees the control. Playwright's own click scrolls to it first, which is the fault looked for here. */
async function clickAt(page: Page, target: Locator): Promise<void> {
  await expect(target).toBeVisible();
  const box = (await target.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
}

test.describe('2,000 photos, scrolled to the middle', () => {
  // The photos come from the flow, not from the seed: two thousand rows would show up in every other flow.
  test.use({ serviceWorkers: 'block' });

  test.beforeEach(async ({ page }) => {
    await page.route(/\/api\/photos\?/, async (route) => {
      const answer = await route.fetch();
      const body = await answer.json();
      const shapes = [[1200, 800], [800, 1200], [1600, 900]];
      const photos = Array.from({ length: 2000 }, (_, i) => ({
        ...body.photos[i % body.photos.length], path: `/many/M${i}.jpg`, filename: `M${i}.jpg`,
        image_width: shapes[i % 3][0], image_height: shapes[i % 3][1],
      }));
      await route.fulfill({ response: answer, json: { ...body, photos, total: 2000, total_pages: 1, has_more: false } });
    });
    await page.route('**/api/photos/keeper_hints', (route) => route.fulfill({ json: {} }));
    await page.route(/\/thumbnail/, (route) => route.fulfill({
      contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="3" height="2"><rect width="3" height="2" fill="#777"/></svg>',
    }));
  });

  const scrollTop = (page: Page) => content(page).evaluate((el) => el.scrollTop);

  async function openInTheMiddle(page: Page, mode: string, width: number): Promise<number> {
    await page.setViewportSize({ width, height: width < 768 ? 740 : 900 });
    await page.addInitScript((value) => {
      localStorage.setItem('facet_gallery_mode', value);
      localStorage.setItem('facet_display_options', JSON.stringify({ tooltip_mode: 'off' }));
    }, mode);
    await page.goto(folderUrl('filter'));
    await expect(page.locator('app-gallery [data-pidx="0"]')).toBeVisible();
    await content(page).evaluate((el) => { el.scrollTop = el.scrollHeight / 2; });
    await settled(page);
    return scrollTop(page);
  }

  for (const mode of ['mosaic', 'grid']) for (const width of [1440, 360]) {
    test(`${mode} at ${width} px: closing a header menu leaves the photos in place`, async ({ page }) => {
      const before = await openInTheMiddle(page, mode, width);
      expect(before).toBeGreaterThan(5000);
      const menus = ['Display', 'Review', ...(width === 1440 ? [/^Sort by/] : [])];

      for (const name of menus) for (const how of ['Escape', 'a click outside']) {
        await test.step(`${name}, closed with ${how}`, async () => {
          const trigger = header(page).getByRole('button', { name });
          await clickAt(page, trigger);
          await expect(trigger).toHaveAttribute('aria-expanded', 'true');
          await settled(page);
          if (how === 'Escape') await page.keyboard.press('Escape');
          else await page.mouse.click(4, 450);
          await expect(trigger).toHaveAttribute('aria-expanded', 'false');
          await expect(trigger).toBeFocused();
          await settled(page);
          expect(await scrollTop(page)).toBe(before);
        });
      }

      await test.step('Display, after choosing an option', async () => {
        const trigger = header(page).getByRole('button', { name: 'Display' });
        await clickAt(page, trigger);
        await page.getByRole('button', { name: /^Tooltip/ }).click();
        await page.getByRole('menuitemradio', { name: 'Click' }).click();
        await expect(page.getByRole('menuitemradio')).toHaveCount(0);
        await page.keyboard.press('Escape');
        await expect(trigger).toBeFocused();
        await settled(page);
        expect(await scrollTop(page)).toBe(before);
      });

      await test.step('Tab and Shift+Tab along the header', async () => {
        await page.keyboard.press('Shift+Tab');
        await page.keyboard.press('Tab');
        await settled(page);
        expect(await scrollTop(page)).toBe(before);
      });
    });
  }

  test('the arrow keys still stop at a photo below the header, not under it', async ({ page }) => {
    await openInTheMiddle(page, 'grid', 1440);
    const line = await page.locator('app-gallery-criteria').evaluate((el) => el.getBoundingClientRect().bottom);
    await page.locator('#gallery-rows-host').focus();
    // The cursor starts at the first photo: go down past the screen, then back up until the rows have to scroll again.
    for (let i = 0; i < 14; i++) await page.keyboard.press('ArrowDown');
    const lowest = await scrollTop(page);
    for (let i = 0; i < 10; i++) await page.keyboard.press('ArrowUp');
    await settled(page);
    expect(await scrollTop(page)).toBeLessThan(lowest);
    const card = page.locator('app-gallery [data-pidx]:has(:focus)');
    expect((await card.boundingBox())!.y).toBeGreaterThanOrEqual(line);
  });
});

test('a Display choice made before the photos arrive keeps the filters of the address, and is kept', async ({ page }) => {
  await page.addInitScript(() => {
    if (sessionStorage.getItem('e2e-seen')) return;
    sessionStorage.setItem('e2e-seen', '1');
    localStorage.setItem('facet_display_options', JSON.stringify({ hide_details: false }));
  });
  // Every answer that says which filters the page opens with waits for the choice.
  let answer!: () => void;
  const chosen = new Promise<void>((resolve) => { answer = resolve; });
  await page.route('**/api/config', async (route) => { await chosen; await route.continue(); });

  await page.goto(folderUrl('filter', '&camera=E2E+Beta&tooltip_mode=hover'));
  await page.getByRole('button', { name: 'Display' }).click();
  await page.getByRole('button', { name: /^Tooltip/ }).click();
  await page.getByRole('menuitemradio', { name: 'Off' }).click();
  await page.keyboard.press('Escape');
  answer();

  await expect(page.getByRole('gridcell')).toHaveCount(3);
  const address = new URL(page.url()).searchParams;
  expect(address.get('path_prefix')).toMatch(/filter$/);
  expect(address.get('camera')).toBe('E2E Beta');
  expect(address.get('hide_bursts')).toBe('false');
  expect(address.get('tooltip_mode')).toBe('off');

  await test.step('The browser keeps the choice beside the display option of an earlier visit', async () => {
    const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('facet_display_options')!));
    expect(saved).toMatchObject({ tooltip_mode: 'off', hide_details: false });
  });

  await test.step('A reload shows the same view', async () => {
    await page.reload();
    await expect(page.getByRole('gridcell')).toHaveCount(3);
    await page.getByRole('button', { name: 'Display' }).click();
    await expect(page.getByRole('button', { name: /^Tooltip/ })).toContainText('Off');
  });
});

test.describe('leaving before the photos arrive', () => {
  test.use({ serviceWorkers: 'block' });

  test('a search typed just before is made without calling the page back', async ({ page }) => {
    const hold = async (url: string | RegExp) => {
      let release!: () => void;
      const held = new Promise<void>((resolve) => { release = resolve; });
      await page.route(url, async (route) => { await held; await route.continue(); });
      return release;
    };
    const answerConfig = await hold('**/api/config');
    await page.goto(folderUrl('filter'));
    await page.getByRole('searchbox', { name: /^Search/ }).fill('0403');
    await page.keyboard.press('Enter');

    // The gallery learns its filters, and makes the search, while the code of the next page is still on its way.
    const answerPage = await hold(/chunk-[^/]*\.js/);
    await page.locator('[data-destination-tabs]').getByRole('link', { name: 'Statistics' }).click();
    const listing = page.waitForRequest(/\/api\/photos\?.*search=0403/);
    answerConfig();
    await listing;
    answerPage();
    await expect(page).toHaveURL(/\/stats/);

    await page.locator('[data-destination-tabs] a[href="/"]').click();
    await expect(page.getByRole('gridcell')).toHaveCount(1);
    await expect(page.getByRole('searchbox', { name: /^Search/ })).toHaveValue('0403');
  });
});
