/** REELIX — how many more videos can be made today, in words. backend/services/usage.py does the counting. */
import { useEffect, useState } from 'react';
import { apiFetch } from '../lib/api';

const at = (ms) => {
  const d = new Date(ms);
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? `today at ${time}` : `tomorrow at ${time}`;
};
const several = (n) => `${n} more video${n === 1 ? '' : 's'}`;

export default function VideosLeft({ online }) {
  const [left, setLeft] = useState(null);
  useEffect(() => {
    if (!online) return undefined;
    let here = true;
    const look = () => apiFetch('/api/left').then((r) => (r.ok ? r.json() : null)).then((d) => { if (here) setLeft(d?.resets ? d : null); }).catch(() => {});
    look();
    const again = () => { if (!document.hidden) look(); };
    document.addEventListener('visibilitychange', again);
    return () => { here = false; document.removeEventListener('visibilitychange', again); };
  }, [online]);
  if (!left) return null;
  const { videos, best, made, resets, bound, cloud } = left;
  const share = videos / Math.max(1, videos + made);
  const [title, note] = bound === 'cloud'
    ? videos ? [`About ${several(videos)} today`, 'These are for the rest of the month, not for each day: then the free cloud time is used up.'] : ['The free cloud time of this month is used up', 'Until it starts again, videos get simple subtitles in 720p. Nothing is charged.']
    : videos ? [`About ${several(videos)} today`, `The count starts again ${at(resets)}.`] : ['The best AI is used up for today', `You can still make videos: a simpler AI checks them, so look over the cuts. The best AI is back ${at(resets)}.`];
  const tone = videos > 5 ? ['bg-emerald-400', 'border-emerald-500/40'] : videos ? ['bg-marigold', 'border-marigold/60'] : ['bg-hotpink', 'border-hotpink/60'];
  return (
    <section data-left aria-label="Videos left" className={`mb-4 px-4 py-3 rounded-2xl border bg-slate-900/70 ${tone[1]}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5">
        <p className="text-base font-black text-slate-50">{title}</p>
        <p className="text-sm font-semibold text-slate-300 tabular-nums">{made ? `${made} made today` : 'None made yet today'}</p>
      </div>
      <div className="mt-2 h-2 rounded-full bg-slate-800 overflow-hidden" aria-hidden="true"><div className={`h-full rounded-full ${tone[0]}`} style={{ width: `${Math.max(videos ? 4 : 0, Math.round(share * 100))}%` }} /></div>
      <p className="mt-1.5 text-xs leading-relaxed text-slate-300">{note}{bound === 'cloud' && best > 0 ? ` The AI alone would be enough for about ${best} today.` : ''}{bound === 'ai' && cloud ? ` This month's cloud time is enough for about ${cloud.videos}.` : ''}</p>
    </section>
  );
}
