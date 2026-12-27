/**
 * REELIX — choose which part of a clip is used: drag either end, or the whole window. The picture on the video lasts
 * exactly as long as the chosen part. c1 = null means "from the start, as long as the words last".
 */

import { useEffect, useRef, useState } from 'react';

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const SHOTS = 9;
const LEAST = 0.5;
const tenth = (v) => Math.round(v * 10) / 10;

export default function ClipTrimmer({ src, c0, c1, spoken, onChange }) {
  const video = useRef(null);
  const bar = useRef(null);
  const [length, setLength] = useState(0);
  const [strip, setStrip] = useState([]);
  const [drag, setDrag] = useState(null); // { mode, x, from, to }
  const [now, setNow] = useState(null); // [from, to] while dragging
  const [at, setAt] = useState(0);
  const [failed, setFailed] = useState(false);

  const saved = c1 != null ? [c0 || 0, c1] : [0, Math.min(length || spoken, Math.max(1.6, spoken))];
  const [from, to] = now || saved;

  // A row of small pictures from the clip, taken with a second hidden player
  useEffect(() => {
    let on = true;
    const v = document.createElement('video');
    Object.assign(v, { src, muted: true, preload: 'auto', crossOrigin: 'anonymous', playsInline: true });
    const seek = (t) => new Promise((done) => { v.addEventListener('seeked', done, { once: true }); v.currentTime = t; setTimeout(done, 1500); });
    v.addEventListener('loadeddata', async () => {
      const shots = [];
      const c = document.createElement('canvas');
      [c.width, c.height] = [Math.round((54 * v.videoWidth) / v.videoHeight), 54];
      for (let i = 0; on && i < SHOTS; i += 1) {
        await seek(((i + 0.5) / SHOTS) * v.duration);
        c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
        shots.push(c.toDataURL('image/jpeg', 0.7));
        if (on) setStrip([...shots]);
      }
      v.removeAttribute('src');
      v.load();
    }, { once: true });
    return () => { on = false; v.removeAttribute('src'); v.load(); };
  }, [src]);

  // The player above loops through the chosen part only
  useEffect(() => {
    const v = video.current;
    if (!v || !length) return undefined;
    if (drag) { v.pause(); v.currentTime = drag.mode === 'to' ? Math.max(0, to - 0.05) : from; return undefined; }
    v.currentTime = from;
    v.play().catch(() => {});
    let raf = 0;
    const tick = () => {
      if (v.currentTime >= to - 0.03 || v.currentTime < from - 0.2) v.currentTime = from;
      setAt(v.currentTime);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [drag, from, to, length]);

  const begin = (ev, mode) => {
    ev.preventDefault();
    ev.stopPropagation();
    bar.current.setPointerCapture(ev.pointerId);
    setDrag({ mode, x: ev.clientX, from, to });
    setNow([from, to]);
  };
  const move = (ev) => {
    if (!drag) return;
    const d = ((ev.clientX - drag.x) / bar.current.getBoundingClientRect().width) * length;
    if (drag.mode === 'from') setNow([tenth(clamp(drag.from + d, 0, drag.to - LEAST)), drag.to]);
    else if (drag.mode === 'to') setNow([drag.from, tenth(clamp(drag.to + d, drag.from + LEAST, length))]);
    else { const a = tenth(clamp(drag.from + d, 0, length - (drag.to - drag.from))); setNow([a, tenth(a + drag.to - drag.from)]); }
  };
  const end = () => {
    if (!drag) return;
    setDrag(null);
    if (now && (now[0] !== saved[0] || now[1] !== saved[1])) onChange(now[0], now[1]);
    setNow(null);
  };
  const type = (which, text) => {
    const v = Number(text);
    if (text === '' || Number.isNaN(v)) return;
    if (which === 0) onChange(tenth(clamp(v, 0, to - LEAST)), to); else onChange(from, tenth(clamp(v, from + LEAST, length)));
  };
  const pct = (v) => `${length ? (v / length) * 100 : 0}%`;

  if (failed) return <p className="text-xs text-amber-200">This clip could not be opened. Try another file.</p>;
  return (
    <div className="space-y-2">
      <video ref={video} src={src} muted playsInline crossOrigin="anonymous" onError={() => setFailed(true)}
        onLoadedMetadata={(ev) => setLength(Math.floor(ev.target.duration * 10) / 10)} className="w-full h-36 object-contain rounded-lg bg-black" />
      <div ref={bar} data-trim className="relative h-12 rounded-md overflow-hidden bg-slate-950 select-none" style={{ touchAction: 'none' }} onPointerMove={move} onPointerUp={end} onPointerCancel={end}>
        <div className="absolute inset-0 flex">{strip.map((s, i) => <img key={i} src={s} alt="" draggable={false} className="h-full min-w-0 object-cover" style={{ width: `${100 / SHOTS}%` }} />)}</div>
        <div className="absolute inset-y-0 left-0 bg-slate-950/75" style={{ width: pct(from) }} />
        <div className="absolute inset-y-0 right-0 bg-slate-950/75" style={{ left: pct(to) }} />
        <div className="absolute inset-y-0 border-y-2 border-amber-300 cursor-grab" style={{ left: pct(from), width: pct(to - from) }} onPointerDown={(ev) => begin(ev, 'window')} />
        {!drag && length > 0 && <div className="absolute inset-y-0 w-px bg-white pointer-events-none" style={{ left: pct(at) }} />}
        {[['from', from], ['to', to]].map(([mode, v]) => (
          <div key={mode} data-trim-handle={mode} role="slider" tabIndex={0} aria-label={mode === 'from' ? 'Start of the part' : 'End of the part'} aria-valuemin={0} aria-valuemax={length} aria-valuenow={v}
            onKeyDown={(ev) => {
              const d = { ArrowLeft: -0.1, ArrowRight: 0.1 }[ev.key];
              if (d) { ev.preventDefault(); ev.stopPropagation(); type(mode === 'from' ? 0 : 1, String(v + d)); }
            }}
            onPointerDown={(ev) => begin(ev, mode)} className="absolute inset-y-0 w-3.5 bg-amber-300 cursor-ew-resize flex items-center justify-center rounded-sm" style={{ left: `clamp(0px, calc(${pct(v)} - 7px), calc(100% - 14px))` }}>
            <span className="w-0.5 h-5 bg-slate-900/70 rounded" />
          </div>
        ))}
      </div>
      <div className="flex items-end gap-2 text-xs text-slate-400">
        {[['From', from, 0], ['To', to, 1]].map(([name, v, i]) => (
          <label key={name} className="flex-1">{name} (s)
            <input key={v} type="number" step="0.1" min="0" max={length} defaultValue={v.toFixed(1)} onBlur={(ev) => Number(ev.target.value) !== v && type(i, ev.target.value)} onKeyDown={(ev) => ev.key === 'Enter' && ev.target.blur()}
              className="w-full bg-slate-950 border border-slate-700 rounded-md px-2 py-1.5 text-sm text-slate-100 focus:outline-none focus:border-amber-300" />
          </label>
        ))}
        <span className="pb-2 text-sm font-semibold tabular-nums text-amber-200 whitespace-nowrap">{(to - from).toFixed(1)} s</span>
      </div>
      <div className="flex gap-4 text-xs font-semibold">
        <button type="button" disabled={!length} onClick={() => onChange(0, length)} className="text-slate-300 hover:text-white cursor-pointer">Use all {length ? `${length.toFixed(1)} s` : ''}</button>
        {c1 != null && <button type="button" onClick={() => onChange(null, null)} className="text-slate-300 hover:text-white cursor-pointer">Match the words ({spoken.toFixed(1)} s)</button>}
      </div>
    </div>
  );
}
