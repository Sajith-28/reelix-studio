/** Real progress of a backend job: stage text, bar and elapsed time. */
import { useEffect, useState } from 'react';

export default function ProgressCard({ title, stage, progress = 0 }) {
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
      <div className="text-xs text-slate-400 tabular-nums">{seconds}s elapsed</div>
    </div>
  );
}
