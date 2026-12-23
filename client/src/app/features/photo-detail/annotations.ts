/**
 * Plugin-written photo annotations (payload v1): the types, the live filter, label
 * placement and the per-source settings remembered by this browser.
 *
 * A plugin (a plate solver, for example) stores its result once; everything
 * here runs client-side on that stored payload, so moving a slider never re-fetches
 * or recomputes on the server. All functions are pure apart from the storage pair.
 */

import { localSettings } from '../../shared/utils/local-settings';

export interface AnnotationGroup {
  id: string;
  label?: string;
  default?: boolean;
}

export interface AnnotationMetric {
  key: string;
  label?: string;
  min: number;
  max: number;
  step?: number;
  default?: number;
  /** ``max``: an item shows while its value is at most the slider; ``min``: at least. */
  direction?: 'max' | 'min';
}

export interface AnnotationScore {
  label?: string;
  min: number;
  max: number;
  default?: number;
}

export type AnnotationPoint = [number, number];

export interface AnnotationItem {
  id: string;
  label: string;
  group: string;
  score?: number;
  shape: 'point' | 'circle' | 'lines';
  x?: number;
  y?: number;
  r?: number;
  segments?: [AnnotationPoint, AnnotationPoint][];
  label_at?: AnnotationPoint;
  values?: Record<string, number>;
  /** Id of the item this one belongs to (a star of an asterism); hidden while that item shows. */
  member_of?: string;
}

export interface AnnotationPayload {
  version: number;
  source?: string;
  title?: string;
  image: { width: number; height: number };
  legend?: string;
  groups?: AnnotationGroup[];
  metrics?: AnnotationMetric[];
  score?: AnnotationScore;
  items: AnnotationItem[];
}

/** What the user chose for one source: group toggles, score and metric thresholds, label options. */
export interface AnnotationSettings {
  groups: Record<string, boolean>;
  score: number | null;
  metrics: Record<string, number>;
  showScores: boolean;
  showMembers: boolean;
}

/** One item as drawn, in the payload's pixel frame (the SVG viewBox). */
export interface DrawnAnnotation {
  id: string;
  shape: AnnotationItem['shape'];
  /** Centre of a marker; the label anchor of a ``lines`` item. */
  x: number;
  y: number;
  r: number;
  /** SVG path data for a ``lines`` item. */
  d: string;
  /** Index into the colour palette, one per group. */
  color: number;
  /** Plain label, or label plus score when "Show scores" is on. */
  text: string;
  /** Label, group, score and values: the hover/focus tooltip. */
  tooltip: string;
  labelX: number;
  labelY: number;
  /** True when the label ends at ``labelX``: it would leave the frame the other way. */
  labelEnd: boolean;
  /** The same for the tooltip, which is longer, also when the label itself was skipped. */
  tooltipX: number;
  tooltipEnd: boolean;
  /** False when the label collided with a higher-scored one: only hover or focus shows it. */
  labelPlaced: boolean;
}

export const ANNOTATION_SETTINGS_KEY = 'facet_annotations:';
export const ANNOTATIONS_ENABLED_KEY = 'facet_annotations_enabled';
/** Label size as a fraction of the frame's longer edge, so it reads the same at any resolution. */
export const ANNOTATION_LABEL_SCALE = 0.013;
/** Smallest marker radius, as a fraction of the longer edge, so a 1-pixel star is still visible. */
export const ANNOTATION_MARKER_SCALE = 0.004;

const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v));
}

/** The payload's own defaults: declared group defaults (an undeclared group is on), slider defaults (a slider without one
 * starts where it lets everything through), labels plain. */
export function defaultAnnotationSettings(p: AnnotationPayload): AnnotationSettings {
  const groups: Record<string, boolean> = {};
  for (const g of p.groups ?? []) groups[g.id] = g.default !== false;
  const metrics: Record<string, number> = {};
  for (const m of p.metrics ?? []) metrics[m.key] = finite(m.default) ? m.default : m.direction === 'min' ? m.min : m.max;
  return {
    groups,
    score: p.score ? (finite(p.score.default) ? p.score.default : p.score.min) : null,
    metrics,
    showScores: false,
    showMembers: false,
  };
}

/**
 * Stored settings laid over the defaults, field by field: anything missing, mistyped
 * or out of range (the plugin narrowed a slider since) falls back to the default,
 * and a group or metric the payload no longer declares is dropped.
 */
export function mergeAnnotationSettings(p: AnnotationPayload, stored: unknown): AnnotationSettings {
  const out = defaultAnnotationSettings(p);
  if (!stored || typeof stored !== 'object') return out;
  const s = stored as Partial<Record<keyof AnnotationSettings, unknown>>;
  const groups = s.groups as Record<string, unknown> | undefined;
  if (groups && typeof groups === 'object') {
    for (const id of Object.keys(out.groups)) if (typeof groups[id] === 'boolean') out.groups[id] = groups[id] as boolean;
  }
  if (p.score && finite(s.score)) out.score = clamp(s.score, p.score.min, p.score.max);
  const metrics = s.metrics as Record<string, unknown> | undefined;
  if (metrics && typeof metrics === 'object') {
    for (const m of p.metrics ?? []) {
      const v = metrics[m.key];
      if (finite(v)) out.metrics[m.key] = clamp(v, m.min, m.max);
    }
  }
  if (typeof s.showScores === 'boolean') out.showScores = s.showScores;
  if (typeof s.showMembers === 'boolean') out.showMembers = s.showMembers;
  return out;
}

/**
 * The items the settings let through: group on, ``score >= slider``, each metric
 * within its slider (an item without that value is not filtered by it), and, unless
 * "Show members" is on, no member of an item that is itself shown.
 */
export function filterAnnotationItems(p: AnnotationPayload, s: AnnotationSettings): AnnotationItem[] {
  const metrics = p.metrics ?? [];
  const passed = p.items.filter((item) => {
    if (s.groups[item.group] === false) return false;
    if (s.score !== null && finite(item.score) && item.score < s.score) return false;
    for (const m of metrics) {
      const v = item.values?.[m.key];
      const limit = s.metrics[m.key];
      if (!finite(v) || !finite(limit)) continue;
      if (m.direction === 'min' ? v < limit : v > limit) return false;
    }
    return true;
  });
  if (s.showMembers) return passed;
  const shown = new Set(passed.map((i) => i.id));
  return passed.filter((i) => !i.member_of || !shown.has(i.member_of));
}

function fmt(v: number): string {
  return Number.isInteger(v) ? String(v) : String(Math.round(v * 100) / 100);
}

/** ``Uranus · Planets · Confidence 100 · mag 5.6``: the label, its group, the score, then each value. */
export function annotationTooltip(item: AnnotationItem, p: AnnotationPayload, scoreLabel: string): string {
  const parts = [item.label];
  const group = p.groups?.find((g) => g.id === item.group)?.label || item.group;
  if (group) parts.push(group);
  if (finite(item.score)) parts.push(`${p.score?.label || scoreLabel} ${fmt(item.score)}`);
  for (const [k, v] of Object.entries(item.values ?? {})) if (finite(v)) parts.push(`${k} ${fmt(v)}`);
  return parts.join(' · ');
}

const markerRadius = (item: AnnotationItem, marker: number) =>
  item.shape === 'circle' ? item.r! : Math.max(item.r ?? 0, marker);

/** The point a label belongs to: the marker's centre, or ``label_at`` / the first segment's middle. */
function anchorPoint(item: AnnotationItem): [number, number] {
  if (item.shape !== 'lines') return [item.x!, item.y!];
  if (item.label_at) return item.label_at;
  const [[x1, y1], [x2, y2]] = item.segments![0];
  return [(x1 + x2) / 2, (y1 + y2) / 2];
}

/**
 * Where a text of this width goes: right of a marker, or centred on a figure's anchor. When it
 * would leave the frame there and the left has more room, it ends on the left instead.
 */
function placeText(item: AnnotationItem, marker: number, fontSize: number, width: number, frame: number) {
  const [x] = anchorPoint(item);
  const lines = item.shape === 'lines';
  const gap = markerRadius(item, marker) + fontSize * 0.3;
  const start = lines ? Math.max(0, x - width / 2) : x + gap;
  const end = Math.min(frame, lines ? x + width / 2 : x - gap);
  const flip = start + width > frame && end > frame - start;
  return flip ? { x: end, end: true, left: end - width } : { x: start, end: false, left: start };
}

/** Rough text width: enough to keep two labels from overprinting, no font metrics needed. */
export function estimateLabelWidth(text: string, fontSize: number): number {
  return text.length * fontSize * 0.58;
}

interface Box { x1: number; y1: number; x2: number; y2: number }

const overlaps = (a: Box, b: Box) => a.x1 < b.x2 && b.x1 < a.x2 && a.y1 < b.y2 && b.y1 < a.y2;

/**
 * Turn the filtered items into drawable ones and place their labels: highest score
 * first, and a label that would overlap one already placed is skipped (its marker
 * still draws, and hovering or focusing it shows the tooltip). Larger discs come
 * first, so within one source they never take the pointer from a smaller one. Each
 * source is its own SVG, so a later source can still cover an earlier one.
 */
export function layoutAnnotations(
  items: AnnotationItem[], p: AnnotationPayload, s: AnnotationSettings, groupOrder: string[], scoreLabel: string,
): DrawnAnnotation[] {
  const edge = Math.max(p.image.width, p.image.height);
  const fontSize = edge * ANNOTATION_LABEL_SCALE;
  const marker = edge * ANNOTATION_MARKER_SCALE;
  const place = (item: AnnotationItem, text: string) =>
    placeText(item, marker, fontSize, estimateLabelWidth(text, fontSize), p.image.width);
  const placed: Box[] = [];
  const byScore = [...items].sort((a, b) => (b.score ?? -Infinity) - (a.score ?? -Infinity));
  const labels = new Map<AnnotationItem, { x: number; y: number; end: boolean; placed: boolean }>();
  const textOf = (item: AnnotationItem) =>
    s.showScores && finite(item.score) ? `${item.label} ${fmt(item.score)}` : item.label;
  for (const item of byScore) {
    const text = textOf(item);
    const { x, end, left } = place(item, text);
    const y = anchorPoint(item)[1] + (item.shape === 'lines' ? 0 : fontSize * 0.35);
    const box = { x1: left, y1: y - fontSize, x2: left + estimateLabelWidth(text, fontSize), y2: y + fontSize * 0.25 };
    const free = !placed.some((b) => overlaps(b, box));
    if (free) placed.push(box);
    labels.set(item, { x, y, end, placed: free });
  }
  const drawn = items.map((item) => {
    const label = labels.get(item)!;
    const group = groupOrder.indexOf(item.group);
    const tooltip = annotationTooltip(item, p, scoreLabel);
    const tip = place(item, tooltip);
    const [x, y] = anchorPoint(item);
    return {
      id: item.id,
      shape: item.shape,
      x,
      y,
      r: markerRadius(item, marker),
      d: item.shape === 'lines'
        ? item.segments!.map(([[x1, y1], [x2, y2]]) => `M${x1} ${y1}L${x2} ${y2}`).join('')
        : '',
      color: group < 0 ? 0 : group,
      text: textOf(item),
      tooltip,
      labelX: label.x,
      labelY: label.y,
      labelEnd: label.end,
      tooltipX: tip.x,
      tooltipEnd: tip.end,
      labelPlaced: label.placed,
    };
  });
  // Only a line figure's strokes take the pointer, so its size does not count.
  const disc = (d: DrawnAnnotation) => d.shape === 'lines' ? 0 : d.r;
  return drawn.sort((a, b) => disc(b) - disc(a));
}

/** An item with the geometry its shape needs; the server checks this too, but one bad item must not break the page. */
export function isDrawableItem(item: AnnotationItem): boolean {
  if (item?.shape === 'lines') {
    return Array.isArray(item.segments) && item.segments.length > 0
      && item.segments.every((s) => s?.length === 2 && s.every((point) => point?.length === 2 && point.every(finite)));
  }
  return finite(item?.x) && finite(item.y) && (item.shape === 'circle' ? finite(item.r) : item.shape === 'point');
}

/** How far the payload's frame may differ from the photo's aspect ratio: a RAW and its preview are cropped a little differently. */
const ASPECT_TOLERANCE = 0.02;

/** Whether the payload was made for a picture of this width / height; true while the photo's size is unknown. */
export function fitsPhoto(p: AnnotationPayload, photoRatio: number | null): boolean {
  return !photoRatio || Math.abs(p.image.width / p.image.height / photoRatio - 1) <= ASPECT_TOLERANCE;
}

/** A payload the layer can draw: version 1, a positive image frame and an item list. */
export function isDrawablePayload(p: unknown): p is AnnotationPayload {
  const v = p as AnnotationPayload | null;
  return !!v && v.version === 1 && Array.isArray(v.items) && !!v.image
    && finite(v.image.width) && v.image.width > 0 && finite(v.image.height) && v.image.height > 0;
}

type SettingsStore = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

/** This browser's settings for ``source``, merged over the payload's defaults. */
export function readAnnotationSettings(source: string, p: AnnotationPayload, store: SettingsStore = localSettings): AnnotationSettings {
  try {
    const raw = store.getItem(ANNOTATION_SETTINGS_KEY + source);
    return mergeAnnotationSettings(p, raw ? JSON.parse(raw) : null);
  } catch {
    return defaultAnnotationSettings(p);
  }
}

/** The stored settings object, or an empty one when nothing readable is stored. */
function storedObject(raw: string | null): Partial<AnnotationSettings> {
  try {
    const value: unknown = JSON.parse(raw || '{}');
    return value && typeof value === 'object' ? value : {};
  } catch {
    return {};
  }
}

/** ``change`` laid over ``base``; groups and metrics are merged entry by entry. */
export function applySettingsChange<T extends Partial<AnnotationSettings>>(base: T, change: Partial<AnnotationSettings>): T {
  const next: T = { ...base, ...change };
  if (change.groups) next.groups = { ...base.groups, ...change.groups };
  if (change.metrics) next.metrics = { ...base.metrics, ...change.metrics };
  return next;
}

/**
 * Merge one change into what this browser stored for ``source``. Only the changed values are
 * written: the open photo may lack a group or metric another photo of that plugin has, and
 * the choice made there must survive.
 */
export function writeAnnotationSettings(source: string, change: Partial<AnnotationSettings>, store: SettingsStore = localSettings): void {
  const key = ANNOTATION_SETTINGS_KEY + source;
  store.setItem(key, JSON.stringify(applySettingsChange(storedObject(store.getItem(key)), change)));
}

/** Forget this browser's choices for ``source``. */
export function clearAnnotationSettings(source: string, store: SettingsStore = localSettings): void {
  store.removeItem(ANNOTATION_SETTINGS_KEY + source);
}

export function readAnnotationsEnabled(store: SettingsStore = localSettings): boolean {
  return store.getItem(ANNOTATIONS_ENABLED_KEY) === '1';
}

export function writeAnnotationsEnabled(on: boolean, store: SettingsStore = localSettings): void {
  store.setItem(ANNOTATIONS_ENABLED_KEY, on ? '1' : '0');
}
