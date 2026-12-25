import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { PanelWidth } from '../../utils/panel-width';

/**
 * The divider that resizes a side panel: drag it, or focus it and use the arrow keys, Home and End; a double click
 * brings the default width back. The user places it on the panel's inner edge and names it (`aria-label`) with its
 * own classes and attributes. The lit line fills the content box, so horizontal padding widens the target without
 * widening the line.
 */
@Component({
  selector: 'app-panel-resize-handle',
  template: '',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    role: 'separator',
    tabindex: '0',
    'aria-orientation': 'vertical',
    class: 'absolute inset-y-0 z-10 bg-clip-content cursor-col-resize touch-none focus-visible:bg-[var(--mat-sys-primary)]',
    '[class]': "panel().dragging() ? 'bg-[var(--mat-sys-primary)]' : ''",
    '[attr.aria-valuemin]': 'panel().min',
    '[attr.aria-valuemax]': 'panel().max()',
    '[attr.aria-valuenow]': 'panel().width()',
    '(pointerdown)': 'panel().start($event)',
    '(pointermove)': 'panel().move($event)',
    '(pointerup)': 'panel().finish($event)',
    '(pointercancel)': 'panel().finish($event, true)',
    '(keydown)': 'panel().key($event)',
    '(dblclick)': 'panel().reset()',
  },
})
export class PanelResizeHandleComponent {
  readonly panel = input.required<PanelWidth>();
}
