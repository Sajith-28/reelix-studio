/**
 * REELIX — earlier projects on the upload page. The list is the uploads folder itself: a project is shown as long as its
 * video is still there, and disappears when the files are deleted.
 */

import { useEffect, useRef, useState } from 'react';
import { apiFetch, resolveMediaUrl } from '../lib/api';

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}`;

function when(seconds) {
  const d = new Date(seconds * 1000);
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86400000);
  if (days === 0) return `Today, ${time}`;
  if (days === 1) return `Yesterday, ${time}`;
  return `${d.toLocaleDateString([], { day: 'numeric', month: 'short', year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' })}, ${time}`;
}

export default function SavedProjects({ online, clients, onOpen, onCount }) {
  const [list, setList] = useState([]);
  const count = useRef(onCount);
  useEffect(() => { count.current = onCount; });
  useEffect(() => {
    if (!online) return undefined;
    const load = () => apiFetch('/api/projects').then((r) => (r.ok ? r.json() : [])).then((found) => { setList(found); count.current(found.length); }).catch(() => {});
    load();
    window.addEventListener('focus', load); // files may have been deleted in the folder meanwhile
    return () => window.removeEventListener('focus', load);
  }, [online]);

  if (!list.length) return null;
  return (
    <section aria-label="Your projects" className="w-full max-w-xl lg:w-96 lg:shrink-0 bg-slate-900/90 border border-slate-800/90 rounded-3xl p-5">
      <h2 className="text-lg font-bold text-white">Your projects</h2>
      <p className="text-sm text-slate-400 mt-0.5">Open one to continue where you stopped.</p>
      <ul className="mt-4 space-y-2 lg:max-h-[620px] overflow-y-auto pr-1">
        {list.map((p) => (
          <li key={p.id}>
            <button type="button" onClick={() => onOpen(p)} data-project={p.id}
              className="w-full flex items-center gap-3 p-2 rounded-xl text-left border border-slate-800 bg-slate-950/60 hover:border-emerald-500/60 hover:bg-slate-950 cursor-pointer focus:outline-none focus-visible:border-emerald-400">
              <img src={resolveMediaUrl(`/api/projects/${p.id}/thumb?v=${p.revision}`)} alt="" loading="lazy" className="w-14 h-20 rounded-lg object-cover bg-slate-800 shrink-0" onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} />
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-slate-100 truncate">{p.name}</span>
                <span className="block text-xs text-slate-300 mt-0.5 truncate">{[clients.find((c) => c.id === p.client)?.name || 'Subtitles', clock(p.duration)].join(', ')}</span>
                <span className="block text-xs text-slate-400 mt-0.5">{when(p.saved)}, {Math.max(1, Math.round(p.size / 1e6))} MB</span>
                {!p.source && <span className="block text-xs text-amber-200 mt-0.5">Original video deleted: clips cannot be changed</span>}
                {!p.cut && <span className="block text-xs text-slate-400 mt-0.5">The cut is made again when you open it</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
