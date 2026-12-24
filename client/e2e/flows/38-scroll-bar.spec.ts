import { test, expect, folderUrl, fakePhotos } from '../fixtures';

// A list that just filled the window made its scroll bar come and go in every frame: with the bar the photos were a
// little narrower and lower and fitted, without it they did not. Playwright hides scroll bars unless told otherwise,
// and only a whole file can tell it.
test.use({ serviceWorkers: 'block', launchOptions: { ignoreDefaultArgs: ['--hide-scrollbars'] } });

for (const mode of ['mosaic', 'grid']) {
  test(`${mode}: photos that just fill the window keep their width`, async ({ page }) => {
    await page.addInitScript((chosen) => localStorage.setItem('facet_gallery_mode', chosen), mode);
    await fakePhotos(page, 45, { image_width: 1200, image_height: 800 });
    await page.goto(folderUrl('filter'));
    await expect(page.getByRole('button', { name: 'M0.jpg', exact: true })).toBeVisible();

    const content = page.locator('app-gallery mat-sidenav-content');
    // One pixel too short for the photos, then up to five pixels more than they need.
    const missing = await content.evaluate((el) => el.scrollHeight - el.clientHeight);
    expect(missing).toBeGreaterThan(0);
    expect(await content.evaluate((el: HTMLElement) => el.offsetWidth - el.clientWidth)).toBe(8);
    for (let room = -1; room <= 5; room++) {
      await page.setViewportSize({ width: 1440, height: 900 + missing + room });
      const widths = await content.evaluate((el) => new Promise<number[]>((done) => {
        const seen: number[] = [];
        const next = () => { if (seen.push(el.clientWidth) < 30) requestAnimationFrame(next); else done(seen.slice(10)); };
        requestAnimationFrame(next);
      }));
      expect(new Set(widths).size, `${room} px more than the photos need`).toBe(1);
      expect(await content.evaluate((el) => el.scrollHeight - el.clientHeight), 'px to scroll').toBe(Math.max(0, -room));
    }
  });
}
