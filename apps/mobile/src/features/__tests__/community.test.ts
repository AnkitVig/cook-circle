import { describe, expect, it } from '@jest/globals';

import i18n from '@/i18n';

import {
  coldStart,
  HANDLE_RE,
  mergePages,
  normalizeHandle,
  notificationText,
  parseObjectRef,
  REPORT_CHOICES,
  reportBody,
  reportChoicesFor,
  tagState,
  variantSize,
  visibleMacros,
} from '../community-model';
import { switchOn } from '../switches';

const p = (id: string) => ({ id });

describe('feed pagination merge (T41)', () => {
  it('keeps order and drops posts that reappear on a later page', () => {
    const pages = [
      { items: [p('a'), p('b'), p('c')] },
      { items: [p('c'), p('d')] },
      { items: [p('a'), p('e')] },
    ];
    expect(mergePages(pages).map((x) => x.id)).toEqual(['a', 'b', 'c', 'd', 'e']);
  });
  it('handles empty pages', () => {
    expect(mergePages([])).toEqual([]);
    expect(mergePages([{ items: [] }, { items: [p('a')] }]).map((x) => x.id)).toEqual(['a']);
  });
  it('cold start never repeats a post already in the feed', () => {
    expect(coldStart([p('a')], [p('a'), p('b')]).map((x) => x.id)).toEqual(['b']);
    expect(coldStart([p('a')], null)).toEqual([]);
  });
});

describe('macros on posts (T27, gap 8)', () => {
  it('hides macros unless the author opted in (key present)', () => {
    expect(visibleMacros({})).toBeNull();
    expect(visibleMacros({ macros: undefined })).toBeNull();
  });
  it('shows opted-in macros, keeping unknown values unknown', () => {
    const m = { energy_kcal: '450', protein_g: null, carb_g: '40', fat_g: null };
    expect(visibleMacros({ macros: m })).toEqual(m);
  });
  it('treats an all-unknown estimate as nothing to show (never zeros)', () => {
    expect(
      visibleMacros({ macros: { energy_kcal: null, protein_g: null, carb_g: null, fat_g: null } }),
    ).toBeNull();
  });
});

describe('report reasons (FR-13, Apple 1.2)', () => {
  it('maps every UI choice to an API reason', () => {
    const allowed = [
      'spam',
      'harassment',
      'hate',
      'nudity',
      'violence',
      'eating_disorder',
      'self_harm',
      'impersonation',
      'copyright',
      'csam',
      'misinformation',
      'other',
    ];
    for (const c of REPORT_CHOICES) expect(allowed).toContain(c.reason);
  });
  it('includes the reasons the PRD requires', () => {
    const ids = REPORT_CHOICES.map((c) => c.id);
    for (const id of ['impersonation', 'eating_disorder', 'harassment', 'spam', 'copyright']) {
      expect(ids).toContain(id);
    }
  });
  it('builds the report body; child safety maps to csam; details are trimmed or null', () => {
    expect(reportBody('post', 'p1', 'child_safety', '  ')).toEqual({
      target_type: 'post',
      target_id: 'p1',
      reason: 'csam',
      details: null,
    });
    expect(reportBody('comment', 'c1', 'unknown-choice', ' rude ').reason).toBe('other');
    expect(reportBody('comment', 'c1', 'spam', ' rude ').details).toBe('rude');
  });
  it('offers profile-appropriate reasons on profiles', () => {
    const ids = reportChoicesFor('profile').map((c) => c.id);
    expect(ids).toContain('impersonation');
    expect(ids).not.toContain('copyright');
  });
});

describe('tag acceptance state (T29)', () => {
  it('pending when the request is in my inbox', () => {
    expect(tagState('p1', 'me', [], [{ post_id: 'p1' }])).toBe('pending');
  });
  it('accepted when my handle is on the post', () => {
    expect(tagState('p1', 'me', [{ handle: 'me' }], [])).toBe('accepted');
  });
  it('none when declined or never tagged', () => {
    expect(tagState('p1', 'me', [{ handle: 'other' }], [{ post_id: 'p2' }])).toBe('none');
    expect(tagState('p1', null, [{ handle: 'me' }], [])).toBe('none');
  });
});

describe('notifications', () => {
  const t = i18n.t.bind(i18n) as (k: string, o?: Record<string, unknown>) => string;
  it('groups actors: "Maya and 4 others reacted to your cook"', () => {
    const n = notificationText({
      kind: 'reaction',
      actors: [{ display_name: 'Maya' }],
      actor_count: 5,
    });
    expect(t(n.key, n.params)).toBe('Maya and 4 others reacted to your cook');
  });
  it('single actor and unknown actor', () => {
    const one = notificationText({
      kind: 'follow',
      actors: [{ display_name: 'Sam' }],
      actor_count: 1,
    });
    expect(t(one.key, one.params)).toBe('Sam started following you');
    const none = notificationText({ kind: 'comment', actors: [], actor_count: 2 });
    expect(t(none.key, none.params)).toBe('Someone commented on your cook');
  });
  it('notification text never carries nutrition', () => {
    for (const kind of [
      'reaction',
      'comment',
      'reply',
      'follow',
      'follow_request',
      'tag',
      'system',
    ]) {
      const n = notificationText({ kind, actors: [{ display_name: 'A' }], actor_count: 3 });
      expect(t(n.key, n.params)).not.toMatch(/kcal|protein|calorie|\d+\s?g\b/i);
    }
  });
  it('parses object refs', () => {
    expect(parseObjectRef('post:abc-1')).toEqual({ type: 'post', id: 'abc-1' });
    expect(parseObjectRef('nonsense')).toBeNull();
  });
});

describe('handles, media and switches', () => {
  it('normalizes and validates handles', () => {
    expect(normalizeHandle(' @Maya.Cooks ')).toBe('maya.cooks');
    expect(HANDLE_RE.test('maya.cooks')).toBe(true);
    expect(HANDLE_RE.test('ab')).toBe(false);
    expect(HANDLE_RE.test('has space')).toBe(false);
  });
  it('picks the smallest variant at least as wide as needed', () => {
    const v = { sizes: { '320': {}, '640': {}, '1080': {} } };
    expect(variantSize(v, 500)).toBe(640);
    expect(variantSize(v, 2000)).toBe(1080);
    expect(variantSize({ sizes: {} }, 320)).toBeNull();
    expect(variantSize(null, 320)).toBeNull();
  });
  it('community switches fail closed and need social.enabled', () => {
    expect(switchOn(undefined, 'social.enabled')).toBe(false);
    expect(switchOn({ 'social.posting.enabled': true }, 'social.posting.enabled')).toBe(false);
    expect(
      switchOn(
        { 'social.enabled': true, 'social.posting.enabled': true },
        'social.posting.enabled',
      ),
    ).toBe(true);
    expect(switchOn({ 'social.enabled': true }, 'social.for_you.enabled')).toBe(false);
  });
});
