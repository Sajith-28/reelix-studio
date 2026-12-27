/**
 * REELIX — kinetic captions: words that arrive as they are spoken, gradient letters, one huge word with a small line
 * across it, a line or a word lit up while it is said.
 * backend/services/kinetic.py draws the same thing into the exported video: change both together.
 */
import { applyTextTransform, captionFontString, groupWordsIntoLines } from './captionStyle';

/** How a word arrives: [milliseconds, scale, drop in em, turn in degrees, opacity, blur in em]. Straight lines in between. */
export const MOTIONS = {
  none: [[0, 1, 0, 0, 1, 0]],
  fade: [[0, 1, 0, 0, 0, 0], [140, 1, 0, 0, 1, 0]],
  pop: [[0, 0.6, 0, 0, 0, 0], [60, 1.12, 0, 0, 1, 0], [120, 0.97, 0, 0, 1, 0], [180, 1, 0, 0, 1, 0]],
  bounce: [[0, 0.3, 0.25, 0, 0, 0], [70, 1.22, -0.1, 0, 1, 0], [140, 0.92, 0.03, 0, 1, 0], [210, 1.05, 0, 0, 1, 0], [270, 1, 0, 0, 1, 0]],
  rise: [[0, 1, 0.6, 0, 0, 0], [50, 1, 0.27, 0, 0.5, 0], [110, 1, 0.07, 0, 0.9, 0], [180, 1, 0, 0, 1, 0]],
  drop: [[0, 1, -0.7, 0, 0, 0], [60, 1, -0.2, 0, 0.7, 0], [110, 1, 0.08, 0, 1, 0], [180, 1, 0, 0, 1, 0]],
  blur: [[0, 1.14, 0, 0, 0, 0.3], [80, 1.06, 0, 0, 0.55, 0.13], [220, 1, 0, 0, 1, 0]],
  slam: [[0, 2.2, 0, 0, 0, 0.08], [80, 0.94, 0, 0, 1, 0], [140, 1.04, 0, 0, 1, 0], [200, 1, 0, 0, 1, 0]],
  tilt: [[0, 0.6, 0.2, -14, 0, 0], [80, 1.08, 0, 5, 1, 0], [150, 0.98, 0, -2, 1, 0], [210, 1, 0, 0, 1, 0]],
};
export const MOTION_LABELS = {
  pop: 'Pop', bounce: 'Bounce', rise: 'Rise', drop: 'Drop', blur: 'Blur in', slam: 'Slam', tilt: 'Tilt', fade: 'Fade', none: 'None',
};
export const RAMP = 0.08; // seconds a word takes to light up and to calm down again
export const GAP = 0.26; // between words, in em
export const BLOCK_STEPS = 6;

/** Kinetic captions belong to the ordinary renderer; blend modes and Negative Text keep their own. */
export const isKinetic = (style) => Boolean(style?.kinetic) && style.renderer !== 'negative' && (style.mixBlendMode || 'normal') === 'normal';

const bare = (w) => String((typeof w === 'string' ? w : w?.word) || '').toLowerCase().replace(/[^\p{L}\p{N}\u0B80-\u0BFF]/gu, '');
const clamp01 = (v) => Math.max(0, Math.min(1, v));

export const isKey = (word, keywords) => {
  const text = bare(word);
  return Boolean(text) && (keywords || []).some((k) => typeof k === 'string' && bare(k) === text);
};

/** The huge word: the last highlighted one, else the longest (the later one of equals). */
export function heroIndex(words, keywords) {
  let best = 0;
  words.forEach((w, i) => { if (bare(w).length >= bare(words[best]).length) best = i; });
  words.forEach((w, i) => { if (isKey(w, keywords)) best = i; });
  return best;
}

/** The font of a row: the small line across a huge word has its own. */
export function faceOf(style, role) {
  const small = role === 'small' && style.accentFontFamily;
  return small
    ? { fontFamily: style.accentFontFamily, fontWeight: style.accentWeight || 400, italic: Boolean(style.accentItalic) }
    : { fontFamily: style.fontFamily, fontWeight: style.fontWeight, italic: Boolean(style.italic) };
}

export const shown = (word, style, role) =>
  applyTextTransform((typeof word === 'string' ? word : word?.word) || '', role === 'small' && style.accentTransform ? style.accentTransform : style.textTransform);

let ctx = null;
/** Width of a word at 1px font size, letter spacing left out. */
function emWidth(text, face) {
  if (!ctx) ctx = document.createElement('canvas').getContext('2d');
  ctx.font = captionFontString(face, 100);
  return ctx.measureText(text).width / 100;
}

/**
 * Rows of a caption, everything in em of the caption's font size except `lefts` and `width`, which are em of the row's own size.
 * [{ words, first, role: 'base'|'small'|'hero', scale, y, h, lefts, widths, width }], and the height of it all.
 * `limit` is the widest a row may be, in em.
 */
export function kineticLayout(words, style, limit = Infinity, keywords = []) {
  const per = Math.max(1, Number(style.maxWordsPerLine) || 3);
  const line = Number(style.lineHeight) || 1.05;
  const spacing = (Number(style.letterSpacing) || 0) / (Number(style.fontSize) || 28);
  const measured = (list, first, role, scale) => {
    const face = faceOf(style, role);
    const widths = list.map((w) => { const t = shown(w, style, role); return emWidth(t, face) + (role === 'small' ? 0 : spacing) * t.length; });
    const lefts = widths.map((_, i) => widths.slice(0, i).reduce((a, b) => a + b, 0) + GAP * i);
    return { words: list, first, role, scale, lefts, widths, width: widths.reduce((a, b) => a + b, 0) + GAP * Math.max(0, list.length - 1), y: 0, h: 0 };
  };
  const chunk = (from, to, role, scale) => (to > from ? groupWordsIntoLines(words.slice(from, to), role === 'one' ? 1 : per)
    .map((row, i) => measured(row, from + i * (role === 'one' ? 1 : per), role === 'one' ? 'base' : role, scale)) : []);
  const fit = (rows) => {
    const widest = Math.max(0, ...rows.map((r) => r.width * r.scale));
    if (widest > limit) rows.forEach((r) => { r.scale *= limit / widest; });
    rows.forEach((r) => { r.h = line * r.scale; });
    return rows;
  };
  const done = (rows) => ({ rows, height: Math.max(0, ...rows.map((r) => r.y + r.h)), width: Math.max(0, ...rows.map((r) => r.width * r.scale)) });
  if (!words.length) return { rows: [], height: 0, width: 0 };

  if (style.kineticLayout === 'one') return done(fit(chunk(0, words.length, 'one', 1)));
  if (style.kineticLayout !== 'hero') {
    const rows = fit(chunk(0, words.length, 'base', 1));
    rows.forEach((r, i) => { r.y = i * r.h; });
    return done(rows);
  }
  const at = heroIndex(words, keywords);
  const hero = measured([words[at]], at, 'hero', 1);
  hero.scale = Math.min(Number(style.heroScale) || 3, limit / Math.max(0.01, hero.width));
  hero.h = line * hero.scale;
  const small = Number(style.accentScale) || 1;
  const before = fit(chunk(0, at, 'small', small));
  const after = fit(chunk(at + 1, words.length, 'small', small));
  // The line before the huge word crosses it at heroCross of its height, the line after it at heroAfter.
  // A long line would hide the word: it goes above it.
  const long = Math.max(0, ...before.map((r) => r.width * r.scale)) > 0.7 * hero.width * hero.scale;
  const cross = long ? Math.min(style.heroCross ?? 0.2, -0.08) : style.heroCross ?? 0.2;
  before.forEach((r, i) => { r.y = hero.h * cross - r.h / 2 - r.h * (before.length - 1 - i); });
  after.forEach((r, i) => { r.y = hero.h * (style.heroAfter ?? 0.86) - r.h / 2 + r.h * i; });
  const rows = [...before, hero, ...after];
  const top = Math.min(...rows.map((r) => r.y));
  rows.forEach((r) => { r.y -= top; });
  return done(rows);
}

/** When each word is said: [{ start, next }]. The first starts with the caption, and each lasts until the one after it. */
export function wordTimes(words, start, end) {
  const n = words.length;
  const known = words.some((w) => Number.isFinite(w?.start));
  let last = start;
  const starts = words.map((w, i) => {
    let at = i === 0 ? start : Number.isFinite(w?.start) ? w.start : known ? last : start + ((end - start) * i) / n;
    at = Math.max(last, Math.min(end, at));
    last = at;
    return at;
  });
  return starts.map((s, i) => ({ start: s, next: i + 1 < n ? starts[i + 1] : end }));
}

/** [scale, drop, turn, opacity, blur] of a motion, `ms` after it began. */
export function sampleMotion(name, ms) {
  const keys = MOTIONS[name] || MOTIONS.none;
  if (ms >= keys[keys.length - 1][0]) return keys[keys.length - 1].slice(1);
  if (ms <= 0) return keys[0].slice(1);
  const i = keys.findIndex((k) => k[0] > ms);
  const [a, b] = [keys[i - 1], keys[i]];
  const p = (ms - a[0]) / (b[0] - a[0]);
  return a.slice(1).map((v, j) => v + (b[j + 1] - v) * p);
}

/** How one word looks at time t. `row` holds the times of its row, `last` says that nothing follows it. */
export function wordState(style, { start, next, row, hero, key, last }, capStart, t) {
  const from = style.reveal === 'word' ? start : capStart;
  const there = t >= from;
  const [grow, drop, turn, seen, blur] = sampleMotion(style.motion, (t - from) * 1000);
  const lit = clamp01((t - start) / RAMP);
  const calm = last ? 0 : clamp01((t - next) / RAMP);
  const active = t >= start && (last || t < next);
  const future = style.futureOpacity ?? 1;
  const past = style.pastOpacity ?? 1;
  const emphasis = style.emphasis || 'word';
  const boxed = style.highlightMode === 'box';
  return {
    opacity: there ? seen * (future + (1 - future) * lit) * (1 + (past - 1) * calm) : 0,
    scale: grow * (1 + ((style.activeScale ?? 1) - 1) * lit * (1 - calm)),
    drop, turn, blur,
    active,
    said: t >= start,
    boxed: boxed && active,
    strong: emphasis === 'word' ? active || (key && !boxed)
      : emphasis === 'row' ? t >= row.start && (row.last || t < row.next)
      : emphasis === 'hero' ? hero : false,
  };
}
