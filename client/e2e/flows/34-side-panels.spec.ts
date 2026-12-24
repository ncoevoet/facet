import type { Locator, Page } from '@playwright/test';
import { test, expect, folderUrl } from '../fixtures';

// #463: with "Side panel" details, the filters and the photo details are two panels beside the photos. They used to
// share one drawer, so opening the filters hid the details. Each panel has its own side and its own width.

type Side = 'left' | 'right';
const SIDES: [filters: Side, details: Side][] = [['right', 'right'], ['left', 'right'], ['right', 'left'], ['left', 'left']];

const filters = (page: Page) => page.getByRole('complementary', { name: 'Filters' });
const details = (page: Page) => page.getByRole('complementary', { name: 'Photo details' });
const filtersHandle = (page: Page) => page.getByRole('separator', { name: 'Resize the filters panel' });
const detailsHandle = (page: Page) => page.getByRole('separator', { name: 'Resize the photo details panel' });
const photos = (page: Page) => page.locator('app-gallery mat-sidenav-content');
const width = async (panel: Locator) => Math.round((await panel.boundingBox())!.width);

/** Start with what an earlier visit left in the browser: the details in the side panel, the filters open. */
async function withPanels(page: Page, stored: Record<string, string> = {}): Promise<void> {
  await page.addInitScript((entries) => {
    if (sessionStorage.getItem('e2e-panels')) return;
    sessionStorage.setItem('e2e-panels', '1');
    for (const [key, value] of Object.entries(entries)) localStorage.setItem(key, value);
  }, { facet_display_options: JSON.stringify({ tooltip_mode: 'panel' }), facet_filter_drawer_open: 'true', ...stored });
}

/** The frames a new width takes to reach the rows. */
const settled = (page: Page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(done)))));

async function selectPhoto(page: Page, name: string): Promise<void> {
  await page.getByRole('button', { name: 'Select', exact: true }).click();
  await page.getByRole('button', { name, exact: true }).click();
}

/** Drag a handle sideways in steps, and leave the button down unless `release`. */
async function drag(page: Page, handle: Locator, by: number, release = true): Promise<void> {
  const box = (await handle.boundingBox())!;
  const x = box.x + box.width / 2, y = box.y + 400;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + by, y, { steps: 10 });
  if (release) await page.mouse.up();
}

/** The parts of the gallery's row from left to right, as measured. */
async function columns(page: Page): Promise<string[]> {
  const parts = await Promise.all((['filters', 'details', 'photos'] as const).map(async (name) =>
    ({ name, x: (await { filters, details, photos }[name](page).boundingBox())!.x })));
  return parts.sort((a, b) => a.x - b.x).map((part) => part.name);
}

test('filters and photo details are open together, each on its side and with its own width', async ({ page }) => {
  await page.goto(folderUrl('filter'));

  await test.step('1. Details in the side panel, then the filters: both are there', async () => {
    await expect(page.getByRole('button', { name: 'IMG_0402.jpg', exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Display' }).click();
    await page.getByRole('button', { name: /^Tooltip/ }).click();
    await page.getByRole('menuitemradio', { name: 'Side panel' }).click();
    await page.keyboard.press('Escape');
    await selectPhoto(page, 'IMG_0402.jpg');
    await expect(details(page)).toContainText('IMG_0402.jpg');
    await page.getByRole('button', { name: /^Filters/ }).click();
    await expect(filters(page)).toBeVisible();
    await expect(details(page)).toContainText('IMG_0402.jpg');
    expect(await columns(page)).toEqual(['photos', 'details', 'filters']);
  });

  await test.step('2. Cross other photos, work in the filters, move an edge with the keyboard: the photo stays', async () => {
    await page.getByRole('button', { name: 'IMG_0400.jpg', exact: true }).hover();
    await filters(page).getByRole('tab', { name: 'Quality' }).click();
    await detailsHandle(page).press('ArrowLeft');
    await expect(detailsHandle(page)).toHaveAttribute('aria-valuenow', '336');
    expect(await width(details(page))).toBe(336);
    await filters(page).getByRole('tab', { name: 'Technical' }).click();
    await expect(details(page)).toContainText('IMG_0402.jpg');
  });

  await test.step('3. Move the filters to the left', async () => {
    await page.getByRole('button', { name: 'Display' }).click();
    await page.getByRole('button', { name: /^Filters position/ }).click();
    await page.getByRole('menuitemradio', { name: 'Left' }).click();
    await page.keyboard.press('Escape');
    expect(await columns(page)).toEqual(['filters', 'photos', 'details']);
    await expect(filters(page).getByRole('tab', { name: 'Technical' })).toHaveAttribute('aria-selected', 'true');
    await expect(details(page)).toContainText('IMG_0402.jpg');
  });

  await test.step('4. Drag both edges, each in its own direction; Escape takes a drag back', async () => {
    await drag(page, filtersHandle(page), 90);
    expect(await width(filters(page))).toBe(410);
    await drag(page, detailsHandle(page), -64);
    expect(await width(details(page))).toBe(400);
    await drag(page, detailsHandle(page), -100, false);
    await expect.poll(() => width(details(page))).toBe(500);
    await page.keyboard.press('Escape');
    await page.mouse.up();
    expect(await width(details(page))).toBe(400);
    await expect(details(page)).toContainText('IMG_0402.jpg');
  });

  await test.step('5. A reload keeps the sides and the widths', async () => {
    await page.reload();
    await selectPhoto(page, 'IMG_0403.jpg');
    await expect(details(page)).toContainText('IMG_0403.jpg');
    expect(await columns(page)).toEqual(['filters', 'photos', 'details']);
    expect([await width(filters(page)), await width(details(page))]).toEqual([410, 400]);
  });

  await test.step('6. The photo page and Back: both panels are still there', async () => {
    await page.getByRole('region', { name: '1 selected' }).getByRole('button', { name: 'Clear' }).click();
    await page.getByRole('button', { name: 'IMG_0403.jpg', exact: true }).click();
    await expect(page).toHaveURL(/\/photo\?/);
    await page.goBack();
    await expect(filters(page)).toBeVisible();
    await expect(details(page)).toBeVisible();
    expect([await width(filters(page)), await width(details(page))]).toEqual([410, 400]);
  });

  await test.step('7. A double click brings one width back, Reset display the rest', async () => {
    await detailsHandle(page).dblclick();
    expect([await width(filters(page)), await width(details(page))]).toEqual([410, 320]);
    await page.getByRole('button', { name: 'Display' }).click();
    await page.getByRole('button', { name: 'Reset display' }).click();
    await page.keyboard.press('Escape');
    await expect.poll(() => width(filters(page))).toBe(320);
    expect((await filters(page).boundingBox())!.x).toBeGreaterThan((await photos(page).boundingBox())!.x);
  });
});

test('closing one panel leaves the other', async ({ page }) => {
  await withPanels(page);
  await page.goto(folderUrl('filter'));
  await selectPhoto(page, 'IMG_0402.jpg');
  await expect(details(page)).toContainText('IMG_0402.jpg');

  await test.step('1. Escape closes an open list in the filters, never the filters', async () => {
    await filters(page).getByRole('tab', { name: 'Technical' }).click();
    await filters(page).getByRole('button', { name: 'Color & Quality' }).click();
    await filters(page).getByRole('combobox', { name: 'Quality Tier' }).click();
    await expect(page.getByRole('listbox')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('listbox')).toHaveCount(0);
    await expect(filters(page).getByRole('combobox', { name: 'Quality Tier' })).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(filters(page)).toBeVisible();
    await expect(details(page)).toContainText('IMG_0402.jpg');
  });

  await test.step('2. The Filters button closes the filters', async () => {
    await page.getByRole('button', { name: /^Filters/ }).click();
    await expect(filters(page)).toHaveCount(0);
    await expect(details(page)).toContainText('IMG_0402.jpg');
  });

  await test.step('3. Deselect closes the details and leaves the filters', async () => {
    await page.getByRole('button', { name: /^Filters/ }).click();
    await details(page).getByRole('button', { name: 'Deselect' }).click();
    await expect(details(page)).toHaveCount(0);
    await expect(filters(page)).toBeVisible();
  });
});

test('details on the left: a click after a hover opens the photo under the pointer', async ({ page }) => {
  await withPanels(page, {
    facet_display_options: JSON.stringify({ tooltip_mode: 'panel', hide_details: true }), facet_gallery_mode: 'mosaic',
    facet_filter_drawer_open: 'false', facet_gallery_details_side: 'left',
  });
  for (const name of ['IMG_0400.jpg', 'IMG_0401.jpg', 'IMG_0402.jpg']) {
    await page.goto(folderUrl('filter'));
    const card = page.getByRole('button', { name, exact: true });
    await expect(card).toBeVisible();
    await settled(page);
    const before = (await card.boundingBox())!;
    await page.mouse.move(before.x + before.width / 2, before.y + before.height / 2);
    await expect(details(page)).toContainText(/IMG_\d+/);
    await settled(page);
    expect(await card.boundingBox()).toEqual(before);
    await page.mouse.down();
    await page.mouse.up();
    await expect(page).toHaveURL(new RegExp(`/photo\\?.*${name}`));
  }
});

// I, T and B can take a panel away while the focus is in it or on its edge: the focus goes on, never to the page body.
test('the keys that close a panel hand the focus on, and I keeps the details closed', async ({ page }) => {
  await withPanels(page, { facet_filter_drawer_open: 'false', facet_gallery_details_side: 'left' });
  await page.goto(folderUrl('filter'));
  const photo = page.getByRole('button', { name: 'IMG_0400.jpg', exact: true });
  await selectPhoto(page, 'IMG_0402.jpg');

  await test.step('1. On the left I closes the details; a hover and an arrow do not open them, I does', async () => {
    await page.keyboard.press('i');
    await expect(details(page)).toHaveCount(0);
    await photo.hover();
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('ArrowLeft');
    await settled(page);
    await expect(details(page)).toHaveCount(0);
    await page.keyboard.press('i');
    await expect(details(page)).toContainText('IMG_0402.jpg');
  });

  await test.step('2. A smaller window and back keeps them closed; another side in Display does not', async () => {
    await page.keyboard.press('i');
    await page.setViewportSize({ width: 1200, height: 900 });
    await settled(page);
    await page.setViewportSize({ width: 1440, height: 900 });
    await settled(page);
    await expect(details(page)).toHaveCount(0);
    await page.getByRole('button', { name: 'Display' }).click();
    await page.getByRole('button', { name: /^Photo details position/ }).click();
    await page.getByRole('menuitemradio', { name: 'Right' }).click();
    await page.keyboard.press('Escape');
    await photo.click();
    await expect(details(page)).toContainText('IMG_0400.jpg');
    expect((await details(page).boundingBox())!.x).toBeGreaterThan((await photos(page).boundingBox())!.x);
  });

  await test.step('3. I on the edge, and during a drag of it, gives the focus to the photo', async () => {
    await detailsHandle(page).focus();
    await page.keyboard.press('i');
    await expect(details(page)).toHaveCount(0);
    await expect(photo).toBeFocused();
    await page.keyboard.press('i');
    await expect(details(page)).toBeVisible();
    await drag(page, detailsHandle(page), -100, false);
    await expect.poll(() => width(details(page))).toBe(420);
    await page.keyboard.press('i');
    await expect(details(page)).toHaveCount(0);
    await expect(photo).toBeFocused();
    await page.mouse.up();
    await expect(photo).toBeFocused();
    expect(await page.evaluate(() => document.body.style.userSelect)).toBe('');
    await page.keyboard.press('i');
    await expect(details(page)).toBeVisible();
    await page.mouse.move(700, 500, { steps: 5 });
    await settled(page);
    expect(await width(details(page))).toBe(320);
  });

  await test.step('4. T inside the details gives it to the photo too', async () => {
    await details(page).getByRole('button', { name: 'Deselect' }).focus();
    await page.keyboard.press('t');
    await expect(details(page)).toHaveCount(0);
    await expect(photo).toBeFocused();
  });

  await test.step('5. B in the filters gives it to their button, in the shared drawer as in a panel', async () => {
    for (const windowWidth of [1440, 1200]) {
      await page.setViewportSize({ width: windowWidth, height: 900 });
      await page.evaluate(() => localStorage.setItem('facet_filter_drawer_open', 'true'));
      await page.reload();
      await page.getByRole('tab', { name: 'Quality' }).focus();
      await page.keyboard.press('b');
      await expect(page.getByRole('tab', { name: 'Quality' })).toHaveCount(0);
      await expect(page.locator('[data-filters-toggle]')).toBeFocused();
    }
  });
});

test('below 1280 px the filters and the details take turns in one drawer on the right', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await withPanels(page, {
    facet_gallery_filters_side: 'left', facet_gallery_details_side: 'left',
    facet_gallery_filters_width: '480', facet_gallery_details_width: '560',
  });
  await page.goto(folderUrl('filter'));
  const drawer = page.locator('app-gallery mat-sidenav');
  // 360 px is Material's own drawer width.
  const right = async () => { const box = (await drawer.boundingBox())!; return [Math.round(box.width), Math.round(box.x + box.width)]; };

  await test.step('1. The filters are in the drawer: no stored side or width, no handle', async () => {
    await expect(drawer.getByRole('tab', { name: 'Quality' })).toBeVisible();
    await expect.poll(right).toEqual([360, 1024]);
    await expect(filters(page)).toHaveCount(0);
    await expect(page.getByRole('separator')).toHaveCount(0);
    await page.getByRole('button', { name: 'Display' }).click();
    await expect(page.getByRole('button', { name: /^Tooltip/ })).toBeVisible();
    await expect(page.getByRole('button', { name: /position/ })).toHaveCount(0);
    await page.keyboard.press('Escape');
  });

  await test.step('2. A wider window splits them into panels, a smaller one puts them back', async () => {
    await page.setViewportSize({ width: 1440, height: 800 });
    await expect(filters(page)).toBeVisible();
    expect(await width(filters(page))).toBe(480);
    await selectPhoto(page, 'IMG_0402.jpg');
    await expect(details(page)).toBeVisible();
    expect(await columns(page)).toEqual(['filters', 'details', 'photos']);
    await page.setViewportSize({ width: 1024, height: 800 });
    await expect(filters(page)).toHaveCount(0);
    await expect.poll(right).toEqual([360, 1024]);
    await expect(drawer.getByRole('tab', { name: 'Quality' })).toHaveCount(1);
    await page.setViewportSize({ width: 1440, height: 800 });
    await expect(filters(page)).toBeVisible();
  });
});

// Escape and a tap beside the drawer used to close the filters and open them again within a frame.
test('in a small window Escape and a tap beside the filters close them for good', async ({ page }) => {
  await withPanels(page, { facet_filter_drawer_open: 'false' });
  await page.setViewportSize({ width: 700, height: 900 });
  await page.goto(folderUrl('filter'));
  const drawer = page.locator('app-gallery mat-sidenav');
  const tab = (name: string) => drawer.getByRole('tab', { name });
  const button = page.locator('[data-filters-toggle]');
  const stored = () => page.evaluate(() => localStorage.getItem('facet_filter_drawer_open'));
  // Over the photos, the drawer takes the focus once it is fully open.
  const opened = () => expect(drawer.locator(':focus')).toHaveCount(1);
  const closed = async () => {
    await expect(button).toBeFocused();
    await expect(drawer).toBeHidden();
    await expect(button).toBeFocused();
    expect(await stored()).toBe('false');
  };

  for (const windowWidth of [700, 390, 1024]) {
    await test.step(`Escape at ${windowWidth} px, and the filters open again at once`, async () => {
      await page.setViewportSize({ width: windowWidth, height: 900 });
      await button.click();
      await tab('Quality').focus();
      await page.keyboard.press('Escape');
      await expect(button).toBeFocused();
      await expect.poll(stored).toBe('false');
      await page.keyboard.press('Enter');
      await expect.poll(stored).toBe('true');
      await tab('Quality').focus();
      await page.keyboard.press('Escape');
      await closed();
    });
  }

  for (const windowWidth of [700, 390]) {
    await test.step(`A tap beside them at ${windowWidth} px`, async () => {
      await page.setViewportSize({ width: windowWidth, height: 900 });
      await button.click();
      await opened();
      await tab('Quality').focus();
      await page.mouse.click(10, 500);
      await closed();
    });
  }

  await test.step('Escape in an open list closes the list only', async () => {
    await button.click();
    await opened();
    await tab('Source').click();
    const list = drawer.getByRole('combobox', { name: 'Camera' });
    await list.click();
    await expect(list).toHaveAttribute('aria-expanded', 'true');
    await page.keyboard.press('Escape');
    await expect(list).toHaveAttribute('aria-expanded', 'false');
    // The list leaves a layer over the page for a moment, which would take the tap.
    await expect(page.locator('.cdk-overlay-backdrop')).toHaveCount(0);
    await expect(drawer).toBeVisible();
    await page.mouse.click(10, 500);
    await closed();
  });

  await test.step('The filters come back where they were scrolled to', async () => {
    await page.setViewportSize({ width: 700, height: 500 });
    const body = drawer.locator('[data-scroll]');
    const scrolled = () => body.evaluate(node => Math.round(node.scrollTop));
    await button.click();
    await opened();
    await tab('Source').click();
    await body.evaluate(node => { node.scrollTop = 120; });
    expect(await scrolled()).toBe(120);
    await tab('Source').focus();
    await page.keyboard.press('Escape');
    await closed();
    await button.click();
    await opened();
    expect(await scrolled()).toBe(120);
    await drawer.getByRole('button', { name: 'Close' }).click();
    await closed();
    await button.click();
    await opened();
    expect(await scrolled()).toBe(120);
    await page.keyboard.press('Escape');
    await closed();
  });

  await test.step('A window that grows keeps the focus in the filters', async () => {
    await page.setViewportSize({ width: 1200, height: 900 });
    await button.click();
    await tab('Quality').focus();
    await page.setViewportSize({ width: 1700, height: 900 });
    await expect(filters(page)).toBeVisible();
    await expect(filters(page)).toBeFocused();
    await page.keyboard.press('Tab');
    expect(await page.evaluate(() => !!document.activeElement!.closest('[data-side-panel="filters"]'))).toBe(true);
  });
});

for (const [filtersSide, detailsSide] of SIDES) {
  test(`filters on the ${filtersSide} and details on the ${detailsSide}: nothing under a panel, Tab goes from left to right`, async ({ page }) => {
    await withPanels(page, { facet_gallery_filters_side: filtersSide, facet_gallery_details_side: detailsSide });
    // Hide bursts stays on: the two folded frames bring the "hidden photos" notice up beside the review one.
    await page.goto(folderUrl('burst').replace('hide_bursts=false&', ''));
    await selectPhoto(page, 'IMG_0001_agy_1.jpg');
    await expect(details(page)).toBeVisible();
    await expect(page.getByRole('region', { name: '1 selected' })).toBeVisible();
    await expect(page.locator('[data-notice-kind="hidden"]')).toBeVisible();

    for (const windowWidth of [1280, 1440, 1920]) {
      await test.step(`${windowWidth} px: the selection card, the notices, the search field and the header stay clear of both panels`, async () => {
        await page.setViewportSize({ width: windowWidth, height: 900 });
        await settled(page);
        // In a narrow column the search field is behind its button.
        const search = page.locator('[data-collection-actions]').getByRole('button', { name: 'Search', exact: true });
        if (await search.isVisible() && await search.getAttribute('aria-expanded') === 'false') await search.click();
        await expect(page.locator('[data-collection-query] input')).toBeVisible();
        const covered = () => page.evaluate(() => {
          const panels = [...document.querySelectorAll('[data-side-panel]')].map((panel) => panel.getBoundingClientRect());
          const visible = ['[data-selection-bar]', '[data-notice-kind], [data-notice-dismiss-all], [data-gallery-notices-pill]', '[data-collection-query] input', '[data-collection-header]', '[data-collection-header] button']
            .map((selector) => [...document.querySelectorAll(selector)]
              .map((node) => ({ name: node.outerHTML.slice(0, 120), rect: node.getBoundingClientRect() })).filter(({ rect }) => rect.width > 0));
          return {
            panels: panels.length, missing: visible.filter((nodes) => !nodes.length).length,
            under: visible.flat().filter(({ rect }) => panels.some((panel) => rect.right > panel.left + 0.5 && rect.left < panel.right - 0.5)).map(({ name }) => name),
          };
        });
        await expect.poll(covered).toEqual({ panels: 2, missing: 0, under: [] });
        const [filtersBox, detailsBox, photosBox] = [await filters(page).boundingBox(), await details(page).boundingBox(), await photos(page).boundingBox()];
        expect(filtersBox!.width + detailsBox!.width + photosBox!.width).toBeCloseTo(windowWidth, 0);
        expect(photosBox!.width).toBeGreaterThanOrEqual(480);
      });
    }

    await test.step('Tab walks the columns in the order they are on screen', async () => {
      const walked: string[] = [];
      await page.locator('header[data-workspace-navigation] :is(a, button)').last().focus();
      await page.keyboard.press('Tab');
      for (let presses = 0; presses < 200; presses++) {
        const column = await page.evaluate(() => {
          const active = document.activeElement;
          const panel = active?.closest<HTMLElement>('[data-side-panel]');
          return panel ? panel.dataset['sidePanel']! : active?.closest('app-gallery') ? 'photos' : null;
        });
        if (column && walked.at(-1) !== column) walked.push(column);
        // Out of the gallery again: every column was walked.
        if (!column && walked.length) break;
        await page.keyboard.press('Tab');
      }
      expect(walked).toEqual(await columns(page));
    });
  });
}

test.describe('a gallery of 2,000 photos', () => {
  // The photos come from the flow, not from the seed: two thousand rows would show up in every other flow.
  test.use({ serviceWorkers: 'block' });

  test.beforeEach(async ({ page }) => {
    let seeded = '';
    await page.route(/\/api\/photos\?/, async (route) => {
      const answer = await route.fetch();
      const body = await answer.json();
      const shapes = [[1200, 800], [800, 1200], [1600, 900]];
      seeded = encodeURIComponent(body.photos[0].path);
      body.photos = Array.from({ length: 2000 }, (_, i) => ({
        ...body.photos[i % body.photos.length], path: `/many/M${i}.jpg`, filename: `M${i}.jpg`,
        image_width: shapes[i % 3][0], image_height: shapes[i % 3][1], tags_list: ['market'],
      }));
      await route.fulfill({ response: answer, json: { ...body, total: 2000, total_pages: 1, has_more: false } });
    });
    // The server knows none of these photos: the details read those of a seeded one.
    await page.route(/\/api\/photo\/(histogram|set)\?/, (route) => route.continue({ url: route.request().url().replace(/path=[^&]+/, `path=${seeded}`) }));
    await page.route('**/api/photos/keeper_hints', (route) => route.fulfill({ json: {} }));
    await page.route(/\/thumbnail/, (route) => route.fulfill({
      contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="3" height="2"><rect width="3" height="2" fill="#777"/></svg>',
    }));
  });

  /** The first photo below the header. */
  const top = (page: Page) => page.evaluate(() => {
    const line = document.querySelector('[data-collection-header]')!.getBoundingClientRect().bottom;
    const card = [...document.querySelectorAll('app-gallery [data-pidx]')].find((node) => node.getBoundingClientRect().bottom > line + 1)!;
    const box = card.getBoundingClientRect();
    return { index: Number(card.getAttribute('data-pidx')), y: box.top, height: box.height };
  });
  /** How far a photo is from where it was; a photo that is not drawn any more is infinitely far. */
  const drift = (page: Page, photo: { index: number; y: number }) => page.evaluate(({ index, y }) => {
    const card = document.querySelector(`app-gallery [data-pidx="${index}"]`);
    return card ? Math.abs(card.getBoundingClientRect().top - y) : Infinity;
  }, photo);

  async function scrollToMiddle(page: Page): Promise<{ index: number; y: number; height: number }> {
    await expect(page.getByRole('button', { name: 'M0.jpg', exact: true })).toBeVisible();
    await photos(page).evaluate((el) => { el.scrollTop = el.scrollHeight / 2; });
    await settled(page);
    const photo = await top(page);
    expect(photo.index).toBeGreaterThan(500);
    return photo;
  }

  test('mosaic: the photo at the top keeps its place while an edge moves, until the user scrolls', async ({ page }) => {
    // Without details: they would open for each photo the pointer meets once an edge is let go.
    await withPanels(page, { facet_display_options: JSON.stringify({ tooltip_mode: 'off' }), facet_gallery_filters_width: '480' });
    await page.goto(folderUrl('filter'));
    await expect(filters(page)).toBeVisible();

    const content = photos(page);
    const columnWidth = async () => (await content.boundingBox())!.width;

    const start = await scrollToMiddle(page);

    await test.step('1. Drag the edge by 200 px: the same photo is at the top, during the drag and after it', async () => {
      const before = await columnWidth();
      await drag(page, filtersHandle(page), 100, false);
      await settled(page);
      expect(await drift(page, start)).toBeLessThanOrEqual(start.height);
      const box = (await filtersHandle(page).boundingBox())!;
      await page.mouse.move(box.x + box.width / 2 + 100, box.y + 400, { steps: 10 });
      await page.mouse.up();
      await settled(page);
      expect(await columnWidth() - before).toBe(200);
      expect(await drift(page, start)).toBeLessThanOrEqual(start.height);
    });

    await test.step('2. The keyboard and a double click hold it too, and the round button stays off the panel', async () => {
      await filtersHandle(page).press('End');
      await filtersHandle(page).dblclick();
      await settled(page);
      expect(await drift(page, start)).toBeLessThanOrEqual(start.height);
      const button = (await page.getByRole('button', { name: 'Scroll to top' }).boundingBox())!;
      expect(button.x + button.width).toBeLessThanOrEqual((await filters(page).boundingBox())!.x);
    });

    await test.step('3. A wheel turn during the drag wins: the edge then holds the photo the user went to', async () => {
      await drag(page, filtersHandle(page), -400, false);
      await settled(page);
      await expect(filtersHandle(page)).toHaveAttribute('aria-valuenow', '480');
      // Past the limit the pointer is over the photos, where the wheel scrolls them.
      const from = await content.evaluate((el) => el.scrollTop);
      await page.mouse.wheel(0, 6000);
      await expect.poll(() => content.evaluate((el) => el.scrollTop)).toBe(from + 6000);
      await settled(page);
      const scrolled = await top(page);
      expect(scrolled.index).toBeGreaterThan(start.index + 50);
      const box = (await filtersHandle(page).boundingBox())!;
      await page.mouse.move(box.x + box.width / 2 + 100, box.y + 400, { steps: 10 });
      await page.mouse.up();
      await settled(page);
      expect(await width(filters(page))).toBeLessThan(400);
      expect(await drift(page, scrolled)).toBeLessThanOrEqual(scrolled.height);
    });
  });

  test('Escape closes a menu in the details, not the details', async ({ page }) => {
    await withPanels(page);
    await page.goto(folderUrl('filter'));
    await selectPhoto(page, 'M1.jpg');
    await details(page).getByRole('button', { name: 'market' }).click();
    await expect(page.getByRole('menu')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('menu')).toHaveCount(0);
    await expect(details(page)).toContainText('M1.jpg');
  });

  for (const mode of ['mosaic', 'grid']) {
    test(`${mode}: the photo at the top keeps its place when a panel opens, closes or changes sides`, async ({ page }) => {
      await withPanels(page, { facet_gallery_mode: mode, facet_filter_drawer_open: 'false' });
      await page.goto(folderUrl('filter'));
      await page.getByRole('button', { name: 'M1.jpg', exact: true }).hover();
      await expect(details(page)).toBeVisible();
      await page.getByRole('button', { name: 'Display' }).hover();
      await scrollToMiddle(page);

      /** A click that does nothing else. `click()` first scrolls its target into view, which moves the photos under
       *  a button of the header that stays at the top. */
      const clickHere = async (button: Locator) => {
        const box = (await button.boundingBox())!;
        await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
      };
      /** Do it, and compare the place of the photo that was at the top. */
      const holds = async (action: () => Promise<void>) => {
        const before = await top(page);
        const wide = (await photos(page).boundingBox())!;
        await action();
        await settled(page);
        expect(await photos(page).boundingBox()).not.toEqual(wide);
        expect(await drift(page, before)).toBeLessThanOrEqual(8);
      };
      /** One choice in Display, compared while Display is still open: closing it is not what is tested here. */
      const display = async (choose: () => Promise<void>) => {
        await clickHere(page.getByRole('button', { name: 'Display' }));
        await expect(page.getByRole('button', { name: 'Reset display' })).toBeVisible();
        await holds(choose);
        await page.keyboard.press('Escape');
        await expect(page.getByRole('button', { name: 'Reset display' })).toHaveCount(0);
        await settled(page);
      };
      const move = (panel: string, side: string) => display(async () => {
        await page.getByRole('button', { name: new RegExp(`^${panel} position`) }).click();
        await page.getByRole('menuitemradio', { name: side }).click();
      });

      const filtersButton = page.getByRole('button', { name: /^Filters/ });
      await test.step('1. The Filters button opens and closes the filters', async () => {
        await holds(() => clickHere(filtersButton));
        await expect(filters(page)).toBeVisible();
        await holds(() => clickHere(filtersButton));
        await expect(filters(page)).toHaveCount(0);
        await holds(() => clickHere(filtersButton));
      });
      await test.step('2. Each panel goes to the left', async () => {
        await move('Filters', 'Left');
        await move('Photo details', 'Left');
        expect(await columns(page)).toEqual(['filters', 'details', 'photos']);
      });
      await test.step('3. Reset display puts them back on the right with their default width', async () => {
        await holds(() => filtersHandle(page).press('End'));
        await display(() => page.getByRole('button', { name: 'Reset display' }).click());
        expect(await columns(page)).toEqual(['photos', 'details', 'filters']);
      });
      await test.step('4. Escape in the details closes them', async () => {
        await detailsHandle(page).focus();
        await holds(() => page.keyboard.press('Escape'));
        await expect(details(page)).toHaveCount(0);
      });
      await test.step('5. A hover opens them again and holds the photo under the pointer', async () => {
        const middle = await page.evaluate(() => {
          const cards = [...document.querySelectorAll('app-gallery [data-pidx]')].map((node) => ({ index: Number(node.getAttribute('data-pidx')), box: node.getBoundingClientRect() }));
          const { index, box } = cards.find((card) => card.box.top > 400)!;
          return { index, x: box.left + box.width / 2, y: box.top, height: box.height };
        });
        await page.mouse.move(middle.x, middle.y + middle.height / 2);
        await expect(details(page)).toBeVisible();
        await settled(page);
        expect(await drift(page, middle)).toBeLessThanOrEqual(8);
      });
      await test.step('6. The window gets too narrow for two panels, then wide again', async () => {
        await page.mouse.move(100, 60);
        // The drawer slides in and out for a moment: compare once the photos have their last width.
        const resize = async (window: number, column: number) => {
          const before = await top(page);
          await page.setViewportSize({ width: window, height: 900 });
          await expect.poll(async () => (await photos(page).boundingBox())!.width).toBe(column);
          await expect.poll(() => drift(page, before)).toBeLessThanOrEqual(8);
        };
        await resize(1279, 919);
        await expect(page.locator('app-gallery mat-sidenav')).toBeVisible();
        // The details come back with the next photo, the filters at once.
        await resize(1440, 1120);
        await expect(filters(page)).toBeVisible();
      });
    });
  }
});
