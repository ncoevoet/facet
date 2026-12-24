/** Runs `during` while a dialog is open over the page, as far as the pages' key handlers can tell: its
 *  container is in the document from the moment it opens, well before it takes the focus. */
export function underDialog(during: () => void): void {
  const dialog = document.body.appendChild(document.createElement('mat-dialog-container'));
  try { during(); } finally { dialog.remove(); }
}
