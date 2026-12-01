import { test, expect, seedTool, folderUrl, libraryPath } from '../fixtures';

// #570: outside Select mode a click opens the photo; the toolbar Select button turns a click into a
// toggle and Shift+click into a range; leaving the mode makes a Shift+click open again.
test('a click opens the photo unless Select mode is on', async ({ page }) => {
  seedTool('reset', 'filter');
  const card = (name: string) => page.getByRole('button', { name, exact: true });
  const opened = (name: string) => (url: URL) => url.pathname === '/photo' &&
    url.searchParams.get('path') === libraryPath('filter', name);

  await test.step('1. A plain click opens that photo and selects nothing', async () => {
    await page.goto(folderUrl('filter'));
    await card('IMG_0401.jpg').click();
    await expect(page).toHaveURL(opened('IMG_0401.jpg'));
    await expect(page.getByRole('heading', { name: 'IMG_0401.jpg', level: 1 })).toBeVisible();
  });

  await test.step('2. Back returns to the gallery with no selection', async () => {
    await page.getByRole('button', { name: 'Back' }).click();
    await expect(page).not.toHaveURL(/\/photo/);
    await expect(card('IMG_0401.jpg')).toBeVisible();
    await expect(page.getByRole('region', { name: /selected/ })).toHaveCount(0);
  });

  await test.step('3. In Select mode a click selects and a Shift+click extends a range', async () => {
    await page.getByRole('button', { name: 'Select', exact: true }).click();
    await card('IMG_0400.jpg').click();
    await expect(page.getByRole('region', { name: '1 selected' })).toBeVisible();
    await card('IMG_0403.jpg').click({ modifiers: ['Shift'] });
    await expect(page.getByRole('region', { name: '4 selected' })).toBeVisible();
    await expect(page).not.toHaveURL(/\/photo/);
  });

  await test.step('4. After Cancel, a Shift+click opens instead of selecting', async () => {
    await page.getByRole('button', { name: /Cancel/ }).first().click();
    await expect(page.getByRole('region', { name: /selected/ })).toHaveCount(0);
    await card('IMG_0402.jpg').click({ modifiers: ['Shift'] });
    await expect(page).toHaveURL(opened('IMG_0402.jpg'));
  });
});
