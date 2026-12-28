/**
 * REELIX — the live stage of a client edit. Draws every title, picture and the logo over the playing video and lets
 * the editor move, resize and turn them there. Nothing has to be rendered first: what you place is what plays.
 *
 * Every line of a title is taken hold of on its own; the chain button takes the whole title. Drag to move (Shift keeps it straight, Ctrl switches snapping off), corners to resize, the round handle to turn,
 * double-click to retype, arrow keys to nudge, Delete to remove.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { apiFetch, resolveMediaUrl, runJob } from '../lib/api';
import { canEmphasize, canSplit, clamp, drawStage, emphasize, flipped, isBack, isEmphasized, linesOf, lookOf, moveTitleWords, singles, togetherAt, wordsOfTitle, loadImage, People, pictureTravel, piecesOf, poseOf, softened, splitLine, textOf, valuesFor, retype } from '../lib/clientStage';
import { around, clicked, follow, sharedScale } from '../lib/wordGroup';
import FontMenu, { fontName } from './FontMenu';
import TitleTools, { GAPS, PLACES } from './TitleTools';

const RAD = Math.PI / 180;
const SNAP = 7; // screen pixels
const HOME = { dx: 0, dy: 0, rot: 0, size: 1, px: 0, py: 0, pz: 1, h: null, cx: null, cy: null, cw: null, gap: null };
/** Lines keep their font when they go back to their place. */
const homeParts = (parts, key) => Object.fromEntries(Object.entries(parts || {}).map(([k, q]) => [k, key === undefined || k === key || k.startsWith(`${key}.`) ? { font: q.font, em: q.em } : q]));
const LEVELS = [['word', 'Word', 'Change one word'], ['line', 'Line', 'Change a whole line'], ['title', 'Title', 'Change this title'], ['all', 'All titles', 'Change every title of the video']];
const baseId = (id) => id?.split('/')[0] ?? null;
const partKey = (id) => id?.split('/')[1];
const LOGO_HOME = { logo_x: null, logo_y: null, logo_w: null, logo_rot: 0 };

const inside = (p, x, y, slack = 0) => {
  const [c, s] = [Math.cos(-p.rot * RAD), Math.sin(-p.rot * RAD)];
  const [dx, dy] = [x - p.x, y - p.y];
  return Math.abs(dx * c - dy * s) <= p.w / 2 + slack && Math.abs(dx * s + dy * c) <= p.h / 2 + slack;
};
const reach = (p) => { // half width and height of the upright box around a turned one
  const [c, s] = [Math.abs(Math.cos(p.rot * RAD)), Math.abs(Math.sin(p.rot * RAD))];
  return [(p.w * c + p.h * s) / 2, (p.w * s + p.h * c) / 2];
};

export default function ClientStage({ area, grid, onGrid, videoRef, width, height, isPlaying, project, layers: incoming, current: upToDate, plan, options, selected, onSelect, also, onChoose, onElement, onOptions, onDuplicate, many, onDelete, onTogglePlay, onPause, onFontSaved }) {
  const canvas = useRef(null);
  const root = useRef(null);
  const scratch = useRef(null);
  const frame = useRef(0);
  const live = useRef(null); // { id, values } while something is being dragged
  const gesture = useRef(null);
  const media = useRef(new Map());
  const [level, setLevel] = useState('word'); // what a click takes hold of: a word, a line or the whole title
  const touched = useRef(null); // where the pointer went down last
  const [adding, setAdding] = useState(false);
  useEffect(() => { if (!selected) setAdding(false); }, [selected]);
  const [ready, setReady] = useState(null); // { layers, images }: a new version is shown only once all of it has loaded
  const [moving, setMoving] = useState(null); // { mode, label, x, y }
  const [guides, setGuides] = useState([]);
  const [hover, setHover] = useState(null);
  const [editing, setEditing] = useState(false); // false, 'text' or 'font'
  const [note, setNote] = useState(null);
  const [, refresh] = useState(0);

  const layers = ready?.layers;
  const k = layers ? width / layers.W : 1; // stage pixels → screen pixels

  // ── what is drawn right now ──
  const current = useCallback(() => {
    const l = live.current;
    return {
      plan: l?.many ? plan.map((e) => (l.many[e.id] ? { ...e, ...l.many[e.id] } : e)) : l && l.id !== 'logo' ? plan.map((e) => (e.id === l.id ? { ...e, ...l.values } : e)) : plan,
      options: l?.id === 'logo' ? { ...options, ...l.values } : options,
    };
  }, [plan, options]);

  const paintRef = useRef(() => {});
  const people = useMemo(() => new People((n) => { if (Math.abs(n - frame.current) <= 2) paintRef.current(); }), []);

  const pictureFor = useCallback((e, t) => {
    const { file } = e;
    const key = `${e.id}/${file}`;
    let m = media.current.get(key);
    if (!m) {
      m = { state: 'loading' };
      media.current.set(key, m);
      const src = resolveMediaUrl(`/api/clients/${project.client}/proxy/${encodeURIComponent(file)}`);
      if (/\.(mp4|mov|webm|m4v)$/i.test(file)) {
        const v = document.createElement('video');
        Object.assign(v, { src, muted: true, loop: true, playsInline: true, preload: 'auto', crossOrigin: 'anonymous' });
        v.addEventListener('loadeddata', () => { Object.assign(m, { state: 'ready', video: true, source: v, size: [v.videoWidth, v.videoHeight] }); paintRef.current(); });
        v.addEventListener('seeked', () => { if (v.paused) paintRef.current(); });
      } else {
        loadImage(src).then((im) => { Object.assign(m, { state: 'ready', source: im, size: [im.naturalWidth, im.naturalHeight] }); paintRef.current(); }).catch(() => { m.state = 'failed'; });
      }
    }
    if (m.state !== 'ready') return null;
    if (m.video) {
      m.used = true;
      const v = m.source;
      const all = v.duration || 8;
      const from = e.c1 != null ? Math.min(e.c0 || 0, Math.max(0, all - 0.2)) : 0; // the part chosen in the trimmer
      const want = from + (t % Math.max(0.2, (e.c1 != null ? Math.min(e.c1, all) : all) - from));
      const off = Math.abs(v.currentTime - want);
      if (!videoRef.current?.paused) {
        if (v.paused) v.play().catch(() => {});
        if (off > 0.25 && !v.seeking) v.currentTime = want;
      } else {
        if (!v.paused) v.pause();
        if (off > 0.03 && !v.seeking) v.currentTime = want;
      }
    }
    return m;
  }, [project.client, videoRef]);

  const paint = useCallback(() => {
    const [c, v] = [canvas.current, videoRef.current];
    if (!c || !ready || !v || v.readyState < 2) return;
    media.current.forEach((m) => { m.used = false; });
    scratch.current = scratch.current || [document.createElement('canvas'), document.createElement('canvas')];
    scratch.current.forEach((x) => { if (x.width !== c.width || x.height !== c.height) [x.width, x.height] = [c.width, c.height]; });
    drawStage(c.getContext('2d'), scratch.current, { ...ready, ...current(), video: v, media: pictureFor, person: (n) => people.at(n) }, frame.current);
    media.current.forEach((m) => { if (m.video && !m.used && !m.source.paused) m.source.pause(); });
  }, [ready, current, pictureFor, people, videoRef]);
  useEffect(() => { paintRef.current = paint; paint(); }, [paint, width, height]);

  // Every picture is fetched up front, so none pops in late while playing
  const files = JSON.stringify(plan.filter((e) => e.type === 'media' && e.file && e.enabled !== false).map(({ id, file, c0, c1 }) => ({ id, file, c0, c1 })));
  useEffect(() => { JSON.parse(files).forEach((e) => pictureFor(e, 0)); }, [files, pictureFor]);

  // Follow the video frame by frame
  useEffect(() => {
    const v = videoRef.current;
    if (!v || !layers) return undefined;
    let handle = 0;
    let alive = true;
    const show = (n) => {
      if (!alive) return;
      const changed = frame.current !== n;
      frame.current = n;
      paintRef.current();
      if (changed && v.paused) refresh((x) => x + 1);
      const total = layers.frames + (options.endcard !== false ? Math.round(layers.card_seconds * layers.fps) : 0);
      if (!v.paused && n >= total) onPause();
    };
    const here = () => show(Math.floor(v.currentTime * layers.fps + 0.02));
    const frames = 'requestVideoFrameCallback' in v;
    const next = () => { handle = frames ? v.requestVideoFrameCallback((_, m) => { show(Math.round(m.mediaTime * layers.fps)); next(); }) : requestAnimationFrame(() => { if (!v.paused) here(); next(); }); };
    next();
    const events = ['seeked', 'loadeddata', 'pause'];
    events.forEach((e) => v.addEventListener(e, here));
    here();
    return () => {
      alive = false;
      if (frames) v.cancelVideoFrameCallback(handle); else cancelAnimationFrame(handle);
      events.forEach((e) => v.removeEventListener(e, here));
    };
  }, [videoRef, layers, options.endcard, onPause]);

  useEffect(() => () => media.current.forEach((m) => { if (m.video) { m.source.pause(); m.source.removeAttribute('src'); m.source.load(); } }), []);

  // ── loading a new version of the lettering ──
  const loaded = useRef(new Map());
  useEffect(() => {
    if (!incoming) return undefined;
    let on = true;
    const get = (url) => {
      if (!loaded.current.has(url)) loaded.current.set(url, loadImage(resolveMediaUrl(url)).catch((e) => { loaded.current.delete(url); throw e; }));
      return loaded.current.get(url);
    };
    const wanted = [...incoming.elements.flatMap((l) => (l.parts || []).map((p) => p.url))];
    Promise.all([
      Promise.all(wanted.map((u) => get(u).then((im) => [u, im]))),
      ...[incoming.logo?.url, incoming.edges, incoming.card].map((u) => (u ? get(u) : null)),
      Promise.all(incoming.notes.map((u) => get(u).then(softened))),
    ]).then(([sheets, logo, edges, card, notes]) => {
      if (on) setReady({ layers: incoming, images: { ...Object.fromEntries(sheets), logo, edges, card, notes } });
    }).catch(() => { if (on) setNote('Some titles could not be drawn. Reload the page to try again.'); });
    return () => { on = false; };
  }, [incoming]);

  // ── the cut-out speaker, wherever something passes behind ──
  const backKey = JSON.stringify(incoming?.back || []);
  const latest = useRef({});
  latest.current = { plan, options };
  useEffect(() => {
    const ranges = JSON.parse(backKey);
    if (!ranges.length || !upToDate) return undefined; // right after a new cut the matching video comes first
    let on = true;
    const missing = () => ranges.some(([a, b]) => { for (let n = a + 2; n < b - 3; n += 1) if (!people.has(n)) return true; return false; });
    const fetchPeople = async () => {
      const res = await apiFetch('/api/client-people', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ job_id: project.job_id, ranges, grade: latest.current.options.grade !== false }) });
      if (res.ok) people.add(await res.json());
      if (on) paintRef.current();
    };
    (async () => {
      try {
        if (!missing()) return;
        setNote('Cutting out the person…');
        await fetchPeople();
        if (!on) return;
        if (!missing()) { setNote(null); return; }
        await runJob('/api/client-prepare', { job_id: project.job_id, ...latest.current }, (j) => { if (on) setNote(`Cutting out the person… ${Math.round(j.progress * 100)}%`); });
        if (on) await fetchPeople();
        if (on) setNote(null);
      } catch {
        if (on) setNote('The person could not be cut out, so this stays in front.');
      }
    })();
    return () => { on = false; setNote(null); };
  }, [backKey, people, project.job_id, upToDate]);

  // ── what is under the pointer ──
  const shown = useCallback(() => {
    if (!layers || frame.current >= layers.frames) return [];
    const t = frame.current / layers.fps;
    const now = current();
    const byId = new Map(now.plan.map((e) => [e.id, e]));
    const list = layers.elements.filter((l) => l.start <= t && t < l.end).map((l) => ({ id: l.id, e: byId.get(l.id), l })).filter(({ e }) => e && e.enabled !== false);
    const filling = ({ e }) => e.type === 'media' && e.layout === 'full';
    const full = list.find((x) => filling(x) && x.e.file && x.e.track !== 'video');
    const rank = (x) => (filling(x) ? -9 + (x.e.line || 0) / 100 : isBack(x.e) ? 0 : 3) + (x.e.type === 'media' ? 0 : 1);
    const order = full ? [full] : [...list].sort((a, b) => rank(a) - rank(b));
    const pieces = order.flatMap((x) => {
      if (!(x.l.parts?.length > 1) || level === 'title' || level === 'all') return [x];
      const keys = level === 'word' ? x.l.parts.map((p) => p.key) : [...new Set(x.l.parts.map((p) => p.key.split('.')[0]))];
      return keys.map((key) => ({ ...x, id: `${x.id}/${key}` }));
    });
    return [...pieces, ...(now.options.logo ? [{ id: 'logo' }] : [])].map((x) => ({ ...x, pose: poseOf(x.id, x.e, x.l, now.options, layers) })).filter((x) => x.pose);
  }, [layers, current, level]);

  const visible = shown();
  // Words, lines and whole titles are never all in the list; what the panel picked is found through its title.
  const whole = visible.find((x) => x.e && x.e.id === baseId(selected));
  const picked = visible.find((x) => x.id === selected) || (whole && { ...whole, id: selected, pose: poseOf(selected, whole.e, whole.l, options, layers) });
  const chosen = picked?.pose ? picked : undefined; // right after a change its lettering may still be on the way
  const part = partKey(chosen?.id);
  const find = (id) => { const x = visible.find((o) => o.e && o.e.id === baseId(id)); const at = x && poseOf(id, x.e, x.l, current().options, layers); return at?.kind === 'free' ? { ...x, id, pose: at } : null; };
  const group = also.length && chosen?.pose.kind === 'free' && chosen.id !== 'logo' ? [chosen, ...also.map(find).filter(Boolean)] : [];
  const upright = (o) => { const [rx, ry] = reach(o.pose); return { left: o.pose.x - rx, right: o.pose.x + rx, top: o.pose.y - ry, bottom: o.pose.y + ry }; };
  const frameOf = (list) => { const b = around(list.map(upright)); return b && { kind: 'free', x: b.left + b.width / 2, y: b.top + b.height / 2, w: b.width, h: b.height, rot: 0, scale: 1, min: 0.05, max: 20 }; };
  /** Everything chosen, changed as one: { element id: its new values }. */
  const together = (list, change) => {
    const scale = sharedScale(list.map((o) => o.pose.scale), change.scale ?? 1, 0.2, 4);
    const next = {};
    list.forEach((o) => {
      const [x, y] = follow([o.pose.x, o.pose.y], { ...change, scale });
      const e = { ...o.e, ...next[o.e.id] };
      next[o.e.id] = { ...next[o.e.id], ...valuesFor(o.id, e, o.l, { ...o.pose, x, y, scale: o.pose.scale * scale, rot: o.pose.rot + (change.turn || 0) }, layers) };
    });
    return next;
  };
  const putAll = (many) => Object.entries(many).forEach(([id, values]) => onElement(id, values));
  const choose = onChoose;
  const at = (ev) => { const r = root.current.getBoundingClientRect(); return [(ev.clientX - r.left) / k, (ev.clientY - r.top) / k]; };
  const hit = (x, y) => {
    if (chosen && chosen.pose.kind === 'free' && inside(chosen.pose, x, y, 4 / k)) return chosen;
    return topmost(x, y);
  };
  const topmost = (x, y) => {
    const list = [...shown()].reverse();
    // Lines overlap, so the one whose middle is nearest wins among those of the same title
    const first = list.find((o) => inside(o.pose, x, y, 0));
    if (first && partKey(first.id) !== undefined) {
      const near = list.filter((o) => o.e?.id === first.e.id && inside(o.pose, x, y, 0));
      return near.sort((a, b) => Math.abs(y - a.pose.y) / a.pose.h - Math.abs(y - b.pose.y) / b.pose.h)[0];
    }
    return first || list.reverse().find((o) => inside(o.pose, x, y, o.pose.kind === 'free' ? 4 / k : 0)) || null;
  };

  const put = (target, values) => (target.id === 'logo' ? onOptions(values) : onElement(target.e.id, values));

  // ── drag, resize, turn ──
  const begin = (ev, target, mode) => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    ev.stopPropagation();
    root.current.setPointerCapture?.(ev.pointerId);
    const [x, y] = at(ev);
    gesture.current = { target, mode, x, y, pose: target.pose, start: { ...target.e }, moved: false, others: target.list ? [] : shown().filter((o) => o.id !== target.id && baseId(o.id) !== target.id && o.pose.kind === 'free').map((o) => o.pose) };
  };

  /** While words are being added, a handle lying over another word must not catch the click. */
  const grab = (ev, target, mode) => {
    const under = (ev.shiftKey || adding) && target.id !== 'logo' ? topmost(...at(ev)) : null;
    if (under?.e && under.pose.kind === 'free' && ![chosen, ...group].some((o) => o.id === under.id)) { ev.stopPropagation(); down(ev); } else begin(ev, target, mode);
  };

  const down = (ev) => {
    if (ev.target.closest('[data-tools]')) return;
    if (ev.button !== 0) return;
    const [x, y] = at(ev);
    touched.current = [x, y];
    const add = ev.shiftKey || adding;
    const under = add || group.length ? topmost(x, y) : null;
    if (under?.e && under.pose.kind === 'free' && (group.length || (add && chosen?.pose.kind === 'free' && chosen.id !== 'logo'))) {
      document.activeElement?.blur?.();
      setEditing(false);
      const { now, later } = clicked(group.length ? group.map((o) => o.id) : [chosen.id], under.id, add);
      choose(now);
      const list = now.map((id) => [chosen, ...group, under].find((o) => o.id === id)).filter(Boolean);
      begin(ev, list.length > 1 ? { id: 'group', list, pose: frameOf(list) } : list[0], 'move');
      if (gesture.current) gesture.current.later = later;
      return;
    }
    const target = hit(x, y);
    document.activeElement?.blur?.();
    if (!target) {
      if (add && selected) return; // a miss while adding keeps what is chosen
      setEditing(false);
      if (selected) onSelect(null); else onTogglePlay();
      return;
    }
    if (isPlaying) onPause();
    const was = selected;
    if (target.id !== selected) { onSelect(target.id); setEditing(false); }
    begin(ev, target, 'move');
    if (gesture.current) gesture.current.click = was === target.id ? [x, y] : null;
  };

  const move = (ev) => {
    const g = gesture.current;
    if (!g) {
      if (!isPlaying && ev.pointerType === 'mouse') { const [x, y] = at(ev); const id = ev.target.closest('[data-tools]') ? null : hit(x, y)?.id ?? null; if (id !== hover) setHover(id); }
      return;
    }
    const [x, y] = at(ev);
    if (!g.moved && Math.hypot(x - g.x, y - g.y) * k < 3) return;
    g.moved = true;
    const { W, H } = layers;
    const { target, pose } = g;
    const near = SNAP / k;
    const free = ev.ctrlKey || ev.metaKey;
    if (target.list) {
      let change;
      let text;
      const guide = [];
      if (g.mode === 'move') {
        let [dx, dy] = [x - g.x, y - g.y];
        if (!free && Math.abs(pose.x + dx - W / 2) <= near) { dx = W / 2 - pose.x; guide.push(['x', 0.5]); }
        dx = clamp(pose.x + dx, 0, W) - pose.x;
        dy = clamp(pose.y + dy, 0, H) - pose.y;
        [change, text] = [{ dx, dy }, `${target.list.length} together`];
      } else if (g.mode === 'size') {
        const scale = Math.hypot(x - pose.x, y - pose.y) / Math.max(1, Math.hypot(g.x - pose.x, g.y - pose.y));
        [change, text] = [{ about: [pose.x, pose.y], scale }, `${Math.round(scale * 100)}%`];
      } else {
        const angle = (Math.atan2(y - pose.y, x - pose.x) - Math.atan2(g.y - pose.y, g.x - pose.x)) / RAD;
        const step = ev.shiftKey ? 15 : 45;
        const turn = ev.shiftKey || (!free && Math.abs(angle - Math.round(angle / step) * step) < 3) ? Math.round(angle / step) * step : angle;
        [change, text] = [{ about: [pose.x, pose.y], turn }, `${Math.round(turn)}°`];
      }
      live.current = { many: together(target.list, change) };
      setGuides(guide);
      setMoving({ mode: g.mode, label: text, x: x * k, y: y * k });
      paintRef.current();
      return;
    }
    let values;
    let label;
    const lines = [];
    if (g.mode === 'height') {
      const h = clamp((pose.h + y - g.y) / H, 0.16, 0.6);
      values = { h: Math.round(h * 1000) / 1000 };
      label = `${Math.round(h * 100)}% high`;
    } else if (g.mode === 'move' && (pose.kind !== 'free' || (ev.altKey && target.e?.type === 'media'))) {
      const m = media.current.get(`${target.e.id}/${target.e.file}`);
      const [tx, ty] = pictureTravel(g.start, m, pose, layers);
      values = {
        px: Math.round(clamp((g.start.px || 0) + (tx > 1 ? (2 * (x - g.x)) / tx : 0), -1, 1) * 1000) / 1000,
        py: Math.round(clamp((g.start.py || 0) + (ty > 1 ? (2 * (y - g.y)) / ty : 0), -1, 1) * 1000) / 1000,
      };
      label = 'Picture position';
    } else if (g.mode === 'move') {
      let [nx, ny] = [pose.x + x - g.x, pose.y + y - g.y];
      if (ev.shiftKey) { if (Math.abs(x - g.x) > Math.abs(y - g.y)) ny = pose.y; else nx = pose.x; }
      if (!free) {
        const [rx, ry] = reach(pose);
        const own = partKey(target.id);
        const origin = target.e && (own === undefined ? { ...target.e, dx: 0, dy: 0, cx: null, cy: null }
          : { ...target.e, parts: Object.fromEntries(Object.entries({ [own]: {}, ...target.e.parts }).map(([key, q]) => [key, key === own || key.startsWith(`${own}.`) ? { ...q, dx: 0, dy: 0 } : q])) });
        const home = poseOf(target.id, origin, target.l, { ...options, logo_x: null, logo_y: null }, layers);
        // [where the centre would land, where the guide is drawn]
        const xs = [[W / 2, W / 2], [0.05 * W + rx, 0.05 * W], [0.95 * W - rx, 0.95 * W], [home.x, null], ...g.others.map((o) => [o.x, o.x])];
        const ys = [[H / 2, H / 2], [0.05 * H + ry, 0.05 * H], [0.95 * H - ry, 0.95 * H], [home.y, null], ...g.others.map((o) => [o.y, o.y])];
        const best = (v, list) => list.map(([to, line]) => [Math.abs(v - to), to, line]).filter(([d]) => d <= near).sort((a, b) => a[0] - b[0])[0];
        const [sx, sy] = [best(nx, xs), best(ny, ys)];
        if (sx) { nx = sx[1]; if (sx[2] !== null) lines.push(['x', sx[2] / W]); }
        if (sy) { ny = sy[1]; if (sy[2] !== null) lines.push(['y', sy[2] / H]); }
      }
      // always leave a piece on the picture to take hold of
      const next = { ...pose, x: clamp(nx, -pose.w * 0.35, W + pose.w * 0.35), y: clamp(ny, -pose.h * 0.35, H + pose.h * 0.35) };
      values = valuesFor(target.id, target.e, target.l, next, layers);
      label = `X ${Math.round((next.x / W) * 100)}   Y ${Math.round((next.y / H) * 100)}`;
    } else if (g.mode === 'size') {
      let scale = (pose.scale * Math.hypot(x - pose.x, y - pose.y)) / Math.max(1, Math.hypot(g.x - pose.x, g.y - pose.y));
      const natural = target.id === 'logo' ? 0.215 : target.e.type === 'media' ? 0.76 : 1;
      if (!free && Math.abs(scale / natural - 1) < 0.025) scale = natural;
      scale = clamp(scale, pose.min, pose.max);
      values = valuesFor(target.id, target.e, target.l, { ...pose, scale }, layers);
      label = `${Math.round((scale / natural) * 100)}%`;
    } else {
      let rot = pose.rot + (Math.atan2(y - pose.y, x - pose.x) - Math.atan2(g.y - pose.y, g.x - pose.x)) / RAD;
      rot = ((((rot + 180) % 360) + 360) % 360) - 180;
      const step = ev.shiftKey ? 15 : 45;
      const round = Math.round(rot / step) * step;
      if (ev.shiftKey || (!free && Math.abs(rot - round) < 3)) rot = round;
      values = valuesFor(target.id, target.e, target.l, { ...pose, rot }, layers);
      label = `${Math.round(rot)}°`;
    }
    live.current = { id: baseId(target.id), values };
    setGuides(lines);
    setMoving({ mode: g.mode, label, x: x * k, y: y * k });
    paintRef.current();
  };

  const finish = (keep) => {
    const [g, l] = [gesture.current, live.current];
    gesture.current = null;
    live.current = null;
    setMoving(null);
    setGuides([]);
    if (keep && g?.moved && l?.many) putAll(l.many);
    else if (keep && g?.moved && l) put(g.target, l.values); else paintRef.current();
    if (keep && g?.later && !g.moved) { choose(g.later); return; }
    if (g?.target.list || g?.later !== undefined) return;
    // A plain click inside the selection picks the line right under the pointer
    if (keep && g && !g.moved && g.click && g.mode === 'move') { const t = topmost(...g.click); if (t && t.id !== g.target.id) { onSelect(t.id); setEditing(false); } }
  };

  // ── wheel: zoom into a picture, or resize the selected title ──
  const wheel = useRef(null);
  wheel.current = (ev) => {
    if (isPlaying || !layers) return;
    const [x, y] = at(ev);
    const target = hit(x, y);
    if (!target || (target.id !== selected && target.e?.type !== 'media')) return;
    ev.preventDefault();
    const f = Math.exp(-ev.deltaY * 0.0012);
    if (target.e?.type === 'media') put(target, { pz: Math.round(clamp((target.e.pz || 1) * f, 1, 4) * 100) / 100 });
    else put(target, valuesFor(target.id, target.e, target.l, { ...target.pose, scale: clamp(target.pose.scale * f, target.pose.min, target.pose.max) }, layers));
  };
  useEffect(() => {
    const el = root.current;
    const on = (ev) => wheel.current(ev);
    el.addEventListener('wheel', on, { passive: false });
    return () => el.removeEventListener('wheel', on);
  }, []);

  // ── keys, ahead of the player's own shortcuts while something is selected ──
  const reset = (target) => {
    const key = partKey(target.id);
    put(target, target.id === 'logo' ? LOGO_HOME : key === undefined ? { ...HOME, parts: homeParts(target.e.parts) } : { parts: homeParts(target.e.parts, key) });
  };
  // The last word first, so the numbers of the others stay right
  const deleteAll = () => (group.length > 1 ? group.map((o) => o.id).sort().reverse() : [chosen.id]).forEach((id) => onDelete(id));
  const keys = useRef(null);
  keys.current = (ev) => {
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName) && ev.target.type !== 'range' && ev.target.type !== 'checkbox') {
      if (ev.key === 'Escape' && editing) { setEditing(false); ev.stopImmediatePropagation(); }
      return;
    }
    if (ev.key === 'Escape' && (gesture.current || selected)) {
      if (gesture.current) finish(false); else if (editing) setEditing(false); else onSelect(null);
    } else if (!chosen || isPlaying || ev.altKey || (many?.current > 1 && !ev.key.startsWith('Arrow'))) return; // the timeline moves and deletes several blocks
    else if (ev.key.startsWith('Arrow')) {
      const d = (ev.shiftKey ? 0.025 : 0.0025) * layers.W;
      const [dx, dy] = { ArrowLeft: [-d, 0], ArrowRight: [d, 0], ArrowUp: [0, -d], ArrowDown: [0, d] }[ev.key];
      if (chosen.pose.kind !== 'free') return;
      if (group.length > 1) putAll(together(group, { dx, dy }));
      else put(chosen, valuesFor(chosen.id, chosen.e, chosen.l, { ...chosen.pose, x: chosen.pose.x + dx, y: chosen.pose.y + dy }, layers));
    } else if (ev.key === 'Delete' || ev.key === 'Backspace') deleteAll();
    else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'd' && chosen.id !== 'logo') onDuplicate(chosen.id);
    else if (ev.key === 'Enter' && canType(chosen.e)) setEditing('text');
    else return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
  };
  useEffect(() => {
    const on = (ev) => keys.current(ev);
    window.addEventListener('keydown', on, true);
    return () => window.removeEventListener('keydown', on, true);
  }, []);

  // ── word, line or title ──
  const takeLevel = (to) => {
    setLevel(to);
    const { e, l } = chosen;
    if (to === 'title' || to === 'all') { onSelect(e.id); return; }
    const [x, y] = touched.current || [chosen.pose.x, chosen.pose.y];
    const near = (keys) => keys.map((key) => ({ key, p: poseOf(`${e.id}/${key}`, e, l, options, layers) })).filter((o) => o.p)
      .sort((a, b) => Math.hypot(a.p.x - x, (a.p.y - y) * 2) - Math.hypot(b.p.x - x, (b.p.y - y) * 2))[0]?.key;
    const line = part?.split('.')[0] ?? near([...new Set(l.parts.map((p) => p.key.split('.')[0]))]) ?? linesOf(e)[0];
    if (to === 'line') { onSelect(`${e.id}/${line}`); return; }
    if (canSplit(e, line) && !e.split?.includes(line)) { onElement(e.id, splitLine(e, line)); onSelect(`${e.id}/${line}.0`); return; }
    const keys = piecesOf(e, line);
    onSelect(`${e.id}/${part?.includes('.') ? part : near(keys) ?? keys[0]}`);
  };

  // ── the special style of the title, for everything chosen ──
  const stressed = (several_) => {
    const keysOf = new Map();
    (several_ ? group : [chosen]).filter((o) => o && canEmphasize(o.e)).forEach((o) => { const key = partKey(o.id); keysOf.set(o.e, [...(keysOf.get(o.e) || []), ...(key === undefined ? linesOf(o.e) : [key])]); });
    const list = [...keysOf];
    const on = list.length > 0 && list.every(([e, keys_]) => singles(e, keys_).every((key) => isEmphasized(e, key, lookOf(e, options))));
    return list.length ? { on, toggle: () => putAll(Object.fromEntries(list.map(([e, keys_]) => [e.id, emphasize(e, keys_, !on, lookOf(e, options))]))) } : null;
  };

  const flip = (target) => put(target, flipped(target.e));

  // ── the options beside the selection ──
  /** Every title that can be placed, also the ones that are not on screen now. */
  const everyTitle = () => layers.elements.map((l) => ({ l, e: plan.find((x) => x.id === l.id) })).filter(({ l, e }) => canEmphasize(e) && e.enabled !== false && l.parts?.length)
    .map((o) => ({ ...o, id: o.e.id, pose: poseOf(o.e.id, o.e, o.l, options, layers) })).filter((o) => o.pose?.kind === 'free');
  const tools = () => {
    const { W, H } = layers;
    const [r, a] = [root.current.getBoundingClientRect(), (area?.current || root.current).getBoundingClientRect()];
    const [rx, ry] = reach(pose);
    const shared = {
      video: r, area: { left: a.left, top: a.top, right: a.right, bottom: Math.max(a.bottom, r.bottom) }, onClose: () => { setEditing(false); onSelect(null); },
      box: { left: r.left + (pose.x - rx) * k, right: r.left + (pose.x + rx) * k, top: r.top + (pose.y - ry) * k, bottom: r.top + (pose.y + ry) * k },
      fontOpen: editing === 'font', onFont: () => setEditing(editing === 'font' ? false : 'font'),
    };
    const typeable = (list) => list.filter((o) => canType(o.e) && partKey(o.id) !== 'hands');
    const menu = (list, value) => {
      const { e } = list[0];
      return (
        <FontMenu client={project.client} clientName={project.clientName} value={value} slot={slotOf(e, partKey(list[0].id) ?? linesOf(e)[0])} slotName={slotName(e)} onSaved={onFontSaved}
          onPick={(font) => { const next = {}; list.forEach((o) => { const key = partKey(o.id); const e_ = { ...o.e, ...next[o.e.id] }; next[o.e.id] = { ...next[o.e.id], parts: withFont(e_, key === undefined ? linesOf(e_) : [key], font) }; }); putAll(next); }} />
      );
    };
    const fontOf = (list) => { const all = new Set(list.flatMap((o) => { const key = partKey(o.id); return singles(o.e, key === undefined ? [] : [key]).map((n) => o.e.parts?.[n]?.font || o.e.parts?.[n.split('.')[0]]?.font || ''); })); return all.size > 1 ? null : [...all][0] || ''; };
    const fonts = (list) => { const font = fontOf(list); return { fontName: font === null ? 'Different fonts' : font ? fontName(font) : 'Same as the style', children: editing === 'font' ? menu(list, font || '') : null }; };

    if (several) {
      const list = typeable(group);
      const { on, toggle } = stressed(true) || {};
      return { ...shared, count: group.length, adding, onAdding: () => setAdding((v) => !v), em: on, onEmphasize: toggle, onSize: (by) => putAll(together(group, { about: [pose.x, pose.y], scale: 1 + by })),
        ...(list.length ? fonts(list) : { onFont: null }), onCenter: () => putAll(together(group, { dx: W / 2 - pose.x })), onDelete: deleteAll,
        onReset: () => { const next = {}; group.forEach((o) => { const key = partKey(o.id); const e = { ...o.e, ...next[o.e.id] }; next[o.e.id] = { ...next[o.e.id], ...(key === undefined ? { ...HOME, parts: homeParts(e.parts) } : { parts: homeParts(e.parts, key) }) }; }); putAll(next); } };
    }
    const { id, e, l } = chosen;
    const free = pose.kind === 'free';
    const natural = id === 'logo' ? 0.215 : e.type === 'media' ? 0.76 : 1;
    const sized = (o, by) => valuesFor(o.id, o.e, o.l, { ...o.pose, scale: clamp(Math.round((o.pose.scale + by * natural) * 1000) / 1000, o.pose.min, o.pose.max) }, layers);
    const to = (o, x, y) => valuesFor(o.id, o.e, o.l, { ...o.pose, x: x ?? o.pose.x, y: y ?? o.pose.y }, layers);
    const base = {
      ...shared, size: free ? Math.round((pose.scale / natural) * 100) : undefined, onSize: free ? (by) => put(chosen, sized(chosen, by)) : null, onCenter: free ? () => put(chosen, to(chosen, W / 2)) : null, onReset: () => reset(chosen),
      behind: Boolean(e?.behind), onBehind: (e?.type === 'media' ? e.layout === 'card' : e && e.type !== 'follow') ? () => flip(chosen) : null,
      onDuplicate: id === 'logo' || part === 'hands' ? null : () => onDuplicate(id), onDelete: part === 'hands' ? null : () => onDelete(id), deleteName: id === 'logo' ? 'Hide' : 'Delete',
    };
    if (!typeable([chosen]).length) return { ...base, onFont: null };

    const now = level === 'all' ? 'all' : part === undefined ? 'title' : part.includes('.') || !canSplit(e, part) ? (level === 'line' && !part.includes('.') ? 'line' : 'word') : 'line';
    const split = l.parts?.length > 1 || linesOf(e).some((line) => canSplit(e, line));
    const levels = LEVELS.filter(([name]) => split || name !== 'word').filter(([name]) => name !== 'line' || linesOf(e).length > 1 || split);
    if (now === 'word' || now === 'line') {
      const { on, toggle } = stressed(false) || {};
      return { ...base, levels, level: now, onLevel: takeLevel, typing: editing === 'text', em: on, onEmphasize: toggle, adding, onAdding: () => setAdding((v) => !v), ...fonts([chosen]),
        ...(now === 'word' && part.includes('.') ? { word: textOf(e, part), onWord: (v) => { setEditing(false); onElement(e.id, retype(e, part, v)); } }
          : { fields: [{ key: part, value: textOf(e, part) }], onField: (key, v) => onElement(e.id, retype(e, key, v)), onFieldDone: () => setEditing(false) }) };
    }
    // the whole title, or all of them: like "All text" of an ordinary caption
    const list = now === 'all' ? everyTitle() : [chosen];
    const each = (make) => putAll(Object.fromEntries(list.map((o) => [o.e.id, make(o)])));
    const near = (v, w) => Math.abs(v - w) < 1.5;
    const side = (o, where) => (where === 'center' ? W / 2 : where === 'left' ? 0.05 * W + reach(o.pose)[0] : 0.95 * W - reach(o.pose)[0]);
    const rows = linesOf(e).includes('top') && linesOf(e).includes('bottom') ? ['top', 'bottom'].map((line) => wordsOfTitle(e).filter((w) => w.line === line)) : null;
    const { on, toggle } = stressed(false) || {};
    // With all titles, the ones behind the person keep their place over the head
    const standing = now === 'all' && list.some((o) => !o.e.behind) ? list.filter((o) => !o.e.behind) : list;
    const moves = (v) => togetherAt(standing.map((o) => ({ id: o.id, start: o.l.start, end: o.l.end, y: o.pose.y, half: reach(o.pose)[1] })), v * H, H);
    return {
      ...base, levels, level: now, onLevel: takeLevel, typing: editing === 'text', ...fonts(list), onCenter: null, grid, onGrid,
      ...(now === 'title' ? { em: on, onEmphasize: toggle, adding, onAdding: () => setAdding((v) => !v), fields: linesOf(e).map((key) => ({ key, value: textOf(e, key) })), onField: (key, v) => onElement(e.id, retype(e, key, v)), onFieldDone: () => setEditing(false) }
        : { size: undefined, onDuplicate: null, onDelete: null, behind: list.every((o) => o.e.behind), onBehind: () => { const all = list.every((o) => o.e.behind); putAll(Object.fromEntries(list.filter((o) => Boolean(o.e.behind) === all).map((o) => [o.e.id, flipped(o.e)]))); } }),
      onSize: (by) => each((o) => sized(o, by)), onReset: now === 'all' ? null : base.onReset,
      align: Object.keys({ left: 1, center: 1, right: 1 }).find((where) => list.every((o) => near(o.pose.x, side(o, where)))) ?? null, onAlign: (where) => each((o) => to(o, side(o, where))),
      place: PLACES.map(([, v]) => v).find((v) => Object.values(moves(v)).every((d) => near(d, 0))) ?? null,
      onPlace: (v) => { const by = moves(v); putAll(Object.fromEntries(standing.map((o) => [o.id, to(o, null, o.pose.y + by[o.id])]))); },
      ...(now === 'title' && rows ? { words: rows.map((row) => row.length), onWords: (by) => { const got = moveTitleWords(plan, [], e.id, [by < 0 ? rows[0].at(-1).key : rows[1][0].key], by < 0 ? 'forward' : 'previous', options); if (got) onElement(e.id, got.plan.find((x) => x.id === e.id)); } } : {}),
      ...(now === 'all' || linesOf(e).filter((line) => textOf(e, line).trim()).length > 1 ? { gap: GAPS.map(([v]) => v).find((v) => list.every((o) => (o.e.gap || 0) === v)) ?? null, onGap: (v) => each(() => ({ gap: v || null })) } : {}),
    };
  };

  const ratio = Math.min(2, window.devicePixelRatio || 1);
  const wide = Math.round(clamp(width * ratio, 540, 1080));
  const box = (p, extra = {}) => ({ left: p.x * k, top: p.y * k, width: p.w * k, height: p.h * k, transform: `translate(-50%, -50%) rotate(${p.rot}deg)`, ...extra });
  const several = group.length > 1;
  const live2 = several && gesture.current?.target.list ? live.current?.many : null; // the frame follows while they are dragged
  const pose = several ? frameOf(live2 ? group.map((o) => ({ ...o, pose: poseOf(o.id, { ...o.e, ...live2[o.e.id] }, o.l, options, layers) || o.pose })) : group) : chosen?.pose;
  const held = several ? { id: 'group', list: group, pose } : chosen;
  const outline = !isPlaying && hover && hover !== selected && !moving ? visible.find((x) => x.id === hover)?.pose : null;
  const cursor = moving ? { move: 'grabbing', size: 'nwse-resize', turn: 'grabbing', height: 'ns-resize' }[moving.mode] : hover && !isPlaying ? 'move' : 'default';

  return (
    <div ref={root} className="absolute inset-0 z-30 select-none" style={{ touchAction: 'none', cursor }}
      onPointerDown={down} onPointerMove={move} onPointerUp={() => finish(true)} onPointerCancel={() => finish(false)} onPointerLeave={() => !gesture.current && setHover(null)}
      onClick={(ev) => ev.stopPropagation()}
      onDoubleClick={(ev) => { const t = ev.target.closest('[data-tools]') ? null : hit(...at(ev)); if (t && canType(t.e)) { onSelect(t.id); setEditing('text'); } }}>
      <canvas ref={canvas} data-stage width={wide} height={Math.round((wide * height) / Math.max(1, width)) || 960} className="absolute inset-0 w-full h-full pointer-events-none" />

      {guides.map(([axis, v]) => (
        <div key={axis + v} className="absolute bg-fuchsia-400 pointer-events-none"
          style={axis === 'x' ? { left: `${v * 100}%`, top: 0, bottom: 0, width: 1 } : { top: `${v * 100}%`, left: 0, right: 0, height: 1 }} />
      ))}

      {outline && <div className="absolute border border-sky-300/80 rounded-sm pointer-events-none" style={box(outline)} />}

      {pose && !isPlaying && root.current && createPortal(
        <div className="fixed z-[35] pointer-events-none" style={(({ left, top }) => ({ left, top, width, height }))(root.current.getBoundingClientRect())}>
        {several && group.map((o) => <div key={o.id} data-mark={o.id} className="absolute border border-sky-300 bg-sky-300/10 rounded-sm" style={box((live2 && poseOf(o.id, { ...o.e, ...live2[o.e.id] }, o.l, options, layers)) || o.pose)} />)}
        <div data-selected={several ? 'group' : chosen.id} className="absolute border-[1.5px] border-sky-400 pointer-events-none" style={box(pose)}>
          {pose.kind === 'free' && [[0, 0], [1, 0], [0, 1], [1, 1]].map(([cx, cy]) => (
            <Handle key={`${cx}${cy}`} name={`corner-${cx}${cy}`} label="Resize" style={{ left: `${cx * 100}%`, top: `${cy * 100}%`, cursor: (cx === cy) === (Math.abs(((pose.rot % 180) + 180) % 180 - 90) > 45) ? 'nwse-resize' : 'nesw-resize' }}
              onPointerDown={(ev) => grab(ev, held, 'size')}><span className="w-2.5 h-2.5 bg-white border-[1.5px] border-sky-500 rounded-[3px]" /></Handle>
          ))}
          {pose.kind === 'free' && (
            // Below the box when the box touches the top of the picture
            <Handle name="turn" label="Rotate" style={{ left: '50%', top: pose.y - pose.h / 2 < 40 / k ? 'calc(100% + 24px)' : '-24px', cursor: 'grab' }} onPointerDown={(ev) => grab(ev, held, 'turn')}>
              <span className="w-5 h-5 rounded-full bg-white border-[1.5px] border-sky-500 text-sky-600 flex items-center justify-center">
                <svg viewBox="0 0 24 24" className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round"><path d="M20 11a8 8 0 1 0-2.3 6.2M20 4v7h-7" /></svg>
              </span>
            </Handle>
          )}
          {pose.kind === 'band' && (
            <Handle name="height" label="Change the height" style={{ left: '50%', top: '100%', cursor: 'ns-resize' }} onPointerDown={(ev) => begin(ev, chosen, 'height')}>
              <span className="w-10 h-2 rounded-full bg-white border-[1.5px] border-sky-500" />
            </Handle>
          )}
        </div>
        </div>, document.fullscreenElement || document.body)}

      {moving && (
        <div className="absolute px-2 py-1 rounded-md bg-slate-950/90 text-white text-xs font-semibold tabular-nums whitespace-pre pointer-events-none"
          style={{ left: clamp(moving.x + 14, 4, Math.max(4, width - 110)), top: clamp(moving.y + 18, 4, height - 30) }}>{moving.label}</div>
      )}

      {pose && !isPlaying && !moving && root.current && <TitleTools {...tools()} />}

      {(note || !ready) && <p role="status" className="absolute left-2 bottom-2 px-2 py-1 rounded-md bg-slate-950/85 text-slate-100 text-xs pointer-events-none">{note || 'Loading titles…'}</p>}
    </div>
  );
}

function canType(e) {
  return Boolean(e) && e.type !== 'media' && linesOf(e).length > 0;
}

const KINDS = { pair: 'two-line title', accent: 'lime title', price: 'price title', model: 'model name', specs: 'specs line', best: 'gold title', bye: 'goodbye' };
export const slotOf = (e, key) => `${e.type}.${key.startsWith('line') ? 'line' : key.split('.')[0]}`;
export const slotName = (e) => KINDS[e.type] || 'title';
export const withFont = (e, keys, font) => {
  const all = keys.flatMap((k) => (e.split?.includes(k) ? textOf(e, k).trim().split(/\s+/).map((_, i) => `${k}.${i}`) : [k]));
  return { ...e.parts, ...Object.fromEntries(all.map((k) => [k, { ...e.parts?.[k], font: font || undefined }])) };
};

function Handle({ name, label, style, onPointerDown, children }) {
  return (
    <div data-handle={name} aria-label={label} title={label} className="absolute w-7 h-7 -translate-x-1/2 -translate-y-1/2 flex items-center justify-center pointer-events-auto" style={style} onPointerDown={onPointerDown}>
      {children}
    </div>
  );
}

