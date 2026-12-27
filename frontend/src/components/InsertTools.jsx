/** REELIX — the row under the timeline's buttons while an added picture, clip or sound is chosen: where it stands, how large, how loud. */
import { useState } from 'react';
import { placeOf, placeValues, PLACES, SPOTS } from '../lib/inserts';

const chip = (on) => `h-7 px-2.5 rounded-lg text-xs font-bold whitespace-nowrap cursor-pointer ${on ? 'bg-emerald-400 text-slate-950' : 'bg-slate-800 text-slate-200 hover:bg-slate-700'}`;
const Slide = ({ name, value, min = 0, max = 100, onChange }) => (
  <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-300 whitespace-nowrap">{name}
    <input type="range" min={min} max={max} value={value} onChange={(e) => onChange(Number(e.target.value))} className="w-24" /><span className="w-9 tabular-nums text-slate-100">{value}%</span>
  </label>
);

/** The same row for a clip of the main video. */
export function ClipTools({ piece, index, count, recording, silent, level, client, busy, seconds, onCaptions, onMove, onLevel, onDelete, onSplit, onEffects, effects, onMoves, moving, onJoin }) {
  const added = recording && recording.id !== 'main';
  const talks = !recording?.silent && !recording?.photo;
  return (
    <div data-clip-tools className="px-2 sm:px-3 py-1.5 border-b border-slate-800 bg-slate-900 flex items-center gap-1.5 overflow-x-auto">
      <span className="text-xs font-bold text-slate-100 whitespace-nowrap pr-1">{added && recording.name ? recording.name.slice(0, 22) : 'Clip'}<span className="font-medium text-slate-400"> {index + 1} of {count}, {seconds.toFixed(1)}s</span></span>
      {talks && (added || !client) && <button type="button" onClick={onCaptions} disabled={busy} title="Listens to this clip and writes what is said, in your template" className={added && !recording.heard ? 'btn-film btn-film-sm h-7 px-3 rounded-lg text-xs font-black whitespace-nowrap disabled:opacity-50' : chip(false)}>{client ? 'Generate titles' : added && !recording.heard ? 'Generate captions' : 'Make its captions again'}</button>}
      <button type="button" onClick={onEffects} aria-expanded={effects} disabled={piece.gone} className={`${chip(effects)} disabled:opacity-35`}>Speed, zoom, colour</button>
      <button type="button" onClick={onMoves} aria-expanded={moving} disabled={piece.gone} className={`${chip(moving)} disabled:opacity-35`}>Animation</button>
      {onJoin && <button type="button" onClick={onJoin} className={chip(false)}>Transition</button>}
      <span className="w-px h-5 bg-slate-700 mx-1 shrink-0" />
      <button type="button" onClick={() => onMove(-1)} disabled={index === 0} className={`${chip(false)} disabled:opacity-35`}>← Move earlier</button>
      <button type="button" onClick={() => onMove(1)} disabled={index === count - 1} className={`${chip(false)} disabled:opacity-35`}>Move later →</button>
      <button type="button" onClick={onSplit} className={chip(false)}>Split</button>
      {talks && <Level value={silent ? 0 : level} onChange={onLevel} />}
      <button type="button" onClick={onDelete} className={chip(false)}>{piece.gone ? 'Bring back' : 'Delete clip'}</button>
    </div>
  );
}
function Level({ value, onChange }) {
  const [live, setLive] = useState(null); // while it is being pulled
  return <span onPointerUp={() => setLive(null)}><Slide name="Sound" value={Math.round((live ?? value) * 100)} onChange={(v) => { setLive(v / 100); onChange(v / 100); }} /></span>;
}

export default function InsertTools({ kind, e, client, busy, onChange, onReplace, onCaptions, onMoves, moving }) {
  const place = kind === 'media' ? placeOf(e) : null;
  const card = place === 'front' || place === 'behind';
  return (
    <div data-insert-tools className="px-2 sm:px-3 py-1.5 border-b border-slate-800 bg-slate-900 flex items-center gap-1.5 overflow-x-auto">
      {kind === 'media' && (
        <>
          {PLACES.filter(([id]) => client || id !== 'band').map(([id, name]) => <button key={id} type="button" aria-pressed={place === id} onClick={() => onChange({ ...placeValues(id), ...(['front', 'behind'].includes(id) && e.cy == null ? { cx: 0.5, cy: 0.5 } : {}) })} className={chip(place === id)}>{name}</button>)}
          {card && <span className="w-px h-5 bg-slate-700 mx-1 shrink-0" />}
          {card && SPOTS.map(([name, cy]) => <button key={name} type="button" aria-pressed={Math.abs((e.cy ?? 0.5) - cy) < 0.004 && (e.cx ?? 0.5) === 0.5} onClick={() => onChange({ cx: 0.5, cy })} className={chip(Math.abs((e.cy ?? 0.5) - cy) < 0.004 && (e.cx ?? 0.5) === 0.5)}>{name}</button>)}
          {card && <Slide name="Size" value={Math.round((e.cw ?? 0.76) * 100)} min={20} max={100} onChange={(v) => onChange({ cw: v / 100 })} />}
          <Slide name="Zoom in" value={Math.round((e.pz || 1) * 100)} min={100} max={400} onChange={(v) => onChange({ pz: v / 100 })} />
          {onMoves && <button type="button" onClick={onMoves} aria-expanded={moving} className={chip(moving)}>Animation</button>}
          <button type="button" onClick={onReplace} className={chip(false)}>Change picture</button>
        </>
      )}
      {e.sound && (
        <>
          {kind === 'media' && <span className="w-px h-5 bg-slate-700 mx-1 shrink-0" />}
          <Slide name="Its sound" value={Math.round((e.vol ?? 1) * 100)} onChange={(v) => onChange({ vol: v / 100 })} />
          <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-300 whitespace-nowrap">Main video meanwhile
            <select value={String(e.main ?? 1)} onChange={(ev) => onChange({ main: Number(ev.target.value) })} className="h-7 px-1.5 rounded-lg bg-slate-950 border border-slate-600 text-xs font-bold text-slate-50">
              <option value="1">Normal</option><option value="0.25">Quiet</option><option value="0">Silent</option>
            </select>
          </label>
          <button type="button" aria-pressed={e.fadeIn > 0} onClick={() => onChange({ fadeIn: e.fadeIn ? 0 : 1.5 })} title="Gets louder slowly at its start" className={chip(e.fadeIn > 0)}>Fade in</button>
          <button type="button" aria-pressed={e.fadeOut > 0} onClick={() => onChange({ fadeOut: e.fadeOut ? 0 : 1.5 })} title="Gets quieter slowly at its end" className={chip(e.fadeOut > 0)}>Fade out</button>
          <button type="button" onClick={onCaptions} disabled={busy} title="Listens to it and writes what is said" className="btn-film btn-film-sm h-7 px-3 rounded-lg text-xs font-black whitespace-nowrap disabled:opacity-50">{client ? 'Make titles from its speech' : 'Make captions from its speech'}</button>
        </>
      )}
    </div>
  );
}
