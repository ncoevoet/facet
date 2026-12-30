import { Pipe, PipeTransform, inject } from '@angular/core';
import { I18nService } from '../../core/services/i18n.service';
import { I18N } from '../../core/i18n/keys';
import { SEQUENCE_KIND_ICONS } from '../../shared/pipes/sequence-kind.pipe';
import type { ComparisonStats } from '../../core/api/types';
import type { CullSuggestion } from '../../core/agent/assistant-cull-plan.service';
import { parseScopeDate } from './culling-date-range';
import { formatDisplayDate } from '../../shared/utils/date-format';

/** Backend-supplied machine reason key + optional value for why a photo ranks lower. */
export interface CullReason {
  key: string;
  value: number | null;
}

/** A single photo within a burst/similar culling group. */
export interface CullingPhoto {
  preview_revision?: string | null;
  path: string;
  filename: string;
  aggregate: number | null;
  aesthetic: number | null;
  tech_sharpness: number | null;
  is_blink: number | null;
  is_burst_lead: number | null;
  date_taken: string | null;
  burst_score: number;
  eyes_open_score?: number | null;
  expression_score?: number | null;
  cull_reason?: CullReason;
  /** The viewing user's own state (per-user in multi-user mode), 0/1 straight from SQLite. */
  is_rejected?: number | null;
  is_kept?: number | null;
  is_favorite?: number | null;
  star_rating?: number | null;
  /** Set when the frame belongs to a deliberate multi-frame sequence ('bracket'). */
  sequence_kind?: string | null;
  /** Stops away from that sequence's base exposure; 0 on the base frame itself. */
  sequence_ev_offset?: number | null;
  /** A manual correction to the set: 'suppressed' ("not a panorama") or the
   *  kind it was forced to. Set for as long as the correction stands. */
  sequence_override?: string | null;
  /** Whether that correction is still waiting on a detection run. */
  sequence_override_pending?: number | null;
}

/** A single detected face within a photo (from POST /api/culling-group/faces). */
export interface CullingFace {
  id: number;
  face_index: number;
  confidence?: number | null;
  eyes_open_score?: number | null;
  smile_score?: number | null;
  expression_score?: number | null;
  is_blink?: boolean;
}

/** Server-side face-signal cutoffs (scoring_config face_detection), returned by
 *  POST /api/culling-group/faces so the client never hardcodes them. */
export interface FaceThresholds {
  eyes_closed_max: number;
  poor_expression_min: number;
}

/** A single photo's subject close-up within a culling group
 *  (from POST /api/culling-group/subjects). One subject per photo. */
export interface CullingSubject {
  path: string;
  has_subject: boolean;
  /** Base64 data URI of the thumbnail cropped to the subject box, or null. */
  crop: string | null;
  subject_sharpness: number | null;
  subject_prominence: number | null;
  crop_sharpness: number | null;
  /** Group-normalized 0..10 sharpness (sharpest crop reads 10). */
  crop_sharpness_score: number | null;
}

/** The group types the culling feed serves; the one list the type, the toolbar's granularity values and their checks share. */
export const CULLING_GROUP_TYPES = ['burst', 'similar', 'lookalike', 'scene', 'bracket', 'panorama', 'hdr_panorama'] as const;
export type CullingGroupType = typeof CULLING_GROUP_TYPES[number];

/** What the assistant's plan says about one group (rows of `POST /culling/plan`). */
export interface CullingGroupPlan {
  /** 1-based position in the whole plan. */
  number: number;
  keep_paths: string[];
  /** `{key, params}` of a `culling.group_reason.*` translation, or null. */
  group_reason: { key: string; params: Record<string, string | number> } | null;
}

/** Why two photos were paired in the look-alikes view; null means the signal was unavailable. */
export interface LookalikeEvidence {
  visual: number;
  hash: number | null;
  seconds_apart: number | null;
  same_camera: boolean | null;
  /** The photo already decided in an earlier review, when exactly one of the pair is. */
  earlier_keeper: string | null;
}

/** A burst, similar, scene, bracket or panorama group surfaced for culling. */
export interface CullingGroup {
  group_id: number;
  type: CullingGroupType | 'duplicate';
  suggestionKey?: string;
  reason: string;
  /** Similar groups only: the threshold the group was formed at. */
  similarity_percent?: number | null;
  /** Look-alike pairs only: the evidence for pairing these two photos (0-1 similarities). */
  lookalike?: LookalikeEvidence;
  photos: CullingPhoto[];
  best_path: string;
  count: number;
  category?: string | null;
  /** Set only when EVERY frame belongs to one sequence, so the group is not a set
   *  of competing takes to choose between. */
  sequence_kind?: string | null;
  /** Scene-only: capture-time window + dominant narrative moment (group_by=scene). */
  start?: string | null;
  end?: string | null;
  moment?: string | null;
  moment_confidence?: number | null;
  /** Present only on the rows of the assistant's plan. */
  plan?: CullingGroupPlan;
}

/** Identity of a group across the feed: ids collide between types (burst 5 and similar 5), so the pair is the key. */
export function cullingGroupKey(group: Pick<CullingGroup, 'group_id' | 'type'>): string {
  return `${group.group_id}_${group.type}`;
}

@Pipe({ name: 'cullGroupKey' })
export class CullGroupKeyPipe implements PipeTransform {
  transform(group: Pick<CullingGroup, 'group_id' | 'type'>): string {
    return cullingGroupKey(group);
  }
}

/** Translation key plus params of a plan group's reason chip, or null when the group has none. */
@Pipe({ name: 'cullPlanGroupReason' })
export class CullPlanGroupReasonPipe implements PipeTransform {
  transform(group: CullingGroup): { key: string; params: Record<string, string | number> } | null {
    const reason = group.plan?.group_reason;
    return reason ? { key: `culling.group_reason.${reason.key}`, params: reason.params } : null;
  }
}

/** How many of a plan group's photos the plan rejects: those not in `plan.keep_paths`, never negative. */
@Pipe({ name: 'planRejectCount' })
export class PlanRejectCountPipe implements PipeTransform {
  transform(group: CullingGroup): number {
    const keep = new Set(group.plan?.keep_paths ?? []);
    return group.photos.filter(p => !keep.has(p.path)).length;
  }
}

/** Whether a photo's current keep state differs from what the plan suggested. */
@Pipe({ name: 'planDiffers' })
export class PlanDiffersPipe implements PipeTransform {
  transform(path: string, group: CullingGroup, selectionsMap: Map<string, Set<string>>): boolean {
    const plan = group.plan;
    const kept = selectionsMap.get(cullingGroupKey(group));
    if (!plan || !kept) return false;
    return kept.has(path) !== plan.keep_paths.includes(path);
  }
}

/**
 * The assistant's suggestion for a photo, while there is something to accept: null without a plan, without
 * a suggestion, in a group no decision can change any more (`closedKeys`), or once the photo already sits
 * in the suggested state. Derived on every read, so flipping the photo back brings the badge back.
 */
@Pipe({ name: 'planSuggestion' })
export class PlanSuggestionPipe implements PipeTransform {
  transform(
    path: string,
    group: CullingGroup,
    selectionsMap: Map<string, Set<string>>,
    suggestions: ReadonlyMap<string, CullSuggestion>,
    closedKeys: ReadonlySet<string>,
  ): CullSuggestion | null {
    const suggestion = suggestions.get(path);
    if (!suggestion || !group.plan) return null;
    const key = cullingGroupKey(group);
    if (closedKeys.has(key)) return null;
    const kept = selectionsMap.get(key)?.has(path) ?? false;
    return kept === (suggestion.action === 'keep') ? null : suggestion;
  }
}

/** Whether the photo's current state is the assistant's suggestion and not what the plan chose: the user took it. */
@Pipe({ name: 'planAccepted' })
export class PlanAcceptedPipe implements PipeTransform {
  transform(
    path: string,
    group: CullingGroup,
    selectionsMap: Map<string, Set<string>>,
    suggestions: ReadonlyMap<string, CullSuggestion>,
  ): boolean {
    const suggestion = suggestions.get(path);
    const plan = group.plan;
    const kept = selectionsMap.get(cullingGroupKey(group));
    if (!suggestion || !plan || !kept) return false;
    const wantsKept = suggestion.action === 'keep';
    return kept.has(path) === wantsKept && plan.keep_paths.includes(path) !== wantsKept;
  }
}

/** The assistant's note on a group: that of the first photo (display order) carrying one. */
@Pipe({ name: 'planGroupNote' })
export class PlanGroupNotePipe implements PipeTransform {
  transform(group: CullingGroup, notes: ReadonlyMap<string, string>): string | null {
    for (const photo of group.photos) {
      const note = notes.get(photo.path);
      if (note) return note;
    }
    return null;
  }
}

/** Render a bracket frame's exposure offset as a signed badge ("+2 EV", "0 EV").
 *  The sign is the whole point -- it says which rung of the ladder a frame is. */
@Pipe({ name: 'evOffset' })
export class EvOffsetPipe implements PipeTransform {
  transform(stops: number | null | undefined): string {
    if (stops === null || stops === undefined || Number.isNaN(stops)) return '';
    const rounded = Math.round(stops * 10) / 10;
    const sign = rounded > 0 ? '+' : rounded < 0 ? '−' : '';
    return `${sign}${Math.abs(rounded)} EV`;
  }
}

@Pipe({ name: 'isKept' })
export class IsKeptPipe implements PipeTransform {
  transform(path: string, selectionsMap: Map<string, Set<string>>, groupKey: string): boolean {
    const kept = selectionsMap.get(groupKey);
    return kept?.has(path) ?? false;
  }
}

@Pipe({ name: 'isDecided' })
export class IsDecidedPipe implements PipeTransform {
  transform(path: string, selectionsMap: Map<string, Set<string>>, groupKey: string, touched = false): boolean {
    const kept = selectionsMap.get(groupKey);
    return kept !== undefined && (kept.size > 0 || touched) && !kept.has(path);
  }
}

@Pipe({ name: 'isConfirmed' })
export class IsConfirmedPipe implements PipeTransform {
  transform(group: CullingGroup, confirmedGroups: Set<string>): boolean {
    return confirmedGroups.has(cullingGroupKey(group));
  }
}

@Pipe({ name: 'isPassing' })
export class IsPassingPipe implements PipeTransform {
  transform(group: CullingGroup, passingGroups: Map<string, number>): boolean {
    return passingGroups.has(cullingGroupKey(group));
  }
}

@Pipe({ name: 'passCountdown' })
export class PassCountdownPipe implements PipeTransform {
  transform(group: CullingGroup, passingGroups: Map<string, number>): number {
    return passingGroups.get(cullingGroupKey(group)) ?? 0;
  }
}

/** Translate a backend cull-reason code into a localized, human-readable label. */
@Pipe({ name: 'cullReason', pure: false })
export class CullReasonPipe implements PipeTransform {
  private readonly i18n = inject(I18nService);

  transform(reason: CullReason | null | undefined): string {
    if (!reason?.key) return '';
    const vars = reason.value != null ? { value: reason.value } : undefined;
    return this.i18n.t(`culling.reason.${reason.key}`, vars);
  }
}

/** Look up the loaded faces for a photo path from the face map. */
@Pipe({ name: 'facesForPath' })
export class FacesForPathPipe implements PipeTransform {
  transform(path: string, faceMap: Map<string, CullingFace[]>): CullingFace[] {
    return faceMap.get(path) ?? [];
  }
}

/** Look up the loaded subject close-up for a photo path from the subject map. */
@Pipe({ name: 'subjectForPath' })
export class SubjectForPathPipe implements PipeTransform {
  transform(path: string, subjectMap: Map<string, CullingSubject>): CullingSubject | null {
    return subjectMap.get(path) ?? null;
  }
}

/** The only coordinate space the key-subject endpoints answer in: every box is
 *  [x0, y0, x1, y1] in fractions of the FULL frame, origin top-left — never of
 *  the thumbnail on screen, and never pixels. Multiply by the rendered size. */
export const KEY_SUBJECT_COORDINATE_SPACE = 'normalized_frame_xyxy';

/** Who / what a photo is about, resolved server-side from its faces and its
 *  persisted saliency box (GET /api/photo/key_subject,
 *  POST /api/photos/key_subjects). Every requested path comes back, an
 *  unknown or invisible one as `kind: 'none'`. */
export interface KeySubject {
  path: string;
  /** 'person' = a detected face won; 'subject' = the BiRefNet saliency box;
   *  'none' = neither, so there is nothing to zoom at or badge. */
  kind: 'person' | 'subject' | 'none';
  /** Always KEY_SUBJECT_COORDINATE_SPACE. */
  coordinate_space: string;
  /** The frame the fractions were measured against — NOT the size on screen. */
  image_width: number | null;
  image_height: number | null;
  bbox: [number, number, number, number] | null;
  /** [cx, cy] centre of bbox, same space: the zoom target. Null for 'none'. */
  center: [number, number] | null;
  area_ratio: number | null;
  centrality: number | null;
  /** Face ranking score, 0..1. Null for kind 'subject'. */
  score: number | null;
  /** Matches CullingFace.id — how the key-person badge finds its face. */
  face_id: number | null;
  face_index: number | null;
  /** Null for an unassigned OR hidden cluster; a null person_name also means
   *  "do not badge", since there is no name to show. */
  person_id: number | null;
  person_name: string | null;
  /** Only filled for kind 'subject' — they grade the saliency box, not a face. */
  subject_sharpness: number | null;
  subject_prominence: number | null;
  subject_placement: number | null;
  bg_separation: number | null;
}

/** Look up the resolved key subject for a photo path from the key-subject map. */
@Pipe({ name: 'keySubjectForPath' })
export class KeySubjectForPathPipe implements PipeTransform {
  transform(path: string, keySubjectMap: Map<string, KeySubject>): KeySubject | null {
    return keySubjectMap.get(path) ?? null;
  }
}

/** True when this face crop is the one the photo's key subject resolved to. */
@Pipe({ name: 'isKeyFace' })
export class IsKeyFacePipe implements PipeTransform {
  transform(face: CullingFace, key: KeySubject | null): boolean {
    return !!key && key.kind === 'person' && key.face_id === face.id;
  }
}

/** Tailwind ring color for a subject crop, ranking by the group-normalized
 *  sharpness score: green = sharpest tier, amber = mid, red = softest. */
@Pipe({ name: 'subjectRingClass' })
export class SubjectRingClassPipe implements PipeTransform {
  transform(subject: CullingSubject): string {
    const score = subject.crop_sharpness_score;
    if (score == null) return 'ring-white/20';
    if (score >= 8) return 'ring-green-500';
    if (score >= 5) return 'ring-amber-500';
    return 'ring-red-500';
  }
}

/**
 * Comparisons still needed in a category before weight optimization unlocks.
 * Returns 0 (falsy) once the threshold is met, so the template's `@else` branch
 * renders the "ready" state.
 */
@Pipe({ name: 'weightRemaining' })
export class WeightRemainingPipe implements PipeTransform {
  /** Mirrors scoring_config viewer.comparison_mode.min_comparisons_for_optimization. */
  private static readonly DEFAULT_THRESHOLD = 50;

  transform(category: string | null | undefined, stats: ComparisonStats | null): number {
    if (!category || !stats) return 0;
    const threshold = stats.min_comparisons_for_optimization ?? WeightRemainingPipe.DEFAULT_THRESHOLD;
    const count = stats.category_breakdown?.find(c => c.category === category)?.count ?? 0;
    return Math.max(0, threshold - count);
  }
}

/** True when a single face has a poor (wide-open) expression worth flagging.
 *  The cutoff comes from the server's `thresholds` object (config-driven). */
@Pipe({ name: 'facePoorExpression' })
export class FacePoorExpressionPipe implements PipeTransform {
  transform(face: CullingFace, thresholds: FaceThresholds | null): boolean {
    const expr = face.expression_score;
    return thresholds != null && expr != null && expr < thresholds.poor_expression_min;
  }
}

/** Tailwind ring color for a face crop: red = eyes closed, orange = poor smile,
 *  green = both signals fine, neutral when signals or thresholds are missing. */
@Pipe({ name: 'faceRingClass' })
export class FaceRingClassPipe implements PipeTransform {
  transform(face: CullingFace, thresholds: FaceThresholds | null): string {
    if (!thresholds) return 'ring-white/20';
    if (face.eyes_open_score != null && face.eyes_open_score <= thresholds.eyes_closed_max) {
      return 'ring-red-500';
    }
    if (face.smile_score != null && face.smile_score < thresholds.poor_expression_min) {
      return 'ring-orange-500';
    }
    if (face.eyes_open_score == null && face.smile_score == null) return 'ring-white/20';
    return 'ring-green-500';
  }
}

/** True when the live face-panel sliders are active and this face is NOT below
 *  either chosen value — such faces render dimmed so the below-threshold ones
 *  stand out. Slider value 0 = filter off. */
@Pipe({ name: 'faceDimmed' })
export class FaceDimmedPipe implements PipeTransform {
  transform(face: CullingFace, eyesMin: number, smileMin: number): boolean {
    if (eyesMin <= 0 && smileMin <= 0) return false;
    const belowEyes = eyesMin > 0 && face.eyes_open_score != null && face.eyes_open_score < eyesMin;
    const belowSmile = smileMin > 0 && face.smile_score != null && face.smile_score < smileMin;
    return !belowEyes && !belowSmile;
  }
}

/** Map a culling sort mode to its Material icon (per-item + trigger). */
@Pipe({ name: 'sortIcon' })
export class SortIconPipe implements PipeTransform {
  private static readonly ICONS: Record<string, string> = {
    easiest: 'bolt',
    redundant: 'content_copy',
    best: 'star',
    recent: 'schedule',
    needs_comparisons: 'compare_arrows',
    chronological: 'history',
  };

  transform(mode: string): string {
    return SortIconPipe.ICONS[mode] ?? 'sort';
  }
}

/** Map a content category to its Material icon, with a generic fallback for
 *  values outside the known vocabulary. */
@Pipe({ name: 'categoryIcon' })
export class CategoryIconPipe implements PipeTransform {
  private static readonly ICONS: Record<string, string> = {
    portrait: 'person',
    portrait_bw: 'filter_b_and_w',
    group_portrait: 'groups',
    human_others: 'people',
    silhouette: 'contrast',
    candid: 'mood',
    art: 'palette',
    abstract: 'blur_on',
    macro: 'zoom_in',
    astro: 'nights_stay',
    street: 'directions_walk',
    aerial: 'flight',
    concert: 'music_note',
    night: 'dark_mode',
    wildlife: 'pets',
    architecture: 'apartment',
    urban: 'location_city',
    food: 'restaurant',
    landscape: 'landscape',
    sports: 'sports_soccer',
    vehicle: 'directions_car',
    travel: 'luggage',
    fashion: 'checkroom',
    long_exposure: 'shutter_speed',
    cinematic: 'movie',
    vintage: 'filter_vintage',
    dramatic: 'flare',
    monochrome: 'tonality',
    weather: 'cloud',
    golden_hour: 'wb_twilight',
    blue_hour: 'bedtime',
    product: 'inventory_2',
    minimalist: 'crop_din',
    default: 'image',
  };

  transform(category: string | null | undefined): string {
    return (category && CategoryIconPipe.ICONS[category]) || 'category';
  }
}

/** Map a genre culling profile id to its Material icon; the shipped presets get
 *  a distinct icon, config-defined custom profiles fall back to the theatre mask. */
@Pipe({ name: 'cullProfileIcon' })
export class CullProfileIconPipe implements PipeTransform {
  private static readonly ICONS: Record<string, string> = {
    balanced: 'balance',
    wedding: 'favorite',
    sports: 'directions_run',
    concert: 'music_note',
    wildlife: 'pets',
  };

  transform(profileId: string | null | undefined): string {
    return (profileId && CullProfileIconPipe.ICONS[profileId]) || 'theaters';
  }
}

/** Map a culling granularity / group kind to its Material icon. */
@Pipe({ name: 'cullGroupIcon' })
export class CullGroupIconPipe implements PipeTransform {
  private static readonly ICONS: Record<string, string> = {
    all: 'dashboard',
    burst: 'burst_mode',
    duplicate: 'content_copy',
    similar: 'filter_none',
    lookalike: 'difference',
    scene: 'movie_filter',
    ...SEQUENCE_KIND_ICONS,
  };

  transform(kind: string): string {
    return Object.hasOwn(CullGroupIconPipe.ICONS, kind) ? CullGroupIconPipe.ICONS[kind] : 'dashboard';
  }
}

/** Map a culling group kind to its localized name key (for tooltips / labels). */
@Pipe({ name: 'cullGroupLabel' })
export class CullGroupLabelPipe implements PipeTransform {
  private static readonly KEYS: Record<string, string> = {
    all: 'culling.group_by.all',
    burst: 'culling.group_by.bursts',
    duplicate: 'stacks.suggestion_duplicate',
    similar: 'culling.group_by.similar',
    lookalike: 'culling.group_by.lookalikes',
    scene: 'culling.group_by.scenes',
    bracket: 'culling.group_by.brackets',
    panorama: 'culling.group_by.panoramas',
    hdr_panorama: 'culling.group_by.hdr_panoramas',
  };

  transform(kind: string): string {
    return Object.hasOwn(CullGroupLabelPipe.KEYS, kind) ? CullGroupLabelPipe.KEYS[kind] : '';
  }
}

/**
 * A group's manual correction, or '' when it carries none.
 *
 * Read off the frames rather than stored on the group: the correction lives
 * per-photo in `photo_sequence_overrides`, and a set is only ever corrected
 * whole, so the first frame carrying one speaks for the group.
 */
@Pipe({ name: 'groupOverride' })
export class GroupOverridePipe implements PipeTransform {
  transform(group: CullingGroup): string {
    return group.photos.find(p => p.sequence_override)?.sequence_override ?? '';
  }
}

/** The frame that stands for a set: the base exposure of a bracket, else the first frame. */
@Pipe({ name: 'setFrame' })
export class SetFramePipe implements PipeTransform {
  transform(group: CullingGroup): CullingPhoto | undefined {
    return group.photos.find(photo => photo.sequence_ev_offset === 0) ?? group.photos[0];
  }
}

/**
 * A group's correction that the detector has not applied yet, or ''.
 *
 * Distinct from `groupOverride`: the correction stays stored once applied, so
 * only this one may drive anything that says "pending".
 */
@Pipe({ name: 'groupOverridePending' })
export class GroupOverridePendingPipe implements PipeTransform {
  transform(group: CullingGroup): string {
    const photo = group.photos.find(p => p.sequence_override && p.sequence_override_pending);
    return photo?.sequence_override ?? '';
  }
}

/**
 * Whether the "Mark as bracket" trigger belongs on a group.
 *
 * `!group.sequence_kind` alone is also true for a MIXED group -- one that
 * contains some, but not all, frames of a bracket/panorama the detector
 * already named (`group.sequence_kind` is only set when EVERY frame shares
 * one sequence). Offering "mark as bracket" there would let the user fold an
 * already-classified frame into a second, competing set. Gate on no photo in
 * the group carrying a `sequence_kind` at all.
 */
@Pipe({ name: 'canMarkBracket' })
export class CanMarkBracketPipe implements PipeTransform {
  transform(group: CullingGroup): boolean {
    return !group.sequence_kind && group.photos.every(p => !p.sequence_kind);
  }
}

/** Whether the darkroom's Stack action applies: two or more frames, none of them part of a
 *  bracket or panorama set (the per-frame rule Suggested stacks applies). */
export function canStackGroup(group: CullingGroup): boolean {
  return group.photos.length > 1 && group.photos.every(p => !p.sequence_kind);
}

@Pipe({ name: 'canStackGroup' })
export class CanStackGroupPipe implements PipeTransform {
  transform(group: CullingGroup): boolean { return canStackGroup(group); }
}

/** A configured darktable style for the edited-look cull preview. */
export interface CullStyle {
  name: string;
  label_key: string;
}

/** Build the cull-preview endpoint URL for a photo rendered through a darktable style. */
export function cullPreviewUrl(path: string, style: string): string {
  const params = new URLSearchParams({ path, style });
  return `/api/photo/cull_preview?${params}`;
}

// --- Darkroom overlays: focus peaking + composition grid ---

/** Natural pixel size of a displayed frame. */
export interface FrameSize {
  w: number;
  h: number;
}

/** Composition grid states, in the order the toggle cycles them. */
export type GridMode = '' | 'thirds' | 'golden';
export const GRID_MODES: readonly GridMode[] = ['', 'thirds', 'golden'];

/** Where each grid draws its lines, as SVG percentage lengths so the same list
 *  serves both axes whatever viewBox the frame ends up with. */
const GRID_LINES: Record<string, string[]> = {
  thirds: ['33.333%', '66.667%'],
  golden: ['38.197%', '61.803%'],
};

/** Working-canvas pixel budget for the edge map: a 2 MP convolution stays under
 *  a frame's worth of latency. */
const PEAKING_MAX_PIXELS = 2_000_000;
/** Fit view is measured at 640 px, the thumbnail size the thresholds below were
 *  tuned on; the 1920 px frame would paint well under half the red. A tuning
 *  constant with its own literal: it must not follow the stored thumbnail edge. */
export const PEAKING_FIT_EDGE = 640;
/** Absolute gradient floor, on the 0-255 Sobel scale: what counts as "in focus"
 *  at all. It is the primary threshold, and being absolute it is the only reason
 *  two frames of the same subject can be compared by how much red each shows. */
const PEAKING_MIN_EDGE = 24;
/** Share of the frame the paint may cover before the floor is raised. A relief
 *  valve for frames that are edge everywhere (noise, foliage, fabric), never the
 *  driver: measured on library frames at this working size, a sharp frame paints
 *  2-3% and its defocused copy 0.3%, so the cap does not engage and coverage is
 *  a purely absolute -- therefore comparable -- reading of in-focus detail. */
const PEAKING_MAX_COVERAGE = 0.15;
const PEAKING_COLOR = [255, 32, 32] as const;
const PEAKING_HISTOGRAM_BINS = 256;

/**
 * The gradient field of one frame: the per-pixel magnitudes a threshold is
 * applied to, and the distribution a threshold is chosen from.
 *
 * Separated from the painting so a compare pair can pool its distributions
 * before either frame is painted — the two frames of a burst must be judged
 * against one ruler, not each against its own.
 */
export interface PeakingField {
  magnitude: Float32Array;
  histogram: Uint32Array;
  /** Pixels the 3x3 window actually visits: what coverage is measured over. */
  area: number;
}

/** A 3x3 Sobel over luma. Pure over pixel data — the canvas work lives in
 *  ``computePeakingOverlay`` — so the decisions built on it are testable
 *  without a rendering surface. */
export function peakingGradientField(
  pixels: Uint8ClampedArray, width: number, height: number,
): PeakingField {
  const magnitude = new Float32Array(width * height);
  const histogram = new Uint32Array(PEAKING_HISTOGRAM_BINS);
  if (width < 3 || height < 3) return { magnitude, histogram, area: 0 };

  const luma = new Float32Array(width * height);
  for (let i = 0; i < luma.length; i++) {
    const p = i * 4;
    luma[i] = 0.299 * pixels[p] + 0.587 * pixels[p + 1] + 0.114 * pixels[p + 2];
  }

  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const i = y * width + x;
      const tl = luma[i - width - 1], t = luma[i - width], tr = luma[i - width + 1];
      const l = luma[i - 1], r = luma[i + 1];
      const bl = luma[i + width - 1], b = luma[i + width], br = luma[i + width + 1];
      const gx = (tr + 2 * r + br) - (tl + 2 * l + bl);
      const gy = (bl + 2 * b + br) - (tl + 2 * t + tr);
      const mag = Math.min(255, Math.hypot(gx, gy) / 4);
      magnitude[i] = mag;
      histogram[Math.round(mag)] += 1;
    }
  }
  return { magnitude, histogram, area: (width - 2) * (height - 2) };
}

/**
 * The one gradient threshold the given frames are painted at.
 *
 * The floor is absolute, so how much red a frame carries stays a reading of its
 * own in-focus detail. Above it, the cap is the relief valve for frames that are
 * edge everywhere — and it is applied to the frames *pooled*: capping each frame
 * on its own hands every one of them the same share of red by construction,
 * which is exactly the comparison a compare grid exists to make. Pooled, the cap
 * bounds the pair's total and lets the sharper frame take the larger part of it.
 *
 * Walks the strongest gradients down towards the floor and stops one bin above
 * the one that would outgrow the cap. The clamp matters for a saturated frame (a
 * document, a graphic): every gradient sits in the top bin there, and without it
 * the sharpest frame there is would go blank.
 */
export function peakingThreshold(fields: readonly PeakingField[]): number {
  const pooled = new Uint32Array(PEAKING_HISTOGRAM_BINS);
  let area = 0;
  for (const field of fields) {
    area += field.area;
    for (let bin = 0; bin < PEAKING_HISTOGRAM_BINS; bin++) pooled[bin] += field.histogram[bin];
  }
  const maxLit = area * PEAKING_MAX_COVERAGE;
  let lit = 0;
  for (let bin = PEAKING_HISTOGRAM_BINS - 1; bin > PEAKING_MIN_EDGE; bin--) {
    lit += pooled[bin];
    if (lit > maxLit) return Math.min(PEAKING_HISTOGRAM_BINS - 1, bin + 1);
  }
  return PEAKING_MIN_EDGE;
}

/** Paint every gradient at or above `threshold` red, and everything else clear. */
export function paintPeakingField(field: PeakingField, threshold: number): Uint8ClampedArray {
  const out = new Uint8ClampedArray(field.magnitude.length * 4);
  for (let i = 0; i < field.magnitude.length; i++) {
    if (field.magnitude[i] < threshold) continue;
    const p = i * 4;
    out[p] = PEAKING_COLOR[0];
    out[p + 1] = PEAKING_COLOR[1];
    out[p + 2] = PEAKING_COLOR[2];
    out[p + 3] = 255;
  }
  return out;
}

/** Paint the in-focus edges of a single RGBA frame, judged on its own. */
export function peakingEdgeOverlay(
  pixels: Uint8ClampedArray, width: number, height: number,
): Uint8ClampedArray {
  const field = peakingGradientField(pixels, width, height);
  return paintPeakingField(field, peakingThreshold([field]));
}

/** Load an image for off-screen raster work; rejects when the source fails. */
export function loadFrameImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`cannot load ${src}`));
    img.src = src;
  });
}

/** A frame rasterised for peaking: its gradient field, and the very canvas it
 *  was measured on, reused to paint the answer back. */
interface PeakingFrame {
  field: PeakingField;
  canvas: HTMLCanvasElement;
  ctx: CanvasRenderingContext2D;
}

/**
 * Draw a frame onto a working canvas and measure its gradients.
 *
 * The canvas keeps the source aspect ratio, so the overlay painted back onto it
 * inherits the frame's own ``object-contain`` letterboxing: the two land on
 * exactly the same pixels under the same transform, with no per-pane
 * measurement.
 */
async function rasterPeakingFrame(src: string, maxEdge?: number): Promise<PeakingFrame | null> {
  const img = await loadFrameImage(src);
  const naturalW = img.naturalWidth || img.width;
  const naturalH = img.naturalHeight || img.height;
  if (!naturalW || !naturalH) return null;
  const { w: width, h: height } = peakingCanvasSize(naturalW, naturalH, maxEdge);
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  // 'low' smoothing aliases on a 3x reduction, and aliasing reads as edges.
  if (maxEdge) ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, 0, 0, width, height);
  const pixels = ctx.getImageData(0, 0, width, height);
  return { field: peakingGradientField(pixels.data, width, height), canvas, ctx };
}

/** Canvas size within the pixel budget and, if given, `maxEdge`. */
export function peakingCanvasSize(naturalW: number, naturalH: number, maxEdge = Infinity): FrameSize {
  const scale = Math.min(1, Math.sqrt(PEAKING_MAX_PIXELS / (naturalW * naturalH)),
    maxEdge / Math.max(naturalW, naturalH));
  return { w: Math.max(1, Math.round(naturalW * scale)), h: Math.max(1, Math.round(naturalH * scale)) };
}

/** Paint a measured frame at `threshold` and hand it back as a PNG data URL. */
function peakingDataUrl(frame: PeakingFrame, threshold: number): string {
  const { canvas, ctx } = frame;
  const overlay = ctx.createImageData(canvas.width, canvas.height);
  overlay.data.set(paintPeakingField(frame.field, threshold));
  ctx.putImageData(overlay, 0, 0);
  return canvas.toDataURL('image/png');
}

/** Build the focus-peaking overlay for one frame as a PNG data URL. */
export async function computePeakingOverlay(src: string, maxEdge?: number): Promise<string | null> {
  const frame = await rasterPeakingFrame(src, maxEdge);
  return frame ? peakingDataUrl(frame, peakingThreshold([frame.field])) : null;
}

/**
 * Build the overlays for a set of frames shown side by side, at one threshold
 * pooled over all of them, keyed by source.
 *
 * This is the whole point of peaking in a compare grid: two frames of the same
 * subject are told apart by how much red each carries, which only means
 * anything when both were painted by the same rule. A frame that fails to load
 * is left out rather than failing the set.
 */
export async function computePooledPeakingOverlays(
  srcs: readonly string[], maxEdge?: number,
): Promise<Map<string, string>> {
  const frames = await Promise.all(
    srcs.map(src => rasterPeakingFrame(src, maxEdge).catch(() => null)),
  );
  const threshold = peakingThreshold(
    frames.filter((frame): frame is PeakingFrame => frame !== null).map(frame => frame.field),
  );
  const overlays = new Map<string, string>();
  srcs.forEach((src, i) => {
    const frame = frames[i];
    if (frame) overlays.set(src, peakingDataUrl(frame, threshold));
  });
  return overlays;
}

/** The generated peaking overlay for a frame, or null while none exists. */
@Pipe({ name: 'peakingOverlay' })
export class PeakingOverlayPipe implements PipeTransform {
  transform(path: string, overlays: Map<string, string>): string | null {
    return overlays.get(path) ?? null;
  }
}

/** A frame's SVG viewBox, so a grid drawn in it letterboxes exactly like the
 *  `object-contain` image it sits on. Null until the size is known. */
@Pipe({ name: 'frameViewBox' })
export class FrameViewBoxPipe implements PipeTransform {
  transform(path: string, sizes: Map<string, FrameSize>): string | null {
    const size = sizes.get(path);
    return size ? `0 0 ${size.w} ${size.h}` : null;
  }
}

/** The line positions of a composition grid; empty when the grid is off. */
@Pipe({ name: 'gridLines' })
export class GridLinesPipe implements PipeTransform {
  transform(mode: GridMode): string[] {
    return GRID_LINES[mode] ?? [];
  }
}

/** A scope date (`YYYY-MM-DD` or the EXIF colon form) as a Date, for the date-range picker's seed; null when unreadable. */
@Pipe({ name: 'scopeDate' })
export class ScopeDatePipe implements PipeTransform {
  transform(value: string | null): Date | null {
    return parseScopeDate(value);
  }
}

/**
 * `from | cullDateRange: to : locale()` as each day the viewer's language writes it (en
 * `1 Jun 2026 - 30 Jun 2026`). Either side may be missing; an unreadable value is shown unchanged.
 * Not `captureDate`: scope dates also arrive in the EXIF colon form of a whole-day edge.
 */
@Pipe({ name: 'cullDateRange' })
export class CullDateRangePipe implements PipeTransform {
  transform(from: string | null, to: string | null, language: string): string {
    if (!from && !to) return '';
    const fmt = (v: string | null): string => {
      const d = parseScopeDate(v);
      if (!v) return '';
      if (!d) return v;
      return formatDisplayDate(d, language);
    };
    return `${fmt(from)} - ${fmt(to)}`.trim();
  }
}

/** A card footer fragment: a translation key and its params. */
export interface LookalikeSignal {
  key: string;
  params: Record<string, number>;
}

/** The evidence of a look-alike pair as the footer's translated fragments, strongest first. */
@Pipe({ name: 'lookalikeSignals' })
export class LookalikeSignalsPipe implements PipeTransform {
  transform(evidence: LookalikeEvidence | undefined): LookalikeSignal[] {
    if (!evidence) return [];
    const signals: LookalikeSignal[] = [{ key: I18N.culling.lookalike.alike, params: { percent: Math.round(evidence.visual * 100) } }];
    // Within 6 of 64 bits: a re-save or resize rather than a retake.
    if (evidence.hash !== null && evidence.hash >= 0.9) signals.push({ key: I18N.culling.lookalike.same_content, params: {} });
    const gap = evidence.seconds_apart;
    if (gap !== null) {
      const [key, value] = gap < 90 ? [I18N.culling.lookalike.apart_seconds, gap]
        : gap < 5400 ? [I18N.culling.lookalike.apart_minutes, gap / 60]
        : gap < 129600 ? [I18N.culling.lookalike.apart_hours, gap / 3600]
        : [I18N.culling.lookalike.apart_days, gap / 86400];
      signals.push({ key, params: { n: Math.max(1, Math.round(value)) } });
    }
    if (evidence.same_camera) signals.push({ key: I18N.culling.lookalike.same_camera, params: {} });
    if (evidence.earlier_keeper) signals.push({ key: I18N.culling.lookalike.kept_earlier, params: {} });
    return signals;
  }
}
