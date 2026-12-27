/** Real progress of a backend job: stage text, bar and elapsed time. */
import { useEffect, useState } from 'react';
import NotifyHint from './NotifyHint';

export default function ProgressCard({ title, stage, progress = 0, onCancel }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const t = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 500);
    return () => clearInterval(t);
  }, []);
  const pct = Math.round(progress * 100);
  return (
    <div className="py-6 px-2 space-y-4" role="status" aria-live="polite">
      <div className="flex items-end justify-between gap-4">
        <div className="min-w-0">
          <div className="text-base font-bold text-slate-100 truncate">{title}</div>
          <div className="text-sm text-emerald-300 mt-1">{stage || 'Starting'}…</div>
        </div>
        <div className="text-3xl font-black tabular-nums text-slate-100">{pct}%</div>
      </div>
      <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
        <div className="h-full bg-emerald-400 rounded-full transition-[width] duration-300" style={{ width: `${Math.max(2, pct)}%` }} />
      </div>
      <div className="flex items-center justify-between gap-4">
        <div className="text-xs text-slate-400 tabular-nums">{seconds}s elapsed</div>
        {onCancel && (
          <button type="button" onClick={onCancel}
            className="px-4 py-2 rounded-lg border border-slate-600 bg-slate-800 hover:bg-rose-500/20 hover:border-rose-400/60 hover:text-rose-200 text-sm font-semibold text-slate-200 cursor-pointer focus:outline-none focus-visible:border-rose-300">
            Cancel
          </button>
        )}
      </div>
      {onCancel && <NotifyHint />}
    </div>
  );
}
