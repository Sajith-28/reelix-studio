/**
 * REELIX — draws a client edit live over the clean video.
 *
 * This mirrors backend/services/compositor.py, which draws the export: same order, same timing, same numbers.
 * Titles arrive as sheets of finished animation frames, so their lettering is exactly the exported one. Only
 * position, size and angle are applied here, which is why moving something shows immediately, playing or paused.
 */

import { viewAt } from './camera.js';

export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const ease = (x) => 1 - (1 - clamp(x, 0, 1)) ** 3;
const glide = (x) => 1 - (1 - clamp(x, 0, 1)) ** 4;
const smooth = (x) => { const v = clamp(x, 0, 1); return v * v * (3 - 2 * v); };
const pulse = (d, rise, fall) => (d > -rise && d <= 0 ? Math.max(0, 1 + d / rise) : d > 0 && d < fall ? Math.max(0, 1 - d / fall) : 0);
const num = (v, fallback) => (v === null || v === undefined || Number.isNaN(Number(v)) ? fallback : Number(v));
const RAD = Math.PI / 180;
const RED = 'rgb(255,34,24)';

/** Same rule as is_back() in the exporter: drawn between the background and the speaker. */
export const isBack = (e) => (e.type === 'media'
  ? Boolean(e.file) && (e.layout === 'behind' || (e.layout === 'card' && Boolean(e.behind)))
  : Boolean(e.behind) && e.type !== 'follow');

/** What a drag, resize or turn changes. These never need the server. */
export const LIVE_KEYS = ['dx', 'dy', 'rot', 'px', 'py', 'pz', 'h', 'cx', 'cy', 'cw'];
const LIVE_OPTIONS = ['logo_x', 'logo_y', 'logo_w', 'logo_rot', 'zoom', 'zooms', 'zoom_amount', 'keep_people', 'frame'];
const without = (o, keys) => Object.fromEntries(Object.entries(o || {}).filter(([k]) => !keys.includes(k)));
const still = (parts) => Object.fromEntries(Object.entries(parts || {}).map(([k, q]) => [k, [q.size || 1, q.font || null, q.em ?? null]]).filter(([, [size, font, em]]) => size !== 1 || font || em !== null));
export const layersKey = (plan, options) => JSON.stringify([(plan || []).map((e) => ({ ...without(e, [...LIVE_KEYS, 'line', 'peaks', 'vol', 'main', 'name', 'ar', 'track']), parts: still(e.parts) })), without(options, LIVE_OPTIONS)]);

// ───────────── where things are ─────────────
// A pose is a box in pixels of the stage: centre, size and angle. Every handle works on poses only.

/** The pose of an element, or of the logo (id "logo"). Null when it cannot be shown. */
export function poseOf(id, element, layer, options, layers) {
  const { W, H } = layers;
  if (id === 'logo') {
    if (!layers.logo) return null;
    const w = clamp(num(options.logo_w, 0.215) || 0.215, 0.06, 0.9) * W;
    const h = w * layers.logo.ratio;
    return {
      kind: 'free', x: options.logo_x != null ? options.logo_x * W : W * 0.965 - w / 2, y: options.logo_y != null ? options.logo_y * H : 0.034 * H + h / 2,
      w, h, rot: num(options.logo_rot, 0), scale: w / W, min: 0.06, max: 0.9,
    };
  }
  if (!element) return null;
  if (element.type === 'media') {
    if (!element.file) return null;
    if (element.layout === 'full') return { kind: 'full', x: W / 2, y: H / 2, w: W, h: H, rot: 0 };
    if (element.layout === 'behind') {
      const h = clamp(num(element.h, 0.315) || 0.315, 0.16, 0.6) * H;
      return { kind: 'band', x: W / 2, y: h / 2, w: W, h, rot: 0 };
    }
    const cw = clamp(num(element.cw, 0.76) || 0.76, 0.2, 1);
    return { kind: 'free', x: num(element.cx, 0.5) * W, y: num(element.cy, 0.7395) * H, w: cw * W, h: element.ar ? (cw * W) / clamp(num(element.ar, 1.5), 0.2, 5) : cw * 0.3224 * H, rot: num(element.rot, 0), scale: cw, min: 0.2, max: 1 };
  }
  if (!layer?.parts?.length) return null;
  const group = groupOf(element, layer, layers);
  const key = id.split('/')[1];
  if (key !== undefined) {
    const part = layer.parts.find((p) => p.key === key);
    if (!part) return lineOf(element, layer, group, key)?.pose ?? null;
    const p = placeOf(element, part, group);
    return { kind: 'free', x: p.x, y: p.y, w: p.w, h: p.h, rot: p.rot, scale: p.own, min: 0.2, max: 4 };
  }
  // the whole title: the box around all its lines, measured along the title's own angle
  const { x0, y0, x1, y1 } = around(element, layer, group);
  const [mx, my] = turn((x0 + x1) / 2, (y0 + y1) / 2, group.rot);
  return { kind: 'free', x: group.x + mx, y: group.y + my, w: x1 - x0, h: y1 - y0, rot: group.rot, scale: group.size, min: 0.2, max: 4 };
}

const turn = (x, y, degrees) => {
  const [c, s] = [Math.cos(degrees * RAD), Math.sin(degrees * RAD)];
  return [x * c - y * s, x * s + y * c];
};

/** The point a title grows and turns around, its size and its angle. */
function groupOf(element, layer, { W, H }) {
  return {
    W, H, ax: layer.anchor[0] * W, ay: layer.anchor[1] * H, x: (layer.anchor[0] + num(element.dx, 0)) * W, y: (layer.anchor[1] + num(element.dy, 0)) * H,
    size: clamp(num(element.size, 1) || 1, 0.2, 4), rot: num(element.rot, 0),
  };
}

/** Where one line (or word) of a title ends up: its own place, size and angle inside those of the title. */
function placeOf(element, part, g) {
  const q = element.parts?.[part.key] || {};
  const own = clamp(num(q.size, 1) || 1, 0.2, 4);
  const [bx, by] = [((part.box[0] + part.box[2]) / 2) * g.W, ((part.box[1] + part.box[3]) / 2) * g.H];
  const home = [(bx - g.ax) / part.grow, (by - g.ay) / part.grow];
  const v = [g.size * (home[0] + num(q.dx, 0) * g.W), g.size * (home[1] + num(q.dy, 0) * g.H)];
  const [x, y] = turn(v[0], v[1], g.rot);
  const k = (g.size * own) / part.size;
  return { x: g.x + x, y: g.y + y, v, home, bx, by, k, own, angle: num(q.rot, 0), rot: g.rot + num(q.rot, 0), w: (part.box[2] - part.box[0]) * g.W * k, h: (part.box[3] - part.box[1]) * g.H * k };
}

function around(element, layer, g) {
  const box = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity };
  layer.parts.forEach((part) => {
    const p = placeOf(element, part, g);
    [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(([a, b]) => {
      const [x, y] = turn((a * p.w) / 2, (b * p.h) / 2, p.angle);
      Object.assign(box, { x0: Math.min(box.x0, p.v[0] + x), y0: Math.min(box.y0, p.v[1] + y), x1: Math.max(box.x1, p.v[0] + x), y1: Math.max(box.y1, p.v[1] + y) });
    });
  });
  return box;
}

/** A line whose words are pieces of their own, taken as one thing: its box, and where each word stands in it. */
function lineOf(element, layer, g, line) {
  const words = layer.parts.filter((p) => p.key.startsWith(`${line}.`)).map((part) => ({ key: part.key, ...placeOf(element, part, g) }));
  if (!words.length) return null;
  const angle = words.every((w) => w.angle === words[0].angle) ? words[0].angle : 0; // measured along the words when they lean together
  const box = [Infinity, Infinity, -Infinity, -Infinity];
  words.forEach((w) => {
    const [cx, cy] = turn(w.v[0], w.v[1], -angle);
    [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(([a, b]) => {
      const [x, y] = turn((a * w.w) / 2, (b * w.h) / 2, w.angle - angle);
      box[0] = Math.min(box[0], cx + x); box[1] = Math.min(box[1], cy + y); box[2] = Math.max(box[2], cx + x); box[3] = Math.max(box[3], cy + y);
    });
  });
  const middle = turn((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, angle);
  const [x, y] = turn(middle[0], middle[1], g.rot);
  return { words, middle, angle, pose: { kind: 'free', x: g.x + x, y: g.y + y, w: box[2] - box[0], h: box[3] - box[1], rot: g.rot + angle, scale: words[0].own, min: 0.2, max: 4 } };
}

/** The plan (or option) values that put something at a pose. */
export function valuesFor(id, element, layer, pose, layers) {
  const { W, H } = layers;
  const r = (v) => Math.round(v * 10000) / 10000;
  const tidy = (v) => Math.round((((((v + 180) % 360) + 360) % 360) - 180) * 10) / 10;
  if (id === 'logo') return { logo_x: r(pose.x / W), logo_y: r(pose.y / H), logo_w: r(pose.scale), logo_rot: tidy(pose.rot) };
  if (element.type === 'media') return { cx: r(pose.x / W), cy: r(pose.y / H), cw: r(pose.scale), rot: tidy(pose.rot) };
  const g = groupOf(element, layer, layers);
  const key = id.split('/')[1];
  const scale = Math.round(pose.scale * 1000) / 1000;
  if (key !== undefined) {
    const part = layer.parts.find((p) => p.key === key);
    if (!part) { // a whole line: every word keeps its place in it
      const line = lineOf(element, layer, g, key);
      const f = pose.scale / line.pose.scale;
      const lean = pose.rot - line.pose.rot;
      const to = turn(pose.x - g.x, pose.y - g.y, -g.rot);
      const parts = { ...element.parts };
      line.words.forEach((w) => {
        const [vx, vy] = turn((w.v[0] - line.middle[0]) * f, (w.v[1] - line.middle[1]) * f, lean);
        parts[w.key] = { ...parts[w.key], dx: r(((to[0] + vx) / g.size - w.home[0]) / W), dy: r(((to[1] + vy) / g.size - w.home[1]) / H),
          size: Math.round(clamp(w.own * f, 0.2, 4) * 1000) / 1000, rot: tidy(w.angle + lean) };
      });
      return { parts };
    }
    const { home } = placeOf(element, part, g);
    const [vx, vy] = turn(pose.x - g.x, pose.y - g.y, -g.rot);
    const q = { ...element.parts?.[key], dx: r((vx / g.size - home[0]) / W), dy: r((vy / g.size - home[1]) / H), size: scale, rot: tidy(pose.rot - g.rot) };
    return { parts: { ...element.parts, [key]: q } };
  }
  const { x0, y0, x1, y1 } = around(element, layer, g);
  const f = pose.scale / g.size;
  const [mx, my] = turn(((x0 + x1) / 2) * f, ((y0 + y1) / 2) * f, pose.rot);
  return { dx: r((pose.x - mx) / W - layer.anchor[0]), dy: r((pose.y - my) / H - layer.anchor[1]), size: scale, rot: tidy(pose.rot) };
}

/** How many pixels a picture can travel inside its frame, so it follows the pointer exactly. */
export function pictureTravel(element, media, pose, layers) {
  const [iw, ih] = media?.size || [0, 0];
  if (!iw) return [0, 0];
  const w = pose.w;
  const h = pose.kind === 'band' ? pose.h + 0.03 * layers.H : pose.h;
  const z = clamp(num(element.pz, 1) || 1, 1, 4);
  const cover = Math.max(w / iw, h / ih) * (media.video ? 1 : 1.07);
  return [iw * cover * z - w, ih * cover * z - h];
}

// ───────────── lines and words ─────────────
// A line is called "top", "bottom", "text" or "line0"; a word of a split line "bottom.1".

const lineText = (e, line) => (line.startsWith('line') ? e.lines?.[Number(line.slice(4))]?.text : e[line]) ?? '';
const setLine = (e, line, text) => (line.startsWith('line')
  ? { check: false, lines: e.lines.map((l, i) => (i === Number(line.slice(4)) ? { ...l, text } : l)) } : { [line]: text });
export const linesOf = (e) => (e.lines ? e.lines.map((_, i) => `line${i}`) : ['top', 'bottom', 'text'].filter((k) => e[k] !== undefined));

export function textOf(e, key) {
  const [line, word] = key.split('.');
  return word === undefined ? lineText(e, line) : lineText(e, line).split(/\s+/).filter(Boolean)[Number(word)] ?? '';
}

/** The change that gives a line or a word another text. Emptying a word takes it out of its line. */
export function retype(e, key, text) {
  const [line, word] = key.split('.');
  if (word === undefined) return { ...setLine(e, line, text), ...oneLeft(e, line, text) };
  const at = Number(word);
  const words = lineText(e, line).split(/\s+/).filter(Boolean);
  const clean = text.trim();
  if (clean) return setLine(e, line, words.map((w, i) => (i === at ? clean : w)).join(' '));
  const parts = {};
  Object.entries(e.parts || {}).forEach(([k, q]) => { // the words after it move up one place, and keep their looks
    const [l, w] = k.split('.');
    if (l !== line || w === undefined || Number(w) < at) parts[k] = q;
    else if (Number(w) > at) parts[`${l}.${Number(w) - 1}`] = q;
  });
  const rest = words.filter((_, i) => i !== at).join(' ');
  return { ...setLine(e, line, rest), parts, ...oneLeft({ ...e, parts }, line, rest) };
}

/** A line with a single word is one piece again, named after the line: the look of that word goes with it. */
function oneLeft(e, line, text) {
  const n = text.trim().split(/\s+/).filter(Boolean).length;
  if (n !== 1 || !e.split?.includes(line)) return {};
  const parts = Object.fromEntries(Object.entries(e.parts || {}).filter(([k]) => k !== line && !k.startsWith(`${line}.`)));
  if (e.parts?.[`${line}.0`]) parts[line] = e.parts[`${line}.0`];
  return { split: e.split.filter((l) => l !== line), parts };
}

export const canSplit = (e, line) => lineText(e, line).trim().split(/\s+/).length > 1;

/** Turns a line into separate words, or back into one line. */
export function splitLine(e, line) {
  const split = e.split || [];
  const parts = { ...e.parts };
  if (split.includes(line)) {
    Object.keys(parts).forEach((k) => { if (k.startsWith(`${line}.`)) delete parts[k]; });
    return { split: split.filter((l) => l !== line), parts };
  }
  if (parts[line]) lineText(e, line).trim().split(/\s+/).forEach((_, i) => { parts[`${line}.${i}`] = { ...parts[line] }; });
  return { split: [...split, line], parts };
}

/**
 * Makes every word a piece of its own, so each can be dragged and styled. It looks exactly as before. Lines that were resized
 * or turned as a whole, and the ones that climb in, would change a little: those are split only when a word of them is picked.
 */
export function eachWord(e) {
  if (e.type === 'media' || e.rise) return e;
  const open = linesOf(e).filter((l) => canSplit(e, l) && !e.split?.includes(l) && (e.parts?.[l]?.size ?? 1) === 1 && !e.parts?.[l]?.rot);
  return open.reduce((x, l) => ({ ...x, ...splitLine(x, l) }), e);
}

/** The plan with every word on its own; the same object when there is nothing to do. */
export const eachWordOf = (plan) => {
  const next = (plan || []).map(eachWord);
  return next.some((e, i) => e !== plan[i]) ? next : plan;
};

/** The pieces a line consists of right now: its words, or the line itself. */
export const piecesOf = (e, line) => (e.split?.includes(line) && canSplit(e, line) ? lineText(e, line).trim().split(/\s+/).map((_, i) => `${line}.${i}`) : [line]);

// ───────────── emphasis ─────────────
// A title has a normal style and a special one: white over lime, the red of a price, the gold of a spec. A word whose look differs
// from its line carries `em`: true for the special style, false for the normal one. The export has the same rule (title_looks.special).

const lineIsSpecial = (e, line, look) => (['pair', 'price'].includes(e.type) ? line === 'bottom' : line !== 'top' || (look || 'ameen') !== 'ameen');
export const canEmphasize = (e) => Boolean(e) && !['media', 'follow', 'bye'].includes(e.type);
export const lookOf = (e, options) => e.look || options?.look || 'ameen';

/** The single pieces behind a list of keys: a line stands for its words, none at all for the whole title. */
export const singles = (e, keys) => [...new Set((keys.length ? keys : linesOf(e)).flatMap((k) => (k.includes('.') ? [k] : piecesOf(e, k))))].filter((k) => textOf(e, k).trim());

export const isEmphasized = (e, key, look) => (e.parts?.[key] ?? e.parts?.[key.split('.')[0]])?.em ?? lineIsSpecial(e, key.split('.')[0], look);

/** The change that gives these words the special style of their title, or the normal one. A font of their own makes room for it. */
export function emphasize(e, keys, on, look) {
  let x = e;
  keys.forEach((k) => { const line = k.split('.')[0]; if (k.includes('.') && !x.split?.includes(line) && canSplit(x, line)) x = { ...x, ...splitLine(x, line) }; });
  const parts = { ...x.parts };
  singles(x, keys).forEach((k) => {
    const { em: _, font: __, ...q } = parts[k] || {};
    parts[k] = on === lineIsSpecial(x, k.split('.')[0], look) ? q : { ...q, em: on };
  });
  return { ...(x.split ? { split: x.split } : {}), parts };
}

// ───────────── words that change lines ─────────────

const wordsIn = (e, line) => lineText(e, line).split(/\s+/).filter(Boolean);
const LONGEST = 40; // letters on one line; more would be too small to read

/** Puts these words, [{ text, q }], on a line of a title. */
function fillLine(e, line, list) {
  const parts = Object.fromEntries(Object.entries(e.parts || {}).filter(([k]) => k !== line && !k.startsWith(`${line}.`)));
  const several = list.length > 1;
  list.forEach(({ q }, i) => { if (q && Object.keys(q).length) parts[several ? `${line}.${i}` : line] = q; });
  return { ...e, ...setLine(e, line, list.map((w) => w.text).join(' ')), parts, split: [...(e.split || []).filter((l) => l !== line), ...(several ? [line] : [])] };
}

/** Where words of a line go: to the next line of their title, or to the title before or after it. `times`: when each title shows. */
export function lineBeside(plan, times, id, line, direction) {
  const back = direction === 'previous';
  const e = plan.find((x) => x.id === id);
  if (!e || !canEmphasize(e)) return null;
  const lines = linesOf(e);
  const beside = lines[lines.indexOf(line) + (back ? -1 : 1)];
  if (beside) return { id, line: beside };
  const when = new Map(times.map((t) => [t.id, t]));
  const row = plan.filter((x) => canEmphasize(x) && x.enabled !== false && when.has(x.id) && !isBlank(x)).sort((a, b) => when.get(a.id).start - when.get(b.id).start);
  const at = row.findIndex((x) => x.id === id);
  const goal = at < 0 ? null : row[at + (back ? -1 : 1)];
  if (!goal) return null;
  const full = linesOf(goal).filter((l) => lineText(goal, l).trim());
  return { id: goal.id, line: back ? full[full.length - 1] : full[0] };
}

/** Every word of a title in the order it is read: { line, text, q: its settings, key: what it is called when chosen }. */
export const wordsOfTitle = (e) => linesOf(e).flatMap((line) => {
  const all = wordsIn(e, line);
  const open = all.length > 1 && e.split?.includes(line);
  return all.map((text, i) => ({ line, text, q: e.parts?.[open ? `${line}.${i}` : line], key: all.length > 1 ? `${line}.${i}` : line }));
});

/** The title with only these of its words, each on its own line still. */
const refill = (e, words) => linesOf(e).reduce((x, line) => fillLine(x, line, words.filter((w) => w.line === line)), e);

/** The title with the lines of these words taken apart, so that each word can be chosen. */
export const opened = (e, keys) => keys.reduce((x, k) => { const line = k.split('.')[0]; return k.includes('.') && !x.split?.includes(line) ? { ...x, ...splitLine(x, line) } : x; }, e);

/** Hands words over from `from` (which becomes `left`) to a line of the title `goal.id`. */
function handOver(plan, times, from, left, moved, goal, back, options, join) {
  const same = goal.id === from.id;
  const to = same ? left : plan.find((x) => x.id === goal.id);
  const special = lineIsSpecial(to, goal.line, lookOf(to, options));
  const come = moved.map(({ text, q = {} }) => {
    const { dx: _, dy: __, em, ...look } = q; // its place belonged to the old line
    return { text, q: em === true && !special ? { ...look, em } : look };
  });
  const there = wordsOfTitle(to).filter((w) => w.line === goal.line);
  const together = back ? [...there, ...come] : [...come, ...there];
  if (together.map((w) => w.text).join(' ').length > LONGEST) return null;
  let next = fillLine(to, goal.line, together);
  let rest = left;
  if (!same) { // titles that follow each other share a border in time, and it moves with the words
    const [a, b] = [times.find((t) => t.id === from.id), times.find((t) => t.id === goal.id)];
    const all = wordsOfTitle(from).length;
    const gone = isBlank(left);
    const r = (v) => Math.round(v * 1000) / 1000;
    if (back && (join || a.start - b.end < 1) && a.start >= b.start) {
      const border = gone ? a.end : Math.min(a.start + ((a.end - a.start) * moved.length) / all, a.end - 0.4);
      if (border > a.start) { next = { ...next, t1: r(Math.max(b.end, gone ? border : border - 0.04)) }; if (!gone) rest = { ...left, t0: r(border), t1: left.t1 ?? r(a.end) }; }
    } else if (!back && b.start - a.end < 1 && b.start >= a.start) {
      const border = gone ? a.start : Math.max(a.end - ((a.end - a.start) * moved.length) / all, a.start + 0.4);
      if (border < a.end) { next = { ...next, t0: r(Math.min(b.start, border)), t1: next.t1 ?? r(b.end) }; if (!gone) rest = { ...left, t1: r(border - 0.04) }; }
    }
  }
  return { plan: plan.flatMap((x) => (x.id === goal.id ? [next] : x.id === from.id ? (isBlank(rest) ? [] : [rest]) : [x])), id: goal.id, first: back ? there.length : 0, count: together.length };
}

/**
 * Moves words of one line to the line before or after, in the order they are spoken: what stands before them goes along backwards,
 * what stands behind them forwards. They take the style of the line they come to; an emphasised word stays special.
 * Returns { plan, id, picked: keys at the new place }, or null when there is no room.
 */
export function moveTitleWords(plan, times, id, keys, direction, options) {
  const line = keys[0]?.split('.')[0];
  const goal = line && lineBeside(plan, times, id, line, direction);
  if (!goal || keys.some((k) => k.split('.')[0] !== line)) return null;
  const back = direction === 'previous';
  const from = plan.find((x) => x.id === id);
  const list = wordsOfTitle(from).filter((w) => w.line === line);
  const chosen = [...new Set(keys.flatMap((k) => (k.includes('.') ? [Number(k.split('.')[1])] : list.map((_, i) => i))))].sort((p, q) => p - q);
  const cut = back ? Math.max(...chosen) + 1 : Math.min(...chosen);
  const [moved, rest] = back ? [list.slice(0, cut), list.slice(cut)] : [list.slice(cut), list.slice(0, cut)];
  if (!moved.length) return null;
  const got = handOver(plan, times, from, fillLine(from, line, rest), moved, goal, back, options);
  return got && { plan: got.plan, id: got.id, picked: chosen.map((i) => (got.count > 1 ? `${goal.line}.${got.first + (back ? i : i - cut)}` : goal.line)) };
}

// ───────────── titles as captions ─────────────
// The Captions tab shows a client's titles like the captions of an ordinary video: one card per title, its lines under each other.

/** [{ id, no, start, end, translated_text, special: numbers of its special words, behind }] in the order they appear. `times`: when each title shows. */
export function titleCards(plan, times, options) {
  const when = new Map(times.map((t) => [t.id, t]));
  return plan.filter((e) => canEmphasize(e) && e.enabled !== false && when.has(e.id)).map((e) => ({ e, t: when.get(e.id) })).sort((a, b) => a.t.start - b.t.start)
    .map(({ e, t }, i) => ({ id: e.id, no: i + 1, start: t.start, end: t.end, translated_text: linesOf(e).map((l) => lineText(e, l)).join('\n'), behind: Boolean(e.behind),
      special: wordsOfTitle(e).flatMap((w, k) => (isEmphasized(e, w.key, lookOf(e, options)) ? [k] : [])) }));
}

/** Words of a card go to the card before or after, like the words of a caption do. `picked` are keys again. */
export function moveCardWords(plan, times, id, chosen, direction, options, join = false) {
  const cards = titleCards(plan, times, options);
  const at = cards.findIndex((c) => c.id === id);
  const back = direction === 'previous';
  const goal = cards[at + (back ? -1 : 1)];
  if (at < 0 || !goal || !chosen.length) return null;
  const from = plan.find((e) => e.id === id);
  const to = plan.find((e) => e.id === goal.id);
  const list = wordsOfTitle(from);
  const cut = back ? Math.max(...chosen) + 1 : Math.min(...chosen);
  const [moved, rest] = back ? [list.slice(0, cut), list.slice(cut)] : [list.slice(cut), list.slice(0, cut)];
  if (!moved.length) return null;
  const lines = linesOf(to);
  const full = lines.filter((l) => wordsIn(to, l).length);
  const line = back ? lines[Math.min(full.length ? lines.indexOf(full[full.length - 1]) + 1 : 0, lines.length - 1)] : full[0] || lines[0]; // an empty line behind them is used first
  const got = handOver(plan, times, from, refill(from, rest), moved, { id: goal.id, line }, back, options, join);
  return got && { plan: got.plan, id: got.id, picked: [...chosen].sort((p, q) => p - q).map((i) => (got.count > 1 ? `${line}.${got.first + (back ? i : i - cut)}` : line)) };
}

/**
 * How far each title moves so that all stand at the height `to`: { id: distance }. Titles that share the screen for a while keep their
 * arrangement and move as one. `items`: [{ id, start, end, y, half }] with half their height; nothing leaves the picture (0 … H).
 */
export function togetherAt(items, to, H) {
  const groups = [];
  [...items].sort((a, b) => a.start - b.start).forEach((o) => {
    const last = groups[groups.length - 1];
    if (last && o.start < last.end - 0.05) { last.list.push(o); last.end = Math.max(last.end, o.end); } else groups.push({ list: [o], end: o.end });
  });
  return Object.fromEntries(groups.flatMap(({ list }) => {
    const [top, bottom] = [Math.min(...list.map((o) => o.y - o.half)), Math.max(...list.map((o) => o.y + o.half))];
    const by = clamp(to - (top + bottom) / 2, -top, Math.max(-top, H - bottom));
    return list.map((o) => [o.id, by]);
  }));
}

/** What was typed on a card: one row per line of the title. Words that only change their row keep their looks. */
export function typeCard(e, value) {
  const lines = linesOf(e);
  const rows = value.split('\n');
  const text = lines.map((_, i) => (i < lines.length - 1 ? rows[i] ?? '' : rows.slice(i).join(' ')));
  const count = (v) => v.split(/\s+/).filter(Boolean).length;
  const old = wordsOfTitle(e);
  if (text.some((v, i) => count(v) !== wordsIn(e, lines[i]).length) && text.join(' ').split(/\s+/).filter(Boolean).join(' ') === old.map((w) => w.text).join(' ')) {
    let k = 0;
    const words = lines.flatMap((line, i) => Array.from({ length: count(text[i]) }, () => { const { q, text: word, line: was } = old[k]; k += 1; const { dx: _, dy: __, ...look } = q || {}; return { line, text: word, q: was === line ? q : look }; }));
    return refill(e, words);
  }
  return lines.reduce((x, line, i) => (text[i] === lineText(x, line) ? x : { ...x, ...retype(x, line, text[i]) }), e);
}

/** One title as two that follow each other: the words said before `time`, and the rest. */
export function splitTitle(e, { start, end }, time, id) {
  const words = wordsOfTitle(e);
  if (words.length < 2 || time < start + 0.2 || time > end - 0.2) return null;
  const n = clamp(Math.round((words.length * (time - start)) / (end - start)), 1, words.length - 1);
  const by = e.lines ? { moved: e.moved || 0.001 } : {}; // the lines of a spec come in while the title is there, whatever their own time was
  return [{ ...refill(e, words.slice(0, n)), ...by, t0: start, t1: time }, { ...refill(e, words.slice(n)), ...by, id, t0: time, t1: end }];
}

/** Other words for some that are written wrong: [title, how often]. `find` are cleaned words, `clean` cleans one. */
export function replaceWords(e, find, put, clean) {
  let n = 0;
  const next = linesOf(e).reduce((x, line) => {
    let list = wordsOfTitle(x).filter((w) => w.line === line);
    const before = n;
    for (let i = 0; i + find.length <= list.length; i += 1) {
      if (!find.every((f, k) => clean(list[i + k].text).toLowerCase() === f)) continue;
      list = [...list.slice(0, i), ...put.map((text, k) => ({ text, q: list[i + Math.min(k, find.length - 1)].q })), ...list.slice(i + find.length)];
      i += put.length - 1;
      n += 1;
    }
    return n === before ? x : fillLine(x, line, list);
  }, e);
  return [next, n];
}

// The model name and the price jump have two places of their own; switching between front and behind must not move them.
const OWN_PLACE = { model: [0.695, 0.186], price: [0.71, 0.23] };

/** The change that puts a title behind the person, or in front, at the place where it is. */
export function flipped(e) {
  const behind = !e.behind;
  const place = OWN_PLACE[e.type];
  return { behind, ...(place ? { dy: Math.round(((e.dy || 0) + (behind ? place[0] - place[1] : place[1] - place[0])) * 10000) / 10000 } : {}) };
}

/** Only this piece of a title left, for a copy of its own. */
export function onlyPart(e, key) {
  const text = textOf(e, key);
  const [line, word] = key.split('.');
  const whole = word === undefined && e.split?.includes(line);
  const emptied = e.lines ? { lines: e.lines.map((l, i) => ({ ...l, text: `line${i}` === line ? text : '' })) }
    : Object.fromEntries(linesOf(e).map((l) => [l, l === line ? text : '']));
  return { ...emptied, split: whole ? [line] : [], parts: whole ? Object.fromEntries(Object.entries(e.parts || {}).filter(([k]) => k.startsWith(`${line}.`))) : { [line]: { ...e.parts?.[key] } } };
}

export const isBlank = (e) => e.type !== 'media' && e.type !== 'follow' && e.type !== 'bye' && linesOf(e).every((l) => !lineText(e, l).trim());

// ───────────── drawing ─────────────

function drawPicture(ctx, media, e, w, h, t, life) {
  const [iw, ih] = media.size;
  const pz = clamp(num(e.pz, 1) || 1, 1, 4);
  const px = clamp(num(e.px, 0), -1, 1);
  const py = clamp(num(e.py, 0), -1, 1);
  let [x, y, dw, dh] = [0, 0, 0, 0];
  if (media.video) {
    const s = Math.max(w / iw, h / ih);
    [dw, dh] = [iw * s, ih * s];
    [x, y] = [((dw - w) * (1 - px)) / 2, ((dh - h) * (1 - py)) / 2];
  } else { // a photo behaves like a slow camera move
    const go = Math.min(1, t / Math.max(0.5, life));
    const s = Math.max(w / iw, h / ih) * (1 + 0.14 * go);
    [dw, dh] = [iw * s, ih * s];
    [x, y] = [(dw - w) * clamp((1 - px) / 2 + 0.12 * (go - 0.5), 0, 1), ((dh - h) * (1 - py)) / 2];
  }
  ctx.drawImage(media.source, -x * pz + (((1 - pz) * w) / 2) * (1 - px), -y * pz + (((1 - pz) * h) / 2) * (1 - py), dw * pz, dh * pz);
}

function drawBand(ctx, e, layer, media, t, { W, H }) {
  const life = layer.end - layer.start;
  const h = Math.trunc(clamp(num(e.h, 0.315) || 0.315, 0.16, 0.6) * H);
  const wave = (x) => (Math.sin((x / W) * 2 * Math.PI * 1.25 + t * 1.6) * 0.0062 + Math.sin((x / W) * 2 * Math.PI * 0.6 + 1) * 0.004) * H + h + 0.012 * H;
  const [line0, line1] = [num(layer.line0, layer.start), num(layer.line1, layer.end)];
  const since = layer.start + t - line0;
  const first = since - t < 0.02;
  const last = Math.abs(line1 - layer.end) < 0.02;
  const edge = W * glide(t / 0.55);
  const start = last ? W * smooth((t - (life - 0.36)) / 0.36) : 0;
  const curve = (from, to) => { for (let x = from; x < to; x += 6) ctx.lineTo(x, wave(x)); ctx.lineTo(to, wave(to)); };
  if (media && edge > start) {
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(start, 0);
    curve(start, edge);
    ctx.lineTo(edge, 0);
    ctx.closePath();
    ctx.clip();
    ctx.translate(edge - W, 0);
    drawPicture(ctx, media, e, W, h + Math.trunc(0.03 * H), t, life);
    ctx.restore();
  }
  // The line crosses once, from the first moment to the last, however many pictures follow each other.
  const done = W * clamp((since - 0.12) / Math.max(0.3, line1 - line0 - 0.3), 0, 1);
  const reach = first ? W * glide((t - 0.04) / 0.55) : W;
  const stroke = (from, to, color) => {
    if (to <= from) return;
    ctx.beginPath();
    ctx.moveTo(from, wave(from));
    curve(from, to);
    ctx.strokeStyle = color;
    ctx.lineWidth = 0.0105 * H + 0.7;
    ctx.stroke();
  };
  stroke(Math.max(start, done), reach, '#fff');
  stroke(start, Math.min(done, reach), RED);
}

function drawCard(ctx, e, layer, media, t, pose, { W, H }) {
  if (!media) return;
  const life = layer.end - layer.start;
  const away = H - (pose.y - pose.h / 2);
  const slide = (1 - glide(t / 0.6)) * away + smooth((t - (life - 0.36)) / 0.36) * away;
  ctx.save();
  ctx.translate(pose.x, pose.y);
  ctx.rotate(pose.rot * RAD);
  ctx.translate(-pose.w / 2, -pose.h / 2 + slide);
  ctx.beginPath();
  ctx.roundRect(0, 0, pose.w, pose.h, 0.03 * W);
  ctx.clip();
  drawPicture(ctx, media, e, pose.w, pose.h, t, life);
  ctx.restore();
}

function drawTitle(ctx, e, layer, images, n, layers) {
  const group = groupOf(e, layer, layers);
  layer.parts.forEach((part) => {
    const image = images[part.url];
    const index = part.frames[clamp(n - layer.first, 0, part.frames.length - 1)];
    if (index === undefined || index < 0 || !image) return;
    const [sx, sy, w, h, x, y] = part.cells[index];
    const p = placeOf(e, part, group);
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.rotate(p.rot * RAD);
    ctx.scale(p.k, p.k);
    ctx.drawImage(image, sx, sy, w, h, x - p.bx, y - p.by, w, h);
    ctx.restore();
  });
}

function drawMoney(ctx, notes, images, t, { W, H }) {
  const k = (0.78 * W) / 1080;
  notes.forEach(([x, late, speed, size, spin, phase], i) => {
    const s = t - late;
    const y = -0.15 + s * speed;
    const image = images[i % 2];
    if (s < 0 || y > 1.1 || !image) return;
    const flip = Math.cos(phase + s * 5);
    ctx.save();
    ctx.translate(x * W + Math.sin(phase + s * 3) * 0.05 * W, y * H);
    ctx.rotate(phase + spin * s);
    ctx.scale(size * k, size * k * (0.35 + 0.65 * Math.abs(flip)));
    ctx.drawImage(size > 1.5 ? image.soft : image.sharp, -210, -90, 420, 180);
    ctx.globalAlpha = 0.28 * (1 - Math.abs(flip)); // darker while edge-on
    ctx.fillRect(-210, -90, 420, 180);
    ctx.restore();
  });
}

/**
 * Draws frame `n` of the edit. `scene` = { layers, plan, options, video, images, media(file, t), person(n) }.
 * `scratch` are two more canvases of the same size for cutting out the speaker.
 */
export function drawStage(ctx, scratch, scene, n) {
  const { layers, plan, options, video, images } = scene;
  const { W, H, fps } = layers;
  const t = n / fps;
  ctx.setTransform(ctx.canvas.width / W, 0, 0, ctx.canvas.height / H, 0, 0);
  ctx.globalAlpha = 1;
  ctx.fillStyle = '#000';
  const white = (level) => {
    if (level <= 0) return;
    ctx.globalAlpha = level;
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, W, H);
    ctx.globalAlpha = 1;
    ctx.fillStyle = '#000';
  };
  const card = options.endcard !== false && images.card;
  if (n >= layers.frames) {
    if (card) {
      const s = Math.max(W / card.width, H / card.height) * (1 + 0.17 * (1 - ease((t - layers.duration) / 2.4)));
      ctx.drawImage(card, W / 2 - (s * card.width) / 2, H / 2 - (s * card.height) / 2, s * card.width, s * card.height);
      white(pulse(t - layers.duration + 1e-6, 0.14, 0.4));
    } else ctx.drawImage(video, 0, 0, W, H);
    return;
  }

  const byId = new Map(plan.map((e) => [e.id, e]));
  const now = layers.elements.filter((l) => l.start <= t && t < l.end && byId.get(l.id)?.enabled !== false && byId.has(l.id))
    .map((l) => ({ l, e: byId.get(l.id), s: t - l.start }));
  const edges = options.dark_edges ? images.edges : null;
  const logo = () => {
    if (!options.logo || !images.logo) return;
    const p = poseOf('logo', null, null, options, layers);
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.rotate(p.rot * RAD);
    ctx.drawImage(images.logo, -p.w / 2, -p.h / 2, p.w, p.h);
    ctx.restore();
  };
  const flash = () => {
    const full = layers.elements.filter((l) => { const e = byId.get(l.id); return e?.type === 'media' && e.layout === 'full' && e.track !== 'video' && e.file && e.enabled !== false; });
    let level = card ? pulse(t - layers.duration, 0.14, 0.4) : 0;
    full.forEach((l, i) => { if (!(full[i + 1] && full[i + 1].start - l.end < 0.3)) level = Math.max(level, pulse(t - l.end, 0.12, 0.3)); });
    white(level);
  };

  const wholes = now.filter(({ e }) => e.type === 'media' && e.layout === 'full').sort((a, b) => (b.e.line || 0) - (a.e.line || 0));
  const whole = wholes.find(({ e }) => e.track !== 'video');
  const wholeMedia = whole && scene.media(whole.e, whole.s);
  if (wholeMedia) {
    drawPicture(ctx, wholeMedia, whole.e, W, H, whole.s, whole.l.end - whole.l.start);
    if (edges) ctx.drawImage(edges, 0, 0, W, H);
    logo();
    flash();
    return;
  }

  const [z, ox, oy] = viewAt(layers.zoom, layers.moments, options, t);
  const view = [ox * W, oy * H, W * z, H * z];
  // A clip on another video line takes the place of the main video; titles, pictures and logo stay on top of it
  const over = wholes.map((x) => ({ ...x, media: scene.media(x.e, x.s) })).find((x) => x.media);
  if (over) drawPicture(ctx, over.media, over.e, W, H, over.s, over.l.end - over.l.start);
  else ctx.drawImage(video, ...view);
  if (edges) ctx.drawImage(edges, 0, 0, W, H);

  const picture = ({ e, l, s }) => (e.layout === 'behind' ? drawBand(ctx, e, l, scene.media(e, s), s, layers)
    : drawCard(ctx, e, l, scene.media(e, s), s, poseOf(e.id, e, l, options, layers), layers));
  const title = ({ e, l }) => l.parts && drawTitle(ctx, e, l, images, n, layers);

  const back = now.filter(({ e }) => isBack(e));
  if (back.length) {
    back.filter(({ e }) => e.type === 'media').forEach(picture);
    back.filter(({ e }) => e.type !== 'media').forEach(title);
    const person = over ? null : scene.person(n);
    if (person) {
      // The cut-out carries clean colours for its soft edge; the sharp video goes on top wherever the speaker is solid.
      const [p, q] = scratch.map((c) => { const x = c.getContext('2d'); x.setTransform(c.width / W, 0, 0, c.height / H, 0, 0); return x; });
      q.globalCompositeOperation = 'copy';
      q.drawImage(person, ...view);
      q.globalCompositeOperation = 'source-in';
      q.drawImage(video, ...view);
      q.globalCompositeOperation = 'destination-in';
      q.drawImage(person, ...view);
      p.globalCompositeOperation = 'copy';
      p.drawImage(person, ...view);
      p.globalCompositeOperation = 'source-atop';
      p.drawImage(scratch[1], 0, 0, W, H);
      if (edges) p.drawImage(edges, 0, 0, W, H);
      ctx.drawImage(scratch[0], 0, 0, W, H);
    }
  }
  now.filter(({ e }) => e.type === 'media' && e.layout === 'card' && !isBack(e)).forEach(picture);
  now.filter(({ e }) => e.type !== 'media' && !isBack(e)).forEach((x) => {
    if (x.l.money) drawMoney(ctx, x.l.money, images.notes || [], x.s, layers);
    title(x);
  });
  logo();
  flash();
}

// ───────────── loading ─────────────

export const loadImage = (src) => new Promise((resolve, reject) => {
  const im = new Image();
  im.crossOrigin = 'anonymous';
  im.onload = () => resolve(im);
  im.onerror = () => reject(new Error('A picture could not be loaded.'));
  im.src = src;
});

/** A banknote, sharp and slightly out of focus for the ones close to the camera. */
export function softened(image) {
  const soft = document.createElement('canvas');
  [soft.width, soft.height] = [image.width, image.height];
  const c = soft.getContext('2d');
  c.filter = 'blur(3px)';
  c.drawImage(image, 0, 0);
  return { sharp: image, soft };
}

/** The cut-out speaker, frame by frame: kept small in memory by unpacking only what is about to be shown. */
export class People {
  constructor(onReady) {
    this.packed = new Map();
    this.open = new Map();
    this.onReady = onReady;
  }

  add(frames) {
    Object.entries(frames).forEach(([n, data]) => this.packed.set(Number(n), data));
  }

  has(n) { return this.packed.has(n); }

  unpack(n) {
    const data = this.packed.get(n);
    if (!data || this.open.has(n)) return;
    this.open.set(n, null);
    const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
    createImageBitmap(new Blob([bytes], { type: 'image/webp' })).then((bitmap) => {
      this.open.set(n, bitmap);
      this.onReady(n);
      while (this.open.size > 48) {
        const [oldest, picture] = this.open.entries().next().value;
        this.open.delete(oldest);
        picture?.close();
      }
    }).catch(() => this.open.delete(n));
  }

  at(n) {
    for (let i = n; i < n + 14; i += 1) this.unpack(i);
    // one frame off is better than the picture jumping in front of the face
    for (const i of [n, n - 1, n + 1, n - 2, n + 2]) if (this.open.get(i)) return this.open.get(i);
    return null;
  }
}
