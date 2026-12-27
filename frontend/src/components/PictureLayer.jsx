/**
 * REELIX — added pictures and clips over an ordinary video: shown as the exporter draws them (backend/services/inserts.py), dragged
 * to move, pulled at a corner to resize. `layer`: "back" lies behind the person, "front" before them. Captions lie over both.
 */
import { useEffect, useRef, useState } from 'react';
import { clipTime, entrance, isMoving, pictureUrl } from '../lib/inserts';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const CORNER = 0.03;
export const isBackPicture = (e) => e.layout !== 'full' && Boolean(e.behind);

function Picture({ project, e, time, isPlaying, rate, W, H, on, hidden, register, onSelect, onChange }) {
  const media = useRef(null);
  const [live, setLive] = useState(null);
  const [facts, setFacts] = useState(null); // [width, height] of the file
  const moving = isMoving(e.file);
  const q = { ...e, ...live };
  const full = q.layout === 'full';
  const t = time - e.start;
  const shown = t >= 0 && time < e.end;
  const { opacity, rise, dx: aside, scale, turn } = entrance(Math.max(0, t), e.end - e.start, full, on && !isPlaying ? {} : e);
  const w = full ? W : clamp(q.cw ?? 0.76, 0.1, 1.5) * W;
  const h = full ? H : w / clamp(q.ar || 1.5, 0.2, 5);
  const [x, y] = full ? [W / 2, H / 2] : [(q.cx ?? 0.5) * W, (q.cy ?? 0.5) * H];

  useEffect(() => register(e.id, media), [e.id, register]);
  useEffect(() => { // the clip follows the video
    const v = media.current;
    if (!moving || !v) return;
    const want = clipTime(e, Math.max(0, t), v.duration || e.seconds);
    const off = Math.abs(v.currentTime - want);
    if (shown && isPlaying) {
      if (v.paused) v.play().catch(() => {});
      v.playbackRate = rate;
      if (off > 0.25 && !v.seeking) v.currentTime = want;
    } else {
      if (!v.paused) v.pause();
      if (off > 0.03 && !v.seeking) v.currentTime = want;
    }
  });

  // The part of the picture that fills its frame: pz zooms in, px and py move it
  const [iw, ih] = facts || [w, h];
  const s = Math.max(w / iw, h / ih) * clamp(q.pz || 1, 1, 4);
  const inside = { position: 'absolute', maxWidth: 'none', width: iw * s, height: ih * s, left: (-(iw * s - w) * (1 - clamp(q.px || 0, -1, 1))) / 2, top: (-(ih * s - h) * (1 - clamp(q.py || 0, -1, 1))) / 2 };

  const grab = (ev, how) => {
    if (ev.button) return;
    ev.stopPropagation();
    ev.preventDefault();
    onSelect(e.id);
    if (full) return;
    const from = [ev.clientX, ev.clientY];
    const box = ev.currentTarget.closest('[data-picture]').parentElement.getBoundingClientRect();
    const middle = [box.left + x, box.top + y];
    const reach = Math.max(8, Math.hypot(from[0] - middle[0], from[1] - middle[1]));
    let next = null;
    const move = (m) => {
      const [dx, dy] = [m.clientX - from[0], m.clientY - from[1]];
      if (!next && Math.hypot(dx, dy) < 4) return;
      if (how === 'size') next = { cw: Math.round(clamp((q.cw ?? 0.76) * (Math.hypot(m.clientX - middle[0], m.clientY - middle[1]) / reach), 0.1, 1.5) * 1000) / 1000 };
      else {
        let [nx, ny] = [clamp((x + dx) / W, 0, 1), clamp((y + dy) / H, 0, 1)];
        if (!m.shiftKey && Math.abs(nx - 0.5) < 0.02) nx = 0.5;
        if (!m.shiftKey && Math.abs(ny - 0.5) < 0.012) ny = 0.5;
        next = { cx: Math.round(nx * 1e4) / 1e4, cy: Math.round(ny * 1e4) / 1e4 };
      }
      setLive(next);
    };
    const end = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
      setLive(null);
      if (next) onChange(e.id, next);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
  };

  const ready = (el) => setFacts([el.videoWidth || el.naturalWidth || 1, el.videoHeight || el.naturalHeight || 1]);
  const clear = /\.png$/i.test(e.file); // a cut-out keeps its own outline
  return (
    <div data-picture={e.id} onPointerDown={(ev) => grab(ev, 'move')} onClick={(ev) => ev.stopPropagation()}
      className={`absolute touch-none ${full ? '' : 'cursor-grab active:cursor-grabbing'}`}
      style={{ left: x - w / 2, top: y - h / 2 + rise * H, width: w, height: h, opacity: hidden ? 0 : on && !isPlaying ? 1 : opacity, visibility: shown ? 'visible' : 'hidden', pointerEvents: shown ? 'auto' : 'none', transform: `translateX(${aside * W}px) rotate(${(full ? 0 : q.rot || 0) + turn}deg) scale(${scale})` }}>
      <div className="absolute inset-0 overflow-hidden pointer-events-none" style={{ borderRadius: full || clear ? 0 : CORNER * W }}>
        {moving
          ? <video ref={media} src={pictureUrl(project, e.file)} crossOrigin="anonymous" muted loop playsInline preload="auto" onLoadedMetadata={(ev) => ready(ev.currentTarget)} style={inside} />
          : <img ref={media} src={pictureUrl(project, e.file)} crossOrigin="anonymous" alt="" draggable={false} onLoad={(ev) => ready(ev.currentTarget)} style={inside} />}
      </div>
      {on && !isPlaying && shown && (
        <div className="absolute inset-0 border-2 border-sky-400 pointer-events-none">
          {!full && [[0, 0], [1, 0], [0, 1], [1, 1]].map(([cx, cy]) => (
            <span key={`${cx}${cy}`} data-corner={`${cx}${cy}`} onPointerDown={(ev) => grab(ev, 'size')} className="absolute w-7 h-7 -translate-x-1/2 -translate-y-1/2 flex items-center justify-center pointer-events-auto touch-none"
              style={{ left: `${cx * 100}%`, top: `${cy * 100}%`, cursor: cx === cy ? 'nwse-resize' : 'nesw-resize' }}><i className="w-3 h-3 bg-white border-2 border-sky-500 rounded-[3px]" /></span>
          ))}
        </div>
      )}
    </div>
  );
}

/** `painter` (a ref) gets a function that draws the pictures into a canvas, for the templates that paint the whole frame themselves. */
export default function PictureLayer({ project, pictures, layer, time, isPlaying, rate = 1, width, height, selected, onSelect, onChange, painter = null, hidden = false, raised = false }) {
  const files = useRef(new Map());
  const [register] = useState(() => (id, ref) => { files.current.set(id, ref); return () => files.current.delete(id); });
  const mine = pictures.filter((e) => e.file && isBackPicture(e) === (layer === 'back')).sort((a, b) => (b.track === 'video') - (a.track === 'video') || (b.layout === 'full') - (a.layout === 'full') || (a.line || 0) - (b.line || 0) || a.start - b.start);
  useEffect(() => {
    if (!painter) return undefined;
    painter.current = (ctx, W, H, at) => mine.forEach((e) => {
      const el = files.current.get(e.id)?.current;
      const [iw, ih] = [el?.videoWidth || el?.naturalWidth, el?.videoHeight || el?.naturalHeight];
      if (!iw || at < e.start || at >= e.end || el.readyState === 0) return;
      const full = e.layout === 'full';
      const { opacity, rise, dx: aside, scale, turn } = entrance(at - e.start, e.end - e.start, full, e);
      const w = full ? W : clamp(e.cw ?? 0.76, 0.1, 1.5) * W;
      const h = full ? H : w / clamp(e.ar || 1.5, 0.2, 5);
      const s = Math.max(w / iw, h / ih) * clamp(e.pz || 1, 1, 4);
      ctx.save();
      ctx.globalAlpha = opacity;
      ctx.translate((full ? W / 2 : (e.cx ?? 0.5) * W) + aside * W, (full ? H / 2 : (e.cy ?? 0.5) * H) + rise * H);
      ctx.rotate((((full ? 0 : e.rot || 0) + turn) * Math.PI) / 180);
      ctx.scale(scale, scale);
      ctx.beginPath();
      ctx.roundRect(-w / 2, -h / 2, w, h, full || /\.png$/i.test(e.file) ? 0 : CORNER * W);
      ctx.clip();
      ctx.drawImage(el, -w / 2 - ((iw * s - w) * (1 - clamp(e.px || 0, -1, 1))) / 2, -h / 2 - ((ih * s - h) * (1 - clamp(e.py || 0, -1, 1))) / 2, iw * s, ih * s);
      ctx.restore();
    });
    return () => { painter.current = null; };
  });
  if (!width) return null;
  return (
    <div data-pictures={layer} className={`absolute inset-0 pointer-events-none ${layer === 'back' && !raised ? 'z-10' : 'z-[22]'}`}>
      {mine.filter((e) => time > e.start - 4 && time < e.end + 1).map((e) => (
        <Picture key={`${e.id} ${e.file}`} project={project} e={e} time={time} isPlaying={isPlaying} rate={rate} W={width} H={height} on={selected === e.id} hidden={hidden} register={register} onSelect={onSelect} onChange={onChange} />
      ))}
    </div>
  );
}
