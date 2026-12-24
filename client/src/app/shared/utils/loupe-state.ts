import { signal } from '@angular/core';
import { isImeOrRepeat, isPageShortcutBlocked } from './keyboard';

/** Shared hover-loupe state (Photo-Mechanic-style Z toggle + zoom level) for the
 *  Scenes and culling contact strips: the two state signals plus a key handler
 *  that flips the loupe unless the key belongs to a field, a chord or something open over the page. */
export function createLoupeState() {
  const loupeActive = signal(false);
  const loupeZoom = signal(3);

  function toggle(event: Event): void {
    if (!(event instanceof KeyboardEvent) || isPageShortcutBlocked(event) || isImeOrRepeat(event)) return;
    event.preventDefault();
    loupeActive.set(!loupeActive());
  }

  return { loupeActive, loupeZoom, toggle };
}
