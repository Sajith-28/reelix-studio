/** REELIX — how one clip changes over to the next. backend/services/reel.py (KINDS) makes the real thing. */
import { useEffect } from 'react';
import { JOINS, PACES } from '../lib/timeline';

const chip = (on) => `h-8 px-3 rounded-lg text-xs font-bold whitespace-nowrap cursor-pointer disabled:opacity-40 disabled:cursor-default ${on ? 'bg-emerald-400 text-slate-950' : 'bg-slate-800 text-slate-200 enabled:hover:bg-slate-700'}`;

export default function Transitions({ seam, count, any, fps, pace, busy, onPace, onPick, onAll, onPlay, onClose }) {
  useEffect(() => {
    const key = (e) => { if (e.key === 'Escape') { e.stopImmediatePropagation(); onClose(); } };
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  });
  const real = seam.frames / fps;
  return (
    <section data-transitions aria-label="Transition between two clips" className="z-[60] lg:fixed lg:right-2 lg:top-16 lg:w-[21rem] lg:max-h-[calc(100dvh-80px)] max-lg:absolute max-lg:bottom-full max-lg:inset-x-2 max-lg:mb-2 max-lg:max-h-[46vh] overflow-y-auto p-4 rounded-2xl bg-slate-900 border border-slate-600 shadow-2xl space-y-3">
      <div className="flex items-center justify-between"><h3 className="text-sm font-black text-slate-50">Transition</h3><button type="button" onClick={onClose} aria-label="Close" className="w-7 h-7 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold cursor-pointer">✕</button></div>
      <div className="grid grid-cols-5 lg:grid-cols-3 gap-1.5 lg:gap-2">
        {[['', 'None'], ...JOINS].map(([id, name]) => {
          const on = (seam.kind || '') === id;
          return (
            <button key={id} type="button" aria-pressed={on} disabled={busy} onClick={() => { if (!on) onPick(id); }} className={`p-1 lg:p-1.5 rounded-xl border-2 text-[11px] leading-tight lg:text-xs font-bold cursor-pointer disabled:cursor-progress ${on ? 'border-emerald-400 bg-emerald-400/10 text-white' : 'border-slate-700 bg-slate-800/60 text-slate-200 hover:border-marigold'}`}>
              <span className="relative block h-9 lg:h-12 rounded-lg overflow-hidden mb-1 bg-gradient-to-br from-ultra to-[#5b2bd6]" aria-hidden="true">
                {id ? <i className={`seam seam-${id} absolute inset-0 bg-gradient-to-br from-marigold to-tangerine`} /> : <i className="absolute inset-y-0 left-1/2 right-0 bg-gradient-to-br from-marigold to-tangerine" />}
                {(id === 'black' || id === 'white') && <i className={`seam seam-veil absolute inset-0 ${id === 'black' ? 'bg-black' : 'bg-white'}`} />}
              </span>{name}
            </button>
          );
        })}
      </div>
      <div><p className="mb-1 text-xs font-bold text-slate-300">Speed</p><div className="flex gap-1">{PACES.map(([v, name]) => <button key={v} type="button" aria-pressed={pace === v} disabled={busy} onClick={() => onPace(v)} className={chip(pace === v)}>{name}</button>)}</div></div>
      {seam.kind && real < pace - 0.05 && <p className="text-xs text-slate-300">It takes {real.toFixed(1)}s here, because one of the clips is very short.</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={onPlay} disabled={busy} className={chip(false)}>▶ Play it</button>
        {count > 1 && (seam.kind || any) && <button type="button" onClick={onAll} disabled={busy} className={chip(false)}>{seam.kind ? `Use on all ${count} cuts` : 'Remove from all cuts'}</button>}
      </div>
      <p className="text-xs leading-relaxed text-slate-400">Your video stays the same length, so captions and sound stay in place.</p>
    </section>
  );
}
