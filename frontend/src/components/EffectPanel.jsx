/** REELIX — the panel of transitions, and of the animations a clip or an overlay comes in and goes out with. The pictures are the effects themselves, in small. */
import { useEffect, useState } from 'react';

const small = (on) => `h-8 px-3 rounded-lg text-xs font-bold whitespace-nowrap cursor-pointer disabled:opacity-40 disabled:cursor-default ${on ? 'bg-emerald-400 text-slate-950' : 'bg-slate-800 text-slate-200 enabled:hover:bg-slate-700'}`;

/** How long it takes. The effect is made anew only when the slider is let go. */
function Length({ value, least, most, disabled, onDone }) {
  const [live, setLive] = useState(null);
  const now = live ?? value;
  const done = () => { if (live !== null && Math.abs(live - value) > 0.01) onDone(live); setLive(null); };
  return (
    <label className={`block text-xs font-bold text-slate-300 ${disabled ? 'opacity-50' : ''}`}>
      <span className="flex justify-between mb-1">How long<span className="tabular-nums text-marigold text-sm">{now.toFixed(1)} s</span></span>
      <input type="range" aria-label="How long" min={least} max={most} step="0.1" value={now} disabled={disabled} onChange={(e) => setLive(Number(e.target.value))} onPointerUp={done} onKeyUp={done} onBlur={done} className="w-full" />
    </label>
  );
}

/** `groups`: [[name, [[id, name]]]]; `tabs`: [[id, name]] for "In" and "Out". */
export default function EffectPanel({ title, mark, groups, file, chosen, seconds, least = 0.2, most, note, busy, tabs = null, tab, onTab, onPick, onLength, children, onClose }) {
  useEffect(() => {
    const key = (e) => { if (e.key === 'Escape') { e.stopImmediatePropagation(); onClose(); } };
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  });
  const tile = ([id, name]) => {
    const on = (chosen || '') === id;
    return (
      <button key={id || 'none'} type="button" aria-pressed={on} disabled={busy} onClick={() => { if (!on) onPick(id); }} className={`p-1 rounded-xl border-2 text-[11px] leading-tight font-bold cursor-pointer disabled:cursor-progress ${on ? 'border-emerald-400 bg-emerald-400/10 text-white' : 'border-slate-700 bg-slate-800/60 text-slate-200 hover:border-marigold'}`}>
        <img src={`/effects/${file(id || 'none')}.webp`} alt="" loading="lazy" draggable={false} className="block w-full aspect-[5/6] object-cover rounded-lg mb-1 bg-black" />{name}
      </button>
    );
  };
  return (
    <section data-effects={mark} data-transitions={mark === 'transition' ? '' : undefined} aria-label={title} className="z-[60] lg:fixed lg:right-2 lg:top-16 lg:w-[21rem] lg:max-h-[calc(100dvh-80px)] max-lg:absolute max-lg:bottom-full max-lg:inset-x-2 max-lg:mb-2 max-lg:max-h-[46vh] flex flex-col rounded-2xl bg-slate-900 border border-slate-600 shadow-2xl">
      <div className="p-4 pb-2 space-y-2 shrink-0">
        <div className="flex items-center justify-between"><h3 className="text-sm font-black text-slate-50">{title}</h3><button type="button" onClick={onClose} aria-label="Close" className="w-7 h-7 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold cursor-pointer">✕</button></div>
        {tabs && <div role="tablist" className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-slate-950">{tabs.map(([id, name]) => <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => onTab(id)} className={`h-8 rounded-lg text-xs font-black cursor-pointer ${tab === id ? 'bg-marigold text-slate-950' : 'text-slate-200 hover:bg-slate-800'}`}>{name}</button>)}</div>}
        <Length key={`${tab} ${chosen}`} value={Math.min(seconds, most)} least={least} most={Math.max(most, least + 0.1)} disabled={busy} onDone={onLength} />
        {note && <p className="text-xs leading-snug text-amber-200">{note}</p>}
      </div>
      <div className="px-4 pb-3 overflow-y-auto min-h-0 flex-1 space-y-3">
        {groups.map(([name, list], i) => (
          <div key={name}><p className="mb-1.5 text-xs font-bold text-slate-400">{name}</p><div className="grid grid-cols-5 lg:grid-cols-4 gap-1.5">{i === 0 && tile(['', 'None'])}{list.map(tile)}</div></div>
        ))}
      </div>
      <div className="p-3 border-t border-slate-700 flex flex-wrap gap-2 shrink-0">{children(small)}</div>
    </section>
  );
}
