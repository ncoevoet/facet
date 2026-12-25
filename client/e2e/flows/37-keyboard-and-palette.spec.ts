import type { Page } from '@playwright/test';
import { test, expect, seedTool, editionToken, unlockEdition, cardNames, folderUrl, libraryPath } from '../fixtures';

const card = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const selected = (page: Page, count: number) => page.getByRole('region', { name: `${count} selected`, exact: true });
const palette = (page: Page) => page.getByRole('combobox', { name: 'Search actions and pages' });

/** The gallery on one folder, with a card focused: the first arrow moves on from the first card to the second. */
async function openOnCard(page: Page, folder: string): Promise<void> {
  await page.goto(folderUrl(folder));
  await expect(page.getByRole('gridcell').first()).toBeVisible();
  await page.getByRole('grid').focus();
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('[role="gridcell"] :focus')).toHaveCount(1);
}

// The gallery from the keyboard: arrows with Shift select, A files the selection in an album, L opens
// its tags, I the details panel, H folds a burst, and none of them fires while a word is typed.
test('the gallery keys select, file, tag and change the view', async ({ page }) => {
  seedTool('reset', 'filter');
  await unlockEdition(page);
  const headers = { Authorization: `Bearer ${await editionToken(page)}` };
  const album = await (await page.request.post('/api/albums', { headers, data: { name: 'E2E keyboard picks' } })).json();

  try {
    await test.step('1. Shift + arrows grow the selection, and shrink it on the way back', async () => {
      await openOnCard(page, 'filter');
      await page.keyboard.press('Shift+ArrowRight');
      await page.keyboard.press('Shift+ArrowRight');
      await expect(selected(page, 3)).toBeVisible();
      await page.keyboard.press('Shift+ArrowLeft');
      await expect(selected(page, 2)).toBeVisible();
    });

    await test.step('2. L opens the tags of the two photos; Escape leaves them selected', async () => {
      await page.keyboard.press('l');
      const tags = page.getByRole('dialog', { name: 'Edit tags' });
      await expect(tags).toContainText('photos: 2');
      await page.keyboard.press('Escape');
      await expect(tags).toHaveCount(0);
      await expect(selected(page, 2)).toBeVisible();
    });

    await test.step('3. A, a word of the album and Enter put both in it', async () => {
      const [, first, second] = await cardNames(page);
      await page.keyboard.press('a');
      await expect(page.getByRole('combobox', { name: 'Search albums' })).toBeFocused();
      await page.keyboard.type('keyb');
      await expect(page.getByRole('option')).toHaveCount(1);
      await expect(page.getByRole('option', { name: 'E2E keyboard picks' })).toBeVisible();
      await page.keyboard.press('Enter');
      await expect(page.getByText('Photos added to album')).toBeVisible();
      await page.goto(`/album/${album.id}`);
      await expect(card(page, first)).toBeVisible();
      await expect(card(page, second)).toBeVisible();
      await expect(page.getByRole('gridcell')).toHaveCount(2);
    });
  } finally {
    await page.request.delete(`/api/albums/${album.id}`, { headers });
  }

  await test.step('4. I hides the details panel, which opened with the focused card, and shows it again', async () => {
    await openOnCard(page, 'filter');
    const panel = page.getByRole('heading', { name: 'Photo details' });
    await expect(panel).toBeVisible();
    await page.keyboard.press('i');
    await expect(panel).toBeHidden();
    await page.keyboard.press('i');
    await expect(panel).toBeVisible();
  });

  await test.step('5. H folds the burst behind its lead and opens it again', async () => {
    await openOnCard(page, 'burst');
    await expect(page.getByRole('gridcell')).toHaveCount(3);
    await page.keyboard.press('h');
    await expect(page.getByRole('gridcell')).toHaveCount(1);
    await page.keyboard.press('h');
    await expect(page.getByRole('gridcell')).toHaveCount(3);
  });

  await test.step('6. In the search box the same letters are text', async () => {
    await page.keyboard.press('/');
    await page.keyboard.type('hal');
    await expect(page.locator(':focus')).toHaveValue('hal');
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });
});

// The palette without a mouse: it opens from a card, marks the line a screen reader reads, and gives
// focus back. Read-only it lists nothing that writes; unlocked, the actions on the selection join it.
test('the command palette lists what can run now and gives focus back', async ({ page }) => {
  await test.step('1. Read-only: open it, move along the lines, leave it', async () => {
    await openOnCard(page, 'filter');
    const focused = await page.locator(':focus').getAttribute('aria-label');
    await page.keyboard.press('ControlOrMeta+k');
    await expect(palette(page)).toBeFocused();
    const lines = (await page.getByRole('option').allInnerTexts()).join('\n');
    for (const line of ['Show / hide the filter sidebar', 'Albums', 'Show this help']) expect(lines).toContain(line);
    for (const write of ['Toggle favorite', 'Reject', 'Keep', 'Add to Album', 'Edit tags', 'Undo']) expect(lines).not.toContain(write);
    const marked = page.getByRole('option', { selected: true });
    await expect(marked).toHaveCount(1);
    const first = (await marked.getAttribute('id'))!;
    await page.keyboard.press('ArrowDown');
    await expect(marked).not.toHaveAttribute('id', first);
    await expect(palette(page)).toHaveAttribute('aria-activedescendant', (await marked.getAttribute('id'))!);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.locator(':focus')).toHaveAttribute('aria-label', focused!);
  });

  await test.step('2. Two words and Enter run an action of the page', async () => {
    const filters = page.getByRole('button', { name: /filters/i, expanded: false }).first();
    await expect(filters).toBeVisible();
    await page.keyboard.press('ControlOrMeta+k');
    await palette(page).pressSequentially('filter sidebar');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('button', { name: /filters/i, expanded: true }).first()).toBeVisible();
  });

  await test.step('3. Unlocked: a line acts on the selection', async () => {
    seedTool('reset', 'filter');
    await unlockEdition(page);
    await openOnCard(page, 'filter');
    await page.keyboard.press('Shift+ArrowRight');
    await expect(selected(page, 2)).toBeVisible();
    await page.keyboard.press('ControlOrMeta+k');
    await palette(page).pressSequentially('add to album');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('dialog', { name: 'Add to Album' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(selected(page, 2)).toBeVisible();
  });
});

// Tab brings the focus to a card without a mark: A and L act on that photo, as F does.
test('A and L act on the card reached with Tab', async ({ page }) => {
  seedTool('reset', 'filter');
  await unlockEdition(page);
  const headers = { Authorization: `Bearer ${await editionToken(page)}` };
  const album = await (await page.request.post('/api/albums', { headers, data: { name: 'E2E tab picks' } })).json();
  try {
    await page.goto(folderUrl('filter'));
    await expect(page.getByRole('gridcell').first()).toBeVisible();
    await page.getByRole('grid').focus();
    await page.keyboard.press('Tab');
    const [first] = await cardNames(page);
    await expect(page.locator('[role="gridcell"] :focus')).toHaveAttribute('aria-label', first);
    await page.keyboard.press('l');
    await expect(page.getByRole('dialog', { name: 'Edit tags' })).toContainText('photos: 1');
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await page.keyboard.press('a');
    await page.keyboard.type('tab picks');
    await expect(page.getByRole('option')).toHaveCount(1);
    await page.keyboard.press('Enter');
    await expect(page.getByText('Photos added to album')).toBeVisible();
    await page.goto(`/album/${album.id}`);
    await expect(card(page, first)).toBeVisible();
    await expect(page.getByRole('gridcell')).toHaveCount(1);
  } finally {
    await page.request.delete(`/api/albums/${album.id}`, { headers });
  }
});

test('the palette opens from the search box and gives the focus back to it', async ({ page }) => {
  await openOnCard(page, 'filter');
  await page.keyboard.press('/');
  await page.keyboard.type('hal');
  await page.keyboard.press('ControlOrMeta+k');
  await expect(palette(page)).toBeFocused();
  await page.keyboard.type('zz');
  await page.keyboard.press('ControlOrMeta+k');
  await expect(page.getByRole('dialog')).toHaveCount(1);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.keyboard.type('o');
  await expect(page.locator('input:focus')).toHaveValue('halo');
});

// G and a letter change the page; any other letter ends the wait and does nothing.
test('G and a letter go to a page of the menu', async ({ page }) => {
  await openOnCard(page, 'filter');
  await page.keyboard.press('g');
  await page.keyboard.press('b');
  await expect(page.getByRole('button', { name: /filters/i, expanded: true })).toHaveCount(0);
  await page.keyboard.press('g');
  await page.keyboard.press('a');
  await expect(page).toHaveURL(/\/albums/);
  await page.keyboard.press('g');
  await page.keyboard.press('s');
  await expect(page).toHaveURL(/\/stats/);
  await page.keyboard.press('g');
  await page.keyboard.press('g');
  await expect(page.getByRole('gridcell').first()).toBeVisible();
});

// One key of the registry, changed once: the button's tooltip, the ? sheet and the palette follow
// without a reload, and the key itself moves.
test('a changed key shows in the tooltip, the sheet and the palette at once', async ({ page }) => {
  await openOnCard(page, 'filter');
  const filters = page.getByRole('button', { name: /filters/i, expanded: false }).first();
  const tooltip = page.locator('mat-tooltip-component');
  await filters.hover();
  await expect(tooltip).toHaveText('Filters (B)');

  await page.getByRole('button', { name: 'User menu' }).click();
  await page.getByRole('menuitem', { name: 'Customize shortcuts' }).click();
  await page.getByRole('button', { name: 'Show / hide the filter sidebar Gallery B' }).click();
  await page.keyboard.press('n');
  await expect(page.getByRole('button', { name: 'Show / hide the filter sidebar Gallery N' })).toBeVisible();
  await page.getByRole('button', { name: 'OK' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);

  await filters.hover();
  await expect(tooltip).toHaveText('Filters (N)');
  await page.keyboard.press('?');
  const sheet = page.getByRole('dialog', { name: /Keyboard shortcuts/ });
  await expect(sheet.locator('div', { has: page.getByText('Show / hide the filter sidebar', { exact: true }) }).last()).toContainText('N');
  await page.keyboard.press('Escape');
  await expect(sheet).toHaveCount(0);
  await page.keyboard.press('ControlOrMeta+k');
  await palette(page).pressSequentially('filter sidebar');
  await expect(page.getByRole('option')).toHaveCount(1);
  await expect(page.getByRole('option')).toContainText('N');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);

  await page.keyboard.press('b');
  await expect(filters).toBeVisible();
  await page.keyboard.press('n');
  await expect(page.getByRole('button', { name: /filters/i, expanded: true }).first()).toBeVisible();
});

// On the photo page [ and ] walk the set strip, where an exposure bracket starts with its base frame,
// and Backspace goes back unless a word is being typed.
test('the photo page steps through a set, and Backspace edits text or goes back', async ({ page }) => {
  await unlockEdition(page);
  await page.goto(folderUrl('bracket'));
  await card(page, 'IMG_1101.jpg').click();
  const shown = (name: string) => expect(page).toHaveURL(new RegExp(`path=.*${name}`));
  const step = async (key: string, name: string) => {
    // The strip of the photo stepped to is loaded once the photo is open: the next key reads it.
    const strip = page.waitForResponse((r) => /\/api\/photo\/set\?/.test(r.url()) && r.url().includes(name));
    await page.keyboard.press(key);
    await strip;
    await shown(name);
    await expect(page.locator('[data-photo-set-strip]')).toBeVisible();
  };
  await shown('IMG_1101');
  await expect(page.locator('[data-photo-set-strip]')).toBeVisible();

  await test.step('1. ] twice and [ once: the second frame; ] at the end stays', async () => {
    await step(']', 'IMG_1100');
    await step(']', 'IMG_1102');
    await page.keyboard.press(']');
    await step('[', 'IMG_1100');
  });

  await test.step('2. Z shows actual pixels and returns to Fit', async () => {
    const actual = page.locator('[data-rendition-actual]');
    await page.keyboard.press('z');
    await expect(actual).toHaveAttribute('aria-current', 'true');
    await page.keyboard.press('z');
    await expect(actual).not.toHaveAttribute('aria-current', 'true');
  });

  await test.step('3. In the caption field Backspace deletes a character', async () => {
    await page.getByRole('button', { name: 'Add caption' }).click();
    const caption = page.getByRole('textbox', { name: 'Caption' });
    await caption.fill('two frames');
    await caption.press('Backspace');
    await expect(caption).toHaveValue('two frame');
    await shown('IMG_1100');
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(caption).toHaveCount(0);
  });

  await test.step('4. Outside it goes back to the gallery', async () => {
    await page.keyboard.press('Backspace');
    await expect(card(page, 'IMG_1101.jpg')).toBeVisible();
    await expect(page).not.toHaveURL(/path=.*IMG_/);
  });
});

/** Every request that is not a read, from now on. `keeper_hints` only reads: its POST carries the paths. */
function watchWrites(page: Page): string[] {
  const writes: string[] = [];
  page.on('request', (request) => {
    if (request.method() !== 'GET' && !request.url().includes('keeper_hints')) writes.push(`${request.method()} ${new URL(request.url()).pathname}`);
  });
  return writes;
}

/** Holds back every answer for `glob`, as a slow network would. */
async function slow(page: Page, glob: string, ms: number): Promise<void> {
  await page.route(glob, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, ms));
    await route.continue().catch(() => undefined);
  });
}

/** Keeps every answer for `glob` until the returned function lets them go. */
async function stall(page: Page, glob: string): Promise<() => Promise<void>> {
  let release!: () => void;
  const released = new Promise<void>((resolve) => { release = resolve; });
  await page.route(glob, async (route) => {
    await released;
    await route.continue().catch(() => undefined);
  });
  return async () => {
    release();
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(500);
  };
}

/** The keys are the page's again: `/` and a word go to the search box. */
async function typesInSearch(page: Page): Promise<void> {
  await page.keyboard.press('/');
  await page.keyboard.type('hal');
  await expect(page.locator('input:focus')).toHaveValue('hal');
}

/** Leaves whatever dialog is open. */
async function leaveDialog(page: Page): Promise<void> {
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
}

// The saved display settings come with the first answers: until then the keys that switch them would start from
// the defaults, so they do nothing and the palette does not offer them.
test.describe('while the settings are read', () => {
  test.use({ serviceWorkers: 'block' });

  test('the display keys wait for the saved settings', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('facet_display_options', JSON.stringify({ tooltip_mode: 'hover' })));
    const release = await stall(page, '**/api/config');
    await page.goto(folderUrl('burst'));
    await expect(page.getByRole('button', { name: /filters/i }).first()).toBeVisible();
    for (const key of ['t', 'h', 'i']) await page.keyboard.press(key);
    await page.keyboard.press('ControlOrMeta+k');
    await expect(page.getByRole('option', { name: 'Show / hide the filter sidebar' })).toHaveCount(1);
    await expect(page.getByRole('option', { name: /where photo details open|photo details panel/ })).toHaveCount(0);
    await page.keyboard.press('Escape');
    await release();
    await expect(page.getByRole('gridcell')).toHaveCount(3);
    await expect(page.getByText(/^Photo details: /)).toHaveCount(0);
    await page.keyboard.press('t');
    await expect(page.getByText('Photo details: Click')).toBeVisible();
  });
});

// Whoever types on after the shortcut, before the dialog is there: the letters reach its field, and the
// page underneath, where each of them is a command, sees none. Real key timing, with the dialog's code
// slow on its first load and at once there afterwards.
test.describe('typing ahead of a dialog', () => {
  // The service worker would answer for the code of the dialogs, past the slow network of these flows.
  test.use({ serviceWorkers: 'block' });

  test('the gallery hands the letters to the palette and to the album picker', async ({ page }) => {
    seedTool('reset', 'filter');
    await unlockEdition(page);
    await openOnCard(page, 'filter');
    const writes = watchWrites(page);
    await slow(page, '**/*.js', 600);

    for (const delay of [80, 20]) {
      await test.step(`1. Ctrl+K and a word at ${delay} ms per key`, async () => {
        await page.keyboard.press('ControlOrMeta+k');
        await page.keyboard.type('kxf5', { delay });
        await expect(palette(page)).toHaveValue('kxf5');
        await leaveDialog(page);
      });
      await test.step(`2. A and a word at ${delay} ms per key`, async () => {
        await page.keyboard.press('a');
        await page.keyboard.type('xy', { delay });
        await expect(page.getByRole('combobox', { name: 'Search albums' })).toHaveValue('xy');
        await leaveDialog(page);
      });
      await test.step(`3. Ctrl+K and Escape at ${delay} ms: the palette closes again`, async () => {
        await page.keyboard.press('ControlOrMeta+k', { delay });
        await page.keyboard.press('Escape', { delay });
        await expect(page.getByRole('dialog')).toHaveCount(0);
        await expect(page.locator('[role="gridcell"] :focus')).toHaveCount(1);
      });
    }
    for (const delay of [80, 20]) {
      await test.step(`4. Ctrl+K, "map", Enter at ${delay} ms opens the map`, async () => {
        await openOnCard(page, 'filter');
        await page.keyboard.press('ControlOrMeta+k');
        await page.keyboard.type('map', { delay });
        await page.keyboard.press('Enter', { delay });
        await expect(page).toHaveURL(/\/map/);
      });
    }
    expect(writes).toEqual([]);
  });

  test('one action at a time: L on the whole view waits for slow answers, and nothing opens over it', async ({ page }) => {
    await unlockEdition(page);
    await openOnCard(page, 'filter');
    await page.keyboard.press('ControlOrMeta+a');
    await expect(page.getByRole('region', { name: /selected/ })).toBeVisible();
    const writes = watchWrites(page);
    await slow(page, '**/api/**', 900);
    await page.keyboard.press('l');
    await page.keyboard.type('xa', { delay: 100 });
    const tags = page.getByRole('dialog', { name: 'Edit tags' });
    await expect(tags).toBeVisible();
    await expect(tags.locator(':focus')).toHaveValue('xa');
    await expect(page.getByRole('dialog')).toHaveCount(1);
    expect(writes).toEqual([]);
    await page.unrouteAll({ behavior: 'ignoreErrors' });
  });

  test('an answer that never comes gives the keys back, and never holds up the mouse', async ({ page }) => {
    await unlockEdition(page);
    const dialogs = page.getByRole('dialog');
    const all = page.getByRole('region', { name: /selected/ });
    const waiting = async () => {
      await openOnCard(page, 'filter');
      await page.keyboard.press('ControlOrMeta+a');
      await expect(all).toBeVisible();
      const asked = page.waitForRequest('**/api/photos/paths**');
      await page.keyboard.press('l');
      await asked;
      await page.keyboard.type('xa');
    };
    let release = await stall(page, '**/api/photos/paths**');
    const writes = watchWrites(page);

    await test.step('1. Escape gives it up, and the selection stays', async () => {
      await waiting();
      await page.keyboard.press('Escape');
      await expect(all).toBeVisible();
      await typesInSearch(page);
    });

    await test.step('2. Tab moves the focus', async () => {
      await waiting();
      const before = await page.locator(':focus').getAttribute('aria-label');
      await page.keyboard.press('Tab');
      await expect(page.locator(':focus')).not.toHaveAttribute('aria-label', before!);
      await typesInSearch(page);
    });

    await test.step('3. So do a click in the search box and ten seconds', async () => {
      await waiting();
      await page.locator('[data-collection-header] input').first().click();
      await page.keyboard.type('hal');
      await expect(page.locator('input:focus')).toHaveValue('hal');
      await waiting();
      await page.waitForTimeout(10_000);
      await typesInSearch(page);
    });

    await test.step('4. Export to edit opens with the mouse', async () => {
      await waiting();
      await all.getByRole('button', { name: 'Actions' }).click();
      await page.getByRole('menuitem', { name: /Export to/ }).click();
      await expect(dialogs).toHaveCount(1);
      await expect(dialogs).toContainText(/Export/);
      await leaveDialog(page);
    });

    await test.step('5. Another page has its keys, and a late answer opens nothing', async () => {
      await page.keyboard.press('g');
      await page.keyboard.press('a');
      await expect(page).toHaveURL(/\/albums/);
      await page.keyboard.press('g');
      await page.keyboard.press('g');
      await expect(page.getByRole('gridcell').first()).toBeVisible();
      await page.getByRole('grid').focus();
      await page.keyboard.press('ControlOrMeta+a');
      await expect(all).toBeVisible();
      await page.keyboard.press('l');
      await page.goBack();
      await expect(page).toHaveURL(/\/albums/);
      await release();
      await expect(dialogs).toHaveCount(0);
      await page.keyboard.press('g');
      await page.keyboard.press('s');
      await expect(page).toHaveURL(/\/stats/);
    });

    await test.step('6. The same for the palette when its code does not come', async () => {
      await openOnCard(page, 'filter');
      release = await stall(page, '**/*.js');
      await page.keyboard.press('ControlOrMeta+k');
      await page.keyboard.type('xa');
      await page.keyboard.press('Escape');
      await typesInSearch(page);
      await release();
      await expect(dialogs).toHaveCount(0);
      await expect(page.locator('input:focus')).toHaveValue('hal');
    });
    expect(writes.filter((write) => !write.endsWith('/api/photos/paths'))).toEqual([]);
  });

  test('the palette hands the letters on to the dialog its line opens', async ({ page }) => {
    seedTool('reset', 'filter');
    await unlockEdition(page);
    await openOnCard(page, 'filter');
    const writes = watchWrites(page);
    await slow(page, '**/*.js', 600);
    for (const delay of [80, 20, 0]) {
      await page.keyboard.press('ControlOrMeta+k');
      await palette(page).pressSequentially('add to album');
      await page.keyboard.press('Enter');
      await page.keyboard.type('xfl', { delay });
      await expect(page.getByRole('combobox', { name: 'Search albums' })).toHaveValue('xfl');
      await leaveDialog(page);
    }
    expect(writes).toEqual([]);
  });

  test('Ctrl+K works in a field that shows its suggestions', async ({ page }) => {
    // A person field has its suggestions open as soon as it has the focus.
    await page.route('**/api/filter_options/persons**', (route) => route.fulfill({ json: { persons: [[1, 'Ada', 3], [2, 'Grace', 2]] } }));
    await page.route(/\/person_thumbnail\//, (route) => route.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>' }));
    await page.goto(folderUrl('people'));
    await page.getByRole('button', { name: /filters/i, expanded: false }).first().click();
    const person = page.getByRole('combobox', { name: 'Person' });
    await person.click();
    await expect(page.getByRole('option').first()).toBeVisible();
    await page.keyboard.press('ControlOrMeta+k');
    await expect(palette(page)).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(person).toBeFocused();
  });

  test('the arrow keys choose a photo right after the A/B tab is opened, letters for the palette or typed over the help do not', async ({ page }) => {
    await unlockEdition(page);
    await page.route('**/api/type_counts**', (route) => route.fulfill({ json: { types: [{ id: '', label: 'All Photos', count: 22 }, { id: 'art', label: 'art', count: 22 }] } }));
    await page.route('**/api/comparison/next_pair**', (route) => route.fulfill({
      json: { a: libraryPath('filter', 'IMG_0401.jpg'), b: libraryPath('filter', 'IMG_0402.jpg'), score_a: 7, score_b: 6 },
    }));
    await page.goto('/compare');
    await page.getByRole('combobox', { name: /Type/ }).click();
    await page.getByRole('option', { name: /art/i }).click();
    await page.getByRole('tab', { name: /A\/B|Compar/i }).first().click();
    await expect(page.getByRole('button', { name: /tie/i })).toBeEnabled();
    await page.route('**/api/comparison/submit', (route) => route.fulfill({ json: { success: true } }));
    const vote = page.waitForRequest('**/api/comparison/submit');
    await page.keyboard.press('ArrowLeft');
    expect((await vote).postDataJSON()).toMatchObject({ winner: 'a' });
    await expect(page.getByRole('button', { name: /tie/i })).toBeEnabled();
    const writes = watchWrites(page);
    await slow(page, '**/*.js', 600);
    for (const delay of [80, 20]) {
      for (const word of ['stats', 'tim']) {
        await test.step(`Ctrl+K, "${word}" at ${delay} ms per key`, async () => {
          await page.keyboard.press('ControlOrMeta+k');
          await page.keyboard.type(word, { delay });
          await expect(palette(page)).toHaveValue(word);
          await leaveDialog(page);
        });
      }
    }
    await page.keyboard.press('?');
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.keyboard.press('t');
    await page.keyboard.press('ArrowLeft');
    await leaveDialog(page);
    expect(writes).toEqual([]);
  });

  test('the stack window takes the keyboard from the photo under it', async ({ page }) => {
    seedTool('reset', 'filter');
    await unlockEdition(page);
    const headers = { Authorization: `Bearer ${await editionToken(page)}` };
    const paths = ['IMG_0400.jpg', 'IMG_0401.jpg', 'IMG_0402.jpg'].map((name) => libraryPath('filter', name));
    const { stack } = await (await page.request.post('/api/stacks', { headers, data: { paths, cover_path: paths[0] } })).json();
    try {
      await page.goto(`/photo?path=${encodeURIComponent(paths[0])}`);
      const manage = page.getByRole('button', { name: 'Manage stack' });
      await expect(manage).toBeVisible();
      const writes = watchWrites(page);
      await slow(page, '**/*.js', 600);
      await manage.click();
      // F and P would mark the photo of the page; the window has no such keys.
      await page.keyboard.type('fp', { delay: 40 });
      await expect(page.getByRole('heading', { name: 'Photo stack' })).toBeFocused();
      await expect(page.locator('[data-stack-focus]')).toHaveCount(3);
      await page.keyboard.press('ArrowRight');
      await expect(page.locator('[data-stack-focus]').nth(1)).toBeFocused();
      await leaveDialog(page);
      expect(writes).toEqual([]);
    } finally {
      await page.request.delete(`/api/stacks/${stack.id}?expected_revision=${stack.revision}`, { headers });
    }
  });

  test('Backspace while the palette is on its way does not leave the photo', async ({ page }) => {
    await page.goto(folderUrl('filter'));
    await card(page, 'IMG_0401.jpg').click();
    await expect(page).toHaveURL(/path=.*IMG_0401/);
    await slow(page, '**/*.js', 600);
    await page.keyboard.press('ControlOrMeta+k');
    await page.keyboard.type('az', { delay: 40 });
    await page.keyboard.press('Backspace', { delay: 40 });
    await expect(palette(page)).toHaveValue('a');
    await expect(page).toHaveURL(/path=.*IMG_0401/);
  });
});

// A key that draws the grid again leaves the marker on its photo, or on the nearest one left.
test('the focused photo stays marked when a key changes what the grid shows', async ({ page }) => {
  await openOnCard(page, 'burst');
  const names = await cardNames(page);
  // The cards are grid cells, or list items in the list layout.
  const focused = page.locator('[data-photo-collection] [data-pidx] :focus');
  const on = (name: string) => expect(focused).toHaveAttribute('aria-label', name);
  const lead = 'IMG_0001_agy_1.jpg';

  await test.step('1. H folds the burst: the marker moves to the frame left, and stays there on the way back', async () => {
    await page.getByRole('grid').focus();
    await page.keyboard.press(names.indexOf(lead) === 0 ? 'ArrowRight' : 'Home');
    await expect(focused).not.toHaveAttribute('aria-label', lead);
    await page.keyboard.press('h');
    await expect(page.getByRole('gridcell')).toHaveCount(1);
    await on(lead);
    await page.keyboard.press('h');
    await expect(page.getByRole('gridcell')).toHaveCount(3);
    await on(lead);
  });

  await test.step('2. Shift+H, V, T and B leave it where it is', async () => {
    const card = page.locator('[data-photo-collection] [data-pidx]').filter({ has: page.getByLabel(lead) }).first();
    for (const key of ['Shift+H', 'Shift+H', 'v', 'v', 'v', 't', 't', 't', 't', 'b', 'b']) {
      const before = await card.boundingBox();
      await page.keyboard.press(key);
      // Another layout is on screen once the card has another size; the other keys only need a moment.
      if (key === 'v') await expect.poll(() => card.boundingBox()).not.toEqual(before);
      await page.waitForTimeout(300);
      await on(lead);
    }
  });
});

// Only the rows near the visible part are in the page: the card that is asked for may not be drawn yet, and the one
// that has the focus goes when the page scrolls.
test('End and Home reach the photos a long list has not drawn yet', async ({ page }) => {
  await page.setViewportSize({ width: 700, height: 420 });
  await unlockEdition(page);
  await page.goto('/?hide_bursts=false');
  await expect(page.getByRole('gridcell').first()).toBeVisible();
  await page.getByRole('grid').focus();
  await page.keyboard.press('v');
  await expect(page.getByRole('gridcell')).toHaveCount(0);
  const cards = page.locator('[data-photo-collection] [data-pidx]');
  const focused = cards.filter({ has: page.locator(':focus') });
  const drawn = await cards.count();
  await page.keyboard.press('Home');
  await expect(focused).toHaveAttribute('data-pidx', '0');
  await page.keyboard.press('End');
  await expect.poll(async () => Number(await focused.getAttribute('data-pidx', { timeout: 500 }).catch(() => -1))).toBeGreaterThanOrEqual(drawn);
  await expect(focused).toBeInViewport();
  await page.keyboard.press('Home');
  await expect(focused).toHaveAttribute('data-pidx', '0');
  await expect(focused).toBeInViewport();
});

// Chrome blurs a card that leaves the page, which must not count as the user leaving the photo.
test.describe('while a rating is saved', () => {
  // The service worker would pass the rating on, past the route that holds it back.
  test.use({ serviceWorkers: 'block' });

  test('the next photo is marked once it is saved, also after V changed the layout', async ({ page }) => {
    seedTool('reset', 'filter');
    await unlockEdition(page);
    await openOnCard(page, 'filter');
    await page.getByRole('button', { name: 'Display' }).click();
    await page.getByRole('checkbox', { name: 'Advance after saving' }).check();
    await page.keyboard.press('Escape');
    // The menu gives the focus back to its button as it closes.
    await expect(page.getByRole('button', { name: 'Display', exact: true })).toBeFocused();
    await page.getByRole('grid').focus();
    await page.keyboard.press('Home');
    const names = await cardNames(page);
    const focused = page.locator('[data-photo-collection] [data-pidx] :focus');
    const save = await stall(page, '**/api/photo/set_rating');
    // From the list to the grid the cards leave the page for a moment; from the mosaic to the list they stay.
    await page.keyboard.press('v');
    await expect(page.getByRole('gridcell')).toHaveCount(0);
    await page.keyboard.press('Home');
    await expect(focused).toHaveAttribute('aria-label', names[0]);
    const asked = page.waitForRequest('**/api/photo/set_rating');
    await page.keyboard.press('3');
    await asked;
    await page.keyboard.press('v');
    await expect(page.getByRole('gridcell').first()).toBeVisible();
    await expect(focused).toHaveAttribute('aria-label', names[0]);
    await save();
    await expect(focused).toHaveAttribute('aria-label', names[1]);
    seedTool('reset', 'filter');
  });
});

// The queue shows every frame of a burst that is still to be decided: the marker goes on, not back to the first frame.
for (const advance of [true, false]) {
  test(`a reject in the queue goes on to the next frame of the burst (advance after saving: ${advance})`, async ({ page }) => {
    seedTool('reset', 'cull');
    await unlockEdition(page);
    await page.goto(folderUrl('cull', '&review_status=undecided'));
    await expect(page.getByRole('gridcell')).toHaveCount(3);
    await page.getByRole('button', { name: 'Display' }).click();
    await page.getByRole('checkbox', { name: 'Advance after saving' }).setChecked(advance);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('button', { name: 'Display', exact: true })).toBeFocused();
    const names = await cardNames(page);
    const focused = page.locator('[data-photo-collection] [data-pidx] :focus');
    await page.getByRole('grid').focus();
    await page.keyboard.press('ArrowRight');
    await expect(focused).toHaveAttribute('aria-label', names[1]);
    await page.keyboard.press('x');
    await expect(page.getByRole('gridcell')).toHaveCount(2);
    await expect(focused).toHaveAttribute('aria-label', names[2]);
    seedTool('reset', 'cull');
  });
}

test('Cancel in the album picker files nothing', async ({ page }) => {
  await unlockEdition(page);
  await openOnCard(page, 'filter');
  const writes = watchWrites(page);
  await page.keyboard.press('a');
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.locator('[role="gridcell"] :focus')).toHaveCount(1);
  // The page is already quiet, so waiting for that proves nothing: give a wrong write the time to leave.
  await page.waitForTimeout(500);
  expect(writes).toEqual([]);
});

// The confirmation of a view key must not take the place of an Undo the user may still want.
test('T leaves an Undo that is on screen alone', async ({ page }) => {
  seedTool('reset', 'filter');
  await unlockEdition(page);
  await openOnCard(page, 'filter');
  await page.keyboard.press('Shift+ArrowRight');
  await page.keyboard.press('x');
  const undo = page.getByRole('button', { name: 'Undo' });
  await expect(undo).toBeVisible();
  const saved = () => page.evaluate(() => localStorage.getItem('facet_display_options'));
  const before = await saved();
  await page.keyboard.press('t');
  await expect.poll(saved).not.toBe(before);
  // A message that takes its place lets the bar fade out first.
  await page.waitForTimeout(600);
  await expect(undo).toBeVisible();
  await page.keyboard.press('ControlOrMeta+z');
  await expect(undo).toHaveCount(0);
  seedTool('reset', 'filter');
});
