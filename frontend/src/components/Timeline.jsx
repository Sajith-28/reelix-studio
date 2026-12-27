/**
 * REELIX — the timeline: text lines, the clips of the video and their sound on one ruler.
 * Blocks are dragged to move, pulled at an edge to trim, dropped on another line to stand there. Texts that overlap get lines of
 * their own. The arithmetic lives in lib/timeline.js; every change goes up through the on… props, so undo and saving see it.
 */
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { clock, JOINS, MOVES, moveBy, movesOf, nearest, pack, paint, pendingOf, piecesOf, recordingOf, ruler, seamsOf, setLevel, soundOf, toEdit, trimClip, trimSound, trimTo, withJoins, withMoves } from '../lib/timeline';
import ClipEffects from './ClipEffects';
import FilmStrip from './FilmStrip';
import InsertTools, { ClipTools } from './InsertTools';
import EffectPanel from './EffectPanel';
import { OVERLAY_MOVES } from '../lib/inserts';

const RULER = 24;
const ROW = 29;
const VIDEO = 42;
const SOUND = 32;
const REACH = 8; // pixels within which an edge jumps to a snap point
const MOST = 260; // pixels per second at the largest zoom
const READABLE = 80; // and at the start
const HEIGHT_KEY = 'reelix_timeline_height';
const SNAP_KEY = 'reelix_timeline_snap';
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const kept = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
const keep = (key, v) => { try { if (v === null) localStorage.removeItem(key); else localStorage.setItem(key, v); } catch { /* private mode */ } };

const KINDS = ['text', 'media', 'video', 'sound'];
const FAMILY = { text: ['text'], media: ['media', 'video'], video: ['media', 'video'], sound: ['sound'] }; // lines a block can be dropped on
const TONES = {
  text: ['bg-emerald-500/25 text-emerald-100 border-emerald-400/50 hover:bg-emerald-500/40', 'bg-emerald-400 text-slate-950 border-emerald-100'],
  picture: ['bg-ultra/25 text-[#e6daff] border-ultra/60 hover:bg-ultra/40', 'bg-ultra text-slate-950 border-[#efe6ff]'],
  sound: ['bg-hotpink/20 text-[#ffd9e6] border-hotpink/60 hover:bg-hotpink/35', 'bg-hotpink text-white border-[#ffe3ec]'],
  extra: ['bg-marigold/20 text-amber-100 border-marigold/50 hover:bg-marigold/35', 'bg-marigold text-slate-950 border-amber-100'],
};

const PATHS = {
  pick: 'M5 3l14 8-6 1.8L10 19z', blade: 'M4 5h16v10l-3 4H7l-3-4zM8.5 10.5h7',
  mic: 'M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6', join: 'M4 6l8 6-8 6zM20 6l-8 6 8 6z',
  layers: 'M12 3l9 5-9 5-9-5zM3 13l9 5 9-5', help: 'M9 9a3 3 0 1 1 4 2.8c-.7.3-1 .9-1 1.7M12 17h.01', add: 'M12 5v14M5 12h14', picture: 'M4 5h16v14H4zM4 16l5-5 4 4 2-2 5 5M15.5 9.5h.01', note: 'M9 18V6l10-2v12M9 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0zM19 16a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z', split: 'M12 3v18M7 8l-4 4 4 4M17 8l4 4-4 4', copy: 'M9 9h11v11H9zM5 15H4V4h11v1', bin: 'M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13', back: 'M4 4v6h6M4.5 10a8 8 0 1 1-.4 5',
  in: 'M7 4v16M20 12H11M14 8l-4 4 4 4', out: 'M17 4v16M4 12h9M10 8l4 4-4 4', magnet: 'M5 4v8a7 7 0 0 0 14 0V4h-4v8a3 3 0 0 1-6 0V4zM5 8h4M15 8h4', fit: 'M4 5v14M20 5v14M8 12h8M10 9l-3 3 3 3M14 9l3 3-3 3',
  sound: 'M4 9v6h4l5 4V5L8 9zM16.5 9a4 4 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11', mute: 'M4 9v6h4l5 4V5L8 9zM17 9.5l5 5M22 9.5l-5 5',
};
const Icon = ({ d, size = 16 }) => <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d.split('|').map((x) => <path key={x} d={x} />)}</svg>;

function Tool({ icon, name, hint, onClick, disabled, on, wide }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} title={hint} aria-label={name} aria-pressed={on}
      className={`h-8 px-2 rounded-lg flex items-center gap-1.5 text-xs font-bold whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-35 disabled:cursor-default ${on ? 'bg-emerald-400 text-slate-950' : 'bg-slate-800 text-slate-200 enabled:hover:bg-slate-700'}`}>
      <Icon d={PATHS[icon]} />{wide && <span className="max-xl:hidden">{name}</span>}
    </button>
  );
}

export default function Timeline({
  project, items = [], titles = false, duration = 0, currentTime = 0, isPlaying = false, clockRef, videoUrl,
  selected = null, onSelect, clip = null, onClip, onSeek, onPause,
  onTreat, onClipPreview, onJoin, onAddToLine, onLift, onToMain, onMoveClip, onClipCaptions, waits = true, // waits: changed clips wait for "Apply cuts"
  insert = null, onAddMedia, onAddAudio, onFiles, onInsert, onReplace, onCaptions, onVoice, onJoins, onMoves, onPlay, busy = false, // insert: { kind, e } of the chosen picture or sound
  onMove, onText, onAddText, onLines, onSplit, onTrimHere, onDuplicate, onCopy, onPaste, onCut, snip = null, many, onShortcuts, onDelete, onVideo, onToggleClip, onApply, onDiscard,
}) {
  const fps = project.fps || 30;
  const canCut = Boolean(project.segments?.length);
  const film = canCut ? project.segments.reduce((n, [a, b]) => n + b - a, 0) / fps : duration; // without the end card
  const total = Math.max(duration, film, 0.1);

  // ── size and zoom ──
  const view = useRef(null);
  const inner = useRef(null);
  const [room, setRoom] = useState(900);
  const [phone, setPhone] = useState(false);
  const head = phone ? 76 : 124;
  useEffect(() => {
    const ro = new ResizeObserver(([e]) => { setRoom(e.contentRect.width); setPhone(window.innerWidth < 640); });
    ro.observe(view.current);
    return () => ro.disconnect();
  }, []);
  const [zoom, setZoom] = useState(null); // null: as large as it takes to read the blocks
  const fit = Math.max(1, (room - head - 56) / total);
  const zoomMost = Math.max(1, MOST / fit);
  const zoomNow = clamp(zoom ?? READABLE / fit, 1, zoomMost);
  const scale = fit * zoomNow; // pixels per second
  const width = total * scale;
  const anchor = useRef(null); // { time, x }: what stays under the pointer while zooming
  const zoomTo = (z, at) => {
    const box = view.current.getBoundingClientRect();
    const here = (now() * scale) - view.current.scrollLeft;
    const x = at ?? (here >= 0 && here <= room - head ? here : (room - head) / 2);
    anchor.current = { time: (view.current.scrollLeft + x) / scale, x, box };
    setZoom(clamp(z, 1, zoomMost));
  };
  useLayoutEffect(() => {
    if (!anchor.current) return;
    view.current.scrollLeft = anchor.current.time * scale - anchor.current.x;
    anchor.current = null;
  }, [scale]);
  const wheel = useRef(null);
  wheel.current = (e) => {
    const el = view.current;
    if (!e.ctrlKey && !e.metaKey) { // a plain wheel goes along the video when there is nothing above or below
      if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY) || el.scrollHeight > el.clientHeight + 2) return;
      e.preventDefault();
      el.scrollLeft += e.deltaMode ? e.deltaY * 30 : e.deltaY;
      return;
    }
    e.preventDefault();
    zoomTo(zoomNow * Math.exp(-clamp(e.deltaY, -120, 120) * 0.0035), clamp(e.clientX - view.current.getBoundingClientRect().left - head, 0, room - head));
  };
  useEffect(() => {
    const el = view.current;
    const on = (e) => wheel.current(e);
    el.addEventListener('wheel', on, { passive: false });
    return () => el.removeEventListener('wheel', on);
  }, []);

  // ── the playhead ──
  const playhead = useRef(null);
  const now = () => (isPlaying ? clockRef?.current?.() ?? currentTime : currentTime);
  const place = (t) => {
    if (!playhead.current) return;
    playhead.current.style.transform = `translateX(${head + t * scale}px)`;
  };
  const inSight = (t, page) => {
    const el = view.current;
    const x = t * scale;
    const wide = el.clientWidth - head;
    if (x < el.scrollLeft || x > el.scrollLeft + wide - 24) el.scrollLeft = page ? x - 40 : x - wide / 2;
  };
  useLayoutEffect(() => {
    if (!isPlaying) { place(held.current?.time ?? currentTime); return undefined; }
    let raf = 0;
    const tick = () => { const t = now(); place(t); if (!live.current) inSight(t, true); raf = requestAnimationFrame(tick); };
    tick();
    return () => cancelAnimationFrame(raf);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isPlaying, currentTime, scale, head]);
  useEffect(() => { if (!isPlaying && !live.current) inSight(currentTime, false);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentTime]);

  // While the playhead is pulled its line is moved here on every frame; the picture follows as fast as the video can be read
  const held = useRef(null); // { time, sent: when, timer }
  const seekSoon = (t) => {
    const h = held.current ||= { sent: 0, timer: 0 };
    h.time = t;
    place(t);
    clearTimeout(h.timer);
    const send = () => { h.sent = performance.now(); onSeek(h.time); };
    const wait = 55 - (performance.now() - h.sent);
    if (wait <= 0) send(); else h.timer = setTimeout(send, wait);
  };
  const seekDone = () => { const h = held.current; if (!h) return; clearTimeout(h.timer); held.current = null; onSeek(h.time); };

  // ── what is being dragged ──
  const live = useRef(null);
  const [drag, showDrag] = useState(null); // { list: Map(id → block), snap, note } or { values, snap, note }
  const [snapping, setSnapping] = useState(() => kept(SNAP_KEY) !== '0');
  const [others, setOthers] = useState({ of: null, list: [] }); // blocks chosen with Shift besides `selected`; another choice made anywhere forgets them
  const more = useMemo(() => (others.of === selected ? others.list : []), [others, selected]);
  const setMore = (list, of = selected) => setOthers({ of, list });
  const chosen = useMemo(() => [...new Set([selected, ...more])].filter((id) => id !== null && items.some((i) => i.id === id)), [selected, more, items]);
  const shownProject = drag?.values ? { ...project, ...drag.values } : project;
  const pieces = useMemo(() => (canCut ? piecesOf(shownProject) : (project.joints || []).concat(film).map((end, i, all) => ({ a: i, b: i + 1, start: i ? all[i - 1] : 0, end, from: i, to: i + 1, before: 0, after: 0 }))),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [shownProject.segments, shownProject.auto, shownProject.clips, shownProject.splits, canCut, film]);
  const pending = useMemo(() => (canCut ? pendingOf(project) : { dirty: false }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [project.segments, project.auto, project.clips, canCut]);
  const sound = shownProject.sound || [];

  const same = useRef(new WeakMap()); // the block made from an item last time: one that did not change is not drawn again
  const blocks = useMemo(() => {
    const made = (i, line) => {
      const was = same.current.get(i);
      if (was && was.line === line) return was;
      const b = { ...i, kind: i.kind || 'text', line };
      same.current.set(i, b);
      return b;
    };
    const list = drag?.list ? items.map((i) => (drag.list.has(i.id) ? { ...i, ...drag.list.get(i.id) } : i)) : items;
    const moved = drag?.list ? [...drag.list.keys()] : [];
    return KINDS.flatMap((kind) => {
      const own = list.filter((i) => (i.kind || 'text') === kind);
      const at = pack(own, moved);
      return own.map((i) => made(i, at.get(i.id)));
    });
  }, [items, drag]);
  /** The rows of one kind: as many as are needed, one more while something is dragged there. */
  const rowsOf = (kind) => {
    const used = blocks.reduce((n, b) => ((b.kind || 'text') === kind ? Math.max(n, b.line + 1) : n), 0);
    const floor = kind === 'text' || kind === 'media' ? 1 : 0;
    const least = Math.max(floor, kind === 'text' ? project.lines || 1 : project.rows?.[kind] || 0);
    const held = drag?.moving ? blocks.some((b) => (b.kind || 'text') === kind && drag.list.has(b.id)) : Boolean(drag?.lift || drag?.reorder) && kind === 'video';
    const n = Math.max(least, used);
    return { used, floor, n: n + (held && used >= n ? 1 : 0) }; // while something is held there is a free line below its own to drop it on; none above, that would move the target away
  };
  const [texts, medias, videos, heards] = KINDS.map(rowsOf);
  const rows = texts.n + medias.n + videos.n + heards.n;

  const time = (e) => (e.clientX - inner.current.getBoundingClientRect().left - head) / scale;
  const points = (without = []) => [0, film, now(), ...pieces.flatMap((p) => [p.start, p.end]), ...items.filter((i) => !without.includes(i.id)).flatMap((i) => [i.start, i.end])];

  /**
   * Follows the pointer until it is let go, once per frame. `move(e)` returns what to show; `done(shown)` keeps it. Esc puts
   * everything back. Near the edge of what is visible the timeline moves along, also while the pointer rests there.
   */
  const follow = (e, move, done, tap, look = 'move') => {
    e.stopPropagation();
    if (e.button) return;
    const from = [e.clientX, e.clientY];
    const mine = {};
    live.current = mine;
    let [shown, on, last, fresh, raf] = [null, false, null, false, 0];
    const slide = () => {
      const el = view.current;
      const box = el.getBoundingClientRect();
      const push = (over) => (over > 0 ? Math.min(22, 3 + over / 3) : 0);
      const [x, y] = [push(last.clientX - box.right + 36) - push(box.left + head + 30 - last.clientX), look === 'edge' || look === 'seek' ? 0 : push(last.clientY - box.bottom + 14) - push(box.top + RULER - last.clientY)];
      const was = [el.scrollLeft, el.scrollTop];
      if (x) el.scrollLeft += x;
      if (y) el.scrollTop += y;
      return el.scrollLeft !== was[0] || el.scrollTop !== was[1];
    };
    const step = () => { fresh = false; shown = move(last); showDrag(shown); };
    const frame = () => { raf = requestAnimationFrame(frame); if (slide() || fresh) step(); };
    const onMove = (ev) => {
      if (ev.pointerId !== e.pointerId) return;
      if (!on && Math.hypot(ev.clientX - from[0], ev.clientY - from[1]) < (e.pointerType === 'touch' ? 8 : 3)) return;
      last = ev;
      fresh = true;
      if (!on) { on = true; onPause(); document.body.dataset.pulling = look; frame(); }
    };
    const end = (ok) => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', cancel);
      window.removeEventListener('keydown', key, true);
      cancelAnimationFrame(raf);
      delete document.body.dataset.pulling;
      if (ok && fresh) step(); // exactly where it was let go
      if (live.current === mine) live.current = null;
      showDrag(null);
      if (ok && on && shown) done(shown);
      else if (ok && !on) tap?.();
      seekDone();
    };
    const up = (ev) => { if (ev.pointerId === e.pointerId) end(true); };
    const cancel = (ev) => { if (ev.pointerId === e.pointerId) end(false); };
    const key = (ev) => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopImmediatePropagation(); end(false); } };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', cancel);
    window.addEventListener('keydown', key, true);
  };
  const reachOf = (ev) => (snapping && !ev.ctrlKey && !ev.metaKey ? REACH / scale : 0); // Ctrl held down: no snapping for a moment

  const scrub = (e) => {
    if (e.button) return;
    const cuts = pieces.map((p) => p.start);
    const go = (ev) => { const t = time(ev); seekSoon(clamp(ev.shiftKey ? nearest(t, [...cuts, ...items.flatMap((i) => [i.start, i.end])], 14 / scale) ?? t : t, 0, total - 0.02)); };
    onPause();
    go(e);
    follow(e, (ev) => { go(ev); return null; }, () => {}, null, 'seek');
  };

  /** Pulls a box over an empty place: every block it touches is chosen. A click there goes to that moment. */
  const lasso = (e) => {
    if (e.button || e.pointerType === 'touch') return;
    if (tool === 'blade') { slice(e, null); return; }
    const spot = (ev) => { const o = inner.current.getBoundingClientRect(); return [Math.max(head, ev.clientX - o.left), Math.max(RULER, ev.clientY - o.top)]; };
    const [x0, y0] = spot(e);
    const before = e.shiftKey || e.ctrlKey || e.metaKey ? chosen : [];
    const go = clamp(time(e), 0, total - 0.02);
    follow(e, (ev) => {
      const [x1, y1] = spot(ev);
      const box = { left: Math.min(x0, x1), top: Math.min(y0, y1), right: Math.max(x0, x1), bottom: Math.max(y0, y1) };
      const o = inner.current.getBoundingClientRect();
      const hits = [...inner.current.querySelectorAll('[data-block]')].filter((el) => { const q = el.getBoundingClientRect(); return q.left - o.left < box.right && q.right - o.left > box.left && q.top - o.top < box.bottom && q.bottom - o.top > box.top; }).map((el) => el.dataset.block);
      return { box, hits: items.filter((i) => before.includes(i.id) || hits.includes(String(i.id))).map((i) => i.id) };
    }, (got) => chooseAll(got.hits), () => { onSelect(null); onClip(null); setMore([]); onSeek(go); }, 'box');
  };
  const chooseAll = (ids) => {
    if (!ids.length) { onSelect(null); onClip(null); setMore([]); return; }
    onSelect(ids[0]);
    setMore(ids.slice(1), ids[0]);
  };

  // ── the blade ──
  const [tool, setTool] = useState('pick');
  const knife = useRef(null); // the line under the pointer
  /** The moment under the pointer; it holds on to the playhead and to the edges of other blocks. */
  const sliceTime = (e, but = null) => {
    const t = time(e);
    const near = reachOf(e) ? nearest(t, [now(), ...items.filter((i) => i.id !== but && !(Math.abs(i.start - t) < 0.02)).flatMap((i) => [i.start, i.end])], reachOf(e)) : null;
    return clamp(near ?? t, 0, total);
  };
  const slice = (e, what) => { // what: { id } or { clip: track }; with Shift everything is cut
    e.preventDefault();
    e.stopPropagation();
    const t = sliceTime(e, what?.id);
    onPause();
    if (e.shiftKey) onCut(t, { all: true });
    else if (what?.id !== undefined) onCut(t, { ids: [what.id] });
    else if (what?.clip) onCut(t, { onClip: true, track: what.clip });
  };
  const showKnife = (e) => {
    const el = knife.current;
    if (!el) return;
    const inside = e && e.clientX > view.current.getBoundingClientRect().left + head;
    el.style.opacity = inside ? 1 : 0;
    if (!inside) return;
    const t = sliceTime(e, Number(e.target.closest?.('[data-block]')?.dataset.block) || e.target.closest?.('[data-block]')?.dataset.block);
    el.style.transform = `translateX(${head + t * scale}px)`;
    el.firstChild.textContent = clock(t);
  };

  const choose = (id, add) => {
    if (add && selected !== null && selected !== id) { setMore(more.includes(id) ? more.filter((x) => x !== id) : [...more, id]); return; }
    setMore([]);
    onSelect(id);
  };

  /** The line under the pointer: "text-0", "video-1", "main" for the main video. */
  const laneAt = (x, y) => document.elementsFromPoint(x, y).map((el) => el.closest?.('[data-lane]')?.dataset.lane).find(Boolean) || null;

  const grabBlock = (e, item) => {
    if (e.button) return;
    if (tool === 'blade') { slice(e, { id: item.id }); return; }
    const copy = e.altKey;
    const start = time(e);
    const order = () => [...inner.current.querySelectorAll('[data-lane]')].map((el) => el.dataset.lane);
    const from = order().indexOf(laneAt(e.clientX, e.clientY));
    const inGroup = chosen.includes(item.id) && chosen.length > 1;
    const add = e.shiftKey || e.ctrlKey || e.metaKey;
    const group = inGroup ? items.filter((i) => chosen.includes(i.id)) : [item];
    const lines = new Map(blocks.map((b) => [b.id, b.line]));
    const magnets = points(group.map((i) => i.id));
    follow(e, (ev) => {
      const { by, snap } = moveBy(group, time(ev) - start, { points: magnets, reach: reachOf(ev), duration: total });
      const under = laneAt(ev.clientX, ev.clientY);
      const kind = item.kind || 'text';
      if (under === 'main' && !copy && !inGroup && FAMILY.video.includes(kind)) { // let go here, it becomes a clip of the main video
        const t = time(ev);
        const to = pieces.findIndex((x) => t < (x.start + x.end) / 2);
        return { main: true, reorder: { from: -1, to: to < 0 ? pieces.length : to }, note: { x: ev.clientX, y: ev.clientY, text: 'Let go to put it on the main line' } };
      }
      const [onto, line] = under && under !== 'main' ? [under.split('-')[0], Number(under.split('-')[1])] : [];
      const lanes = order();
      const down = under && from >= 0 ? lanes.indexOf(under) - from : 0;
      return { moving: true, copy, from: group.map((i) => ({ ...i, kind: i.kind || 'text', line: lines.get(i.id) })), by, snap, list: new Map(group.map((i) => [i.id, { start: i.start + by, end: i.end + by,
        ...(inGroup ? { line: Math.max(0, lines.get(i.id) + down) } : onto && FAMILY[kind].includes(onto) ? { kind: onto, line } : { line: lines.get(i.id) }) }])), note: { x: ev.clientX, y: ev.clientY, text: `${copy ? 'Copy to ' : ''}${clock(group[0].start + by)}  (${by < 0 ? '−' : '+'}${Math.abs(by).toFixed(1)}s)` } };
    }, (got) => {
      if (!inGroup && item.id !== selected) choose(item.id, false);
      if (got.main) { onToMain(item.id, got.reorder.to < pieces.length ? pieces[got.reorder.to].start : null); return; }
      if (got.copy) { chooseCopies(onDuplicate([...got.list.keys()], got.by, got.list)); return; }
      const ids = onMove([...got.list].map(([id, v]) => ({ id, by: got.by, ...v })), 'move'); // captions are numbered by time, so they may have new numbers
      if (ids && inGroup) setMore(more.map((id) => ids.get(id) ?? id), ids.get(selected) ?? selected);
    }, () => { choose(item.id, add); if (!add && !inGroup && (now() < item.start || now() >= item.end)) onSeek(item.rest ?? item.start); });
  };

  const chooseCopies = (ids) => { if (ids?.length) setMore(ids.slice(1), ids[0]); };

  const grabEdge = (e, item, side) => {
    if (e.button) return;
    if (tool === 'blade') { slice(e, { id: item.id }); return; }
    const first = item[side];
    const off = time(e) - first;
    const { line } = blocks.find((b) => b.id === item.id);
    // On one line an edge stops at its neighbour. With Shift the cut between two that touch is moved: one gets longer, the other shorter
    const far = side === 'start' ? 'end' : 'start';
    const mates = blocks.filter((b) => b.id !== item.id && (b.kind || 'text') === (item.kind || 'text') && b.line === line && (side === 'start' ? b.start < item.start : b.start >= item.start));
    const mate = mates.sort((a, b) => (side === 'start' ? b.end - a.end : a.start - b.start))[0];
    const roll = e.shiftKey && mate && Math.abs(mate[far] - first) < 0.06 ? mate : null;
    const wall = roll ? (side === 'start' ? Math.max(roll.start + 0.1, roll.lo ?? 0) : Math.min(roll.end - 0.1, roll.hi ?? Infinity)) : mate ? mate[far] : side === 'start' ? 0 : Infinity;
    const held_ = side === 'start' ? { ...item, lo: Math.max(item.lo ?? 0, Math.min(first, wall)) } : { ...item, hi: Math.min(item.hi ?? Infinity, Math.max(first, wall)) };
    const magnets = points(roll ? [item.id, roll.id] : [item.id]);
    follow(e, (ev) => {
      const got = trimTo(held_, side, time(ev) - off, { points: magnets, reach: reachOf(ev), duration: total, least: titles ? 0.3 : undefined });
      const next = { ...item, [side]: got.time };
      return { snap: got.snap, list: new Map([[item.id, { start: next.start, end: next.end, line }], ...(roll ? [[roll.id, { start: roll.start, end: roll.end, line, [far]: got.time }]] : [])]), note: { x: ev.clientX, y: ev.clientY, text: `${roll ? 'Cut' : side === 'start' ? 'Starts' : 'Ends'} ${clock(got.time)}, ${(next.end - next.start).toFixed(1)}s long` } };
    }, (got) => {
      choose(item.id, false);
      onMove([...got.list].map(([id, v]) => ({ id, how: id === item.id ? side : far, by: v[id === item.id ? side : far] - (id === item.id ? first : roll[far]), ...v })), side);
    }, () => choose(item.id, e.shiftKey || e.ctrlKey || e.metaKey), 'edge');
  };

  const grabClip = (e, track, index, side) => {
    if (e.button) return;
    const p = pieces[index];
    if (tool === 'blade') { slice(e, { clip: track }); return; }
    if (!side || !canCut) {
      const time0 = time(e);
      const moves = track === 'video' && canCut && !p.gone && pieces.length > 1 && e.pointerType !== 'touch'; // on a touch screen that swipe scrolls
      follow(e, (ev) => {
        if (!moves) return null;
        const t = time(ev);
        const under = laneAt(ev.clientX, ev.clientY);
        const ghost = { from: p.start * scale, width: (p.end - p.start) * scale, x: ev.clientX, y: ev.clientY };
        if (under && /^(media|video)-/.test(under)) { // away from the main line, onto a line of its own
          const start = clamp(p.start + t - time0, 0, total);
          return { ghost, lift: { kind: under.split('-')[0], line: Number(under.split('-')[1]), start, end: start + p.end - p.start, from: index }, note: { x: ev.clientX, y: ev.clientY, text: `Let go to put the clip here, ${clock(start)}` } };
        }
        const to = pieces.findIndex((x) => t < (x.start + x.end) / 2);
        return { ghost, reorder: { from: index, to: to < 0 ? pieces.length : to }, note: { x: ev.clientX, y: ev.clientY, text: 'Let go to put the clip here' } };
      }, (got) => (got.lift ? onLift(p, got.lift) : onMoveClip(got.reorder.from, got.reorder.to)), () => { onClip({ track, a: p.a }); const t = time(e); if (t >= p.start && t < p.end) { onPause(); onSeek(clamp(t, 0, total)); } });
      return;
    }
    const magnets = [now(), ...items.flatMap((i) => [i.start, i.end])];
    const begin = time(e);
    const heard = soundOf(sound, p);
    const was = track === 'sound' ? heard[side === 'start' ? 'from' : 'to'] : side === 'start' ? (p.before ? p.a - p.before : p.from) : p.after ? p.b + p.after : p.to;
    follow(e, (ev) => {
      const t = p.start + (was - p.a) / fps + time(ev) - begin;
      const snap = reachOf(ev) ? nearest(t, magnets, reachOf(ev)) : null;
      const frame = p.a + Math.round(((snap ?? t) - p.start) * fps);
      const values = track === 'sound' ? { sound: trimSound(project.sound || [], p, side, frame) } : trimClip(project, pieces, index, side, frame);
      const after = track === 'sound' ? soundOf(values.sound, p) : piecesOf({ ...project, ...values })[index];
      const now_ = track === 'sound' ? after[side === 'start' ? 'from' : 'to'] : side === 'start' ? (after.before ? after.a - after.before : after.from) : after.after ? after.b + after.after : after.to;
      if (!after) return null;
      const by = (side === 'start' ? was - now_ : now_ - was) / fps;
      if (track === 'video' && now_ >= p.a && now_ <= p.b) seekSoon(clamp(p.start + (now_ - p.a) / fps - (side === 'end' ? 1 / fps : 0), 0, total)); // the picture the clip will start or end with
      return { values, snap, note: { x: ev.clientX, y: ev.clientY, text: `${by < 0 ? '−' : '+'}${Math.abs(by).toFixed(1)}s${track === 'sound' ? ' of sound' : ''}` } };
    }, (got) => { onClip({ track, a: p.a }); onVideo(got.values); }, () => onClip({ track, a: p.a }), 'edge');
  };

  // ── the chosen thing ──
  const item = chosen.length === 1 ? items.find((i) => i.id === chosen[0]) : null;
  const at = clip ? pieces.findIndex((p) => p.a <= clip.a && p.b > clip.a) : -1;
  const piece = at >= 0 ? pieces[at] : null;
  const field = useRef(null);
  const [typing, setTyping] = useState(0);
  // The box can come a moment after the wish to type; until then no key may be taken for a shortcut
  const wantsToType = useRef(false);
  useEffect(() => { if (typing) wantsToType.current = true; }, [typing]);
  useEffect(() => { if (wantsToType.current && field.current) { wantsToType.current = false; field.current.focus(); field.current.select(); } }, [typing, item?.id]);
  const silent = pieces.length > 0 && pieces.every((p) => soundOf(sound, p).silent);
  const heardNow = piece && soundOf(sound, piece);
  const recording = piece && canCut ? recordingOf(project, piece.a) : null;

  // ── the menu of the right mouse button, and the help ──
  // ── keys ── Before the keys of the rest of the editor: with several blocks chosen, they mean all of them
  if (many) many.current = chosen.length;
  const keys = useRef(null);
  keys.current = (e) => {
    const el = e.target;
    if (live.current || /^(TEXTAREA|SELECT)$/.test(el.tagName) || (el.tagName === 'INPUT' && !/^(range|button|color|file|checkbox|radio)$/.test(el.type)) || el.isContentEditable || document.querySelector('[role="dialog"]')) return;
    const ctrl = e.ctrlKey || e.metaKey;
    const [left, up] = [{ ArrowLeft: -1, ArrowRight: 1 }[e.key], { ArrowUp: -1, ArrowDown: 1 }[e.key]];
    const go = (() => {
      if (ctrl && !e.altKey && !e.shiftKey) {
        if (e.code === 'KeyA') return () => { onClip(null); chooseAll(items.map((i) => i.id)); };
        if (e.code === 'KeyV') return () => chooseCopies(onPaste());
        if (!chosen.length || window.getSelection()?.toString()) return null;
        if (e.code === 'KeyC') return () => onCopy(chosen);
        if (e.code === 'KeyX') return () => { onCopy(chosen); onDelete(chosen); setMore([]); };
        if (e.code === 'KeyD') return () => chooseCopies(onDuplicate(chosen));
        return null;
      }
      if (ctrl) return null;
      if (e.altKey) {
        if (!left && !up) return null;
        if (!chosen.length) return piece && canCut && left && !e.repeat ? () => { const to = left < 0 ? at - 1 : at + 2; if (to >= 0 && to <= pieces.length) onMoveClip(at, to); } : () => {};
        return () => nudge(left ? (left * (e.shiftKey ? 10 : 1)) / fps : 0, up || 0);
      }
      if (e.code === 'KeyB') return () => setTool(tool === 'blade' ? 'pick' : 'blade');
      if (e.code === 'KeyV' || (e.key === 'Escape' && tool === 'blade')) return () => setTool('pick');
      if (e.code === 'KeyN') return flipSnap;
      if (e.code === 'KeyZ' && e.shiftKey) return () => { setZoom(1); view.current.scrollLeft = 0; };
      if (e.key === '+' || e.key === '=') return () => zoomTo(zoomNow * 1.35);
      if (e.key === '-' || e.key === '_') return () => zoomTo(zoomNow / 1.35);
      if (e.key === 'Escape' && more.length) return () => setMore([]);
      if ((e.key === 'Delete' || e.key === 'Backspace') && chosen.length > 1) return () => { onDelete(chosen); setMore([]); };
      return null;
    })();
    if (!go) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    go();
  };
  useEffect(() => { const on = (e) => keys.current(e); window.addEventListener('keydown', on, true); return () => window.removeEventListener('keydown', on, true); }, []);
  const flipSnap = () => { keep(SNAP_KEY, snapping ? '0' : '1'); setSnapping(!snapping); };
  /** Moves the chosen blocks by some frames, or to the next line. */
  const nudge = (seconds, down) => {
    const group = items.filter((i) => chosen.includes(i.id));
    const lines = new Map(blocks.map((b) => [b.id, b.line]));
    const { by } = moveBy(group, seconds, { duration: total });
    if (!by && !down) return;
    onPause();
    const ids = onMove(group.map((i) => ({ id: i.id, by, start: i.start + by, end: i.end + by, line: Math.max(0, lines.get(i.id) + down) })), 'move');
    if (ids) setMore(more.map((id) => ids.get(id) ?? id), ids.get(selected) ?? selected);
  };
  /** The middle mouse button takes hold of the timeline itself. */
  const pan = (e) => {
    if (e.button !== 1) return;
    e.preventDefault();
    e.stopPropagation();
    const el = view.current;
    const [x, y, l, t] = [e.clientX, e.clientY, el.scrollLeft, el.scrollTop];
    const move = (ev) => { el.scrollLeft = l + x - ev.clientX; el.scrollTop = t + y - ev.clientY; };
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); delete document.body.dataset.pulling; };
    document.body.dataset.pulling = 'move';
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  const [menu, setMenu] = useState(null); // { x, y, list: [[name, what to do, key]] }
  const [help, setHelp] = useState(false);
  const [effects, setEffects] = useState(false);
  const seams = useMemo(() => (canCut ? seamsOf(project) : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [project.segments, project.recordings, project.joins, canCut]);
  const [seamAt, setSeamAt] = useState(null); // the first frame of the clip that comes in
  const [pace, setPace] = useState(0.8); // seconds of the next transition
  const [moving, setMoving] = useState(null); // 'in' or 'out' while the animations of the chosen clip or overlay are open
  const [ease, setEase] = useState(0.6); // seconds of the next animation
  const seam = seamAt === null ? null : seams.find((s) => s.first === seamAt) || null;
const openSeam = (s) => { setEffects(false); setMoving(null); setSeamAt(s.first); onPause(); onSeek(clamp(s.time, 0, total)); };
  const openMoves = () => { setEffects(false); setSeamAt(null); setMoving(moving ? null : 'in'); };
  const clipMoves = piece && canCut ? movesOf(project, piece.a) : null;
  const seamOf = (p) => seams.find((s) => Math.abs(s.time - p.start) < 0.5 / fps);
  useEffect(() => { if (!clip) setEffects(false); }, [clip]);
  const chosenThing = insert ? `insert ${insert.e.id}` : clip ? 'clip' : null;
  useEffect(() => { if (!chosenThing) setMoving(null); }, [chosenThing]);
  useEffect(() => {
    if (!menu && !help) return undefined;
    const close = (e) => { if (e.type === 'keydown' ? e.key === 'Escape' : !e.target.closest?.('[data-menu]')) { setMenu(null); setHelp(false); } };
    window.addEventListener('pointerdown', close, true);
    window.addEventListener('keydown', close, true);
    return () => { window.removeEventListener('pointerdown', close, true); window.removeEventListener('keydown', close, true); };
  }, [menu, help]);
  const openMenu = (e, list) => { e.preventDefault(); e.stopPropagation(); setMenu({ x: Math.min(e.clientX, window.innerWidth - 230), y: Math.min(e.clientY, window.innerHeight - 12 - list.length * 36), list }); };
  const blockMenu = (e, b) => {
    if (chosen.length > 1 && chosen.includes(b.id)) {
      openMenu(e, [['Copy all', () => onCopy(chosen), 'Ctrl C'], ['Duplicate all', () => chooseCopies(onDuplicate(chosen)), 'Ctrl D'], ['Delete all', () => { onDelete(chosen); setMore([]); }, 'Del']]);
      return;
    }
    choose(b.id, false);
    const later = items.filter((i) => i.start >= b.start - 0.001 && i.id !== b.id).map((i) => i.id);
    openMenu(e, [...(b.fields?.length ? [['Type the text', () => setTyping((v) => v + 1), 'Enter']] : []), ...(titles && b.kind === 'text' ? [] : [['Split at the playhead', onSplit, 'S']]), ...(!titles && b.kind === 'text' ? [['Join with the next text', () => onJoin(b.id)]] : []), ['Start at the playhead', () => onTrimHere('start'), 'Q'], ['End at the playhead', () => onTrimHere('end'), 'W'],
      ...(FAMILY.video.includes(b.kind) && canCut ? [['Put it on the main line', () => onToMain(b.id, b.start)]] : []), ['Duplicate', () => onDuplicate(b.id), 'Ctrl D'], ...(later.length ? [['Choose this and all after it', () => chooseAll([b.id, ...later])]] : []), ['Delete', () => { onDelete([b.id]); setMore([]); }, 'Del']]);
  };
  const clipMenu = (e, track, index) => {
    const p = pieces[index];
    if (!canCut) return;
    onClip({ track, a: p.a });
    const m = recordingOf(project, p.a);
    const quiet = soundOf(sound, p).silent;
    openMenu(e, [...(!m?.silent && !m?.photo && (m?.id !== 'main' || !titles) ? [[titles ? 'Generate titles from its speech' : 'Generate captions', () => onClipCaptions(p)]] : []), ['Split at the playhead', onSplit, 'S'],
      ['Animation in and out', () => { setSeamAt(null); setMoving('in'); }], ['Speed, zoom, colour', () => setEffects(true)], ...(seamOf(p) ? [['Transition before this clip', () => openSeam(seamOf(p))]] : []), ...(index ? [['Move earlier', () => onMoveClip(index, index - 1)]] : []), ...(index < pieces.length - 1 ? [['Move later', () => onMoveClip(index, index + 2)]] : []),
      ...(pieces.length > 1 && !p.gone ? [['Put it on a line of its own', () => onLift(p, { kind: 'video', line: videos.used, start: p.start })]] : []),
      [quiet ? 'Turn its sound on' : 'Mute its sound', () => onVideo({ sound: setLevel(sound, p, quiet ? 1 : 0) })], ['Add a video or photo after it', () => onAddToLine(p.end)], [p.gone ? 'Bring back' : 'Delete clip', () => onToggleClip(p), 'Del']]);
  };

  // ── height ──
  const [tall, setTall] = useState(() => Number(kept(HEIGHT_KEY)) || null);
  const calm = useRef(0); // the height it had before something was picked up: a line that is offered meanwhile must not move the others away from the pointer
  if (!drag) calm.current = RULER + rows * ROW + VIDEO + SOUND + 14;
  const natural = calm.current;
  const [dropAt, setDropAt] = useState(null); // files from the computer are held over the timeline
  const height = tall ? clamp(tall, 110, Math.round(window.innerHeight * 0.6)) : Math.min(natural, phone ? 250 : Math.max(190, Math.round(window.innerHeight * 0.36)));
  const resize = (e) => {
    const [y, h] = [e.clientY, height];
    follow(e, (ev) => { const v = clamp(h + y - ev.clientY, 110, Math.round(window.innerHeight * 0.6)); setTall(v); keep(HEIGHT_KEY, String(Math.round(v))); return null; }, () => {});
  };

  // The blocks get the same functions every time, so playing does not draw them all again
  const acts = useRef({});
  acts.current = { grabBlock, grabEdge, grabClip, blockMenu, clipMenu, type: (id) => { choose(id, false); setTyping((v) => v + 1); } };
  const stable = useMemo(() => Object.fromEntries(['grabBlock', 'grabEdge', 'grabClip', 'type', 'blockMenu', 'clipMenu'].map((k) => [k, (...a) => acts.current[k](...a)])), []);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const levels = useMemo(() => (canCut ? toEdit(project.segments, sound, fps) : null), [canCut, project.segments, shownProject.sound, fps]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const heard = useMemo(() => pieces.map((p) => (canCut ? soundOf(sound, p) : null)), [pieces, shownProject.sound, canCut]);

  // The name of an added recording stands on its first clip
  const newOnes = useMemo(() => {
    const seen = new Set();
    const out = new Map();
    pieces.forEach((p, i) => {
      const m = canCut ? recordingOf(project, p.a) : null;
      if (m && m.id !== 'main' && !seen.has(m.id)) { seen.add(m.id); out.set(i, m.name || 'Added clip'); }
    });
    return { has: (i) => out.get(i) || '' };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pieces, project.recordings, canCut]);

  const { big, small } = ruler(scale);
  const marks = useMemo(() => Array.from({ length: Math.floor(total / big) + 1 }, (_, i) => i * big), [total, big]);
  const lane = (kind, n) => (
    <div data-line={kind === 'text' ? n : undefined} data-lane={`${kind}-${n}`} onPointerDown={lasso} onClick={(e) => { if (e.target === e.currentTarget && e.nativeEvent.pointerType === 'touch') onSeek(clamp(time(e), 0, total - 0.02)); }}
      className={`relative flex-1 border-b border-slate-800/80 ${drag?.moving && blocks.some((b) => (b.kind || 'text') === kind && b.line === n && drag.list.has(b.id)) ? 'bg-emerald-400/10' : n % 2 ? 'bg-slate-900/70' : 'bg-slate-900/40'}`}>
      {drag?.from?.filter((i) => i.kind === kind && i.line === n).map((i) => <div key={`was ${i.id}`} className={`absolute top-[3px] bottom-[3px] rounded-md pointer-events-none text-xs font-bold flex items-center px-2 overflow-hidden whitespace-nowrap ${drag.copy ? 'bg-slate-600/60 text-slate-100' : 'border border-dashed border-slate-500'}`} style={{ left: i.start * scale, width: Math.max(4, (i.end - i.start) * scale - 1) }}>{drag.copy ? i.text : ''}</div>)}
      {drag?.lift?.kind === kind && drag.lift.line === n && <div className="absolute top-[3px] bottom-[3px] rounded-md border-2 border-dashed border-marigold bg-marigold/20 pointer-events-none" style={{ left: drag.lift.start * scale, width: (drag.lift.end - drag.lift.start) * scale }} />}
      {!drag && kind !== 'text' && !blocks.some((b) => (b.kind || 'text') === kind && b.line === n) && (kind === 'sound' ? (
        <label className="absolute left-2 top-1/2 -translate-y-1/2 h-6 px-2 rounded-md flex items-center text-[11px] font-semibold text-slate-400 hover:text-white hover:bg-slate-800 whitespace-nowrap cursor-pointer" onPointerDown={(e) => e.stopPropagation()}>+ Add music or a voice here
          <input type="file" accept="audio/*,video/*,.mp3,.m4a,.wav,.aac,.ogg,.opus" aria-label={`Add audio to line ${n + 2}`} className="sr-only" onChange={(e) => { if (e.target.files[0]) onAddAudio(e.target.files[0], n); e.target.value = ''; }} />
        </label>
      ) : (
        <button type="button" onPointerDown={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); onAddMedia({ kind, line: n }); }} className="absolute left-2 top-1/2 -translate-y-1/2 h-6 px-2 rounded-md text-[11px] font-semibold text-slate-400 hover:text-white hover:bg-slate-800 whitespace-nowrap cursor-pointer">{kind === 'video' ? '+ Add a video here, or drag a clip from the main line' : '+ Add a photo or video over the main video'}</button>
      ))}
      {blocks.filter((b) => (b.kind || 'text') === kind && b.line === n).map((b) => (
        <Block key={b.id} block={b} scale={scale} on={drag?.hits ? drag.hits.includes(b.id) : chosen.includes(b.id)} held={Boolean(drag?.list?.has(b.id))} onGrab={stable.grabBlock} onEdge={stable.grabEdge} onType={stable.type} onMenu={stable.blockMenu} />
      ))}
    </div>
  );
  /** "+" on the last line of a kind adds one more; "×" takes an empty one away again. */
  const more_ = (kind, row, name) => {
    if (drag) return null;
    const small = 'w-5 h-5 rounded-md bg-slate-800 hover:bg-slate-700 leading-none cursor-pointer shrink-0';
    return (
      <span className="flex gap-0.5 shrink-0">
        {row.n > Math.max(row.floor, row.used) && <button type="button" onClick={() => onLines(kind, row.n - 1)} title="Remove this empty line" aria-label={kind === 'text' ? 'Remove this empty line' : `Remove this empty ${name} line`} className={`${small} text-slate-300`}>×</button>}
        <button type="button" onClick={() => onLines(kind, row.n + 1)} title={`Add another ${name} line`} aria-label={`Add another ${name} line`} className={`${small} text-slate-100`}>+</button>
      </span>
    );
  };
  const label = 'sticky left-0 z-30 shrink-0 flex items-center gap-1 px-2 text-xs font-bold bg-slate-900 border-r border-slate-700';
  const seconds = (v) => `${v.toFixed(1)}s`;

  return (
    <section aria-label="Timeline" className="bg-slate-900 border-t border-slate-700 flex flex-col shrink-0 select-none relative">
      <div onPointerDown={resize} onDoubleClick={() => { setTall(null); keep(HEIGHT_KEY, null); }} title="Drag to make the timeline taller. Double-click for the usual height." role="separator" aria-orientation="horizontal"
        className="absolute -top-1 inset-x-0 h-2.5 z-50 cursor-ns-resize touch-none group flex justify-center max-lg:hidden"><span className="mt-0.5 w-12 h-1 rounded-full bg-slate-600 group-hover:bg-marigold" /></div>

      {/* What can be done, and the chosen block */}
      <div className="px-2 sm:px-3 py-1.5 border-b border-slate-800 flex max-lg:flex-wrap items-center gap-1.5 bg-slate-950/40">
        <button type="button" onClick={() => { onAddText(); setTyping((n) => n + 1); }} title="Add a text at the playhead" className="btn-film btn-film-sm h-8 px-3 rounded-lg flex items-center gap-1.5 text-xs font-black whitespace-nowrap shrink-0"><Icon d={PATHS.add} />Text</button>
        <button type="button" onClick={() => onAddToLine()} disabled={!canCut} title="Put a video or a photo on the main line: your video gets longer" aria-label="Add media" className="h-8 px-2.5 rounded-lg flex items-center gap-1.5 text-xs font-black whitespace-nowrap shrink-0 bg-ultra text-slate-950 hover:brightness-110 cursor-pointer disabled:opacity-40"><Icon d={PATHS.picture} /><span className="max-sm:hidden">Add media</span></button>
        <button type="button" onClick={() => onAddMedia()} title="Lay a photo or a video over the main video" aria-label="Overlay" className="h-8 px-2.5 rounded-lg flex items-center gap-1.5 text-xs font-black whitespace-nowrap shrink-0 bg-sky-400 text-slate-950 hover:brightness-110 cursor-pointer"><Icon d={PATHS.layers} /><span className="max-sm:hidden">Overlay</span></button>
        <label title="Add music or a voice recording at the playhead" className="h-8 px-2.5 rounded-lg flex items-center gap-1.5 text-xs font-black whitespace-nowrap shrink-0 bg-hotpink text-white hover:brightness-110 cursor-pointer focus-within:outline-2 focus-within:outline-marigold"><Icon d={PATHS.note} /><span className="max-sm:hidden">Audio</span>
          <input type="file" accept="audio/*,video/*,.mp3,.m4a,.wav,.aac,.ogg,.opus" aria-label="Add audio" className="sr-only" onChange={(e) => { if (e.target.files[0]) onAddAudio(e.target.files[0]); e.target.value = ''; }} />
        </label>
        <button type="button" onClick={onVoice} disabled={busy} title="Record your voice while the video plays" aria-label="Record your voice" className="h-8 px-2 rounded-lg flex items-center gap-1.5 text-xs font-black whitespace-nowrap shrink-0 border border-hotpink text-[#ffb3cb] hover:bg-hotpink/20 cursor-pointer disabled:opacity-40"><Icon d={PATHS.mic} /><span className="max-2xl:hidden">Voice</span></button>
        <span role="group" aria-label="Tool" className="flex shrink-0 rounded-lg overflow-hidden border border-slate-600">
          {[['pick', 'Pointer', 'Choose, move and trim (V)'], ['blade', 'Blade', 'Blade: click anywhere to cut there (B). With Shift it cuts everything']].map(([id, name, hint]) => <button key={id} type="button" aria-pressed={tool === id} aria-label={name} title={hint} onClick={() => setTool(id)} className={`w-8 h-[30px] flex items-center justify-center cursor-pointer ${tool === id ? 'bg-marigold text-slate-950' : 'bg-slate-800 text-slate-200 hover:bg-slate-700'}`}><Icon d={PATHS[id]} /></button>)}
        </span>
        <Tool wide icon="split" name="Split" hint={piece ? 'Split this clip at the playhead (S)' : titles ? 'Split the video at the playhead (S)' : 'Split the text or the clip at the playhead (S)'} onClick={onSplit} disabled={!canCut && titles} />
        <Tool icon="in" name="Start here" hint="Start the chosen block at the playhead (Q)" onClick={() => onTrimHere('start')} disabled={!item && !piece} />
        <Tool icon="out" name="End here" hint="End the chosen block at the playhead (W)" onClick={() => onTrimHere('end')} disabled={!item && !piece} />
        <Tool icon="copy" name="Duplicate" hint="Duplicate what is chosen (Ctrl + D)" onClick={() => chooseCopies(onDuplicate(chosen))} disabled={!chosen.length} />
        {piece?.gone
          ? <Tool wide icon="back" name="Bring back" hint="Put this clip back into the video (Delete)" onClick={() => onToggleClip(piece)} />
          : <Tool wide icon="bin" name="Delete" hint="Delete what is chosen (Delete)" disabled={!chosen.length && (!piece || !canCut)} onClick={() => (piece ? (clip.track === 'sound' ? onVideo({ sound: setLevel(sound, piece, 0) }) : onToggleClip(piece)) : (onDelete(chosen), setMore([])))} />}

        <div className="flex-1 min-w-0 max-lg:order-last max-lg:basis-full flex items-center gap-2 px-1">
          {item?.fields?.length ? (
            <>
              {item.fields.map((f, i) => (
                <input key={`${item.id} ${f.key}`} ref={i === 0 ? field : undefined} value={f.value} onChange={(e) => onText(item.id, f.key, e.target.value)} aria-label="Text of the chosen block" placeholder={i ? 'Second line' : 'Type the text'}
                  onKeyDown={(e) => { if (e.key === 'Enter' || e.key === 'Escape') e.currentTarget.blur(); }}
                  className="flex-1 min-w-0 h-8 px-3 rounded-lg bg-slate-950 border border-slate-600 text-sm font-semibold text-slate-50 select-text focus:outline-none focus:border-emerald-400" />
              ))}
              <span className="text-xs text-slate-400 tabular-nums whitespace-nowrap max-xl:hidden">{clock(item.start)} to {clock(item.end)}</span>
            </>
          ) : chosen.length > 1 ? (
            <p className="text-xs font-semibold text-slate-200 truncate">{chosen.length} blocks chosen. Drag one and all of them move. Delete removes them all.</p>
          ) : item ? (
            <p className="text-xs font-semibold text-slate-200 truncate">{item.text}, {seconds(item.end - item.start)}</p>
          ) : piece && clip.track === 'sound' ? (
            <div className="flex items-center gap-2 min-w-0 text-xs font-semibold text-slate-200">
              <Tool icon={heardNow.silent ? 'mute' : 'sound'} name={heardNow.silent ? 'Sound on' : 'Mute this clip'} hint={heardNow.silent ? 'Let this clip be heard again' : 'Mute this clip'} on={heardNow.silent} onClick={() => onVideo({ sound: setLevel(sound, piece, heardNow.silent ? 1 : 0) })} />
              <input type="range" min="0" max="100" step="1" value={Math.round(heardNow.level * 100)} aria-label="Loudness of this clip" onChange={(e) => { const v = Number(e.target.value) / 100; if (v > 0 || !heardNow.silent) onVideo({ sound: setLevel(sound, piece, v) }); }} className="w-32 sm:w-44" />
              <span className="tabular-nums whitespace-nowrap">{Math.round(heardNow.level * 100)}% loud</span>
            </div>
          ) : piece ? (
            <p className="text-xs font-semibold text-slate-200 truncate">{piece.gone ? `Clip ${at + 1} will be removed. Press Bring back to keep it.` : `Clip ${at + 1} of ${pieces.length}, ${seconds((piece.to - piece.from) / (canCut ? fps : 1) || piece.end - piece.start)}. Pull an edge to trim it.`}</p>
          ) : (
            <p className={`text-xs truncate max-lg:hidden ${tool === 'blade' ? 'font-bold text-marigold' : 'text-slate-400'}`}>{tool === 'blade' ? 'Blade: click where you want to cut. Shift cuts everything. Press V to stop.' : 'Click a block to change it. Drag to move, pull an edge to trim, drop it on another line.'}</p>
          )}
        </div>

        {pending.dirty && waits && (
          <div className="flex items-center gap-1.5 shrink-0 rounded-xl bg-amber-500/15 border border-marigold/60 pl-2.5 p-0.5" role="status">
            <span className="text-xs font-bold text-amber-100 tabular-nums whitespace-nowrap">{[pending.removed > 0.01 && `−${seconds(pending.removed)}`, pending.added > 0.01 && `+${seconds(pending.added)}`].filter(Boolean).join(' ')}</span>
            <button type="button" onClick={onDiscard} title="Forget the changes to the clips" className="h-7 px-2 rounded-lg text-xs font-bold text-slate-200 hover:bg-slate-800 cursor-pointer">Discard</button>
            <button type="button" onClick={onApply} title="Make the video with these changes" className="btn-film btn-film-sm h-7 px-3 rounded-lg text-xs font-black whitespace-nowrap">Apply cuts</button>
          </div>
        )}
        <div className="flex items-center gap-1 shrink-0 max-lg:ml-auto">
          <span className="relative" data-menu><Tool icon="help" name="Help" hint="How the timeline works" on={help} onClick={() => setHelp(!help)} />{help && <Help onAll={() => { setHelp(false); onShortcuts(); }} />}</span>
          <Tool icon="magnet" name="Snapping" hint={snapping ? 'Snapping is on: edges jump to each other (N, or hold Ctrl to pause it)' : 'Snapping is off (N)'} on={snapping} onClick={flipSnap} />
          <Tool icon="fit" name="Show all" hint="Show the whole video (Shift + Z)" onClick={() => { setZoom(1); view.current.scrollLeft = 0; }} disabled={zoomNow <= 1.001} />
          <input type="range" min="0" max="100" step="1" aria-label="Zoom of the timeline" title="Zoom (Ctrl + scroll)" value={zoomMost > 1 ? (Math.log(zoomNow) / Math.log(zoomMost)) * 100 : 0}
            onChange={(e) => zoomTo(zoomMost ** (Number(e.target.value) / 100))} onPointerUp={(e) => e.currentTarget.blur()} className="w-20 xl:w-28 max-sm:hidden" />
          <span className="pl-1 text-xs font-bold text-marigold tabular-nums whitespace-nowrap max-sm:hidden" data-time>{clock(currentTime)} / {clock(duration)}</span>
        </div>
      </div>

      {piece && canCut && !insert && (
        <ClipTools piece={piece} index={at} count={pieces.length} recording={recording} silent={heardNow.silent} level={heardNow.level} client={titles} busy={busy} seconds={piece.gone ? piece.end - piece.start : (piece.to - piece.from + piece.before + piece.after) / fps}
          onCaptions={() => onClipCaptions(piece)} onMove={(by) => onMoveClip(at, by < 0 ? at - 1 : at + 2)} onLevel={(v) => onVideo({ sound: setLevel(sound, piece, v) })} onDelete={() => onToggleClip(piece)} onSplit={onSplit} onEffects={() => { setSeamAt(null); setMoving(null); setEffects(!effects); }} effects={effects} onMoves={openMoves} moving={Boolean(moving)} onJoin={seamOf(piece) && (() => openSeam(seamOf(piece)))} />
      )}
      {effects && piece && canCut && !insert && <ClipEffects key={piece.a} made={recording?.made} seconds={(piece.to - piece.from) / fps} onPreview={(how) => onClipPreview(how && { ...how, start: piece.start, end: piece.end })} onApply={(how) => { setEffects(false); onTreat(piece, how); }} onClose={() => setEffects(false)} />}
      {seam && (
        <EffectPanel title="Transition" mark="transition" groups={JOINS} file={(id) => `join-${id}`} chosen={seam.kind} busy={busy} seconds={seam.kind ? seam.wish / fps : pace} most={Math.min(3, Math.max(0.3, Math.floor(seam.most * 10) / 10))}
          note={seam.kind && seam.frames / fps < seam.wish / fps - 0.06 ? `Only ${(seam.frames / fps).toFixed(1)} s fit here, because one of the clips is short.` : ''} onClose={() => setSeamAt(null)}
          onLength={(v) => { setPace(v); if (seam.kind) onJoins(withJoins(project, [seam], seam.kind, v), seam.time); }} onPick={(kind) => onJoins(withJoins(project, [seam], kind, seam.kind ? seam.wish / fps : pace), seam.time)}>
          {(look) => <>
            <button type="button" onClick={() => onPlay(Math.max(0, seam.time - 1 - seam.frames / fps / 2))} disabled={busy} className={look(false)}>▶ Play it</button>
            {seams.length > 1 && (seam.kind || seams.some((x) => x.kind)) && <button type="button" onClick={() => onJoins(withJoins(project, seams, seam.kind, seam.wish / fps), seam.time)} disabled={busy} className={look(false)}>{seam.kind ? `Use on all ${seams.length} cuts` : 'Remove from all cuts'}</button>}
          </>}
        </EffectPanel>
      )}
      {moving && piece && canCut && !insert && clipMoves && (() => {
        const mine = clipMoves[moving];
        const at = moving === 'in' ? piece.start : Math.max(piece.start, piece.end - (mine.seconds || ease) - 0.4);
        const make = (kind, long, all) => onMoves(withMoves(project, piece.a, moving, kind, long, all), at);
        return (
          <EffectPanel title="Animation of this clip" mark="moves" groups={moving === 'in' ? MOVES : OUT_MOVES} file={(id) => `${moving}-${id}`} tabs={[['in', 'Comes in'], ['out', 'Goes out']]} tab={moving} onTab={setMoving} chosen={mine.kind} busy={busy} least={0.1}
            seconds={mine.kind ? mine.seconds : ease} most={Math.min(3, Math.max(0.3, Math.floor(clipMoves.long * 10) / 10))} note={clipMoves.joined[moving] ? 'There is a transition at this end. It is shown instead of the animation.' : ''} onClose={() => setMoving(null)}
            onLength={(v) => { setEase(v); if (mine.kind) make(mine.kind, v); }} onPick={(kind) => make(kind, mine.kind ? mine.seconds : ease)}>
            {(look) => <>
              <button type="button" onClick={() => onPlay(Math.max(0, at - (moving === 'in' ? 0.5 : 0)))} disabled={busy} className={look(false)}>▶ Play it</button>
              {pieces.length > 1 && mine.kind && <button type="button" onClick={() => make(mine.kind, mine.seconds, true)} disabled={busy} className={look(false)}>Use on all {pieces.length} clips</button>}
            </>}
          </EffectPanel>
        );
      })()}
      {moving && insert?.kind === 'media' && !titles && (() => {
        const [k, t] = moving === 'in' ? ['ain', 'ainT'] : ['aout', 'aoutT'];
        const long = insert.e.end - insert.e.start;
        return (
          <EffectPanel title="Animation of this overlay" mark="moves" groups={OVERLAY_MOVES(moving)} file={(id) => `${moving}-${{ usual: 'fade', pop: 'zoomin', none: 'none' }[id] || id}`} tabs={[['in', 'Comes in'], ['out', 'Goes out']]} tab={moving} onTab={setMoving} chosen={insert.e[k] || 'usual'} busy={false} least={0.1}
            seconds={insert.e[t] || 0.5} most={Math.min(3, Math.max(0.3, Math.floor(long * 5) / 10))} onClose={() => setMoving(null)} onLength={(v) => onInsert({ [t]: v })} onPick={(kind) => onInsert({ [k]: kind || 'none', [t]: insert.e[t] || 0.5 })}>
            {(look) => <button type="button" onClick={() => onPlay(moving === 'in' ? Math.max(0, insert.e.start - 0.4) : Math.max(insert.e.start, insert.e.end - (insert.e[t] || 0.5) - 0.5))} className={look(false)}>▶ Play it</button>}
          </EffectPanel>
        );
      })()}
      {insert && <InsertTools kind={insert.kind} e={insert.e} client={titles} busy={busy} onChange={onInsert} onReplace={onReplace} onCaptions={onCaptions} onMoves={titles ? null : openMoves} moving={Boolean(moving)} />}

      {/* The tracks: one ruler for all of them, the names stay on the left */}
      <div ref={view} className={`overflow-auto overscroll-contain bg-slate-950 relative ${tool === 'blade' ? 'blade' : ''}`} style={{ height }} data-tracks onPointerDownCapture={pan} onPointerMove={tool === 'blade' ? showKnife : undefined} onPointerLeave={tool === 'blade' ? () => showKnife(null) : undefined}
        onDragOver={(e) => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); setDropAt(clamp(time(e), 0, total)); } }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDropAt(null); }}
        onDrop={(e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); const t = clamp(time(e), 0, total); const on = document.elementFromPoint(e.clientX, e.clientY)?.closest('[data-lane]')?.dataset.lane; setDropAt(null); onFiles([...e.dataTransfer.files], t, on); }}>
        <div ref={inner} className="relative" style={{ width: head + width + 56, minWidth: '100%', minHeight: '100%' }}>
          <div className="sticky top-0 z-40 flex" style={{ height: RULER }}>
            <div className={`${label} !z-40 text-slate-400 tabular-nums`} style={{ width: head }}>{phone ? clock(currentTime) : 'Time'}</div>
            <div data-ruler onPointerDown={scrub} className="relative flex-1 bg-slate-900 border-b border-slate-700 cursor-ew-resize touch-none overflow-hidden"
              style={{ backgroundImage: 'linear-gradient(90deg, var(--color-slate-600) 1px, transparent 1px)', backgroundSize: `${small * scale}px 5px`, backgroundPosition: '0 100%', backgroundRepeat: 'repeat-x' }}>
              {marks.map((t) => <span key={t} className="absolute top-0 bottom-0 border-l border-slate-500 pl-1 text-[10px] leading-4 text-slate-300 tabular-nums pointer-events-none" style={{ left: t * scale }}>{clock(t, false)}</span>)}
            </div>
          </div>

          {Array.from({ length: texts.n }, (_, n) => (
            <div key={n} className="flex" style={{ height: ROW }}>
              <div className={`${label} text-emerald-300`} style={{ width: head }}>
                <span className="flex-1 truncate">{phone ? `T${n + 1}` : `Text ${n + 1}`}</span>
                {n === texts.n - 1 && more_('text', texts, 'text')}
              </div>
              {lane('text', n)}
            </div>
          ))}
          {Array.from({ length: medias.n }, (_, n) => (
            <div key={`media ${n}`} className="flex" style={{ height: ROW }}>
              <div className={`${label} text-[#cdb8ff]`} style={{ width: head }}>
                <span className="flex-1 truncate">{phone ? `O${n + 1}` : `Overlay ${n + 1}`}</span>
                {n === medias.n - 1 && more_('media', medias, 'overlay')}
              </div>
              {lane('media', n)}
            </div>
          ))}

          <div className="flex" data-lane="main" style={{ height: VIDEO }}>
            <div className={`${label} text-[#cdb8ff]`} style={{ width: head }}>
              <span className="flex-1 truncate" title="The main video">{phone ? 'V1' : 'Video 1'}</span>
              {videos.n === 0 && more_('video', videos, 'video')}
            </div>
            <div className="relative flex-1 bg-slate-950 border-b border-slate-800">
              <div data-strip className="absolute inset-y-1 left-0 overflow-hidden rounded-md bg-ultra/15" style={{ width: film * scale }}><FilmStrip url={videoUrl} duration={film} width={film * scale} height={VIDEO - 8} /></div>
              {pieces.map((p, i) => <Clip key={`${p.a}`} piece={p} index={i} track="video" scale={scale} fps={fps} on={clip?.track === 'video' && i === at} canCut={canCut} onGrab={stable.grabClip} onMenu={stable.clipMenu} moved={(drag?.reorder ?? drag?.lift)?.from === i} fresh={newOnes.has(i)} />)}
              {!drag && canCut && (project.moves || []).map((m) => {
                const p = pieces.find((x) => m[0] >= x.a && m[0] < x.b);
                if (!p) return null;
                const wide = Math.min(m[3] / fps, p.end - p.start) * scale;
                return <span key={`${m[0]} ${m[1]}`} data-move={m[1]} aria-hidden="true" className="absolute top-1 h-2 z-10 pointer-events-none bg-gradient-to-r from-tangerine to-marigold" style={{ left: m[1] === 'in' ? p.start * scale : p.end * scale - wide, width: wide, clipPath: m[1] === 'in' ? 'polygon(0 0, 100% 0, 0 100%)' : 'polygon(0 0, 100% 0, 100% 100%)' }} />;
              })}
              {!drag && seams.map((s, i) => {
                if (!s.kind && Math.min(s.time - (seams[i - 1]?.time ?? 0), (seams[i + 1]?.time ?? film) - s.time) * scale < 24) return null; // no room for it: the menu of the clip has it too
                return (
                  <button key={s.first} type="button" data-seam={i} onPointerDown={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); openSeam(s); }} aria-label={s.kind ? 'Change this transition' : 'Add a transition here'} title={s.kind ? 'Change this transition' : 'Add a transition here'}
                    className={`absolute z-20 bottom-0 w-5 h-5 -ml-2.5 rounded-md flex items-center justify-center border cursor-pointer ${s.kind ? 'bg-marigold text-slate-950 border-white' : 'bg-slate-900 text-slate-200 border-slate-400 hover:bg-white hover:text-slate-950'} ${s.first === seamAt ? 'ring-2 ring-white' : ''}`} style={{ left: s.time * scale }}><Icon d={PATHS.join} size={12} /></button>
                );
              })}
              {drag?.reorder && <div className="absolute -inset-y-1 w-1.5 -ml-[3px] rounded-full bg-marigold z-30 pointer-events-none shadow-[0_0_12px_#ffc53d]" style={{ left: (pieces[drag.reorder.to]?.start ?? film) * scale }} />}
              {canCut && total - film <= 0.3 && <button type="button" onClick={() => onAddToLine(null)} title="Add a video or a photo at the end" aria-label="Add media at the end" className="absolute inset-y-1 w-10 rounded-md border-2 border-dashed border-slate-500 text-slate-200 hover:border-marigold hover:text-marigold flex items-center justify-center text-lg leading-none cursor-pointer" style={{ left: film * scale + 5 }}>+</button>}
              {total - film > 0.3 && <div className="absolute inset-y-1 rounded-md border border-dashed border-slate-600 bg-slate-800/60 px-2 flex items-center text-[11px] font-semibold text-slate-300 overflow-hidden whitespace-nowrap" style={{ left: film * scale + 2, width: (total - film) * scale - 2 }}>End card</div>}
            </div>
          </div>

          {Array.from({ length: videos.n }, (_, n) => (
            <div key={`video ${n}`} className="flex" style={{ height: ROW }}>
              <div className={`${label} text-[#cdb8ff]`} style={{ width: head }}>
                <span className="flex-1 truncate">{phone ? `V${n + 2}` : `Video ${n + 2}`}</span>
                {n === videos.n - 1 && more_('video', videos, 'video')}
              </div>
              {lane('video', n)}
            </div>
          ))}

          <div className="flex" style={{ height: SOUND }}>
            <div className={`${label} text-cyan-300`} style={{ width: head }}>
              <span className="flex-1 truncate" title="The sound of the main video">{phone ? '' : 'Audio 1'}</span>
              <button type="button" aria-pressed={silent} aria-label={silent ? 'Turn the sound of the video on' : 'Mute the whole video'} title={silent ? 'Turn the sound of the video on' : 'Mute the whole video, also in the export'} disabled={!canCut}
                onClick={() => onVideo({ sound: silent ? [] : paint([], 0, project.total_frames || pieces.at(-1).b, 0) })}
                className={`w-6 h-6 rounded-md flex items-center justify-center cursor-pointer ${silent ? 'bg-hotpink text-white' : 'bg-slate-800 hover:bg-slate-700 text-slate-200'}`}><Icon d={PATHS[silent ? 'mute' : 'sound']} size={14} /></button>
              {heards.n === 0 && more_('sound', heards, 'audio')}
            </div>
            <div className="relative flex-1 bg-slate-950">
              <div className="absolute inset-y-1 left-0 rounded-md bg-cyan-400/10 overflow-hidden" style={{ width: film * scale }}><Wave peaks={project.peaks} levels={levels} duration={film} width={film * scale} height={SOUND - 8} /></div>
              {pieces.map((p, i) => <Clip key={`${p.a}`} piece={p} index={i} track="sound" heard={heard[i]} scale={scale} fps={fps} on={clip?.track === 'sound' && i === at} canCut={canCut} onGrab={stable.grabClip} onMenu={stable.clipMenu} moved={(drag?.reorder ?? drag?.lift)?.from === i} fresh={newOnes.has(i)} />)}
            </div>
          </div>

          {Array.from({ length: heards.n }, (_, n) => (
            <div key={`sound ${n}`} className="flex border-t border-slate-800" style={{ height: ROW }}>
              <div className={`${label} text-[#ff9dbd]`} style={{ width: head }}><span className="flex-1 truncate">{phone ? `A${n + 2}` : `Audio ${n + 2}`}</span>{n === heards.n - 1 && more_('sound', heards, 'audio')}</div>
              {lane('sound', n)}
            </div>
          ))}

          {dropAt !== null && <div className="absolute top-0 bottom-0 w-1 -ml-0.5 bg-marigold z-30 pointer-events-none" style={{ left: head + dropAt * scale }}><span className="sticky top-8 ml-2 px-2 py-1 rounded-md bg-marigold text-slate-950 text-xs font-black whitespace-nowrap">Drop here, {clock(dropAt)}</span></div>}
          {tool === 'blade' && <div ref={knife} className="absolute top-0 bottom-0 left-0 w-0 z-[38] pointer-events-none opacity-0"><b className="sticky top-7 ml-2 px-1.5 py-0.5 rounded-md bg-hotpink text-white text-[11px] tabular-nums whitespace-nowrap" /><i className="absolute inset-y-0 -left-px w-0.5 bg-hotpink shadow-[0_0_8px_#ff3d7f]" /></div>}
          {snip && <div key={snip.n} className="snip absolute top-0 bottom-0 z-[39] pointer-events-none" style={{ left: head + snip.time * scale }} />}
          {drag?.box && <div className="absolute z-[37] rounded-sm border border-marigold bg-marigold/15 pointer-events-none" style={{ left: drag.box.left, top: drag.box.top, width: drag.box.right - drag.box.left, height: drag.box.bottom - drag.box.top }} />}
          {drag?.snap != null && <div className="absolute top-0 bottom-0 w-px bg-hotpink z-30 pointer-events-none" style={{ left: head + drag.snap * scale }} />}
          <div ref={playhead} data-playhead className="absolute top-0 bottom-0 left-0 w-0 z-[25] pointer-events-none">
            <div className="absolute inset-y-0 -left-px w-0.5 bg-marigold shadow-[0_0_10px_#ff7a1a]" />
          </div>
          <PlayheadGrip follow={playhead} onGrab={scrub} />
        </div>
      </div>

      {menu && (
        <div data-menu role="menu" className="fixed z-[75] w-56 p-1 rounded-xl bg-slate-900 border border-slate-600 shadow-2xl" style={{ left: menu.x, top: menu.y }}>
          {menu.list.map(([name, go, key]) => <button key={name} type="button" role="menuitem" onClick={() => { setMenu(null); go(); }} className="w-full h-9 px-3 rounded-lg flex items-center justify-between gap-3 text-sm font-semibold text-slate-100 hover:bg-slate-700 cursor-pointer">{name}{key && <kbd className="text-[11px] font-bold text-slate-400">{key}</kbd>}</button>)}
        </div>
      )}

      {drag?.ghost && <Ghost {...drag.ghost} strip={inner} />}
      {drag?.note && <div className="fixed z-[70] px-2 py-1 rounded-md bg-slate-950 border border-slate-600 text-xs font-bold text-white tabular-nums whitespace-pre pointer-events-none" style={{ left: clamp(drag.note.x + 12, 4, window.innerWidth - 170), top: drag.note.y - 34 }}>{drag.note.text}</div>}
    </section>
  );
}

/** The same animations with the names they have when a clip leaves. */
const OUT_MOVES = MOVES.map(([group, list]) => [group, list.map(([id, name]) => [id, { left: 'To the left', right: 'To the right', up: 'Upwards', down: 'Downwards', zoomin: 'Shrink', zoomout: 'Grow' }[id] || name])]);

const TIPS = [['Add media', 'puts a video or photo on the main line. Your video gets longer.'], ['Overlay', 'lays a photo or video over the main video.'], ['Drag a clip', 'left or right to change the order, or down onto another video line.'], ['The small button between two clips', 'adds a transition.'], ['The microphone', 'records your voice while the video plays.'], ['+', 'next to a line adds one more line of that kind.'], ['Pull an edge', 'to make anything shorter or longer.'],
  ['Right-click', 'any block to see all it can do.'], ['Shift + click', 'or a box drawn on an empty place chooses several blocks.'], ['Alt + drag', 'takes a copy.']];
const KEYS = [['S', 'Split'], ['Q / W', 'Start / end at the playhead'], ['Del', 'Delete'], ['Ctrl + Z', 'Undo'], ['Ctrl + C / V', 'Copy and paste'], ['Ctrl + D', 'Duplicate'], ['↑ / ↓', 'Previous / next cut'], ['← / →', 'One frame back / on'], ['B', 'Blade'], ['Ctrl + scroll', 'Zoom']];
function Help({ onAll }) {
  return (
    <div className="absolute right-0 bottom-10 w-80 max-sm:fixed max-sm:inset-x-3 max-sm:bottom-28 max-sm:w-auto z-[75] p-4 rounded-2xl bg-slate-900 border border-slate-600 shadow-2xl text-left whitespace-normal">
      <h3 className="text-sm font-black text-slate-50 mb-2">How the timeline works</h3>
      <ul className="space-y-1 text-xs leading-relaxed text-slate-300">{TIPS.map(([a, b]) => <li key={a}><b className="text-slate-50">{a}</b> {b}</li>)}</ul>
      <dl className="max-sm:hidden mt-3 pt-3 border-t border-slate-700 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">{KEYS.map(([k, what]) => [<dt key={k} className="font-bold text-marigold whitespace-nowrap">{k}</dt>, <dd key={`${k} what`} className="text-slate-300">{what}</dd>])}</dl>
      <button type="button" onClick={onAll} className="mt-3 w-full h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-bold text-slate-50 cursor-pointer">All keyboard shortcuts</button>
    </div>
  );
}

/** The handle of the playhead on the ruler. It copies the place of the line, so playing never draws the whole timeline again. */
function PlayheadGrip({ follow, onGrab }) {
  const me = useRef(null);
  useEffect(() => {
    const copy = () => { if (me.current && follow.current) me.current.style.transform = follow.current.style.transform; };
    copy();
    const watch = new MutationObserver(copy);
    watch.observe(follow.current, { attributes: true, attributeFilter: ['style'] });
    return () => watch.disconnect();
  }, [follow]);
  return (
    <div className="absolute inset-y-0 left-0 w-0 z-[41] pointer-events-none">
      <div className="sticky top-0"><div ref={me}>
        <button type="button" tabIndex={-1} aria-label="Playhead" title="Drag to move through the video" onPointerDown={onGrab} className="absolute -left-2.5 top-0.5 w-5 h-5 flex justify-center pointer-events-auto cursor-ew-resize touch-none">
          <span className="w-3 h-4 bg-marigold shadow-md" style={{ clipPath: 'polygon(0 0, 100% 0, 100% 62%, 50% 100%, 0 62%)' }} />
        </button>
      </div></div>
    </div>
  );
}

/** The clip that is being carried: a small piece of its film at the pointer. */
function Ghost({ from, width, x, y, strip }) {
  const canvas = useRef(null);
  const wide = Math.round(Math.min(180, Math.max(40, width)));
  useEffect(() => {
    const film = strip.current?.querySelector('[data-strip] canvas');
    if (!film?.width || !film.clientWidth) return;
    const k = film.width / film.clientWidth;
    canvas.current.getContext('2d').drawImage(film, from * k, 0, wide * k, film.height, 0, 0, canvas.current.width, canvas.current.height);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return <canvas ref={canvas} data-ghost width={wide * 2} height={84} className="fixed z-[69] h-[42px] rounded-lg border-2 border-marigold bg-ultra/60 shadow-[0_12px_28px_rgb(0_0_0/0.6)] rotate-2 pointer-events-none" style={{ width: wide, left: 0, top: 0, translate: `${x - wide / 2}px ${y - 18}px` }} />;
}

const edge = 'absolute inset-y-0 z-10 flex items-center justify-center cursor-ew-resize touch-none';

const Block = memo(function Block({ block, scale, on, held, onGrab, onEdge, onType, onMenu }) {
  const wide = Math.max((block.end - block.start) * scale, 6);
  const grip = wide < 26 ? Math.max(3, wide / 5) : on ? 11 : 8;
  return (
    <div data-block={block.id} role="button" tabIndex={0} aria-pressed={on} aria-label={`${block.text || 'Empty text'}, ${clock(block.start)} to ${clock(block.end)}`} title={`${block.text}\n${clock(block.start)} to ${clock(block.end)}. Double-click to type.`}
      onPointerDown={(e) => onGrab(e, block)} onContextMenu={(e) => onMenu(e, block)} onDoubleClick={() => onType(block.id)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); onType(block.id); } }}
      className={`group/b absolute top-[3px] bottom-[3px] rounded-md border text-xs font-bold flex items-center overflow-hidden cursor-grab active:cursor-grabbing touch-none ${TONES[block.tone || 'text'][on ? 1 : 0]} ${on ? 'z-10 shadow-[0_0_0_2px_rgb(255_255_255/0.85)]' : ''} ${held ? 'opacity-90 shadow-xl z-20' : ''}`}
      style={{ left: block.start * scale, width: Math.max(wide - 1, 5) }}>
      <span className={edge} style={{ left: 0, width: grip }} onPointerDown={(e) => onEdge(e, block, 'start')} data-edge="start">{wide > 26 && <i className={`w-[3px] h-3.5 rounded ${on ? 'bg-slate-950/70' : 'bg-white/80 opacity-0 group-hover/b:opacity-100'}`} />}</span>
      {block.peaks && <Peaks peaks={block.peaks} from={(block.from || 0) / block.seconds} to={((block.from || 0) + block.end - block.start) / block.seconds} />}
      <span className="relative truncate pointer-events-none" style={{ paddingLeft: wide < 26 ? 2 : grip + 3, paddingRight: 4 }}>{block.text}</span>
      <span className={edge} style={{ right: 0, width: grip }} onPointerDown={(e) => onEdge(e, block, 'end')} data-edge="end">{wide > 26 && <i className={`w-[3px] h-3.5 rounded ${on ? 'bg-slate-950/70' : 'bg-white/80 opacity-0 group-hover/b:opacity-100'}`} />}</span>
    </div>
  );
});

/** The sound inside an added block: only the part that is used. */
function Peaks({ peaks, from, to }) {
  const [a, b] = [Math.floor(clamp(from, 0, 1) * peaks.length), Math.ceil(clamp(to, 0, 1) * peaks.length)];
  const part = peaks.slice(a, Math.max(a + 1, b));
  return (
    <svg className="absolute inset-0 w-full h-full opacity-45 pointer-events-none" viewBox={`0 0 ${part.length} 100`} preserveAspectRatio="none" aria-hidden="true">
      <path fill="currentColor" d={part.map((p, i) => { const h = Math.max(4, p * 92); return `M${i} ${50 - h / 2}h.7v${h}h-.7z`; }).join('')} />
    </svg>
  );
}

const HATCH = 'repeating-linear-gradient(135deg, rgb(255 61 127 / 0.55) 0 5px, rgb(14 8 12 / 0.82) 5px 11px)';

/** One clip of the video, or its sound. What will be taken out is hatched until the cuts are applied. */
const Clip = memo(function Clip({ piece: p, index, track, heard, scale, fps, on, canCut, onGrab, onMenu, moved, fresh }) {
  const wide = (p.end - p.start) * scale;
  const x = (frame) => ((frame - p.a) / fps) * scale;
  const [from, to] = !canCut || p.gone ? [0, wide] : track === 'sound' ? [x(heard.from), x(heard.to)] : [x(p.from), x(p.to)];
  const colour = track === 'sound' ? 'border-cyan-300/70' : 'border-[#cdb8ff]/80';
  const grip = Math.min(on ? 11 : 8, Math.max(3, (to - from) / 5));
  const name = `${track === 'sound' ? 'Sound of clip' : 'Clip'} ${index + 1}`;
  return (
    <div data-clip={`${track}-${index}`} role="button" tabIndex={0} aria-pressed={on} aria-label={p.gone ? `${name}, will be removed` : name} title={p.gone ? `${name} will be removed when you press Apply cuts` : `${name}. Pull an edge to trim${track === 'sound' ? ' the sound' : ''}.`}
      onPointerDown={(e) => onGrab(e, track, index, null)} onContextMenu={(e) => onMenu(e, track, index)} className={`group/c absolute inset-y-1 cursor-pointer touch-manipulation ${moved ? 'opacity-40' : ''}`} style={{ left: p.start * scale, width: Math.max(2, wide - 1) }}>
      {p.gone && <span className="absolute inset-0 rounded-md" style={{ background: HATCH }} />}
      {!p.gone && track === 'video' && from > 0.5 && <span className="absolute inset-y-0 left-0" style={{ width: from, background: HATCH }} />}
      {!p.gone && track === 'video' && wide - to > 0.5 && <span className="absolute inset-y-0" style={{ left: to, right: 0, background: HATCH }} />}
      <span className={`absolute inset-y-0 rounded-md border-2 ${on ? 'border-white shadow-[0_0_0_2px_rgb(255_197_61/0.8)] z-10' : colour}`} style={{ left: from, width: Math.max(2, to - from - 1) }}>
        {canCut && !p.gone && !heard?.silent && (
          <>
            <span className={edge} style={{ left: -2, width: grip }} data-edge="start" onPointerDown={(e) => onGrab(e, track, index, 'start')}><i className={`w-[3px] h-4 rounded bg-white ${on ? '' : 'opacity-0 group-hover/c:opacity-80'}`} /></span>
            <span className={edge} style={{ right: -2, width: grip }} data-edge="end" onPointerDown={(e) => onGrab(e, track, index, 'end')}><i className={`w-[3px] h-4 rounded bg-white ${on ? '' : 'opacity-0 group-hover/c:opacity-80'}`} /></span>
          </>
        )}
        {track === 'sound' && heard && heard.level < 1 && to - from > 34 && <b className="absolute left-2 top-1/2 -translate-y-1/2 px-1 rounded bg-slate-950/85 text-[10px] text-cyan-100 tabular-nums pointer-events-none">{heard.silent ? 'Muted' : `${Math.round(heard.level * 100)}%`}</b>}
        {track === 'video' && fresh && !p.gone && to - from > 60 && <b className="absolute left-3 bottom-0.5 max-w-[calc(100%-20px)] truncate px-1 rounded bg-slate-950/85 text-[10px] text-marigold pointer-events-none">{fresh}</b>}
        {track === 'video' && p.gone && wide > 62 && <b className="absolute left-1.5 top-1/2 -translate-y-1/2 px-1 rounded bg-slate-950/90 text-[10px] text-white pointer-events-none">Removed</b>}
      </span>
      {track === 'video' && p.before > 0 && <b className="absolute z-20 left-0.5 -top-0.5 px-1 rounded bg-emerald-400 text-[10px] text-slate-950 tabular-nums pointer-events-none">+{(p.before / fps).toFixed(1)}s</b>}
      {track === 'video' && p.after > 0 && <b className="absolute z-20 right-0.5 -top-0.5 px-1 rounded bg-emerald-400 text-[10px] text-slate-950 tabular-nums pointer-events-none">+{(p.after / fps).toFixed(1)}s</b>}
    </div>
  );
});

/** The loudness of the video, as loud as it will be heard. */
const Wave = memo(function Wave({ peaks = [], levels, duration, width, height }) {
  const canvas = useRef(null);
  useEffect(() => {
    const el = canvas.current;
    const w = Math.max(1, Math.min(8000, Math.round(width)));
    el.width = w;
    el.height = height * 2;
    const ctx = el.getContext('2d');
    ctx.fillStyle = '#67e8f9';
    let r = 0;
    for (let x = 0; x < w; x += 3) {
      const t = (x / w) * duration;
      while (levels && r < levels.length && levels[r][1] <= t) r += 1;
      const level = levels?.[r] && levels[r][0] <= t ? levels[r][2] : 1;
      const [a, b] = [Math.floor((x / w) * peaks.length), Math.max(Math.floor((x / w) * peaks.length) + 1, Math.ceil(((x + 3) / w) * peaks.length))];
      let top = 0;
      for (let i = a; i < b && i < peaks.length; i += 1) top = Math.max(top, peaks[i]);
      const h = Math.max(2, top * level * height * 1.8);
      ctx.fillRect(x, height - h / 2, 2, h);
    }
  }, [peaks, levels, duration, width, height]);
  return <canvas ref={canvas} aria-hidden="true" className="absolute inset-0 w-full h-full" />;
});
