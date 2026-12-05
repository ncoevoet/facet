import { test, expect, cardNames, folderUrl } from '../fixtures';

test('the gallery opens when the browser refuses local storage', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', {
      get() { throw new DOMException('Storage is blocked', 'SecurityError'); },
    });
  });
  // Warm the model/profile checks on the cold server before timing gallery startup.
  const config = await page.request.get('/api/config', { timeout: 30_000 });
  expect(config.ok()).toBe(true);
  await page.goto(folderUrl('filter'));
  await expect(page.getByRole('status').filter({ hasText: '5 photos' })).toBeVisible({ timeout: 20_000 });
  const original = await cardNames(page);
  expect(original).toHaveLength(5);

  await page.getByRole('button', { name: 'Descending', exact: true }).click();
  await expect.poll(() => cardNames(page)).toEqual([...original].reverse());
});
