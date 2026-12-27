/** Zoom and position of the picture: for the whole video, and for each automatic zoom. */
import { useState } from 'react';
import { frameOf, ownOf, settled, withFrame, withZoom } from '../lib/camera';

const NAMES = { open: 'Opening zoom', talk: 'Zoom while talking', close: 'Closing zoom', card: 'Zoom with the picture', follow: 'Zoom at FOLLOW' };

function Row({ label, value, min, max, unit = '%', onChange }) {
  return (
    <label className="block text-xs text-slate-300">
      <span className="flex justify-between"><span>{label}</span><span className="tabular-nums text-slate-100">{Math.round(value)}{unit}</span></span>
      <input type="range" min={min} max={max} value={value} aria-label={label} onChange={(e) => onChange(Number(e.target.value))} className="w-full accent-emerald-400 cursor-pointer" />
    </label>
  );
}

export default function CameraPanel({ moments = [], options, onOptions, onSeek, hand, onHand }) {
  const [open, setOpen] = useState(null);
  const f = frameOf(options);
  const auto = options.zoom !== false;
  const list = moments.filter(Boolean);
  return (
    <details className="rounded-xl border border-slate-700 bg-slate-950/40" data-camera-panel>
      <summary className="px-3 py-2.5 text-sm font-bold text-slate-100 cursor-pointer">Zoom and position of the video</summary>
      <div className="px-3 pb-3 space-y-3">
        <button type="button" aria-pressed={hand} onClick={() => onHand(!hand)}
          className={`w-full py-2 rounded-lg text-sm font-bold cursor-pointer border ${hand ? 'bg-emerald-400 border-emerald-300 text-slate-950' : 'bg-slate-800 border-emerald-500/50 text-emerald-300 hover:bg-slate-700'}`}>
          {hand ? 'Done moving' : 'Move the video by hand'}
        </button>
        <div className="space-y-2">
          <Row label="Zoom of the whole video" value={f.z * 100} min={100} max={300} onChange={(v) => onOptions(withFrame(options, { z: v / 100 }))} />
          {f.z > 1.001 && (
            <>
              <Row label="Show more of the left or right" value={f.x * 100} min={0} max={100} onChange={(v) => onOptions(withFrame(options, { x: v / 100 }))} />
              <Row label="Show more of the top or bottom" value={f.y * 100} min={0} max={100} onChange={(v) => onOptions(withFrame(options, { y: v / 100 }))} />
              <button type="button" onClick={() => onOptions({ ...options, frame: null })} className="text-xs font-semibold text-slate-300 hover:text-white cursor-pointer">Original picture</button>
            </>
          )}
        </div>
        <div className="pt-2 border-t border-slate-800 space-y-2">
          <label className="flex items-center gap-2 text-sm text-slate-200 cursor-pointer">
            <input type="checkbox" className="accent-emerald-400" checked={auto} onChange={(e) => onOptions({ ...options, zoom: e.target.checked })} />Automatic zooms
          </label>
          {auto && (
            <>
              <label className="flex items-center gap-2 text-sm text-slate-200 cursor-pointer">
                <input type="checkbox" className="accent-emerald-400" checked={options.keep_people !== false} onChange={(e) => onOptions({ ...options, keep_people: e.target.checked })} />Never cut anybody out
              </label>
              <Row label="Strength of the zooms" value={(options.zoom_amount ?? 1) * 100} min={0} max={200} onChange={(v) => onOptions({ ...options, zoom_amount: v / 100 })} />
              {list.map((m) => {
                const [z, x, y] = settled(m, options);
                const own = ownOf(m, options);
                const on = open === m.at;
                return (
                  <div key={`${m.kind}${m.at}`} className={`rounded-lg border ${on ? 'border-emerald-500/60' : 'border-slate-700'}`}>
                    <div className="flex items-center gap-2 px-2.5 py-2">
                      <input type="checkbox" className="accent-emerald-400" aria-label={`${NAMES[m.kind]} at ${m.start}s`} checked={!own.off} onChange={(e) => onOptions(withZoom(options, m, { off: !e.target.checked }))} />
                      <button type="button" aria-expanded={on} onClick={() => { setOpen(on ? null : m.at); onSeek((m.start + m.end) / 2); }} className="flex-1 text-left text-xs font-semibold text-slate-100 cursor-pointer">
                        {NAMES[m.kind]}<span className="block font-medium text-slate-400">{m.start.toFixed(1)} to {m.end.toFixed(1)}s · {own.off ? 'off' : z <= 1.005 ? 'no room to zoom without cutting somebody' : `${Math.round(z * 100)}%`}</span>
                      </button>
                    </div>
                    {on && !own.off && (
                      <div className="px-2.5 pb-2.5 space-y-2">
                        <Row label="Zoom" value={z * 100} min={100} max={300} onChange={(v) => onOptions(withZoom(options, m, { z: v / 100 }))} />
                        <Row label="Left or right" value={x * 100} min={0} max={100} onChange={(v) => onOptions(withZoom(options, m, { x: v / 100 }))} />
                        <Row label="Top or bottom" value={y * 100} min={0} max={100} onChange={(v) => onOptions(withZoom(options, m, { y: v / 100 }))} />
                        {own.at !== undefined && <button type="button" onClick={() => onOptions(withZoom(options, m, null))} className="text-xs font-semibold text-slate-300 hover:text-white cursor-pointer">Automatic again</button>}
                      </div>
                    )}
                  </div>
                );
              })}
            </>
          )}
        </div>
      </div>
    </details>
  );
}
