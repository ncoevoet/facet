import type { Page } from '@playwright/test';
import { test, expect, libraryPath, editionToken } from '../fixtures';

// The gallery's listing lives in a root store. Opening an album kept the photos of the view shown
// last on screen, and clickable, until the album's own config and album reads had finished.

/** Hold the visit's config and album reads (1.5 s each): the window in which the old photos showed. */
async function holdVisitReads(page: Page, albumId: number): Promise<() => boolean> {
  let held = false;
  // On the context: with the service worker on, page.route does not see the app's requests.
  await page.context().route(new RegExp(`/api/(config|albums/${albumId})(\\?.*)?$`), async (route) => {
    held = true;
    await new Promise((resolve) => setTimeout(resolve, 1_500));
    await route.continue();
  });
  return () => held;
}

/** While the URL is `path`, record every card named other than `own`, and the empty-gallery text. */
async function watchForStrangers(page: Page, path: string, own: string[]): Promise<void> {
  await page.evaluate(([path, own]) => {
    const w = window as unknown as { __strangers: string[]; __ticks: number; __watch?: ReturnType<typeof setInterval> };
    clearInterval(w.__watch);
    w.__strangers = [];
    w.__ticks = 0;
    w.__watch = setInterval(() => {
      if (location.pathname !== path) return;
      w.__ticks++;
      const seen = Array.from(document.querySelectorAll('app-photo-card [role="button"]'), (card) => card.getAttribute('aria-label') ?? '');
      if (document.body.innerText.includes('No photos found')) seen.push('No photos found');
      w.__strangers.push(...seen.filter((name) => !own.includes(name) && !w.__strangers.includes(name)));
    }, 25);
  }, [path, own] as const);
}

test("opening an album never shows the previous view's photos or an empty gallery", async ({ page }) => {
  const headers = { Authorization: `Bearer ${await editionToken(page)}` };
  const albums = [
    { name: 'E2E switch A', folder: 'review', photos: ['IMG_0300.jpg', 'IMG_0301.jpg'], id: 0 },
    { name: 'E2E switch B', folder: 'filter', photos: ['IMG_0400.jpg', 'IMG_0401.jpg'], id: 0 },
  ];
  const albumLink = (name: string) => page.getByRole('link', { name: new RegExp(name) });

  /** Open the album by its card on the Albums page; only its own photos may ever be on screen. */
  async function openSlowly(album: (typeof albums)[number]): Promise<void> {
    const held = await holdVisitReads(page, album.id);
    await watchForStrangers(page, `/album/${album.id}`, album.photos);
    await albumLink(album.name).click();
    await expect(page.getByRole('heading', { name: album.name, level: 1 })).toBeVisible();
    for (const photo of album.photos) await expect(page.getByRole('button', { name: photo, exact: true })).toBeVisible();
    expect(held(), "the visit's reads were held back").toBe(true);
    const seen = await page.evaluate(() => {
      const w = window as unknown as { __strangers: string[]; __ticks: number };
      return { strangers: w.__strangers, ticks: w.__ticks };
    });
    expect(seen.ticks, '25 ms looks at the page while its reads were held').toBeGreaterThan(40);
    expect(seen.strangers, `seen under ${album.name}`).toEqual([]);
    await page.context().unrouteAll();
  }

  try {
    await test.step('1. Create two albums with different photos', async () => {
      for (const album of albums) {
        const created = await page.request.post('/api/albums', { headers, data: { name: album.name, description: '', is_smart: false } });
        expect(created.ok(), `create: ${created.status()}`).toBeTruthy();
        album.id = (await created.json()).id as number;
        const added = await page.request.post(`/api/albums/${album.id}/photos`, {
          headers, data: { photo_paths: album.photos.map((photo) => libraryPath(album.folder, photo)) },
        });
        expect((await added.json()).added).toBe(2);
      }
    });

    await test.step('2. From the plain gallery to album A on a slow network', async () => {
      await page.goto('/');
      await expect(page.getByRole('button', { name: 'IMG_0400.jpg', exact: true })).toBeVisible();
      await page.getByRole('link', { name: /Albums$/ }).click();
      await openSlowly(albums[0]);
    });

    await test.step('3. Back to the list, then album B on a slow network', async () => {
      await page.goBack();
      await openSlowly(albums[1]);
    });
  } finally {
    await page.context().unrouteAll();
    for (const album of albums) if (album.id) await page.request.delete(`/api/albums/${album.id}`, { headers });
  }
});
