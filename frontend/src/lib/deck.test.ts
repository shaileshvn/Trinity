import { describe, expect, it } from 'vitest';
import { ago, bar, blocks, clock12, compact, dayLabel, drew, goalNote, metricsOf, missing, parseTarget, placeApps, reportTalk, reportText, sortIdeas, weekDays, type App, type Goal, type Idea, type Report } from './deck';

const app = (id: string, connected = false): App => ({ id, name: id, how: 'own', url: '', does: '', custom: false, connected, note: '' });

describe('the dashboard', () => {
  it('floats every app inside its space, on both sides, with a place to add one', () => {
    for (const [w, h] of [[400, 420], [900, 640]]) {
      const s = placeApps(['a', 'b', 'c', 'd', 'e'].map((x) => app(x)), w, h);
      expect(s.map((x) => x.id).sort()).toEqual(['a', 'add', 'b', 'c', 'd', 'e']);
      for (const p of s) {
        expect(p.x).toBeGreaterThanOrEqual(46);
        expect(p.x).toBeLessThanOrEqual(w - 46);
        expect(p.y).toBeLessThan(h - 60);
      }
    }
    expect(placeApps([app('a')], 200, 500)).toEqual([]);
  });
  it('reads her headings, lists and paragraphs, and shows no marks', () => {
    expect(blocks('### Is it safe?\n**Yes** it is [1].\n\n*   Cooler is better\n1. First\n---')).toEqual([
      { kind: 'h', text: 'Is it safe?' }, { kind: 'p', text: 'Yes it is [1].' }, { kind: 'li', text: 'Cooler is better' }, { kind: 'li', text: 'First' },
    ]);
  });
  it('copies a report whole', () => {
    const r = { id: 'x', title: 'T', kind: 'channel_videos', status: 'done', step: '', created: 0, finished: 0,
      videos: [{ id: '1', title: 'One', views: 5, views_text: '5', age: '1d ago', channel: 'C', length: '', url: 'u', thumb: '' }],
      script: { text: 'HOOK', by: 'ChatGPT', n: 1, source: null } } as Report;
    expect(reportText(r)).toBe('T\n\nHOOK\n\n1. One\n   C, 5 views, 1d ago\n   u\n');
  });
  it('tells the best of a report in a sentence or two', () => {
    const v = { id: '1', title: 'Black holes', views: 5, views_text: '5M', age: '', channel: 'C', length: '', url: '', thumb: '' };
    const base = { id: 'x', title: 'T', status: 'done', step: '', created: 0, finished: 0 } as Report;
    expect(reportTalk({ ...base, kind: 'channel_videos', videos: [v], script: { text: '', by: '', n: 8, source: null } }))
      .toBe('Your report is ready. The most viewed video is “Black holes”, with 5M views. I also wrote a new script from number 8.');
    expect(reportTalk({ ...base, kind: 'web', text: '# Tea\nYes, tea is fine [1, 2]. More words.' })).toBe('Your report is ready. Yes, tea is fine.');
    expect(reportTalk({ ...base, kind: 'topic_videos', videos: [v], ask: { said: 'वीडियो ढूंढो' } })).toContain('रिपोर्ट तैयार है');
    expect(reportTalk({ ...base, status: 'failed', kind: 'web', error: 'No internet.' })).toBe("I couldn't finish this one. No internet.");
  });
  it('says what is missing and how long ago', () => {
    expect(missing('channel_videos', ' ')).toBe('Which channel?');
    expect(missing('web', 'x')).toBe('');
    expect([ago(0, 30), ago(0, 600), ago(0, 90000)]).toEqual(['just now', '10 min ago', 'yesterday']);
    expect(bar(1, 1000)).toBe('1%');
  });
});

describe('the creator desk', () => {
  const goal = (over: Partial<Goal>): Goal => ({
    id: 'g', channel: 'UC1', channel_name: 'Fire Lab', metric: 'subscribers', target: 100000, by: '', now: 12300, left: 87700,
    percent: 12, reached: false, days_left: null, need: null, pace: null, on_track: null, eta: '', ...over,
  });

  it('writes counts short', () => {
    expect([compact(950), compact(12345), compact(1_500_000), compact(2_000_000_000)]).toEqual(['950', '12.3K', '1.5M', '2B']);
  });

  it('reads a goal typed the way people say it', () => {
    expect([parseTarget('100k'), parseTarget('1.5 lakh'), parseTarget('2 crore'), parseTarget('1,00,000'), parseTarget('5')])
      .toEqual([100000, 150000, 20000000, 100000, 5]);
    expect(parseTarget('a lot')).toBeNaN();
    expect(parseTarget('')).toBeNaN();
  });

  it('says where a goal stands', () => {
    expect(goalNote(goal({ days_left: 100, need: 877 }))).toBe('100 days left: needs 877 a day. Her pace shows after a few days of notes.');
    expect(goalNote(goal({ days_left: 100, need: 877, pace: 100, on_track: false }))).toBe('100 days left: needs 877 a day, you gain about 100 a day: behind.');
    expect(goalNote(goal({ days_left: 100, need: 2.5, pace: 4, on_track: true }))).toBe('100 days left: needs 2.5 a day, you gain about 4 a day: on track.');
    expect(goalNote(goal({ pace: 120, eta: '2028-03-01' }))).toBe('At about 120 a day you reach it around 2028-03-01.');
    expect(goalNote(goal({ days_left: -2 }))).toBe('The day you set has passed.');
    expect(goalNote(goal({ reached: true }))).toBe('Reached.');
    expect(goalNote(goal({ metric: 'videos_week', left: 3 }))).toBe('3 more by Sunday.');
    expect(goalNote(goal({ metric: 'videos_week', reached: true, left: 0 }))).toBe('Met for this week.');
  });

  it('speaks of an Instagram page in followers and posts, and of what a post drew', () => {
    expect(metricsOf('instagram')).toEqual({ subscribers: 'followers', videos_week: 'posts a week' });
    expect(Object.keys(metricsOf('youtube'))).toEqual(['subscribers', 'views', 'videos_week']);
    expect(metricsOf()).toBe(metricsOf('youtube'));
    const post = { id: 'a', title: '', at: 0, views: 0, short: false, url: '' };
    expect(drew({ ...post, views: 9000 }, 'instagram')).toBe('9,000 plays');
    expect(drew({ ...post, likes: 120 }, 'instagram')).toBe('120 likes');
    expect(drew(post, 'instagram')).toBe('');
    expect(drew({ ...post, views: 1000 }, 'youtube')).toBe('1,000 views');
  });

  it('lays a week out from Monday, whatever day it is', () => {
    const week = ['2026-12-21', '2026-12-22', '2026-12-23', '2026-12-24', '2026-12-25', '2026-12-26', '2026-12-27'];
    expect(weekDays('2026-12-24')).toEqual(week);
    expect(weekDays('2026-12-21')).toEqual(week);
    expect(weekDays('2026-12-27')).toEqual(week);
    expect(weekDays('2026-12-24', 1)[0]).toBe('2026-12-28');
    expect(weekDays('2026-12-24', 1)[6]).toBe('2027-01-03');
    expect(weekDays('2026-12-24', -1)[0]).toBe('2026-12-14');
    expect(['2026-12-25', '2027-01-03', '2028-02-29'].map(dayLabel)).toEqual(['Fri 25 Dec', 'Sun 3 Jan', 'Tue 29 Feb']);
  });

  it('puts each idea where it belongs: on its day, late, waiting or done', () => {
    const idea = (id: string, day = '', done = false): Idea => ({ id, text: id, channel: '', channel_name: '', kind: '', day, done, at: 0, done_at: 0 });
    const all = [idea('fri', '2026-12-25'), idea('made', '2026-12-22', true), idea('late', '2026-12-15'), idea('wait'), idea('old', '2026-12-01', true), idea('next', '2026-12-29'), idea('free', '', true)];
    const got = sortIdeas(all, '2026-12-24', weekDays('2026-12-24'));
    expect(got.byDay['2026-12-25'].map((i) => i.id)).toEqual(['fri']);
    expect(got.byDay['2026-12-22'].map((i) => i.id)).toEqual(['made']);
    expect(got.byDay['2026-12-24']).toEqual([]);
    expect(got.late.map((i) => i.id)).toEqual(['late']);
    expect(got.waiting.map((i) => i.id)).toEqual(['wait']);
    expect(got.done.map((i) => i.id)).toEqual(['old', 'free']);
  });

  it('shows the time of the brief the way it is said', () => {
    expect(['09:00', '19:30', '00:05', '12:00', 'soon'].map(clock12)).toEqual(['9 AM', '7:30 PM', '12:05 AM', '12 PM', 'soon']);
  });
});
