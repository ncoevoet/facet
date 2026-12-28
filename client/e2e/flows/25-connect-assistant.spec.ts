import type { Page } from '@playwright/test';
import { test, expect, editionToken, unlockEdition } from '../fixtures';

/** Names of the tools the page offers to an assistant inside the browser. */
function pageTools(page: Page): Promise<string[]> {
  return page.evaluate(async () => {
    const context = (document as unknown as { modelContext?: { getTools(): Promise<{ name: string }[]> } }).modelContext;
    return context ? (await context.getTools()).map((tool) => tool.name) : [];
  });
}

// Connect an assistant: a named token is created, its connection prompt is shown once, it is listed under
// Manage tokens, and revoking it empties the list again.
test('an assistant token can be created and revoked', async ({ page }) => {
  await unlockEdition(page);
  await page.goto('/');
  await page.getByRole('button', { name: 'User menu' }).click();
  await page.getByRole('menuitem', { name: 'Connect an assistant' }).click();
  const dialog = page.getByRole('dialog', { name: 'Connect an assistant' });

  await test.step('1. Create is disabled until the token has a name', async () => {
    await expect(dialog.getByRole('button', { name: 'Create token' })).toBeDisabled();
    await dialog.getByRole('textbox', { name: 'Name' }).fill('e2e assistant');
    await expect(dialog.getByRole('button', { name: 'Create token' })).toBeEnabled();
  });

  await test.step('2. Creating it shows the prompt once, then lists the token under Manage tokens', async () => {
    await dialog.getByRole('button', { name: 'Create token' }).click();
    await expect(dialog.getByText('Paste this into your assistant')).toBeVisible();
    const prompt = dialog.locator('textarea');
    await expect(prompt).toHaveValue(/Authorization: Bearer fct_/);
    await expect(prompt).toHaveValue(/Access granted: Read and pilot only/);
    await dialog.getByRole('button', { name: 'Done' }).click();
    await expect(dialog.getByText('Paste this into your assistant')).toHaveCount(0);
    await expect(dialog.getByText('Manage tokens (1)')).toBeVisible();
    await dialog.getByText('Manage tokens (1)').click();
    await expect(dialog.getByRole('button', { name: /Revoke/ })).toHaveCount(1);
  });

  await test.step('3. Revoking it empties the list', async () => {
    await dialog.getByRole('button', { name: /Revoke/ }).click();
    await dialog.getByRole('button', { name: 'Yes, revoke' }).click();
    await expect(dialog.getByText('Manage tokens (0)')).toBeVisible();
  });
});

// The header button: one press offers the library tools to assistants in this browser without a token, the next one
// stops every assistant of the account, one with a token included.
test('the header button starts and stops assistants', async ({ page }) => {
  const headers = { Authorization: `Bearer ${await editionToken(page)}` };
  await page.request.put('/api/mcp/access', { headers, data: { enabled: true } });
  await unlockEdition(page);
  await page.goto('/');
  const button = page.getByRole('button', { name: 'Assistant access' });

  await test.step('1. With nothing set up, the page offers only the tools that drive it', async () => {
    await expect(button).toHaveAttribute('aria-pressed', 'false');
    await expect.poll(() => pageTools(page)).toContain('ui_get_context');
    expect(await pageTools(page)).not.toContain('search_photos');
  });

  await test.step('2. One press adds the library tools', async () => {
    await button.click();
    await expect(button).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(() => pageTools(page)).toContain('search_photos');
  });

  await test.step('3. The next press removes every tool', async () => {
    await button.click();
    await expect(button).toHaveAttribute('aria-pressed', 'false');
    await expect.poll(() => pageTools(page)).toEqual([]);
  });

  await test.step('4. An assistant with a token is refused until access is on again', async () => {
    const minted = await (await page.request.post('/api/mcp/tokens', { headers, data: { name: 'e2e switch', level: 'readonly' } })).json();
    const search = async () => {
      const answer = await page.request.post('/mcp', {
        headers: { Authorization: `Bearer ${minted.token}`, Accept: 'application/json, text/event-stream' },
        data: { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'search_photos', arguments: { per_page: 1 } } },
      });
      return JSON.stringify((await answer.json()).result);
    };
    try {
      expect(await search()).toContain('feature_disabled');
      await button.click();
      await expect(button).toHaveAttribute('aria-pressed', 'true');
      expect(await search()).not.toContain('feature_disabled');
    } finally {
      await page.request.delete(`/api/mcp/tokens/${minted.id}`, { headers });
    }
  });

  await test.step('5. The header fits, and a phone has the button in the user menu', async () => {
    for (const width of [1280, 768, 360]) {
      await page.setViewportSize({ width, height: 800 });
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    }
    await expect(button).toBeHidden();
    await page.getByRole('button', { name: 'User menu' }).click();
    await expect(page.getByRole('menuitem', { name: 'Stop assistants' })).toBeVisible();
  });
});
