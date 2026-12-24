import type { components } from '../../core/api/schema';

/** "A better shot exists in this group" hint from the learned keeper head. */
export interface KeeperHint {
  has_better: boolean;
  best_path: string | null;
  keeper_prob: number | null;
}

export interface Photo {
  /** Account-scoped logical review snapshot; omitted on public/restricted views. */
  logical_review?: components['schemas']['LogicalReviewState'] | null;
  /** Explicit receipt for this stored scan; absent means no known reason. */
  assessment_states?: { face_quality_iqa?: 'not_applicable' } | null;
  preview_revision?: string | null;
  path: string;
  /** The original this photo was made from, when it is a recorded AI edit. */
  ai_edit_of?: string | null;
  filename: string;
  // Scores
  /** Null for a row the scoring pass has not reached yet (e.g. mid-scan). */
  aggregate: number | null;
  aesthetic: number;
  face_quality: number | null;
  comp_score: number | null;
  tech_sharpness: number | null;
  color_score: number | null;
  exposure_score: number | null;
  // Optional below: only sent when the DB has run the migration that added
  // the column (api/db_helpers.py PHOTO_OPTIONAL_COLS is filtered against
  // the DB's actual column set at query time — see api/__init__.py).
  quality_score?: number | null;
  topiq_score?: number | null;
  isolation_bonus: number | null;
  // Extended quality
  aesthetic_iaa?: number | null;
  face_quality_iqa?: number | null;
  liqe_score?: number | null;
  // Extended IQA tier (config-gated; optional — absent/null unless iqa_extended is enabled)
  qrealign_score?: number | null;
  aesthetic_v25?: number | null;
  deqa_score?: number | null;
  // Subject saliency
  subject_sharpness?: number | null;
  subject_prominence?: number | null;
  subject_placement?: number | null;
  bg_separation?: number | null;
  // Form facet + color harmony (optional — absent until the columns are populated)
  form_symmetry?: number | null;
  form_balance?: number | null;
  form_edge_entropy?: number | null;
  form_fractal?: number | null;
  color_harmony?: number | null;
  // Face
  face_count: number;
  face_ratio: number;
  eye_sharpness: number | null;
  face_sharpness: number | null;
  face_confidence?: number | null;
  is_blink: boolean | null;
  // Camera
  camera_model: string | null;
  lens_model: string | null;
  iso: number | null;
  f_stop: number | null;
  /** EXIF exposure time in seconds, as the API sends it: the column has TEXT
   *  affinity, so SQLite stores the scanner's float as a string ('0.0125').
   *  ShutterSpeedPipe coerces before formatting. */
  shutter_speed: string | null;
  focal_length: number | null;
  /** 35 mm equivalent focal length; absent on a store copy that predates the field. */
  focal_length_35mm?: number | null;
  /** Exposure compensation in EV. `0` is a real value, so test `!= null`. */
  exposure_compensation?: number | null;
  /** Raw EXIF Flash code; bit 0 = fired. `0` means did not fire. */
  flash?: number | null;
  /** Raw EXIF WhiteBalance: 0 auto, 1 manual. */
  white_balance?: number | null;
  /** Raw EXIF MeteringMode: 0 unknown, 1 average, 2 center-weighted, 3 spot, 4 multi-spot, 5 pattern, 6 partial, 255 other. */
  metering_mode?: number | null;
  artist?: string | null;
  copyright?: string | null;
  /** File size in bytes; null until the exiftool read or `--backfill-exif-meta` stored it. */
  file_size?: number | null;
  // Technical
  noise_sigma?: number | null;
  contrast_score?: number | null;
  dynamic_range_stops?: number | null;
  mean_saturation?: number | null;
  mean_luminance?: number | null;
  histogram_spread?: number | null;
  // Composition
  composition_pattern?: string | null;
  power_point_score?: number | null;
  leading_lines_score?: number | null;
  // Classification
  category: string | null;
  narrative_moment?: string | null;
  /** Junk classification. 'not_junk' means evaluated and clean; absent means never evaluated. */
  junk_kind?: string | null;
  narrative_moment_confidence?: number | null;
  tags?: string | null;
  tags_list: string[];
  /** Tags the user typed by hand, sorted. Always on the wire (`[]` when none); never shown on a share link. */
  manual_tags: string[];
  /** Album (organisation) tags: event, part, photographer. Kept off the photo page's tag list. */
  album_tags?: string[];
  is_monochrome?: boolean | null;
  is_silhouette?: boolean | null;
  /** Worst-channel share of pixels pinned to bin 0 / bin 255, as a percentage.
   *  `null`/absent means the photo was never measured — its stored histogram
   *  predates the per-channel format — which is NOT the same as "clean". */
  channel_clip_shadow_pct?: number | null;
  channel_clip_highlight_pct?: number | null;
  /** RAW of the same name beside this JPEG/HEIF: its file name, or `'yes'` when several accounts
   *  share the library; `''` = checked, none; `null`/absent = unknown or not a JPEG/HEIF. */
  raw_companion?: string | null;
  // Metadata
  date_taken: string | null;
  /** When the row was first scanned into the library (ISO UTC). Null for a photo
   *  that predates the column and has not been rescanned since. */
  date_added?: string | null;
  /** Pixel dimensions of the frame the scan analysed. Null when the recorded
   *  pair was proven to have been fabricated from the thumbnail and cleared —
   *  see `image_aspect`, and `repair_thumbnail_dimensions` server-side. */
  image_width: number | null;
  image_height: number | null;
  /** Display aspect (width / height) kept when the dimensions above were
   *  cleared: a thumbnail is scaled, not cropped, so the ratio survived even
   *  though the resolution did not. Null whenever the dimensions are real —
   *  it is a fallback, never a preference. */
  image_aspect?: number | null;
  // Owner-private manual stack enrichment (absent on public shares).
  stack_id?: string | null;
  stack_revision?: number | null;
  stack_count?: number | null;
  stack_total_count?: number | null;
  // Burst/Duplicate
  /** The frame that stands for its burst. Named for the column the API sends:
   *  the client used to declare an `is_best_of_burst` that no backend has ever
   *  produced, so the badge keyed on it could never fire. */
  is_burst_lead: boolean | null;
  burst_group_id?: number | null;
  duplicate_group_id?: number | null;
  /** The frame that stands for its duplicate group. No template reads it yet,
   *  but it is a live wire field — `HIDDEN_DUPLICATE_SQL` and the gallery's
   *  visibility clause both key on it — so it is declared and normalised here
   *  rather than left off. Dropping it once already meant the next reader would
   *  have got a raw 0/1 that no longer passed through `normalisePhotoFlags`. */
  is_duplicate_lead?: boolean | null;
  // Persons & Rating
  persons: { id: number; name: string }[];
  unassigned_faces: number;
  star_rating?: number | null;
  is_favorite?: boolean | null;
  is_rejected?: boolean | null;
  is_kept?: boolean | null;
  keeper_hint?: KeeperHint | null;
  /** 'bracket' | 'panorama' | 'hdr_panorama' when this frame belongs to a
   *  deliberate multi-frame set. With the matching hide toggle on, the tile
   *  showing it stands for the whole set. */
  sequence_kind?: string | null;
  /** Which deliberate multi-frame set this frame belongs to. Ephemeral —
   *  renumbered from 1 on every detection pass, so it is only good for
   *  scoping the current view, never for a bookmark. */
  sequence_group_id?: number | null;
  /** This frame's stops from the set's base exposure. Only a bracket has one
   *  — NULL for every other kind, which has no base frame to measure against. */
  sequence_ev_offset?: number | null;
  /** A manual correction to what this frame's set is: 'suppressed' ("not a
   *  panorama") or the kind it was forced to. Independent of `sequence_kind`,
   *  which the detector owns — a forced set has none at all until the next run.
   *  Set for as long as the correction stands, applied or not. */
  sequence_override?: string | null;
  /** Whether that correction is still waiting on a detection run. The badge
   *  keys on this, never on `sequence_override`, which stays set afterwards. */
  sequence_override_pending?: number | null;
  /** What became of the file once Facet trashed or moved it, or it was marked missing; null while on disk. */
  file_state?: 'trashed' | 'moved' | 'missing' | null;
  similarity?: number;
  embedding_similarity?: number;
  caption?: string | null;
  caption_translated?: string | null;
  gps_latitude?: number | null;
  gps_longitude?: number | null;
  /** 1 when the capture date was corrected in the viewer; rescans then keep it. */
  date_manually_set?: number | null;
  /** The camera's own capture time. Equals `date_taken` while not corrected; kept beside a
   *  correction (null when it was never recorded). */
  date_taken_camera?: string | null;
  /** The correction, corrected minus camera time, as text, e.g. `+3m`, `-9h41m`; null when not corrected or
   *  the camera time is unknown. All capture times are local walltimes, zone unknown. */
  time_correction?: string | null;
  /** The same correction in seconds. */
  time_correction_seconds?: number | null;
  /** 1 when the location was set in the viewer; rescans then keep it. */
  gps_manually_set?: number | null;
}

/** One sibling frame within a `PhotoSet`, from `GET /api/photo/set`. */
export interface PhotoSetMember {
  path: string;
  /** Stops from the set's base exposure. Only a bracket has one — NULL for
   *  every other kind, which has no base frame to measure against. */
  ev_offset: number | null;
  is_lead: boolean;
  /** The gallery hides blinks by default, so a set opened there can show
   *  fewer frames than `count`; the photo page names them up front. */
  is_blink?: boolean;
  /** The original's path when this frame is an AI edit of it; null (or absent) otherwise. */
  ai_edit_of?: string | null;
  preview_revision?: string | null;
}


/** The bracket/panorama/hdr_panorama/burst/duplicate set a photo belongs to,
 *  resolved server-side from the photo's own row (never from a group id,
 *  which the detector renumbers from 1 on every run). `kind` is null when
 *  the photo belongs to no set at all. */
export interface PhotoSet {
  kind: string | null;
  group_id: number | null;
  count: number;
  /** Widest exposure swing in the set, in stops. Only a bracket has one. */
  ev_span: number | null;
  members: PhotoSetMember[];
}

/** The columns SQLite stores as 0/1 and this client declares as booleans. */
const PHOTO_FLAG_FIELDS = [
  'is_blink',
  'is_monochrome',
  'is_silhouette',
  'is_burst_lead',
  'is_duplicate_lead',
  'is_favorite',
  'is_rejected',
  'is_kept',
] as const;

type PhotoFlagField = typeof PHOTO_FLAG_FIELDS[number];

type PhotoBooleanField = {
  [K in keyof Photo]-?: [NonNullable<Photo[K]>] extends [boolean] ? K : never;
}[keyof Photo];

type AssertNever<T extends never> = T;

/**
 * Compile-time proof that {@link PHOTO_FLAG_FIELDS} lists every field `Photo`
 * declares as a boolean.
 *
 * SQLite has no boolean type, so a new `boolean` declaration means a new 0/1
 * column, and one left off the list above would be coerced nowhere — the exact
 * bug the normaliser exists to prevent, reintroduced silently on a field nobody
 * thought to re-check. Adding the field to `PHOTO_FLAG_FIELDS` is the fix; a
 * genuinely non-wire boolean belongs on a nested type, not on `Photo`.
 */
export type PhotoFlagCoverage = AssertNever<Exclude<PhotoBooleanField, PhotoFlagField>>;

/** Whether the photo carries any EXIF field a viewer shows. */
export function hasExifFields(p: Photo): boolean {
  return !!(p.camera_model || p.lens_model || p.focal_length || p.f_stop || p.shutter_speed || p.iso
    || p.raw_companion);
}

/** Whether the photo carries a stored file fact (size) the EXIF tab shows; 0 marks an edited photo the next scan scores again. Dimensions and path are on nearly every row and would pin the tab. */
export function hasFileFields(p: Photo): boolean {
  return (p.file_size ?? 0) > 0;
}


/**
 * Coerce the 0/1 flag columns to real booleans as a photo enters the client.
 *
 * The API serialises these straight out of SQLite, so every `boolean`
 * declaration above was a lie about the wire until this ran — the values
 * arrived as `1`/`0` and only ever worked because nothing compared them with
 * `===`. `GET /api/photo/set` already returns real booleans for `is_lead`, so
 * this brings the photo payloads in line with the shape the client declares.
 *
 * `null` is preserved rather than folded to `false`: it means "no stored
 * value", which is what `is_favorite` and `is_rejected` hold for all but a
 * handful of rows in a real library, and photo-detail depends on the
 * distinction to leave a flag untouched when the server has no opinion.
 */
export function normalisePhotoFlags<T extends Partial<Photo>>(photo: T): T {
  const out: Record<string, unknown> = { ...photo };
  if (photo.logical_review) Object.assign(out, photo.logical_review.values);
  for (const field of PHOTO_FLAG_FIELDS) {
    const value = out[field];
    if (value !== null && value !== undefined) {
      out[field] = !!value;
    }
  }
  return out as T;
}

/** {@link normalisePhotoFlags} over a payload's worth of photos. */
export function normalisePhotoFlagsAll<T extends Partial<Photo>>(photos: T[]): T[] {
  return photos.map(normalisePhotoFlags);
}
