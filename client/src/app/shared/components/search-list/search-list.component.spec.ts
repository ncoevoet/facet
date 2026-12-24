import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { I18nService } from '../../../core/services/i18n.service';
import { SearchListComponent, SearchListItem } from './search-list.component';

describe('SearchListComponent', () => {
  const items: SearchListItem[] = [
    { label: 'Éditer les tags manuels', icon: 'sell', keys: ['L'] },
    { label: 'Panneau des filtres', keys: ['B'] },
    { label: 'Masquer les rafales' },
  ];
  let fixture: ComponentFixture<SearchListComponent<SearchListItem>>;
  let picked: SearchListItem[];
  let input: HTMLInputElement;
  const options = () => [...fixture.nativeElement.querySelectorAll('[role="option"]')] as HTMLElement[];
  const labels = () => options().map(option => option.querySelector('span')!.textContent);
  const activeOption = () => document.getElementById(input.getAttribute('aria-activedescendant')!);
  const type = (value: string) => {
    input.value = value;
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();
  };
  const press = (key: string, init: KeyboardEventInit = {}) => {
    const event = new KeyboardEvent('keydown', { key, cancelable: true, bubbles: true, ...init });
    input.dispatchEvent(event);
    fixture.detectChanges();
    return event;
  };

  beforeEach(() => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({
      providers: [{ provide: I18nService, useValue: { translations: signal({}), t: (key: string, params?: object) => `${key} ${JSON.stringify(params)}` } }],
    });
    fixture = TestBed.createComponent(SearchListComponent<SearchListItem>);
    fixture.componentRef.setInput('items', items);
    fixture.componentRef.setInput('label', 'Rechercher');
    fixture.componentRef.setInput('emptyLabel', 'Aucun résultat');
    picked = [];
    fixture.componentInstance.picked.subscribe(item => picked.push(item));
    document.body.append(fixture.nativeElement);
    fixture.detectChanges();
    input = fixture.nativeElement.querySelector('input');
  });
  afterEach(() => { fixture.nativeElement.remove(); vi.useRealTimers(); });

  it('names the field and the list, and points the field at the marked line', () => {
    const list = fixture.nativeElement.querySelector('[role="listbox"]') as HTMLElement;
    expect(input.getAttribute('role')).toBe('combobox');
    expect(input.getAttribute('aria-controls')).toBe(list.id);
    expect(list.getAttribute('aria-label')).toBe('Rechercher');
    expect(activeOption()).toBe(options()[0]);
    expect(options().map(option => option.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false']);
    expect(options()[0].querySelector('kbd')?.textContent).toBe('L');
  });

  it('finds every typed word, in any order and without accents', () => {
    type('tags editer');
    expect(labels()).toEqual(['Éditer les tags manuels']);
    type('les');
    expect(labels()).toEqual(['Éditer les tags manuels', 'Masquer les rafales']);
    type('  ');
    expect(labels()).toHaveLength(3);
  });

  it.each([
    ["l'ancien", 'Ouvrir l’ancien album'],
    ['l’ancien', "Ouvrir l'ancien album"],
    ['lʼancien', 'Ouvrir l‘ancien album'],
  ])('finds %s whatever apostrophe the line has', (typed, label) => {
    fixture.componentRef.setInput('items', [{ label }, { label: 'Lancien' }]);
    type(typed);
    expect(labels()).toEqual([label]);
  });

  it('reads out how many lines match once the typing rests, and not on every key', () => {
    const live = fixture.nativeElement.querySelector('[data-testid="result-count"]') as HTMLElement;
    const wait = (ms: number) => { vi.advanceTimersByTime(ms); TestBed.tick(); fixture.detectChanges(); };
    expect(live.getAttribute('aria-live')).toBe('polite');
    type('l');
    wait(300);
    type('le');
    wait(300);
    expect(live.textContent).toBe('');
    type('les');
    wait(1000);
    expect(live.textContent).toBe('shortcuts.results_plural {"count":2}');
    type('rafales');
    wait(1000);
    expect(live.textContent).toBe('shortcuts.results {"count":1}');
    type('zzz');
    wait(1000);
    expect(live.textContent).toBe('');
  });

  it('moves the mark with the arrow keys, round the ends, and picks it with Enter', () => {
    press('ArrowUp');
    expect(activeOption()).toBe(options()[2]);
    press('ArrowDown');
    press('ArrowDown');
    expect(activeOption()).toBe(options()[1]);
    expect(press('Enter').defaultPrevented).toBe(true);
    expect(picked).toEqual([items[1]]);
  });

  it('starts at the first line again when the words change', () => {
    press('ArrowDown');
    type('les');
    expect(activeOption()).toBe(options()[0]);
  });

  it('leaves the other keys to the field, and a held or composing Enter alone', () => {
    expect(press('Home').defaultPrevented).toBe(false);
    press('Enter', { repeat: true });
    press('Enter', { isComposing: true });
    expect(picked).toEqual([]);
  });

  it('says so when nothing matches, and Enter picks nothing', () => {
    type('zzz');
    expect(fixture.nativeElement.querySelector('[role="status"]:not([data-testid])').textContent).toBe('Aucun résultat');
    expect(input.hasAttribute('aria-activedescendant')).toBe(false);
    press('Enter');
    expect(picked).toEqual([]);
  });

  it('picks a clicked line and keeps the focus in the field', () => {
    const down = new MouseEvent('mousedown', { cancelable: true, bubbles: true });
    options()[1].dispatchEvent(down);
    options()[1].click();
    expect(down.defaultPrevented).toBe(true);
    expect(picked).toEqual([items[1]]);
    options()[0].querySelector('kbd')!.click();
    expect(picked).toEqual([items[1], items[0]]);
  });

  it('picks nothing when the click is beside the lines, and Tab does not stop at the list', () => {
    const list = fixture.nativeElement.querySelector('[role="listbox"]') as HTMLElement;
    list.click();
    expect(picked).toEqual([]);
    expect(list.tabIndex).toBe(-1);
  });
});
