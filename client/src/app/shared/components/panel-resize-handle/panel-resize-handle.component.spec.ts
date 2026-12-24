import { ChangeDetectionStrategy, Component, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { localSettings } from '../../utils/local-settings';
import { PanelSide, PanelWidth } from '../../utils/panel-width';
import { PanelResizeHandleComponent } from './panel-resize-handle.component';

const KEY = 'panel_resize_handle_spec';
const max = signal(400);
const side = signal<PanelSide>('left');

@Component({
  imports: [PanelResizeHandleComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: '<app-panel-resize-handle [panel]="panel" aria-label="Resize" class="w-6" />',
})
class HostComponent {
  readonly panel = new PanelWidth({ storageKey: KEY, defaultWidth: 300, min: 200, max, side });
}

describe('PanelResizeHandleComponent', () => {
  let fixture: ComponentFixture<HostComponent>;
  let handle: HTMLElement;
  const values = () => ['aria-valuemin', 'aria-valuenow', 'aria-valuemax'].map(name => handle.getAttribute(name));
  const fire = (event: Event) => { handle.dispatchEvent(event); fixture.detectChanges(); return event; };
  const key = (name: string) => fire(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }));
  const pointer = (type: string, clientX: number) =>
    fire(new PointerEvent(type, { clientX, pointerId: 1, isPrimary: true, button: 0, bubbles: true, cancelable: true }));

  beforeEach(() => {
    max.set(400); side.set('left');
    fixture = TestBed.createComponent(HostComponent);
    fixture.detectChanges();
    handle = fixture.nativeElement.querySelector('app-panel-resize-handle');
  });
  afterEach(() => { TestBed.resetTestingModule(); localSettings.removeItem(KEY); });

  it('is a named, focusable vertical separator that reports its width and its limits', () => {
    expect(['role', 'tabindex', 'aria-orientation', 'aria-label'].map(name => handle.getAttribute(name)))
      .toEqual(['separator', '0', 'vertical', 'Resize']);
    expect(handle.classList).toContain('w-6');
    expect(values()).toEqual(['200', '300', '400']);
    max.set(280);
    fixture.detectChanges();
    expect(values()).toEqual(['200', '280', '280']);
  });

  it('moves with the arrow keys in the direction of the arrow, on either side', () => {
    expect(key('ArrowRight').defaultPrevented).toBe(true);
    expect(values()[1]).toBe('316');
    side.set('right');
    key('ArrowRight');
    expect(values()[1]).toBe('300');
    key('Home');
    expect(values()[1]).toBe('200');
    key('End');
    expect(values()[1]).toBe('400');
  });

  it('lights up while it is dragged, and Escape or a cancelled pointer brings the first width back', () => {
    for (const cancel of [() => key('Escape'), () => pointer('pointercancel', 180)]) {
      pointer('pointerdown', 100);
      expect(handle.classList).toContain('bg-[var(--mat-sys-primary)]');
      pointer('pointermove', 180);
      cancel();
      expect(handle.classList).not.toContain('bg-[var(--mat-sys-primary)]');
      expect(values()[1]).toBe('300');
      expect(localStorage.getItem(KEY)).toBeNull();
    }
  });

  it('saves the width on release, and a double click brings the default back', () => {
    pointer('pointerdown', 100);
    pointer('pointermove', 180);
    pointer('pointerup', 180);
    expect(values()[1]).toBe('380');
    expect(localStorage.getItem(KEY)).toBe('380');
    fire(new MouseEvent('dblclick', { bubbles: true }));
    expect(values()[1]).toBe('300');
    expect(localStorage.getItem(KEY)).toBeNull();
  });
});
