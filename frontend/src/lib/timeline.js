/**
 * REELIX — the arithmetic of the timeline: text lines, moving and trimming, and the clips of the video.
 * Nothing here draws or stores anything, so it can be tested on its own (backend/tests/timeline_node.mjs).
 *
 * All recordings of a project stand one behind the other on one row of frames, the reel. `segments` are the parts of it in the video that
 * is playing now, as they are played; `order` says in which order its frames are played. `clips` and `sound` are lists of [first frame,
 * last frame (exclusive), value]. backend/services/reel.py and lanes.py work with the same lists: change them together.
 */
import { splitWords } from './captionText';

const EPS = 0.02; // seconds two blocks may touch without counting as overlapping
export const SHORTEST = 0.1; // seconds a text can be trimmed to
const CLIP_MIN = 3; // frames of a clip that always stay
const round3 = (v) => Math.round(v * 1000) / 1000;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// ───────────── text lines ─────────────

const meets = (a, b) => a.start < b.end - EPS && b.start < a.end - EPS;

/**
 * Which text line every block stands on: its own if it is free there, else the next one below that is. Blocks in `moved` give way
 * to the others, so dropping something never pushes away what was already there. Returns a Map from id to line.
 */
export function pack(items, moved = []) {
  const lines = [];
  const at = new Map();
  const late = new Set(moved);
  const order = [...items].sort((a, b) => late.has(a.id) - late.has(b.id) || (a.line || 0) - (b.line || 0) || a.start - b.start);
  for (const item of order) {
    let n = Math.max(0, item.line || 0);
    while (lines[n]?.some((other) => meets(item, other))) n += 1;
    (lines[n] ||= []).push(item);
    at.set(item.id, n);
  }
  return at;
}

/**
 * Captions with their text lines settled. A caption that runs into the next one by a blink is shortened; one that really overlaps
 * goes down to the next free line. Returns the same list when nothing has to change.
 */
export function settle(captions, moved = []) {
  const late = new Set(moved);
  let changed = false;
  const sorted = [...captions].sort((a, b) => a.start - b.start);
  const next = new Map(captions.map((c) => [c.id, c]));
  sorted.forEach((c, i) => {
    const mate = sorted.slice(i + 1).find((o) => (o.line || 0) === (c.line || 0));
    const over = mate ? c.end - mate.start : 0;
    if (over > EPS && over <= 0.15 && mate.start - c.start > 0.3 && !late.has(mate.id)) {
      next.set(c.id, { ...c, end: mate.start });
      changed = true;
    }
  });
  const list = captions.map((c) => next.get(c.id));
  const at = pack(list, moved);
  const out = list.map((c) => {
    if ((c.line || 0) === at.get(c.id)) return c;
    changed = true;
    return { ...c, line: at.get(c.id) };
  });
  return changed ? out : captions;
}

/** In order of time and numbered again. `ids`: from the old number to the new one. */
export function renumber(captions) {
  const ids = new Map();
  const list = [...captions].sort((a, b) => a.start - b.start || (a.line || 0) - (b.line || 0)).map((c, i) => { ids.set(c.id, i + 1); return c.id === i + 1 ? c : { ...c, id: i + 1 }; });
  return { captions: list, ids };
}

/** A caption `by` seconds later; its words go along. */
export const shifted = (c, by) => ({
  ...c, start: round3(c.start + by), end: round3(c.end + by),
  words: (c.words || []).map((w) => ({ ...w, start: round3(w.start + by), end: round3(w.end + by) })),
});

/** The style for a caption on text line `line`: every line stands one step higher, or lower when the text is near the top. */
export function lifted(style, line) {
  const n = Math.trunc(Number(line) || 0);
  if (n <= 0) return style;
  const y = style.yPercent ?? (style.position === 'top' ? 15 : style.position === 'center' ? 50 : 82);
  const step = clamp((Number(style.fontSize ?? 28) * Number(style.lineHeight ?? 1.05) * 2) / 5.2 + 3, 12, 24);
  return { ...style, yPercent: Math.round(clamp(y + (y >= 40 ? -step : step) * n, 5, 95) * 100) / 100 };
}

/** The words of a caption with their times; a text that was retyped without them shares the caption's time. */
export function wordsOf(caption) {
  const text = splitWords(caption?.translated_text);
  if (caption?.words?.length && caption.words.length === text.length) return caption.words;
  return text.map((word) => ({ word, start: caption?.start || 0, end: caption?.end || 0 }));
}

// ───────────── dragging ─────────────

/** The closest of `points` within `reach`, or null. */
export function nearest(time, points, reach) {
  let best = null;
  for (const p of points) if (Math.abs(p - time) <= reach && (best === null || Math.abs(p - time) < Math.abs(best - time))) best = p;
  return best;
}

/** How far blocks really move: inside the video, and with an edge on a snap point when one is near. { by, snap } */
export function moveBy(items, by, { points = [], reach = 0, duration = Infinity } = {}) {
  const from = Math.min(...items.map((i) => i.start));
  const to = Math.max(...items.map((i) => i.end));
  let snap = null;
  let best = by;
  for (const edge of [from, to]) {
    const p = nearest(edge + by, points, snap === null ? reach : Math.abs(best - by));
    if (p !== null && (snap === null || Math.abs(p - edge - by) < Math.abs(best - by))) { snap = p; best = p - edge; }
  }
  const inside = clamp(best, -from, Math.max(-from, duration - to));
  return { by: inside, snap: Math.abs(inside - best) < 1e-6 ? snap : null };
}

/** Where a dragged edge ends up. { time, snap } */
export function trimTo(item, side, time, { points = [], reach = 0, duration = Infinity, least = SHORTEST } = {}) {
  const snap = nearest(time, points, reach);
  const [lo, hi] = side === 'start' ? [Math.max(0, item.lo ?? 0), item.end - least] : [item.start + least, Math.min(duration, item.hi ?? duration)]; // `lo`, `hi`: a sound cannot be longer than its file
  const t = clamp(snap ?? time, lo, hi);
  return { time: t, snap: t === snap ? snap : null };
}

// ───────────── clips of the video ─────────────

/** The list with [a, b) set to `value`; null takes the range out of the list. */
export function paint(list, a, b, value = null) {
  const out = [];
  for (const [x, y, v] of list || []) {
    if (x < Math.min(y, a)) out.push([x, Math.min(y, a), v]);
    if (Math.max(x, b) < y) out.push([Math.max(x, b), y, v]);
  }
  if (value !== null && b > a) out.push([a, b, value]);
  out.sort((p, q) => p[0] - q[0]);
  const joined = [];
  for (const r of out) {
    const last = joined.at(-1);
    if (last && last[1] === r[0] && last[2] === r[2]) last[1] = r[1];
    else joined.push([...r]);
  }
  return joined;
}

/** Parts of the ranges that lie inside [a, b). */
const within = (ranges, a, b) => ranges.map(([x, y]) => [Math.max(x, a), Math.min(y, b)]).filter(([x, y]) => y > x);
/** What is in `ranges` but not in `others`. */
export function minus(ranges, others) {
  let left = ranges.map(([a, b]) => [a, b]);
  for (const [a, b] of others) left = left.flatMap(([x, y]) => [[x, Math.min(y, a)], [Math.max(x, b), y]].filter(([p, q]) => q > p));
  return left;
}
const length = (ranges) => ranges.reduce((n, [a, b]) => n + b - a, 0);

/** The frames that stay: the automatic cut with the changes made by hand on top. */
export function wanted(auto, clips) {
  const keep = (clips || []).filter((c) => c[2]);
  const drop = (clips || []).filter((c) => !c[2]);
  const all = [...minus(auto || [], [...keep, ...drop]), ...keep.map(([a, b]) => [a, b])].sort((p, q) => p[0] - q[0]);
  const out = [];
  for (const r of all) {
    if (out.length && out.at(-1)[1] === r[0]) out.at(-1)[1] = r[1];
    else out.push([...r]);
  }
  return out;
}

/** The smallest list that makes [a, b) stay or go. */
export function choose(clips, auto, a, b, stays) {
  if (b <= a) return clips || [];
  const has = within(auto, a, b);
  let out = paint(clips, a, b);
  for (const [x, y] of stays ? minus([[a, b]], has) : has) out = paint(out, x, y, stays ? 1 : 0);
  return out;
}

/**
 * The clips on the video track, in the time of the video that is playing now.
 * { a, b: its frames in the recording, start, end: seconds, from, to: the frames that stay, gone, before, after: frames brought back at its edges }
 */
export function piecesOf(project) {
  const fps = project.fps || 30;
  const now = project.segments || [];
  const want = wanted(project.auto || now, project.clips);
  const added = minus(want, now);
  // Two files that were added together stand next to each other on the reel, but each is a clip of its own
  const cuts = [...new Set([...(project.splits || []), ...(project.recordings || []).map((m) => m.first)])].sort((x, y) => x - y);
  const out = [];
  let frame = 0;
  now.forEach(([a, b]) => {
    const edges = [a, ...cuts.filter((s) => s > a && s < b), b];
    for (let i = 0; i + 1 < edges.length; i += 1) {
      const [x, y] = [edges[i], edges[i + 1]];
      const left = within(want, x, y);
      out.push({
        a: x, b: y, start: (frame + x - a) / fps, end: (frame + y - a) / fps, gone: !left.length,
        from: left.length ? left[0][0] : x, to: left.length ? left.at(-1)[1] : y,
        before: added.filter((r) => r[1] === x).reduce((n, r) => n + r[1] - r[0], 0), after: added.filter((r) => r[0] === y).reduce((n, r) => n + r[1] - r[0], 0),
      });
    }
    frame += b - a;
  });
  return out;
}

/** Transitions between two clips, in groups; the pictures of them are in public/effects. backend/services/effects.py draws the first two groups. */
export const JOINS = [['Film and light', [['burn', 'Film burn'], ['gold', 'Golden burn'], ['leak', 'Light leak'], ['glare', 'Glare'], ['roll', 'Film roll'], ['white', 'White flash']]],
  ['Movement', [['whip', 'Whip'], ['spin', 'Spin'], ['zoom', 'Push in'], ['slide', 'Slide'], ['up', 'Slide up'], ['glitch', 'Glitch']]], ['Simple', [['cross', 'Crossfade'], ['blur', 'Blur'], ['circle', 'Circle'], ['black', 'Black']]]];
/** What one clip can come in or go out with. */
export const MOVES = [['Film and light', [['burn', 'Film burn'], ['gold', 'Golden burn'], ['leak', 'Light leak'], ['glare', 'Glare'], ['flash', 'White flash'], ['fade', 'Fade']]],
  ['Movement', [['zoomin', 'Zoom in'], ['zoomout', 'Zoom out'], ['spin', 'Spin'], ['left', 'From left'], ['right', 'From right'], ['up', 'From above'], ['down', 'From below'], ['blur', 'Blur'], ['shake', 'Shake'], ['glitch', 'Glitch']]]];
const LONGEST = 180;

/** The clips as reel.py (stretches) counts them: [first, last) in the order they are played, cut at added files and at the editor's splits. */
function cutsOf(project) {
  const starts = [...new Set([...(project.recordings || []).map((m) => m.first), ...(project.splits || [])])].sort((x, y) => x - y);
  return (project.segments || []).flatMap(([a, b]) => { const edges = [a, ...starts.filter((f) => f > a && f < b), b]; return edges.slice(1).map((e, i) => [edges[i], e]); });
}
const holds = (list, [a, b]) => (list || []).find((k) => k[0] >= a && k[0] < b);

/** Every place where one clip changes over to another: [{ time, first, last, kind, frames, wish, most: seconds }]. */
export function seamsOf(project) {
  const fps = project.fps || 30;
  const out = [];
  let frame = 0;
  const cuts = cutsOf(project);
  cuts.forEach(([a, b], i) => {
    if (i) {
      const most = Math.min(Math.floor(((cuts[i - 1][1] - cuts[i - 1][0]) * 9) / 20), Math.floor(((b - a) * 9) / 20));
      const j = holds(project.joins, [a, b]);
      if (most >= 2) out.push({ time: frame / fps, first: a, last: b, kind: j?.[1] || '', wish: j?.[2] || 0, frames: j ? 2 * Math.min(Math.floor(j[2] / 2), most) : 0, most: (2 * most) / fps });
    }
    frame += b - a;
  });
  return out;
}

const framesOf = (project, seconds, least, step) => Math.min(LONGEST, Math.max(least, Math.round((seconds * (project.fps || 30)) / step) * step));
// A mark stands near the start of its clip, so it stays with the first half when the clip is cut in two
const markIn = ([a, b]) => a + Math.min(4, Math.floor((b - a) / 2));

/** The transitions with `kind` at these seams; '' takes them away. */
export function withJoins(project, seams, kind, seconds) {
  const kept = (project.joins || []).filter((j) => !seams.some((s) => j[0] >= s.first && j[0] < s.last));
  return kind ? [...kept, ...seams.map((s) => [markIn([s.first, s.last]), kind, framesOf(project, seconds, 4, 2)])] : kept;
}

/** How the clip around frame `a` comes in and goes out: { in, out: { kind, seconds }, joined: { in, out }, long: seconds }. */
export function movesOf(project, a) {
  const fps = project.fps || 30;
  const cuts = cutsOf(project);
  const i = cuts.findIndex(([x, y]) => a >= x && a < y);
  if (i < 0) return null;
  const mine = (side) => { const m = (project.moves || []).find((k) => k[1] === side && k[0] >= cuts[i][0] && k[0] < cuts[i][1]); return { kind: m?.[2] || '', seconds: m ? m[3] / fps : 0 }; };
  return { in: mine('in'), out: mine('out'), joined: { in: i > 0 && Boolean(holds(project.joins, cuts[i])), out: i + 1 < cuts.length && Boolean(holds(project.joins, cuts[i + 1])) }, long: (cuts[i][1] - cuts[i][0]) / fps, cut: cuts[i] };
}

/** The animations with `kind` at one side of the clip around frame `a`, or of `all` clips. */
export function withMoves(project, a, side, kind, seconds, all = false) {
  const cuts = cutsOf(project).filter(([x, y]) => all || (a >= x && a < y));
  const kept = (project.moves || []).filter((m) => m[1] !== side || !cuts.some(([x, y]) => m[0] >= x && m[0] < y));
  return kind ? [...kept, ...cuts.map((cut) => [side === 'in' ? markIn(cut) : cut[1] - 1 - Math.min(3, Math.floor((cut[1] - cut[0]) / 2)), side, kind, framesOf(project, seconds, 3, 1)])] : kept;
}

/** What a split leaves behind: the marks of a clip stay at the end they belong to, wherever it was cut. */
export function marksAfterSplit(project, frame) {
  const cut = cutsOf(project).find(([a, b]) => frame > a && frame < b);
  if (!cut) return {};
  const inside = (m) => m[0] >= cut[0] && m[0] < cut[1];
  const [first, last] = [markIn([cut[0], frame]), cut[1] - 1 - Math.min(3, Math.floor((cut[1] - frame) / 2))];
  return { joins: (project.joins || []).map((j) => (inside(j) ? [first, ...j.slice(1)] : j)), moves: (project.moves || []).map((m) => (inside(m) ? [m[1] === 'in' ? first : last, ...m.slice(1)] : m)) };
}

/** The order as blocks [first, last) that hold every frame once. */
export function blocksOf(order, total, without = []) {
  const out = [];
  let free = minus([[0, total]], without);
  for (const [a, b] of order || []) {
    for (const r of within(free, a, b)) out.push(r);
    free = minus(free, [[a, b]]);
  }
  return joinedUp([...out, ...free]);
}
const joinedUp = (list) => list.reduce((out, [a, b]) => {
  if (out.length && out.at(-1)[1] === a) out.at(-1)[1] = b;
  else if (b > a) out.push([a, b]);
  return out;
}, []);

/** Recordings the order does not know: they were taken off the main line by going back. */
export const absentOf = (project) => (!project.order ? [] : (project.recordings || []).filter((m) => m.id !== 'main' && !project.order.some(([a, b]) => a < m.first + m.frames && b > m.first)).map((m) => [m.first, m.first + m.frames]));

/** The order with frames [first, last) moved right before frame `before`, or right after frame `after`; to the end without either. */
export function place(order, total, first, last, { before = null, after = null, without = [] } = {}) {
  const at = before ?? (after === null ? null : after + 1);
  const rest = blocksOf(order, total, without).flatMap(([a, b]) => [[a, Math.min(b, first)], [Math.max(a, last), b]].filter(([x, y]) => y > x));
  const out = [];
  let done = false;
  for (const [a, b] of rest) {
    if (!done && at !== null && (before !== null ? a <= at && at < b : a < at && at <= b)) {
      out.push(...[[a, at], [first, last], [at, b]].filter(([x, y]) => y > x));
      done = true;
    } else out.push([a, b]);
  }
  return blocksOf(done ? out : [...out, [first, last]], total, without);
}

/** The frames that will be played, in their order. */
export function arranged(project) {
  const want = wanted(project.auto || project.segments, project.clips);
  const total = project.total_frames || Math.max(0, ...want.map((r) => r[1]));
  return joinedUp(blocksOf(project.order, total, absentOf(project)).flatMap(([a, b]) => within(want, a, b)));
}

/** The order with clip `from` moved in front of clip `to` (as many as there are clips: to the end). */
export function moveClip(project, pieces, from, to) {
  if (to === from || to === from + 1) return null;
  const p = pieces[from];
  const total = project.total_frames;
  return to >= pieces.length ? place(project.order, total, p.a, p.b, { after: pieces.at(-1).b - 1, without: absentOf(project) }) : place(project.order, total, p.a, p.b, { before: pieces[to].a, without: absentOf(project) });
}

/** The recording a frame belongs to. */
export const recordingOf = (project, frame) => (project.recordings || []).find((m) => frame >= m.first && frame < m.first + m.frames) || null;

/** How the video would change with the next "Apply": seconds taken out and brought back, and the parts to skip while playing. */
export function pendingOf(project) {
  const fps = project.fps || 30;
  const now = project.segments || [];
  const want = wanted(project.auto || now, project.clips);
  const [removed, added] = [minus(now, want), minus(want, now)];
  const same = JSON.stringify(arranged(project)) === JSON.stringify(joinedUp(now.map(([a, b]) => [a, b])));
  return { dirty: !same, removed: length(removed) / fps, added: length(added) / fps, skips: toEdit(now, removed, fps).map(([s, e]) => [s, e]) };
}

/** The changes to the clips that are not in the video yet, forgotten again. */
export function discarded(project) {
  const auto = project.auto || project.segments;
  const want = wanted(auto, project.clips);
  let clips = project.clips || [];
  for (const [a, b] of minus(project.segments, want)) clips = choose(clips, auto, a, b, true);
  for (const [a, b] of minus(want, project.segments)) clips = choose(clips, auto, a, b, false);
  return clips;
}

/** Ranges of the recording as [start, end, value] seconds of the edit; parts that are not in it are left out. */
export function toEdit(segments, ranges, fps) {
  const out = [];
  let frame = 0;
  for (const [a, b] of segments || []) {
    for (const [x, y, v] of ranges || []) {
      const [p, q] = [Math.max(a, x), Math.min(b, y)];
      if (q > p) out.push([(frame + p - a) / fps, (frame + q - a) / fps, v]);
    }
    frame += b - a;
  }
  return out.sort((p, q) => p[0] - q[0]);
}

/** The frame of the recording that is on screen at `time` seconds of the edit. */
export function frameAt(segments, time, fps) {
  let f = Math.round(time * fps);
  for (const [a, b] of segments || []) {
    if (f < b - a) return a + Math.max(0, f);
    f -= b - a;
  }
  return segments?.length ? segments.at(-1)[1] : 0;
}

/** When a frame of the reel is played: seconds of the edit, or of the clip after it when it was cut away. */
export function timeOf(segments, frame, fps) {
  let at = 0;
  let after = null;
  for (const [a, b] of segments || []) {
    if (frame >= a && frame < b) return (at + frame - a) / fps;
    if (a >= frame && (!after || a < after[0])) after = [a, at];
    at += b - a;
  }
  return (after ? after[1] : at) / fps;
}

/** The change that puts one edge of a clip on `frame`: { clips, order }. Outward it brings footage back, as far as the clip next to it in the recording. */
export function trimClip(project, pieces, index, side, frame) {
  const p = pieces[index];
  const auto = project.auto || project.segments;
  const m = recordingOf(project, p.a);
  let clips = project.clips || [];
  let { order } = project;
  if (side === 'start') {
    const lo = Math.max(m?.first ?? 0, ...pieces.filter((x) => x.b <= p.a).map((x) => x.b));
    const f = clamp(Math.round(frame), lo, p.to - CLIP_MIN);
    const now = p.before ? p.a - p.before : p.from;
    if (f < now) clips = choose(clips, auto, f, now, true);
    if (f < p.a && order) order = place(order, project.total_frames, f, p.a, { before: p.a, without: absentOf(project) }); // what comes back stays with its clip
    clips = choose(clips, auto, lo, f, false);
  } else {
    const hi = Math.min(m ? m.first + m.frames : project.total_frames ?? p.b, ...pieces.filter((x) => x.a >= p.b).map((x) => x.a));
    const f = clamp(Math.round(frame), p.from + CLIP_MIN, hi);
    const now = p.after ? p.b + p.after : p.to;
    if (f > now) clips = choose(clips, auto, now, f, true);
    if (f > p.b && order) order = place(order, project.total_frames, p.b, f, { after: p.b - 1, without: absentOf(project) });
    clips = choose(clips, auto, f, hi, false);
  }
  return order ? { clips, order } : { clips };
}

/** Takes a clip out, or brings it back. Null when nothing would be left of the video. */
export function toggleClip(project, piece) {
  const auto = project.auto || project.segments;
  const clips = choose(project.clips, auto, piece.a, piece.b, piece.gone);
  return length(wanted(auto, clips)) < 0.5 * (project.fps || 30) ? null : clips;
}

/** The recording cut in two at `time`, or null where there is a cut already. */
export function splitAt(project, time) {
  const fps = project.fps || 30;
  const f = frameAt(project.segments, time, fps);
  const near = piecesOf(project).find((p) => f >= p.a && f < p.b);
  if (!near || f - near.a < CLIP_MIN || near.b - f < CLIP_MIN) return null;
  return [...(project.splits || []), f].sort((a, b) => a - b);
}

// ───────────── sound ─────────────

/** What is heard of a clip: { from, to: frames, level: 0 to 1, silent }. */
export function soundOf(sound, piece) {
  const own = within2(sound, piece.a, piece.b);
  const mute = own.filter((r) => r[2] <= 0);
  const heard = minus([[piece.a, piece.b]], mute);
  if (!heard.length) return { from: piece.a, to: piece.b, level: 0, silent: true };
  const [from, to] = [heard[0][0], heard.at(-1)[1]];
  return { from, to, level: own.find((r) => r[0] <= from && r[1] > from)?.[2] ?? 1, silent: false };
}
const within2 = (ranges, a, b) => (ranges || []).map(([x, y, v]) => [Math.max(x, a), Math.min(y, b), v]).filter(([x, y]) => y > x);

/** The sound of a clip with another loudness; a clip that was silent is heard from end to end again. */
export function setLevel(sound, piece, level) {
  const now = soundOf(sound, piece);
  const v = Math.round(clamp(level, 0, 1) * 100) / 100;
  return paint(sound, now.from, now.to, v >= 1 ? null : v);
}

/** The sound of a clip starting later or ending earlier than its picture. */
export function trimSound(sound, piece, side, frame) {
  const now = soundOf(sound, piece);
  const v = now.level >= 1 || now.silent ? null : now.level;
  const f = Math.round(frame);
  if (side === 'start') {
    const at = clamp(f, piece.a, now.to - CLIP_MIN);
    return paint(paint(sound, at, now.to, v), piece.a, at, at > piece.a ? 0 : null);
  }
  const at = clamp(f, now.from + CLIP_MIN, piece.b);
  return paint(paint(sound, now.from, at, v), at, piece.b, at < piece.b ? 0 : null);
}

/** The loudness of the video with the parts where something added asks it to be quieter: [[start, end, loudness]]. */
export function quieter(levels, sounds) {
  const asks = (sounds || []).filter((s) => (s.main ?? 1) < 1 && (s.vol ?? 1) > 0);
  if (!asks.length) return levels;
  const at = [...new Set([...levels.flatMap(([a, b]) => [a, b]), ...asks.flatMap((s) => [s.start, s.end])])].sort((a, b) => a - b);
  const out = [];
  at.slice(0, -1).forEach((a, i) => {
    const mid = (a + at[i + 1]) / 2;
    const own = levels.find(([x, y]) => mid >= x && mid < y)?.[2] ?? 1;
    const v = own * Math.min(1, ...asks.filter((s) => mid >= s.start && mid < s.end).map((s) => s.main));
    if (v >= 1) return;
    if (out.length && out.at(-1)[1] === a && out.at(-1)[2] === v) out.at(-1)[1] = at[i + 1];
    else out.push([a, at[i + 1], v]);
  });
  return out;
}

// ───────────── the ruler ─────────────

const STEPS = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300];
/** { big, small }: seconds between two labels and between two marks. */
export function ruler(perSecond) {
  const big = STEPS.find((s) => s * perSecond >= 64) ?? 600;
  return { big, small: big / (big === 0.2 || big === 2 ? 4 : 5) };
}

export function clock(sec, exact = true) {
  const t = Math.max(0, Number(sec) || 0);
  const whole = exact ? Math.floor(t * 10 + 1e-6) / 10 : Math.round(t * 10) / 10;
  const m = Math.floor(whole / 60);
  const s = whole - m * 60;
  return `${m}:${exact || s % 1 ? s.toFixed(1).padStart(4, '0') : String(Math.round(s)).padStart(2, '0')}`;
}
