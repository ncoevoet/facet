import type { Page } from '@playwright/test';
import { test, expect, expectFailedLoad, seedTool, unlockEdition, folderUrl, libraryPath } from '../fixtures';

// Ctrl+Z takes back the newest change of the organization history, or none: when that one cannot
// be restored, an older change to another photo must stay as it is.
const OLDER = libraryPath('undo', 'IMG_1000.jpg');
const NEWEST = libraryPath('undo', 'IMG_1001.jpg');

const star = (page: Page, stars: number) =>
  page.getByRole('region', { name: 'Review' }).getByRole('button', { name: `Set rating: ${stars}` });

async function openPhoto(page: Page, path: string): Promise<void> {
  await page.goto(`/photo?path=${encodeURIComponent(path)}`);
  await expect(star(page, 5)).toBeVisible();
}

async function ratePhoto(page: Page, path: string, stars: number): Promise<void> {
  await openPhoto(page, path);
  const saved = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith('/api/photo/set_rating'));
  await star(page, stars).click();
  expect((await saved).ok()).toBeTruthy();
}

/** The stars the photo page reads back from the server; 0 is no rating. */
async function expectStars(page: Page, path: string, stars: number): Promise<void> {
  await openPhoto(page, path);
  for (const value of [1, 2, 3, 4, 5]) {
    await expect(star(page, value)).toHaveAttribute('aria-pressed', String(value === stars));
  }
}

/** Press Ctrl+Z `times` times in a row and return the answers, in the order they came. */
async function undo(page: Page, times = 1): Promise<number[]> {
  const answers: number[] = [];
  const listen = (r: { url(): string; status(): number }) => {
    if (r.url().endsWith('/api/organization_history/undo')) answers.push(r.status());
  };
  page.on('response', listen);
  for (let i = 0; i < times; i++) await page.keyboard.press('Control+z');
  await expect.poll(() => answers.length).toBe(times);
  page.off('response', listen);
  return answers;
}

test.beforeEach(async ({ page }) => {
  seedTool('reset', 'undo');
  await unlockEdition(page);
  await ratePhoto(page, OLDER, 4);
  await ratePhoto(page, NEWEST, 3);
});

test('Ctrl+Z undoes the last changes one by one, and Ctrl+Shift+Z redoes', async ({ page }) => {
  await test.step('1. Two quick presses in the gallery undo both ratings', async () => {
    await page.goto(folderUrl('undo'));
    await expect(page.getByRole('gridcell')).toHaveCount(2);
    expect(await undo(page, 2)).toEqual([200, 200]);
    await expectStars(page, NEWEST, 0);
    await expectStars(page, OLDER, 0);
  });

  await test.step('2. Ctrl+Shift+Z puts back the last undone rating, on the open photo page', async () => {
    await page.keyboard.press('Control+Shift+z');
    await expect(page.getByText('Redone: Review · Photos: 1')).toBeVisible();
    await expect(star(page, 4)).toHaveAttribute('aria-pressed', 'true');
    await expectStars(page, NEWEST, 0);
  });
});

test('a rating made while an undo is on its way is kept', async ({ page }) => {
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  const posts: string[] = [];
  // On the context: with the service worker on, page.route does not see the app's requests.
  await page.context().route(/\/api\/(organization_history\/undo|photo\/set_rating)$/, async (route) => {
    const path = new URL(route.request().url()).pathname;
    posts.push(path);
    if (path.endsWith('/undo')) await held;
    await route.continue();
  });

  await test.step('1. Two quick presses, then a new rating before the first is answered', async () => {
    await openPhoto(page, OLDER);
    await page.keyboard.press('Control+z');
    await page.keyboard.press('Control+z');
    await expect.poll(() => posts.length).toBe(1);
    await star(page, 2).click();
  });

  await test.step('2. The rating waits for the first undo, and the second is dropped', async () => {
    expect(posts).toEqual(['/api/organization_history/undo']);
    const saved = page.waitForResponse('**/api/photo/set_rating');
    release();
    expect((await saved).ok()).toBeTruthy();
    await expect(page.getByText('Undone: Review · Photos: 1')).toBeVisible();
    await expectStars(page, OLDER, 2);
    await expectStars(page, NEWEST, 0);
    expect(posts).toEqual(['/api/organization_history/undo', '/api/photo/set_rating']);
  });
});

test('a rating held back by an unanswered undo is saved when the page closes', async ({ page }) => {
  let leave!: () => void;
  const left = new Promise<void>((resolve) => { leave = resolve; });
  let asked = false;
  await page.context().route('**/api/organization_history/undo', async (route) => {
    asked = true;
    await left;
    await route.abort().catch(() => undefined);
  });
  const saved: string[] = [];
  page.context().on('request', (request) => { if (request.url().endsWith('/api/photo/set_rating')) saved.push(request.method()); });

  await test.step('1. The rating waits for the undo', async () => {
    await openPhoto(page, OLDER);
    await page.keyboard.press('Control+z');
    await expect.poll(() => asked).toBe(true);
    await star(page, 2).click();
    await page.waitForTimeout(300);
    expect(saved).toEqual([]);
  });

  await test.step('2. Leaving the page sends it', async () => {
    await expectStars(page, NEWEST, 3);
    leave();
    await expectStars(page, OLDER, 2);
  });
});

test('the newest change cannot be reverted: nothing else changes', async ({ page }) => {
  expectFailedLoad(page, /^409 POST .*\/api\/organization_history\/undo$/);

  await test.step('1. The newest rated photo changes outside the history', async () => {
    seedTool('rate', NEWEST, '5');
  });

  await test.step('2. Every press stops there and says why', async () => {
    await page.goto(folderUrl('undo'));
    await expect(page.getByRole('gridcell')).toHaveCount(2);
    for (let press = 0; press < 2; press++) {
      expect(await undo(page)).toEqual([409]);
      // One bar: the message of the press before it has left.
      await expect(page.getByText('Photos changed since this action. Nothing was restored.')).toHaveCount(1);
    }
  });

  await test.step('3. Show history opens the list', async () => {
    await page.getByRole('button', { name: 'Show history' }).click();
    const history = page.getByRole('dialog', { name: 'Organization history' });
    await expect(history.getByRole('button', { name: 'Close' })).toBeVisible();
    await history.getByRole('button', { name: 'Close' }).click();
    await expect(history).toBeHidden();
  });

  await test.step('4. Neither photo changed', async () => {
    await expectStars(page, OLDER, 4);
    await expectStars(page, NEWEST, 5);
  });
});
