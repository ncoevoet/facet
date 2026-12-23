import { test, expect } from '../fixtures';

// Hide bursts (on by default) folds each burst behind its lead; Show all brings every frame back.
test('Hide bursts folds a burst behind its lead and Show all brings the frames back', async ({ page }) => {
  // Only the read-only 'burst' folder's frames: the other flows add and delete photos in theirs.
  const cards = page.getByRole('button', { name: /^IMG_000\d(_agy_\d+)?\.jpg$/ });

  await test.step('1. By default the burst shows as one card, its lead', async () => {
    await page.goto('/');
    await expect(cards).toHaveCount(1);
  });

  await test.step('2. Show all lists all three of its frames', async () => {
    await page.getByRole('button', { name: 'Show all' }).click();
    await expect(cards).toHaveCount(3);
  });
});

// Opening a burst lists its frames by lifting Hide bursts. That lift used to be saved, so clearing
// the set left every burst of the library unfolded.
test('opening a burst from its card lists its frames, and clearing the set folds it again', async ({ page }) => {
  const cards = page.getByRole('button', { name: /^IMG_000\d(_agy_\d+)?\.jpg$/ });
  // "Open burst group" is one of the card buttons an install turns on itself.
  await page.addInitScript(() => localStorage.setItem('facet_card_actions', JSON.stringify({ order: ['burst_set'], hidden: [] })));
  await page.goto('/');
  await expect(cards).toHaveCount(1);

  await test.step('1. Open the burst from its card', async () => {
    // The details panel opens on the first hover and moves the cards, so point at the card again.
    await cards.hover();
    await expect(page.getByText('Photo details')).toBeVisible();
    await cards.hover();
    await page.locator('app-photo-card').filter({ has: cards }).getByRole('button', { name: 'Open burst group' }).click();
    await expect(page.getByText('Showing one photo set')).toBeVisible();
    await expect(cards).toHaveCount(3);
  });

  await test.step('2. Clear it: the burst is one card again, also after a reload', async () => {
    await page.getByRole('button', { name: 'Clear', exact: true }).click();
    await expect(cards).toHaveCount(1);
    await page.reload();
    await expect(cards).toHaveCount(1);
  });
});

// The photo page opens the same set by another way, which did not record the lift: a later change
// of any other option wrote the released Hide bursts into the address and the saved settings.
test('a burst opened from the photo page folds again after a reload and after Back', async ({ page }) => {
  const cards = page.getByRole('button', { name: /^IMG_000\d(_agy_\d+)?\.jpg$/ });
  const openSet = async () => {
    await cards.dblclick();
    await expect(page).toHaveURL(/\/photo\?/);
    await page.getByRole('button', { name: 'Open this set in the gallery' }).click();
    await expect(page.getByText('Showing one photo set')).toBeVisible();
    await expect(cards).toHaveCount(3);
  };
  await page.goto('/');
  await expect(cards).toHaveCount(1);

  await test.step('1. Open the set, then go Back past the photo: the gallery is folded', async () => {
    await openSet();
    await page.goBack();
    await expect(page).toHaveURL(/\/photo\?/);
    await page.goBack();
    await expect(page).not.toHaveURL(/\/photo\?/);
    await expect(cards).toHaveCount(1);
  });

  await test.step('2. Change the order inside the set and reload: the gallery is folded', async () => {
    await openSet();
    await page.getByRole('button', { name: 'Descending', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Ascending', exact: true })).toBeVisible();
    await expect(cards).toHaveCount(3);
    await page.reload();
    await expect(cards).toHaveCount(1);
  });
});
