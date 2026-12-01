# Spec: Gallery click opens the photo outside Select mode (issue #570)

Base commit: 283259b76 (master, after the 66-commit fast-forward). Line numbers below were checked against it; the builder re-greps each anchor before editing.
Node: client build/tests need Node 24, portable copy at `D:\facet-scratch\node-v24.22.3-win-x64` (system `D:\nodejs` is v22, too old). Prepend it to PATH for every gate command: `export PATH="/d/facet-scratch/node-v24.22.3-win-x64:$PATH"` (bash) and confirm `node -v` prints v24.
Python on this box: `D:/photo-llm/conda/python.exe` (there is no `venv/`).

## Objective + success criteria
- Outside Select mode a plain click or tap on a gallery card navigates to `/photo?path=...` and never selects.
- **Select mode is `selectingPhotos()` exactly as it stands** (`gallery.component.ts:1297`, `selectionAffordance() || selectionCount() > 0`), i.e. the toolbar Select button's visible state. Entered via the toolbar Select: lasts until cancelled. Entered by selecting directly (Space, Ctrl+A, view-scoped select-all, a review/bulk action leaving a selection): ends when the selection drops to zero, and the next click opens again.
- Inside Select mode click toggles and Shift+click extends a range, as today.
- Shift/Ctrl/Cmd+click outside the mode just opens (no selection, no range). The card is a `div role="button"`, not a link, so there is no new-tab behaviour to keep.
- Space still selects (which enters the mode); Enter still opens.
- Docked rail (`tooltipMode 'panel'`): follows hover always, follows click only inside Select mode. A click outside the mode must not change the rail's photo at all (neither `tooltipPhoto` nor `activeIndex`-driven `panelPhoto`, `gallery.component.ts:3339-3340`).
- 'click' tooltipMode (non-panel bubble): a click outside the mode opens instead, so the click bubble only works in Select mode. On narrow screens `cardTooltipMode` is forced to `'off'` while selecting (`:1358-1359`), so on phones the click bubble becomes unreachable. Accepted consequence of the maintainer's decision 3; documented.
- A double-click outside the mode opens exactly once, deterministically (card-side rule, not router timing).
- `shared-view.component.ts` (bindings at 388, 410) is byte-for-byte unchanged and behaves as before.
- `aria-pressed` is absent on a click-opens card; present (true/false) in Select mode and in shared-view.
- Docs (English + 6 translations) no longer claim click selects / double-click opens / click retargets the panel outside Select mode.

## Files to create / change
- `client/src/app/shared/components/photo-card/photo-card.component.ts`
- `client/src/app/features/gallery/gallery.component.ts`
- Unit/integration specs: `photo-card.component.spec.ts`, `gallery.component.spec.ts`, `tag-navigation.integration.spec.ts` (289, 381), `review-return.integration.spec.ts` (91, 118), `review-activity.integration.spec.ts` (140)
- E2E: new `client/e2e/flows/31-click-opens-photo.spec.ts`; flows 06 and 30 run unchanged (verify only); flows 11/13/15/18/19/26 already press Select first (verify only)
- Docs: `docs/VIEWER.md` (347, 369, 477, 478, 481, 482, 1264-1265), `docs/CONFIGURATION.md` (~1688), and the six copies `docs/{de,es,fr,it,pt,zh}/VIEWER.md` + `CONFIGURATION.md`. Translated VIEWER shortcut-table rows: de/es 1263-1264, fr/it 1262-1263, pt 1260-1261, zh 1263; translated prose near ~346 (Shift+Click), ~368 (double-click to open), ~476-478/~481 (panel/tooltip activation).
- i18n JSON: no change. `gallery.tooltip_mode.panel_empty` ("Hover or click a photo to see its details here") stays true in Select mode; `panel_activation` keys are labels only (`en.json:1275-1280`).

## Open questions / risks
- Open output: reuse the existing `doubleClicked` output (Enter already uses it via `onKeyOpen`); no new output.
- `downloadPhoto` (`gallery.component.ts:2852-2857`) is a bare `router.navigate(['/photo'], { queryParams: { path }, state: { photo, photoSession } })`. A new navigation started while one is in flight SUPERSEDES it (it is not ignored), so add the guard other openers use (`openStack` ~2839): return when `this.parked || this.router.currentNavigation?.() || this.store.slideshowActive()`. Accepted side effect: a click that lands during one of the gallery's own URL-sync navigations is dropped silently; the user clicks again.
- Cursor/focus: the open path must NOT call `setCursor`: `setCursor` calls `openRail()` (`:3252-3254`) and `panelPhoto` reads `activeIndex`, so it would retarget the rail. On return from `/photo`, the existing return logic (~`2073-2085`) restores cursor and focus.
- Mode flip mid-double-click inside Select mode (2nd click deselects the last photo → mode ends → `clickOpens` becomes true before the `dblclick`): with the card rule in step 1 the `dblclick` emits nothing, so nothing opens. Acceptable edge, no extra code.
- Context menu / long-press: separate `contextmenu` handler; `touchOnly` disables the menu (`:1293`, `:482`). Middle-click fires `auxclick`. Both unchanged.
- Child controls (action bar, stars, favorite, filter chips, stack badge) already `stopPropagation` (card `:203`, `:331`); unchanged.
- Touch: a tap is a click; no extra code.
- Behaviour change for users who relied on click-to-select: intended; call it out in the PR body.

## Steps
1. photo-card: add `clickOpens = input(false)`; branch `onSelect`, the `dblclick` binding and `aria-pressed`.
   - key decision: how a clickOpens click maps to outputs, and double-click determinism.
   - default: in `onSelect(event)`, if `clickOpens()`: emit `doubleClicked` only when `event.detail <= 1` (first click of a click sequence; keyboard-synthesised clicks have detail 0), then return — never `selectionChange` / `tooltipShow`, regardless of modifiers. Replace the inline `(dblclick)` (line 153) with an `onDblClick($event)` event handler that always stops propagation and emits `doubleClicked` only when `!clickOpens()`. `[attr.aria-pressed]` (147) becomes `clickOpens() ? null : isSelected()`. `onKeySelect` / `onKeyOpen` unchanged. Default false keeps shared-view identical.
   - verify: step-4 photo-card tests fail when the `clickOpens` branch or the `detail` check is removed by hand; `npx tsc --noEmit -p tsconfig.app.json` exit 0.
   - affected files: photo-card.component.ts
2. gallery: bind `[clickOpens]="!selectingPhotos()"` on all three `<app-photo-card>` usages (433, 505, 571). Keep `(doubleClicked)="downloadPhoto($event)"` as is. Add the in-flight guard to `downloadPhoto`. No `openCard`, no `setCursor` on open.
   - key decision: none beyond the guard; `toggleSelection`, `toggleMobileSelection` and the hover path are untouched.
   - verify: `grep -c '\[clickOpens\]="!selectingPhotos()"' gallery.component.ts` prints 3; step-4 gallery tests fail when the binding is removed from one usage they render.
   - affected files: gallery.component.ts
3. Docs in the same change, English + 6 translations.
   - key decision: wording; must state the rule, how the mode ends, and the panel/tooltip consequence.
   - default (English, translate the same sentences):
     - VIEWER.md 369: "Click a photo to open it. To select, press **Select** in the toolbar (or press Space on a focused photo): in Select mode a click toggles a photo and Shift+Click selects a range. Select mode started from the toolbar lasts until you cancel it; one started by selecting directly ends when the last photo is deselected."
     - 347: Shift+Click selects a range "in Select mode".
     - 477: touch advice: on touch screens the panel follows taps only in Select mode; outside it a tap opens the photo.
     - 478: "In Select mode, clicking a photo holds the panel on it until you press **Deselect**…"; outside Select mode a click opens the photo.
     - 481: the **Click** bubble appears only in Select mode; on phones, where tooltips are off while selecting, the click bubble is therefore unavailable — use Hover or Panel.
     - 482: panel_activation "Click" / "Hover or click": the click part applies only in Select mode.
     - Shortcut table (1264-1265): add `Click` = open photo (toggle in Select mode); `Shift+Click` = range-select in Select mode; `Double-click` row removed (a double-click now simply opens).
     - CONFIGURATION.md ~1688 (`panel_activation` / `tooltip_mode`): same "click applies only in Select mode" caveat.
   - verify (each must print nothing / the expected value):
     - old open sentence gone per language: `grep -n "Double-click a photo to open it" docs/VIEWER.md`; `grep -n "Doppelklick" docs/de/VIEWER.md`; `grep -n "doble clic" docs/es/VIEWER.md`; `grep -n "ouble-cliqu\|ouble clic" docs/fr/VIEWER.md`; `grep -n "oppio clic" docs/it/VIEWER.md`; `grep -n "uplo clique" docs/pt/VIEWER.md`; `grep -n "双击照片" docs/zh/VIEWER.md` — the builder first runs each on the base tree and confirms it MATCHES there (non-zero hits), otherwise the pattern is wrong and must be fixed before it counts.
     - table: `grep -n '| `Double-click`' docs/VIEWER.md docs/*/VIEWER.md` prints nothing; `grep -c '| `Click`' ` on each of the 7 files prints ≥1.
     - `git diff --stat -- docs` lists all 7 VIEWER.md and all 7 CONFIGURATION.md.
     - `D:/photo-llm/conda/python.exe -m pytest tests/test_i18n.py tests/test_audit_i18n.py -q --basetemp=D:/facet-scratch/tmp/pt570` exit 0, non-zero test count.
   - affected files: docs/VIEWER.md, docs/CONFIGURATION.md, docs/{de,es,fr,it,pt,zh}/{VIEWER,CONFIGURATION}.md
4. Unit / integration tests.
   - existing tests to adapt (adapted = enter Select mode first; ASSERTION CHANGE = expectation changed):
     - `gallery.component.spec.ts` `clickCard` helper (1587) callers 1613, 1622, 1635, 1659 (cursor/focus after click): set `selectionAffordance` true first. Adapted.
     - `review-return.integration.spec.ts:91` (clicks 6 cards, expects them selected) and `:118` (`cards()[6].click()` after Keep emptied the selection, expects `[rows[6].path]`): press the toolbar Select before each click sequence. Adapted.
     - `review-activity.integration.spec.ts:140`: expected aria-pressed `['false','false']` → `[null, null]` outside the mode. **ASSERTION CHANGE**: a card that opens on click is not a toggle button, so announcing a pressed state would be false.
     - `tag-navigation.integration.spec.ts:289, 381`: they dispatch a lone `dblclick` and await navigation; with step 1 a lone dblclick emits nothing. Switch the dispatch to a click (detail 1). Adapted (gesture changed, the asserted outcome — navigation to /photo — is the same).
     - `photo-card.component.spec.ts` 943-1094 (selectionChange / panel click-activation): unchanged, valid for `clickOpens` false (the default).
   - new tests:
     - photo-card: with `clickOpens` true, a click (detail 1) emits `doubleClicked` once and no `selectionChange` / `tooltipShow`, also with shiftKey / ctrlKey / metaKey; click detail 1 + click detail 2 + dblclick emit `doubleClicked` exactly once in total; aria-pressed null when clickOpens, "false"/"true" otherwise; with default input a click still emits `selectionChange` (shared-view contract).
     - gallery: click outside the mode navigates to /photo and `store.toggleSelection` is not called; with `selectionAffordance` true a click toggles; Shift+click outside the mode does not select; a view-scoped selection counts as the mode; in panel mode a click outside the mode leaves the rendered rail photo (`panelPhoto` / the rail's displayed filename) AND `activeIndex` unchanged, while inside the mode it retargets; Space-select one photo, deselect it, then click → opens (mode ended); toolbar Select, select and deselect one photo, then click → toggles (mode kept); `downloadPhoto` while `router.currentNavigation()` is truthy does not navigate.
   - verify: `npm run test -- --include <glob>` for each touched spec file; each run must report a NON-ZERO test count and exit 0. Fault injection: revert the step-1 `clickOpens` branch and the step-2 binding by hand, confirm the new tests fail, retype the original by hand, then `git status --porcelain <file>` must show only the intended change (never `git checkout`).
   - affected files: the five spec files listed above
5. E2E.
   - default: add `31-click-opens-photo.spec.ts`: plain click opens `/photo?path=`; back; toolbar Select, click selects and shows the count, Shift+click selects a range; cancel the mode, Shift+click opens instead of selecting. Flows 06 and 30 use `dblclick()`: with the card rule (only the detail-1 click opens, dblclick emits nothing) they open exactly once and still land on `/photo`; run them unchanged.
   - verify: `ng build` first (client/e2e/README.md), then `FACET_E2E_PYTHON=D:/photo-llm/conda/python.exe npm run e2e -- 31-click-opens-photo 06-photo-page 11-gallery-select-and-rate 30-photo-source-readout`, exit 0 with 4 spec files run; flow 31 fails when the step-2 binding is reverted by hand (restore by retyping, confirm `git status --porcelain`).
   - affected files: client/e2e/flows/31-click-opens-photo.spec.ts

## Final verification gate
From `D:/photo-llm/client`, Node 24 on PATH, TMP/TEMP=D:\facet-scratch\tmp: `npx tsc --noEmit -p tsconfig.app.json`, `npx tsc --noEmit -p tsconfig.spec.json`, `npx ng lint`, `npm run test` (full; state file and test counts), the e2e flows above, the step-3 doc greps, the i18n pytest. `git diff --stat` shows no change to `shared-view.component.ts`; no custom CSS classes; no method calls in template data expressions. Browser check on a built viewer against a COPY of the DB (never the prod DB): click opens, Select then click toggles, Shift+click range, panel rail not moved by an out-of-mode click.

## Adversarial review
Independent opus reviewer (no access to the spec-writer's context), one pass, read-only on 283259b76. Rulings by the orchestrator:

- BLOCKER — `review-return.integration.spec.ts:91/118` click cards expecting selection; the spec claimed it "only queries cards". **Accepted**: added to step 4 (enter Select mode first).
- BLOCKER — `review-activity.integration.spec.ts:140` asserts aria-pressed `'false'` outside the mode. **Accepted**: step 4 assertion change to null, justified.
- BLOCKER — `openCard` → `setCursor` → `openRail()`; `panelPhoto` reads `activeIndex`, so an out-of-mode click retargets the rail (breaks decision 2) and the planned `tooltipPhoto` test could not catch it. **Accepted**: `openCard` dropped (step 2); rail test now asserts `panelPhoto`/`activeIndex` (step 4).
- GAP — mode exit undefined when a selection not entered via toolbar Select drops to zero. **Ruled**: mode = `selectingPhotos()` as is; documented in step 3 and objective; two tests in step 4.
- GAP — double-click determinism depended on router timing / input CD lag. **Accepted**: `event.detail <= 1` rule in step 1; card-side tests in step 4; flows 06/30 rationale in step 5.
- GAP — `tag-navigation.integration.spec.ts:289/381` send a lone dblclick; "assert a single navigation" cannot pass. **Accepted**: switch to a click (step 4).
- GAP — click tooltip bubble unreachable outside Select mode / on phones; VIEWER 477, 478, 481, CONFIGURATION 1688 and translations not covered. **Accepted**: step 3 lines added; phone consequence documented.
- GAP — rail empty-state string "Hover or click a photo…". **Ruled no change**: still true in Select mode.
- GAP — doc grep covered only en/zh. **Accepted**: per-language patterns, each proven to match on the base tree first.
- GAP — nonexistent i18n parity script. **Accepted**: `tests/test_i18n.py` + `tests/test_audit_i18n.py` with conda python.
- NOTE — `npm run test -- <files>` filtering: **Accepted**: `--include`, non-zero count required.
- NOTE — view-scope `selectionCount` can reach 0 while `viewScopeSelected` is true: **covered** by the mode-exit rule (mode ends, click opens).
- NOTE — guard drops a click during the gallery's own URL-sync navigation: **accepted** as a minor, silent, retryable edge (risks).
- NOTE — router supersedes, not ignores, a navigation in flight: **premise corrected** (risks).
- NOTE — translated doc line numbers wrong: **corrected** in Files.
- NOTE — `downloadPhoto` passes `queryParams: { path }`: **recorded** in risks.
