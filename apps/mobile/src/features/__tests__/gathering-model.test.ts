import { describe, expect, it } from '@jest/globals';

import {
  canClaim,
  isFuture,
  neighbourhoodOk,
  placesLeft,
  startFrom,
  statusKey,
} from '../gathering-model';

describe('gathering model', () => {
  it('describes where the viewer stands', () => {
    expect(statusKey(true, null, null)).toBe('gatherings.youHost');
    expect(statusKey(false, 'accepted', 'going')).toBe('gatherings.youreGoing');
    expect(statusKey(false, 'pending', 'going')).toBe('gatherings.waitingForHost');
    expect(statusKey(false, 'waitlisted', 'going')).toBe('gatherings.onWaitlist');
    expect(statusKey(false, 'none', 'maybe')).toBe('gatherings.youSaidMaybe');
    expect(statusKey(false, 'none', 'declined')).toBe('gatherings.youCantGo');
    expect(statusKey(false, null, null)).toBe('gatherings.youreInvited');
  });

  it('counts places and who may claim a dish', () => {
    expect(placesLeft(4, 3)).toBe(1);
    expect(placesLeft(2, 5)).toBe(0);
    expect(canClaim({ claimed_by: null, claimed_by_me: false }, true, false)).toBe(true);
    expect(canClaim({ claimed_by: null, claimed_by_me: false }, true, true)).toBe(false);
    expect(canClaim({ claimed_by: {}, claimed_by_me: false }, true, false)).toBe(false);
    expect(canClaim({ claimed_by: null, claimed_by_me: false }, false, false)).toBe(false);
  });

  it('builds a start time from steps', () => {
    const now = new Date(2026, 11, 21, 15, 0);
    const start = startFrom(1, 18 * 60 + 30, now);
    expect([start.getDate(), start.getHours(), start.getMinutes()]).toEqual([22, 18, 30]);
    expect(isFuture(start, now)).toBe(true);
    expect(isFuture(startFrom(0, 9 * 60, now), now)).toBe(false);
  });

  it('refuses street addresses as neighbourhoods', () => {
    expect(neighbourhoodOk('Leslieville')).toBe(true);
    expect(neighbourhoodOk('M4M area')).toBe(true);
    expect(neighbourhoodOk('12 Queen St')).toBe(false);
    expect(neighbourhoodOk('   ')).toBe(false);
  });
});
