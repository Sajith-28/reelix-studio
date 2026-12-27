/** REELIX — speed, zoom, colour and fades of the chosen clip. The player shows zoom and colour at once; "Apply" makes the clip anew. */
import { useEffect, useState } from 'react';
import { COLOURS, PLAIN, SPEEDS, same } from '../lib/treat';

const chip = (on) => `h-8 px-2.5 rounded-lg text-xs font-bold whitespace-nowrap cursor-pointer ${on ? 'bg-emerald-400 text-slate-950' : 'bg-slate-800 text-slate-200 hover:bg-slate-700'}`;
const Row = ({ name, children }) => <div><p className="mb-1 text-xs font-bold text-slate-300">{name}</p><div className="flex flex-wrap items-center gap-1">{children}</div></div>;
const Slide = ({ name, value, onChange, min, max, show }) => (
  <label className="flex-1 min-w-36 flex items-center gap-2 text-xs font-semibold text-slate-300">{name}<input type="range" min={min} max={max} value={value} onChange={(e) => onChange(Number(e.target.value))} className="flex-1 min-w-0" /><span className="w-10 tabular-nums text-slate-100">{show}</span></label>
);

export default function ClipEffects({ made, seconds, onPreview, onApply, onClose }) {
  const now = { ...PLAIN, ...Object.fromEntries(Object.keys(PLAIN).filter((k) => made?.[k] !== undefined).map((k) => [k, made[k]])) };
  const [how, setHow] = useState(now);
  const set = (values) => setHow((h) => ({ ...h, ...values }));
  const natural = seconds * now.speed;
  // A clip that is zoomed already is shown with the difference only
  useEffect(() => { onPreview({ ...how, zoom: how.zoom / now.zoom, colour: how.colour === now.colour ? '' : how.colour }); return () => onPreview(null);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [how]);
  useEffect(() => {
    const key = (e) => { if (e.key === 'Escape') { e.stopImmediatePropagation(); onClose(); } };
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  });
  const changed = !same(how, now);
  return (
    <section data-clip-effects aria-label="Speed, zoom and colour of this clip" className="z-[60] lg:fixed lg:right-2 lg:top-16 lg:w-[21rem] lg:max-h-[calc(100dvh-80px)] max-lg:absolute max-lg:bottom-full max-lg:inset-x-2 max-lg:mb-2 max-lg:max-h-[46vh] overflow-y-auto p-4 rounded-2xl bg-slate-900 border border-slate-600 shadow-2xl space-y-3">
      <div className="flex items-center justify-between"><h3 className="text-sm font-black text-slate-50">Speed, zoom and colour</h3><button type="button" onClick={onClose} aria-label="Close" className="w-7 h-7 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold cursor-pointer">✕</button></div>
      <Row name={`Speed: ${(natural / how.speed).toFixed(1)}s long`}>{SPEEDS.map((v) => <button key={v} type="button" aria-pressed={how.speed === v} onClick={() => set({ speed: v })} className={chip(how.speed === v)}>{v === 1 ? 'Normal' : `${v}×`}</button>)}</Row>
      <Row name="Zoom">
        <Slide name="Closer" min={100} max={250} value={Math.round(how.zoom * 100)} show={`${Math.round(how.zoom * 100)}%`} onChange={(v) => set({ zoom: v / 100 })} />
        {how.zoom > 1 && <><Slide name="Left, right" min={0} max={100} value={Math.round(how.x * 100)} show={`${Math.round(how.x * 100)}%`} onChange={(v) => set({ x: v / 100 })} /><Slide name="Up, down" min={0} max={100} value={Math.round(how.y * 100)} show={`${Math.round(how.y * 100)}%`} onChange={(v) => set({ y: v / 100 })} /></>}
      </Row>
      <Row name="Colour">{COLOURS.map(([id, name]) => <button key={id} type="button" aria-pressed={how.colour === id} onClick={() => set({ colour: id })} className={chip(how.colour === id)}>{name}</button>)}</Row>
      <Row name="Fades">
        {[['fade_in', 'Start'], ['fade_out', 'End']].map(([k, name]) => (
          <span key={k} className="flex items-center gap-1 mr-3"><span className="text-xs text-slate-300">{name}</span>{[['', 'None'], ['black', 'Black'], ['white', 'White flash']].map(([v, label]) => <button key={v} type="button" aria-pressed={how[k] === v} onClick={() => set({ [k]: v })} className={chip(how[k] === v)}>{label}</button>)}</span>
        ))}
      </Row>
      <div className="flex gap-2 pt-1">
        <button type="button" onClick={() => onApply(how)} disabled={!changed} className="btn-film btn-film-sm h-10 px-5 rounded-xl text-sm font-black disabled:opacity-50">Apply to this clip</button>
        {!same(now, PLAIN) && <button type="button" onClick={() => onApply(PLAIN)} className="h-10 px-4 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-bold text-slate-100 cursor-pointer">Back to the original</button>}
      </div>
    </section>
  );
}
