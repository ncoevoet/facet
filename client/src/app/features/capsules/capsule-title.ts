import { I18N } from '../../core/i18n/keys';
import { cachedDateTimeFormat } from '../../shared/utils/date-format';

/**
 * The API sends capsule title parameters as English names and ISO dates. This rewrites the ones that
 * are words or dates into the interface language. The capsule type decides what a parameter is, never
 * its text: a person, camera, lens or place name that reads like a tag or a category stays as sent.
 */

export interface LocalizableCapsule {
  type: string;
  title_params: Record<string, string>;
}

export interface TitleContext {
  locale: () => string;
  t: (key: string) => string;
}

/** Returns the localized text, or undefined to keep what the API sent. */
type Localizer = (value: string, ctx: TitleContext, params: Record<string, string>) => string | undefined;

/** A translation that exists, undefined for a missing key. */
function lookup(ctx: TitleContext, key: string | undefined): string | undefined {
  if (!key) return undefined;
  const text = ctx.t(key);
  return text === key ? undefined : text;
}

const slug = (value: string): string => value.toLowerCase().replaceAll(' ', '_');

function fromNames(names: Record<string, string>): Localizer {
  const keys = new Map(Object.entries(names));
  return (value, ctx) => lookup(ctx, keys.get(value));
}

function formatDates(ctx: TitleContext, options: Intl.DateTimeFormatOptions, from: string, to = from): string {
  return cachedDateTimeFormat(ctx.locale(), { ...options, timeZone: 'UTC' })
    .formatRange(new Date(from), new Date(to));
}

const MONTH_AND_YEAR: Intl.DateTimeFormatOptions = { month: 'long', year: 'numeric' };

/** "2022-04" */
const month: Localizer = (value, ctx) =>
  /^\d{4}-(0[1-9]|1[0-2])$/.test(value) ? formatDates(ctx, MONTH_AND_YEAR, value) : undefined;

/** A month that opens the title takes a capital, which several languages do not give month names. */
const leadingMonth: Localizer = (value, ctx, params) => {
  const text = month(value, ctx, params);
  return text && text.charAt(0).toLocaleUpperCase(ctx.locale()) + text.slice(1);
};

/** The instant of a real "YYYY-MM-DD" day, undefined for anything else, "2021-02-30" included. */
function isoDay(value: string | undefined): number | undefined {
  const time = Date.parse(value ?? '');
  return !Number.isNaN(time) && new Date(time).toISOString().slice(0, 10) === value ? time : undefined;
}

/** An English date ("3–6 January 2021"), rebuilt from the ISO fields sent beside it. */
const period: Localizer = (value, ctx, params) => {
  if (params['date_month']) return month(params['date_month'], ctx, params);
  const start = isoDay(params['date_start']);
  const end = isoDay(params['date_end']);
  if (start === undefined || end === undefined || end < start) return undefined;
  return formatDates(ctx, { day: 'numeric', ...MONTH_AND_YEAR }, params['date_start'], params['date_end']);
};

/** In `Date.getDay()` order. */
const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const weekday: Localizer = (value, ctx) => {
  const day = WEEKDAYS.indexOf(value);
  if (day < 0) return undefined;
  // 1 January 2023 was a Sunday.
  return cachedDateTimeFormat(ctx.locale(), { weekday: 'long', timeZone: 'UTC' })
    .format(Date.UTC(2023, 0, 1 + day));
};

const timeOfDay = fromNames({
  'Golden Morning': I18N.capsules.time_golden_morning,
  'Morning Light': I18N.capsules.time_morning,
  Midday: I18N.capsules.time_midday,
  Afternoon: I18N.capsules.time_afternoon,
  'Golden Evening': I18N.capsules.time_golden_evening,
  Night: I18N.capsules.time_night,
});

const focalRange = fromNames({
  'Ultra Wide (<24mm)': I18N.capsules.focal_ultra_wide,
  'Wide (24–35mm)': I18N.capsules.focal_wide,
  'Standard (36–70mm)': I18N.capsules.focal_standard,
  'Portrait (71–135mm)': I18N.capsules.focal_portrait,
  'Telephoto (136–300mm)': I18N.capsules.focal_telephoto,
  'Super Telephoto (300mm+)': I18N.capsules.focal_super_telephoto,
});

/** "IAA" is an acronym and stays. */
const score = fromNames({
  Aesthetic: I18N.stats.axes.aesthetic,
  Composition: I18N.stats.axes.composition,
  Sharpness: I18N.stats.axes.sharpness,
  'Face Quality': I18N.stats.axes.face_quality,
});

const season: Localizer = (value, ctx) => lookup(ctx, `capsules.season_${value}`);
const category: Localizer = (value, ctx) => lookup(ctx, `category_names.${slug(value)}`);
const composition: Localizer = (value, ctx) => lookup(ctx, `composition_patterns.${slug(value)}`);
/** Tags that are also categories ("Night", "Food") reuse the category's name. */
const tag: Localizer = (value, ctx) =>
  lookup(ctx, `tag_names.${slug(value)}`) ?? lookup(ctx, `category_names.${slug(value)}`);

const mood: Localizer = fromNames({
  Monochrome: 'category_names.monochrome',
  Vibrant: I18N.capsules.mood_vibrant,
  Muted: I18N.capsules.mood_muted,
});

/** A colour story is named after its two main tags ("Beach & Sunset"). */
const story: Localizer = (value, ctx, params) => {
  if (value === 'Visual Story') return lookup(ctx, I18N.capsules.visual_story);
  return value.split(' & ').map(part => tag(part, ctx, params) ?? part).join(' & ');
};

/** Parameters to rewrite, by capsule type. Anything absent (names, years) is left as sent. */
const LOCALIZERS = new Map(Object.entries<Record<string, Localizer>>({
  day_of_week: { day: weekday },
  time_of_day: { time: timeOfDay },
  seasonal: { season },
  favorites: { season },
  month: { date: leadingMonth },
  tag: { tag },
  category: { category },
  composition: { pattern: composition },
  focal_range: { range: focalRange },
  color_story: { name: story },
  color_palette: { mood, date: month },
  journey: { date: period },
  seeded: { date: period, tag },
  // Combined capsules: {a} — {b}, in the order of the type name.
  camera_month: { b: month },
  lens_month: { b: month },
  tag_year: { a: tag },
  tag_month: { a: tag, b: month },
  person_month: { b: month },
  person_tag: { b: tag },
  composition_camera: { a: composition },
  composition_year: { a: composition },
  focal_range_category: { a: focalRange, b: category },
  focal_range_year: { a: focalRange },
  category_year: { a: category },
  category_camera: { a: category },
  // Best-of capsules: {score}: {dimension}. The dimension is a person, camera, lens or year.
  score_aesthetic_person: { score },
  score_aesthetic_camera: { score },
  score_aesthetic_year: { score },
  score_aesthetic_lens: { score },
  score_iaa_person: { score },
  score_composition_person: { score },
  score_composition_camera: { score },
  score_sharpness_camera: { score },
  score_sharpness_lens: { score },
  score_face_quality_person: { score },
}));

export function localizeCapsule<T extends LocalizableCapsule>(capsule: T, ctx: TitleContext): T {
  const localizers = LOCALIZERS.get(capsule.type);
  if (!localizers) return capsule;
  const params = { ...capsule.title_params };
  for (const [name, localize] of Object.entries(localizers)) {
    const value = capsule.title_params[name];
    if (value) params[name] = localize(value, ctx, capsule.title_params) ?? value;
  }
  return { ...capsule, title_params: params };
}
