import deBundle from '../../../../../i18n/translations/de.json';
import enBundle from '../../../../../i18n/translations/en.json';
import esBundle from '../../../../../i18n/translations/es.json';
import frBundle from '../../../../../i18n/translations/fr.json';
import itBundle from '../../../../../i18n/translations/it.json';
import jaBundle from '../../../../../i18n/translations/ja.json';
import koBundle from '../../../../../i18n/translations/ko.json';
import ptBundle from '../../../../../i18n/translations/pt.json';
import zhBundle from '../../../../../i18n/translations/zh.json';
import { localizeCapsule } from './capsule-title';

const BUNDLES: Record<string, unknown> = {
  en: enBundle, de: deBundle, es: esBundle, fr: frBundle, it: itBundle, pt: ptBundle, zh: zhBundle,
  ja: jaBundle, ko: koBundle,
};

function context(lang: string) {
  return {
    locale: () => lang,
    t: (key: string): string => {
      const found = key.split('.').reduce<unknown>(
        (node, part) => (node as Record<string, unknown> | undefined)?.[part], BUNDLES[lang]);
      return typeof found === 'string' ? found : key;
    },
  };
}

const params = (lang: string, type: string, title_params: Record<string, string>) =>
  localizeCapsule({ type, title_params }, context(lang)).title_params;

describe('localizeCapsule', () => {
  it.each([
    ['month', { date: '2022-04' }, { date: 'Avril 2022' }],
    ['camera_month', { a: 'Canon R5', b: '2022-04' }, { a: 'Canon R5', b: 'avril 2022' }],
    ['lens_month', { a: 'RF 50mm', b: '2022-08' }, { a: 'RF 50mm', b: 'août 2022' }],
    ['person_month', { a: 'Ann', b: '2022-10' }, { a: 'Ann', b: 'octobre 2022' }],
    ['tag', { tag: 'Golden_Hour' }, { tag: 'Heure dorée' }],
    ['tag', { tag: 'City Lights' }, { tag: 'Lumières de la ville' }],
    ['tag_year', { a: 'Beach', b: '2024' }, { a: 'Plage', b: '2024' }],
    ['tag_month', { a: 'Night', b: '2024-03' }, { a: 'Nuit', b: 'mars 2024' }],
    ['category', { category: 'Group Portrait' }, { category: 'Portrait de groupe' }],
    ['category_camera', { a: 'Street', b: 'Street' }, { a: 'Rue', b: 'Street' }],
    ['composition_year', { a: 'Rule Of Thirds', b: '2024' }, { a: 'Règle des tiers', b: '2024' }],
    ['focal_range', { range: 'Telephoto (136–300mm)' }, { range: 'Téléobjectif (136–300 mm)' }],
    ['focal_range_category', { a: 'Wide (24–35mm)', b: 'Food' }, { a: 'Grand-angle (24–35 mm)', b: 'Nourriture' }],
    ['score_face_quality_person', { score: 'Face Quality', dimension: 'Ann' }, { score: 'Qualité visage', dimension: 'Ann' }],
    ['color_palette', { mood: 'Muted', date: '2022-04' }, { mood: 'Couleurs douces', date: 'avril 2022' }],
    ['color_story', { name: 'Beach & Sunset' }, { name: 'Plage & Coucher de soleil' }],
    ['color_story', { name: 'Visual Story' }, { name: 'Histoire visuelle' }],
    ['journey', { date: 'March 2024', date_month: '2024-03' }, { date: 'mars 2024', date_month: '2024-03' }],
    ['seeded', { tag: 'Snow' }, { tag: 'Neige' }],
    ['seasonal', { season: 'autumn', year: '2024' }, { season: 'Automne', year: '2024' }],
    ['favorites', { season: 'autumn', year: '2024' }, { season: 'Automne', year: '2024' }],
    ['person_tag', { a: 'Night', b: 'Beach' }, { a: 'Night', b: 'Plage' }],
    ['seeded', { date: 'March 2024', date_month: '2024-03' }, { date: 'mars 2024', date_month: '2024-03' }],
    ['focal_range', { range: 'Standard (36–70mm)' }, { range: 'Standard (36–70 mm)' }],
    ['score_sharpness_lens', { score: 'Sharpness', dimension: 'RF 50mm' }, { score: 'Netteté', dimension: 'RF 50mm' }],
  ])('writes a %s title in French: %o', (type, sent, expected) => {
    expect(params('fr', type, sent)).toEqual(expected);
  });

  it('formats a journey day range and a single day from the ISO fields', () => {
    const range = { date: '3–6 January 2021', date_start: '2021-01-03', date_end: '2021-01-06' };
    expect(params('fr', 'journey', range)['date']).toMatch(/^3\s?–\s?6 janvier 2021$/);
    expect(params('zh', 'journey', range)['date']).toContain('2021/1/3');
    expect(params('de', 'journey', { ...range, date_end: '2021-01-03' })['date']).toBe('3. Januar 2021');
  });

  it.each([
    ['garbage', '2021-01-06'],
    ['2021-01-03', 'garbage'],
    ['2021-02-30', '2021-03-06'],
    ['2021-01-03', '2021-13-01'],
    ['2021-01-06', '2021-01-03'],
  ])('keeps the English date for a journey from %s to %s', (date_start, date_end) => {
    const sent = { date: '3–6 January 2021', date_start, date_end };
    expect(params('fr', 'journey', sent)).toEqual(sent);
  });

  describe('west of UTC', () => {
    beforeAll(() => vi.stubEnv('TZ', 'America/New_York'));
    const machineZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    afterAll(() => {
      // Deleting TZ alone leaves Node on the stubbed zone.
      vi.stubEnv('TZ', machineZone);
      vi.unstubAllEnvs();
    });

    it('writes the month, days and weekday that were sent, not the ones before', () => {
      // The zone took: UTC midnight on 1 April is still March here.
      expect(new Date(Date.UTC(2022, 3, 1)).getMonth()).toBe(2);
      // A locale no other test uses, so its formatters are built in this zone.
      expect(params('fr-CA', 'month', { date: '2022-04' })['date']).toBe('Avril 2022');
      const day = { date: '1 April 2022', date_start: '2022-04-01', date_end: '2022-04-01' };
      expect(params('fr-CA', 'journey', day)['date']).toBe('1 avril 2022');
      expect(params('fr-CA', 'day_of_week', { day: 'Tuesday' })['day']).toBe('mardi');
    });
  });

  it.each([
    ['fr', 'Avril 2022', 'mardi'],
    ['de', 'April 2022', 'Dienstag'],
  ])('builds no second date formatter for the same titles in %s', (lang, month, weekday) => {
    const titles = () => [
      params(lang, 'month', { date: '2022-04' })['date'], params(lang, 'day_of_week', { day: 'Tuesday' })['day'],
    ];
    expect(titles()).toEqual([month, weekday]);
    const build = vi.spyOn(Intl, 'DateTimeFormat');
    onTestFinished(() => { build.mockRestore(); });

    expect(titles()).toEqual([month, weekday]);
    expect(build).not.toHaveBeenCalled();
  });

  it('writes months in Chinese', () => {
    expect(params('zh', 'month', { date: '2022-04' })['date']).toBe('2022年4月');
  });

  // A person, camera, lens or place may be named like a tag, a category or a month.
  it.each([
    ['faces_of', { name: 'Night' }],
    ['person_pair', { name1: 'Snow', name2: 'Food' }],
    ['rare_pair', { name1: 'Snow', name2: 'Food' }],
    ['camera', { camera: 'Street' }],
    ['lens', { lens: 'Portrait' }],
    ['location', { location: 'Beach' }],
    ['camera_lens', { a: 'Night', b: 'Portrait' }],
    ['person_year', { a: 'Night', b: '2024' }],
    ['person_lens', { a: 'Food', b: 'Portrait' }],
    ['person_camera', { a: 'Food', b: 'Street' }],
    ['seeded', { name: 'Night' }],
    ['seeded', { place: 'Beach' }],
    ['journey', { destination: 'Night', date: 'unknown' }],
    ['score_aesthetic_person', { dimension: 'Night' }],
  ])('leaves the names of a %s capsule alone', (type, sent) => {
    expect(params('fr', type, sent)).toEqual(sent);
  });

  it.each([
    ['tag', { tag: 'My Own Tag' }],
    ['category', { category: 'Nope' }],
    ['composition', { pattern: 'Spiral' }],
    ['focal_range', { range: 'Huge' }],
    ['month', { date: 'sometime' }],
    ['month', { date: '2022-13' }],
    ['journey', { date: 'March 2024' }],
    ['color_palette', { mood: 'Gloomy' }],
    ['score_iaa_person', { score: 'IAA' }],
    ['not_a_type', { tag: 'Beach' }],
  ])('keeps what the API sent for an unknown %s value', (type, sent) => {
    expect(params('fr', type, sent)).toEqual(sent);
  });

  it.each(['de', 'en', 'es', 'fr', 'it', 'pt', 'zh', 'ja', 'ko'])('has the same tag names in %s as in English', lang => {
    const names = (bundle: unknown) => Object.keys((bundle as { tag_names: object }).tag_names);
    expect(names(BUNDLES[lang])).toEqual(names(enBundle));
  });
});
