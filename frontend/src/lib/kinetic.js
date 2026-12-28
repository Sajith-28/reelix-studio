/**
 * REELIX — kinetic captions: words that arrive as they are spoken, gradient letters, one huge word with a small line
 * across it, a line or a word lit up while it is said.
 * backend/services/kinetic.py draws the same thing into the exported video: change both together.
 */
import { OWN, applyTextTransform, captionFontString, captionRows, isSpecial } from './captionStyle';

/** How a word arrives: [milliseconds, scale, drop in em, turn in degrees, opacity, blur in em]. Straight lines in between. */
export const MOTIONS = {
  none: [[0, 1, 0, 0, 1, 0]],
  fade: [[0, 1, 0, 0, 0, 0], [40, 1, 0, 0, 0.36, 0], [80, 1, 0, 0, 0.64, 0], [130, 1, 0, 0, 0.878, 0], [200, 1, 0, 0, 1, 0]],
  pop: [[0, 0.62, 0, 0, 0, 0], [30, 0.712, 0, 0, 0.6, 0], [60, 0.876, 0, 0, 1, 0], [90, 1.001, 0, 0, 1, 0], [120, 1.057, 0, 0, 1, 0], [160, 1.05, 0, 0, 1, 0], [200, 1.016, 0, 0, 1, 0], [250, 0.991, 0, 0, 1, 0], [310, 0.994, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
  bounce: [[0, 0.25, 0.35, 0, 0, 0], [30, 0.444, 0.281, 0, 0.75, 0], [60, 0.814, 0.147, 0, 1, 0], [90, 1.108, 0.03, 0, 1, 0], [120, 1.221, -0.037, 0, 1, 0], [160, 1.147, -0.056, 0, 1, 0], [200, 1.005, -0.032, 0, 1, 0], [250, 0.934, -0.001, 0, 1, 0], [310, 0.984, 0.009, 0, 1, 0], [380, 1.02, 0.002, 0, 1, 0], [460, 1, 0, 0, 1, 0]],
  rise: [[0, 1, 0.62, 0, 0, 0.1], [30, 1, 0.428, 0, 0.34, 0.072], [60, 1, 0.285, 0, 0.609, 0.049], [90, 1, 0.181, 0, 0.809, 0.03], [120, 1, 0.109, 0, 0.938, 0.016], [160, 1, 0.049, 0, 1, 0.004], [200, 1, 0.018, 0, 1, 0], [250, 1, 0.003, 0, 1, 0], [310, 1, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
  drop: [[0, 1, -0.7, 0, 0, 0], [30, 1, -0.586, 0, 0.429, 0], [60, 1, -0.367, 0, 0.857, 0], [90, 1, -0.166, 0, 1, 0], [120, 1, -0.029, 0, 1, 0], [160, 1, 0.05, 0, 1, 0], [200, 1, 0.055, 0, 1, 0], [250, 1, 0.026, 0, 1, 0], [310, 1, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
  blur: [[0, 1.1, 0, 0, 0, 0.34], [30, 1.078, 0, 0, 0.234, 0.275], [60, 1.06, 0, 0, 0.438, 0.218], [90, 1.044, 0, 0, 0.609, 0.167], [120, 1.032, 0, 0, 0.75, 0.122], [160, 1.019, 0, 0, 0.889, 0.074], [200, 1.011, 0, 0, 0.972, 0.038], [250, 1.004, 0, 0, 1, 0.009], [310, 1.001, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
  slam: [[0, 2.1, 0, 0, 0, 0.12], [30, 1.903, 0, 0, 0.5, 0.08], [60, 1.504, 0, 0, 1, 0.04], [90, 0.96, 0, 0, 1, 0], [120, 0.975, 0, 0, 1, 0], [160, 1.003, 0, 0, 1, 0], [200, 1.01, 0, 0, 1, 0], [250, 1.001, 0, 0, 1, 0], [310, 0.998, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
  tilt: [[0, 0.7, 0.25, -11, 0, 0], [30, 0.764, 0.154, -9.061, 0.6, 0], [60, 0.883, 0.086, -5.025, 1, 0], [90, 0.984, 0.042, -1.086, 1, 0], [120, 1.037, 0.016, 1.527, 1, 0], [160, 1.046, 0.002, 2.566, 1, 0], [200, 1.022, 0, 1.745, 1, 0], [250, 0.997, 0, 0.185, 1, 0], [310, 0.993, 0, -0.597, 1, 0], [380, 1, 0, 0, 1, 0]],
  reveal: [[0, 1, 1.12, 0, 1, 0], [30, 1, 0.806, 0, 1, 0], [60, 1, 0.563, 0, 1, 0], [90, 1, 0.38, 0, 1, 0], [120, 1, 0.245, 0, 1, 0], [160, 1, 0.126, 0, 1, 0], [200, 1, 0.056, 0, 1, 0], [250, 1, 0.015, 0, 1, 0], [310, 1, 0.001, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
};
export const MOTION_LABELS = {
  pop: 'Pop', bounce: 'Bounce', rise: 'Rise', drop: 'Drop', reveal: 'Slide up', blur: 'Blur in', slam: 'Slam', tilt: 'Tilt', fade: 'Fade', none: 'None',
};
export const RAMP = 0.08; // seconds a word takes to light up and to calm down again
export const EXIT = 0.06; // seconds a caption takes to leave
export const GAP = 0.26; // between words, in em
export const BLOCK_STEPS = 6;

/** Kinetic captions belong to the ordinary renderer; blend modes and Negative Text keep their own. */
export const isKinetic = (style) => Boolean(style?.kinetic) && style.renderer !== 'negative' && (style.mixBlendMode || 'normal') === 'normal';

const bare = (w) => String((typeof w === 'string' ? w : w?.word) || '').toLowerCase().replace(/[^\p{L}\p{N}\u0B80-\u0BFF]/gu, '');
const clamp01 = (v) => Math.max(0, Math.min(1, v));

export const isKey = isSpecial;

/** The huge word: the last highlighted one, else the longest (the later one of equals). */
export function heroIndex(words, keywords) {
  let best = 0;
  words.forEach((w, i) => { if (bare(w).length >= bare(words[best]).length) best = i; });
  words.forEach((w, i) => { if (isKey(w, keywords)) best = i; });
  return best;
}

/** The marked words at the end of a caption, when they are the only ones: they fill the lower line of a 'duo' template. Where that line starts, or -1. */
function tailOf(words, per) {
  const at = words.findIndex((w) => w?.em);
  return at > 0 && words.length - at <= per && words.slice(at).every((w) => w?.em) ? at : -1;
}
const looseDuo = (words, style, keywords) => style.kineticLayout === 'duo' && keywords === OWN && tailOf(words, Math.max(1, Number(style.maxWordsPerLine) || 3)) < 0;

/** The words inside a line that wear the second font of their template. Mirrors picks_of() in kinetic.py. */
export function picksOf(words, style, keywords) {
  if (style.kineticLayout !== 'mix' && !looseDuo(words, style, keywords)) return new Set();
  if (keywords !== OWN) return new Set(words.length ? [heroIndex(words, keywords)] : []);
  return new Set(words.flatMap((w, i) => (w?.em ? [i] : [])));
}

/** The words that look special right now: what "Emphasize" shows as pressed. */
export function specialNow(caption, style, keywords) {
  const words = wordList(caption);
  const named = words.flatMap((w, i) => (isKey(w, keywords) ? [i] : []));
  if (!words.length) return [];
  if (isKinetic(style) && style.kineticLayout === 'hero') return [heroIndex(words, keywords)];
  if (isKinetic(style) && style.kineticLayout === 'mix') return [...picksOf(words, style, keywords)];
  const duo = isKinetic(style) ? style.kineticLayout === 'duo' : style.captionLayout === 'duo';
  if (duo && keywords !== OWN) { const low = captionRows(words, { ...style, captionLayout: 'duo' }, keywords).find((r) => r.lower); return low ? low.words.map((_, k) => low.first + k) : named; }
  return named;
}
const wordList = (caption) => { const text = String(caption?.translated_text || '').split(/\s+/).filter(Boolean); return caption?.words?.length === text.length ? caption.words : text.map((word) => ({ word })); };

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
/** Width and ink of a word at font size 1, letter spacing left out. `mid`: how far the baseline lies below the middle of the line box. */
function measure(text, face) {
  if (!ctx) ctx = document.createElement('canvas').getContext('2d');
  ctx.font = captionFontString(face, 100);
  const m = ctx.measureText(text);
  return { width: m.width / 100, up: m.actualBoundingBoxAscent / 100, down: m.actualBoundingBoxDescent / 100, mid: (m.fontBoundingBoxAscent - m.fontBoundingBoxDescent) / 200 };
}

/** Cuts words into rows of at most `per` that are as equally wide as they can be: [number of words in each row]. */
export function balanced(widths, per, gap = GAP) {
  const rows = Math.ceil(widths.length / per);
  let best = null;
  const walk = (from, left, sizes, sum) => {
    if (left === 0) {
      if (from === widths.length && (!best || sum < best.sum - 1e-6)) best = { sum, sizes };
      return;
    }
    for (let n = Math.min(per, widths.length - from - (left - 1)); n >= 1; n -= 1) {
      const wide = widths.slice(from, from + n).reduce((x, y) => x + y, 0) + gap * (n - 1);
      walk(from + n, left - 1, [...sizes, n], sum + wide * wide);
    }
  };
  if (rows > 4) return Array.from({ length: rows }, (_, i) => Math.min(per, widths.length - i * per));
  walk(0, rows, [], 0);
  return best ? best.sizes : [];
}

/**
 * Rows of a caption, everything in em of the caption's font size except what is inside a row, which is in em of the row's own.
 * [{ words, first, role: 'base'|'small'|'hero', scale, y, h, lefts, widths, width, faces, sizes, tops }], and the height of it all.
 * `limit` is the widest a row may be, in em.
 */
export function kineticLayout(words, style, limit = Infinity, keywords = []) {
  const per = Math.max(1, Number(style.maxWordsPerLine) || 3);
  const line = Number(style.lineHeight) || 1.05;
  const space = style.wordGap ?? GAP;
  const spacing = (Number(style.letterSpacing) || 0) / (Number(style.fontSize) || 28);
  const picked = picksOf(words, style, keywords);
  const measured = (list, first, role, scale) => {
    const inks = [];
    const faces = list.map((_, i) => faceOf(style, picked.has(first + i) ? 'small' : role));
    const sizes = list.map((_, i) => (picked.has(first + i) ? Number(style.accentScale) || 1 : 1));
    const widths = list.map((w, i) => {
      const other = role === 'small' || picked.has(first + i);
      const t = shown(w, style, other ? 'small' : role);
      const m = measure(t, faces[i]);
      inks.push(m);
      return (m.width + (other ? 0 : spacing) * t.length) * sizes[i];
    });
    const lefts = widths.map((_, i) => widths.slice(0, i).reduce((a, b) => a + b, 0) + space * i);
    // Words of different size stand on one baseline
    const stands = inks.map((m, i) => (line / 2 + m.mid) * sizes[i]);
    const plain = stands.filter((_, i) => !picked.has(first + i));
    const base = Math.max(...(plain.length ? plain : stands)); // a larger word does not push its line down
    return { words: list, first, role, scale, lefts, widths, faces, sizes, tops: stands.map((v) => base - v), base,
      up: Math.max(0, ...inks.map((m, i) => m.up * sizes[i])), down: Math.max(0, ...inks.map((m, i) => m.down * sizes[i])),
      width: widths.reduce((a, b) => a + b, 0) + space * Math.max(0, list.length - 1), y: 0, h: 0 };
  };
  const chunk = (from, to, role, scale) => {
    if (to <= from) return [];
    const all = measured(words.slice(from, to), from, role === 'one' ? 'base' : role, scale);
    let at = from;
    return balanced(all.widths, role === 'one' ? 1 : per, space).map((n) => { at += n; return measured(words.slice(at - n, at), at - n, role === 'one' ? 'base' : role, scale); });
  };
  const fit = (rows) => {
    const widest = Math.max(0, ...rows.map((r) => r.width * r.scale));
    if (widest > limit) rows.forEach((r) => { r.scale *= limit / widest; });
    rows.forEach((r) => { r.h = line * r.scale; });
    return rows;
  };
  const done = (rows) => ({ rows, height: Math.max(0, ...rows.map((r) => r.y + r.h)), width: Math.max(0, ...rows.map((r) => r.width * r.scale)) });
  if (!words.length) return { rows: [], height: 0, width: 0 };

  if (style.kineticLayout === 'one') return done(fit(chunk(0, words.length, 'one', 1)));
  if (style.kineticLayout === 'duo' && !looseDuo(words, style, keywords)) { // the last words on a line of their own in the accent font, tucked under the rest
    const cut = keywords === OWN ? tailOf(words, per) : captionRows(words, { ...style, captionLayout: 'duo' }, keywords).find((r) => r.lower).first;
    const upper = fit(chunk(0, cut, 'base', 1));
    const [lower] = fit([measured(words.slice(cut), cut, 'small', Number(style.accentScale) || 1)]);
    upper.forEach((r, i) => { r.y = i * r.h; });
    const above = upper[upper.length - 1];
    lower.y = above ? above.y + above.base * above.scale + (style.heroGap ?? 0.24) - (lower.base - lower.up) * lower.scale : 0;
    const top = Math.min(0, lower.y);
    const both = [...upper, lower];
    both.forEach((r) => { r.y -= top; });
    return done(both);
  }
  if (style.kineticLayout !== 'hero') {
    const rows = chunk(0, words.length, 'base', 1);
    if (style.kineticLayout === 'stack') { // every row as wide as the widest one, like a poster
      const widest = Math.max(...rows.map((r) => r.width));
      rows.forEach((r) => { r.scale = Math.min(Number(style.heroScale) || 1.8, widest / Math.max(0.01, r.width)); });
    }
    fit(rows);
    rows.forEach((r, i) => { // a larger word needs a little more room under the line above it
      r.y = i ? rows[i - 1].y + rows[i - 1].h + 0.6 * Math.max(0, -Math.min(...r.tops)) * r.scale : 0;
    });
    return done(rows);
  }
  const at = heroIndex(words, keywords);
  const hero = measured([words[at]], at, 'hero', 1);
  hero.scale = Math.min(Number(style.heroScale) || 3, limit / Math.max(0.01, hero.width));
  hero.h = line * hero.scale;
  const small = Number(style.accentScale) || 1;
  const gap = (style.heroGap ?? 0.24) * small;
  const before = fit(chunk(0, at, 'small', small));
  const after = fit(chunk(at + 1, words.length, 'small', small));
  // The small lines keep the same distance to the ink of the huge word whatever its font: one gap above, one below.
  // With heroCross the line before runs across the word instead, unless it is so long that it would hide it.
  const long = Math.max(0, ...before.map((r) => r.width * r.scale)) > 0.62 * hero.width * hero.scale;
  const last = before[before.length - 1];
  const inkTop = (hero.base - hero.up) * hero.scale;
  const inkEnd = (hero.base + hero.down) * hero.scale;
  if (last) {
    const foot = style.heroCross != null && !long ? inkTop + (inkEnd - inkTop) * style.heroCross + (last.up * last.scale) / 2 : inkTop - gap;
    before.forEach((r, i) => { r.y = foot - last.base * last.scale - last.h * (before.length - 1 - i); });
  }
  if (after.length) after.forEach((r, i) => { r.y = inkEnd + gap - (after[0].base - after[0].up) * after[0].scale + after[0].h * i; });
  const rows = [...before, hero, ...after];
  const top = Math.min(...rows.map((r) => r.y));
  rows.forEach((r) => { r.y -= top; });
  return done(rows);
}

/** Colours between two hex colours; 0 is the first, 1 the second. */
export function mix(a, b, p) {
  const read = (c) => [1, 3, 5].map((i) => parseInt(String(c).slice(i, i + 2), 16) || 0);
  const [x, y] = [read(a), read(b)];
  return `#${x.map((v, i) => Math.round(v + (y[i] - v) * p).toString(16).padStart(2, '0')).join('')}`;
}

/** The colours of the highlight from first to last. A template's extra steps count only while its two ends are unchanged. */
export function highlightSteps(style) {
  const [a, b, steps] = [style.highlightColor || '#facc15', style.highlightColor2, style.highlightSteps];
  if (!b) return [a];
  return Array.isArray(steps) && steps.length > 2 && steps[0] === a && steps[steps.length - 1] === b ? steps : [a, b];
}

/** A shadow in three layers: a crisp dark edge, a soft one close by, a wide shade. [down, blur, opacity] in design px. Mirrors studio_shadow(). */
export function studioShadow(style) {
  const wide = style.shadowBlur ?? 18;
  const o = style.shadowOpacity ?? 1;
  return [[0.05 * wide, 0.07 * wide, 0.5 * o], [0.12 * wide, 0.36 * wide, 0.4 * o], [0.2 * wide, wide, 0.34 * o]];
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
export function wordState(style, { start, next, row, hero, pick, key, last }, capStart, capEnd, t) {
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
    opacity: there ? seen * (future + (1 - future) * lit) * (1 + (past - 1) * calm) * (style.exit ? clamp01((capEnd - t) / EXIT) : 1) : 0,
    scale: grow * (1 + ((style.activeScale ?? 1) - 1) * lit * (1 - calm)),
    drop, turn, blur, lit,
    active,
    said: t >= start,
    past: !last && t >= next,
    boxed: boxed && active,
    strong: emphasis === 'word' ? active || (key && !boxed)
      : emphasis === 'row' ? t >= row.start && (row.last || t < row.next)
      : emphasis === 'hero' ? hero : emphasis === 'pick' ? pick : false,
  };
}
