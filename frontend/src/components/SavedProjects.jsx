/**
 * REELIX — earlier projects on the upload page. The list is the uploads folder itself: a project is shown as long as its
 * video is still there, and disappears when the files are deleted.
 */

import { useEffect, useState } from 'react';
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

export default function SavedProjects({ online, clients, onOpen }) {
  const [list, setList] = useState([]);
  useEffect(() => {
    if (!online) return undefined;
    const load = () => apiFetch('/api/projects').then((r) => (r.ok ? r.json() : [])).then(setList).catch(() => {});
    load();
    window.addEventListener('focus', load); // files may have been deleted in the folder meanwhile
    return () => window.removeEventListener('focus', load);
  }, [online]);

  const [asking, setAsking] = useState(null); // the project that would be deleted
  const [note, setNote] = useState('');
  const remove = async (p) => {
    setAsking(null);
    try {
      const res = await apiFetch(`/api/projects/${p.id}/delete`, { method: 'POST' });
      if (!res.ok) throw new Error();
      setList((l) => l.filter((x) => x.id !== p.id));
      setNote(`${p.name} was deleted.`);
    } catch { setNote(`${p.name} could not be deleted. Try again in a moment.`); }
  };
  const total = list.reduce((n, p) => n + p.size, 0) / 1e9;

  if (!list.length) return null;
  return (
    <section aria-label="Your projects" className="w-full lg:w-[340px] lg:shrink-0 panel-3d rounded-[28px] p-4 sm:p-5">
      <h2 className="text-lg font-black text-slate-50">Your projects</h2>
      <p className="text-sm text-slate-400 mt-0.5">Open one to continue. Together they take {total.toFixed(1)} GB.</p>
      {note && <p role="status" className="mt-2 text-xs font-semibold text-emerald-200">{note}</p>}
      <ul className="mt-4 space-y-2.5 lg:max-h-[66vh] lg:overflow-y-auto lg:-mx-2 lg:px-2 py-1">
        {list.map((p) => (
          <li key={p.id} className="relative group">
            <button type="button" onClick={() => onOpen(p)} data-project={p.id}
              className="tilt w-full flex items-center gap-3 p-2 rounded-2xl text-left border border-slate-700 bg-slate-950/60 hover:border-tangerine cursor-pointer">
              <img src={resolveMediaUrl(`/api/projects/${p.id}/thumb?v=${p.revision}`)} alt="" loading="lazy" className="w-14 h-20 rounded-xl object-cover bg-slate-800 shrink-0" onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} />
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-slate-100 truncate">{p.name}</span>
                <span className="block text-xs text-slate-300 mt-0.5 truncate">{[clients.find((c) => c.id === p.client)?.name || 'Subtitles', clock(p.duration)].join(', ')}</span>
                <span className="block text-xs text-slate-400 mt-0.5">{when(p.saved)}, {Math.max(1, Math.round(p.size / 1e6))} MB</span>
                {!p.source && <span className="block text-xs text-amber-200 mt-0.5">Original video deleted: clips cannot be changed</span>}
                {!p.cut && <span className="block text-xs text-slate-400 mt-0.5">The cut is made again when you open it</span>}
              </span>
            </button>
            {asking === p.id ? (
              <div role="alertdialog" aria-label={`Delete ${p.name}`} className="absolute inset-0 z-10 rounded-2xl bg-slate-950/95 border border-hotpink p-3 flex flex-col justify-center gap-2">
                <p className="text-xs font-semibold text-slate-100">Delete <b>{p.name}</b> and its video for good? This cannot be undone.</p>
                <div className="flex gap-2"><button type="button" onClick={() => remove(p)} className="h-8 px-3 rounded-lg bg-hotpink text-white text-xs font-black cursor-pointer">Delete, free {Math.max(1, Math.round(p.size / 1e6))} MB</button><button type="button" autoFocus onClick={() => setAsking(null)} className="h-8 px-3 rounded-lg bg-slate-800 text-slate-100 text-xs font-bold cursor-pointer">Keep it</button></div>
              </div>
            ) : (
              <button type="button" onClick={() => setAsking(p.id)} aria-label={`Delete ${p.name}`} title="Delete this project" className="absolute right-2 top-2 w-8 h-8 rounded-lg flex items-center justify-center text-slate-400 hover:text-white hover:bg-hotpink/80 lg:opacity-0 lg:group-hover:opacity-100 focus-visible:opacity-100 cursor-pointer">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13" /></svg>
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
