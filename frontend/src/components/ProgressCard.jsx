/** A running job: the film helix lights up with the real progress, the steps say in plain words where it is. */
import { useEffect, useRef, useState } from 'react';
import FilmScene from './FilmScene';
import NotifyHint from './NotifyHint';

export function moodOf(stage = '') {
  if (/upload|waking/i.test(stage)) return 'upload';
  if (/title|caption|spelling/i.test(stage) && !/burn/i.test(stage)) return 'titles';
  if (/preview|person|draw|burn|behind|roto|open/i.test(stage)) return 'preview';
  if (/cut|silence|clip/i.test(stage)) return 'cut';
  if (/transcrib|listen|reading/i.test(stage)) return 'listen';
  return 'upload';
}

const STEPS = { upload: 'Upload', listen: 'Listen', titles: 'Write', cut: 'Cut', preview: 'Preview' };
const ORDER = Object.keys(STEPS);

/** Uploading, making and previewing each count 0…100% on the server; here they are one way from start to end. */
function overall(stage, progress, last) {
  const mood = moodOf(stage);
  if (mood === 'upload') return /upload/i.test(stage) ? progress * 0.15 : 0;
  if (mood === 'preview') return 0.85 + progress * 0.15;
  return 0.15 + progress * (last === 'preview' ? 0.7 : 0.85);
}

export default function ProgressCard({ title, stage, progress = 0, onCancel, steps = null, compact = false }) {
  const [seconds, setSeconds] = useState(0);
  const [popped, setPopped] = useState(0);
  const most = useRef(0);
  useEffect(() => {
    const started = Date.now();
    const t = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 500);
    return () => clearInterval(t);
  }, []);
  const last = steps === 'client' ? 'preview' : 'cut';
  most.current = steps ? Math.max(most.current, overall(stage || '', progress, last)) : progress;
  const pct = Math.min(100, Math.round(most.current * 100));
  const mood = moodOf(stage || (steps ? 'upload' : 'open'));
  const list = ORDER.slice(0, ORDER.indexOf(last) + 1);
  const at = list.indexOf(mood);
  const clock = seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;

  return (
    <div role="status" aria-live="polite" className="py-2">
      <div className={`relative ${compact ? 'h-52' : 'h-[clamp(230px,44vh,430px)]'} rounded-3xl overflow-hidden bg-[radial-gradient(80%_110%_at_50%_10%,#3b1626,#120a0f_72%)]`}>
        <FilmScene mood={mood} progress={most.current} energy={0.1} onPop={() => setPopped((n) => n + 1)} className="absolute inset-0" />
        <p className="absolute left-3 top-3 px-3 py-1 rounded-full bg-slate-950/70 text-xs font-semibold text-slate-200 pointer-events-none">{popped ? `${popped} frame${popped > 1 ? 's' : ''} popped` : 'Spin it, or tap the frames'}</p>
      </div>
      <div className="mt-4 flex items-end justify-between gap-4">
        <div className="min-w-0">
          <div className="text-lg font-black text-slate-50 truncate">{title}</div>
          <div className="text-sm text-marigold mt-0.5">{stage || 'Starting'}…</div>
        </div>
        <div className="font-display text-4xl font-black tabular-nums text-slate-50 leading-none">{pct}<span className="text-xl text-slate-400">%</span></div>
      </div>
      <div className="mt-3 h-3 rounded-full bg-slate-950 border border-slate-700 overflow-hidden" aria-hidden="true">
        <div className="h-full rounded-full bg-[linear-gradient(90deg,#ffc53d,#ff7a1a_45%,#ff3d7f)] shadow-[inset_0_1px_0_rgb(255_255_255/0.5)] transition-[width] duration-500" style={{ width: `${Math.max(2, pct)}%` }} />
      </div>
      {steps && (
        <ol className="mt-3 flex justify-between gap-1 text-xs sm:text-sm font-semibold">
          {list.map((id, i) => (
            <li key={id} aria-current={i === at ? 'step' : undefined} className={`flex items-center gap-1.5 ${i < at ? 'text-emerald-300' : i === at ? 'text-slate-50' : 'text-slate-500'}`}>
              <span aria-hidden="true" className={`w-5 h-5 rounded-full grid place-items-center text-[11px] font-black ${i < at ? 'bg-emerald-400 text-slate-950' : i === at ? 'bg-marigold text-slate-950 logo-breathe' : 'border border-slate-600'}`}>{i < at ? '✓' : i + 1}</span>
              <span className={i === at ? '' : 'hidden sm:inline'}>{STEPS[id]}</span>
            </li>
          ))}
        </ol>
      )}
      <div className="mt-4 flex items-center justify-between gap-4">
        <div className="text-sm text-slate-400 tabular-nums">{clock} so far</div>
        {onCancel && (
          <button type="button" onClick={onCancel}
            className="px-5 py-2 rounded-xl border border-slate-600 bg-slate-800 hover:bg-hotpink/20 hover:border-hotpink/70 text-sm font-bold text-slate-100 cursor-pointer">
            Cancel
          </button>
        )}
      </div>
      {onCancel && <div className="mt-3"><NotifyHint /></div>}
    </div>
  );
}
