/** REELIX — the window that adds a photo or a video at the playhead: from this device, from the free library, made by AI, or used before. */
import { useEffect, useRef, useState } from 'react';
import { apiFetch, runJob, sendFile } from '../lib/api';
import { isMoving, pictureUrl, PLACES, sendPicture } from '../lib/inserts';
import { clock } from '../lib/timeline';

const TABS = [['device', 'From this device'], ['search', 'Free photos and videos'], ['ai', 'Create with AI'], ['before', 'Used before']];
const field = 'w-full h-11 px-4 rounded-xl bg-slate-950 border border-slate-600 text-sm text-slate-50 focus:outline-none focus:border-emerald-400';

export default function AddMedia({ project, time, spoken = '', replacing = false, line = false, target = '', place: firstPlace, onAdd, onClose }) {
  const [tab, setTab] = useState('device');
  const [place, setPlace] = useState(firstPlace);
  const [busy, setBusy] = useState(null); // what is being done
  const [error, setError] = useState(null);
  const [words, setWords] = useState('');
  const [kind, setKind] = useState('photos');
  const [found, setFound] = useState(null);
  const [scene, setScene] = useState('');
  const [ready, setReady] = useState({});
  const [before, setBefore] = useState(null);
  const [over, setOver] = useState(false);
  const box = useRef(null);
  const alive = useRef(true);
  // On the main line a clip has a moment, over the video it has a place
  const places = line ? [['here', `At the playhead, ${clock(time)}`], ['start', 'At the start'], ['end', 'At the end']] : PLACES.filter(([id]) => project.client || id !== 'band');
  const stopping = useRef(null);

  useEffect(() => { alive.current = true; return () => { alive.current = false; stopping.current?.abort(); }; }, []);
  useEffect(() => { apiFetch('/api/pictures/sources').then((r) => (r.ok ? r.json() : {})).then(setReady).catch(() => {}); }, []);
  useEffect(() => {
    if (tab !== 'before' || before) return;
    apiFetch(`/api/pictures/${project.job_id}/list?client=${project.client || ''}`).then((r) => (r.ok ? r.json() : [])).then(setBefore).catch(() => setBefore([]));
  }, [tab, before, project.job_id, project.client]);
  useEffect(() => {
    box.current?.focus();
    const key = (e) => { if (e.key === 'Escape') { e.stopImmediatePropagation(); onClose(); } else if (e.target === document.body || box.current?.contains(e.target)) e.stopPropagation(); };
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const work = async (what, how) => {
    if (busy) return;
    setBusy(what);
    setError(null);
    try {
      const got = await how();
      if (got && alive.current) onAdd(got, place);
    } catch (err) {
      if (alive.current && err.name !== 'AbortError') setError(err.message);
    } finally {
      if (alive.current) setBusy(null);
    }
  };
  const upload = (files) => files.length > 0 && work('Uploading', async () => {
    const { signal } = stopping.current = new AbortController();
    const list = line ? [...files] : [files[0]];
    const told = (file, i) => (j) => alive.current && setBusy(`Uploading ${file.name}${list.length > 1 ? `, ${i + 1} of ${list.length}` : ''}: ${Math.round(j.progress * 100)}%`);
    if (!line) return sendPicture(project, list[0], told(list[0], 0), signal);
    const sent = [];
    for (const [i, file] of list.entries()) sent.push(await sendFile(file, told(file, i), signal));
    return sent;
  });
  const search = (q = words, k = kind) => {
    if (!q.trim()) return;
    work('Searching', async () => {
      const res = await apiFetch(`/api/pictures/search?q=${encodeURIComponent(q)}&kind=${k}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'The search did not work. Try again.');
      if (alive.current) setFound(data);
    });
  };
  const idea = () => work('Thinking of a picture', async () => {
    const res = await apiFetch('/api/pictures/idea', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: spoken }) });
    const q = (await res.json().catch(() => ({}))).search;
    if (!q) throw new Error('No idea came back. Type what you want to see.');
    if (!alive.current) return;
    setWords(q);
    const list = await apiFetch(`/api/pictures/search?q=${encodeURIComponent(q)}&kind=${kind}`).then((r) => (r.ok ? r.json() : []));
    if (alive.current) setFound(list);
  });
  const take = (body, what) => work(what, () => runJob('/api/pictures/take', { job_id: project.job_id, client: project.client || '', topic: words, ...body }, () => {}).then((r) => ({ ...r, topic: words })));
  const again = (file) => work('Adding it', async () => {
    const res = await apiFetch(`/api/pictures/${project.job_id}/facts/${encodeURIComponent(file)}?client=${project.client || ''}`);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || 'That file is not there any more.');
    return data;
  });

  return (
    <div className="fixed inset-0 z-[80] bg-slate-950/75 flex items-end sm:items-center justify-center sm:p-4" onPointerDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label={replacing ? 'Change this picture' : line ? 'Add media to the main video' : 'Add an overlay'} className="panel-3d w-full max-w-3xl max-h-[88dvh] rounded-t-3xl sm:rounded-3xl flex flex-col overflow-hidden outline-none">
        <div className="px-5 pt-4 pb-3 flex items-start gap-3">
          <div className="flex-1 min-w-0">
            <h2 className="font-display text-xl font-black text-slate-50">{replacing ? 'Change this picture' : line ? 'Add media to the main video' : target ? `Add to ${target}` : 'Add an overlay'}</h2>
            <p className="text-sm text-slate-300">{replacing ? 'It keeps its place and its time.' : line ? 'Your video gets longer. You can drag the clip to another place afterwards.' : `It lies over the main video from ${clock(time)} on. You can move it afterwards.`}</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="w-9 h-9 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold cursor-pointer">✕</button>
        </div>
        {!replacing && (
          <div className="px-5 pb-3 flex flex-wrap items-center gap-1.5" role="group" aria-label="Where it goes">
            <span className="text-xs font-bold text-slate-400 mr-1">Where</span>
            {places.map(([id, name]) => <button key={id} type="button" aria-pressed={place === id} onClick={() => setPlace(id)} className={`h-8 px-3 rounded-full text-xs font-bold cursor-pointer ${place === id ? 'bg-emerald-400 text-slate-950' : 'bg-slate-800 text-slate-200 hover:bg-slate-700'}`}>{name}</button>)}
          </div>
        )}
        <div className="px-5 flex gap-1 overflow-x-auto border-b border-slate-700 shrink-0" role="tablist">
          {TABS.map(([id, name]) => <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => { setTab(id); setError(null); }} className={`px-3 py-2.5 text-sm font-bold whitespace-nowrap border-b-[3px] cursor-pointer ${tab === id ? 'border-marigold text-marigold' : 'border-transparent text-slate-300 hover:text-white'}`}>{name}</button>)}
        </div>

        <div className="p-5 overflow-y-auto min-h-64 flex-1">
          {error && <p role="alert" className="mb-3 px-3 py-2 rounded-xl bg-amber-500/15 border border-marigold/50 text-sm text-amber-100">{error}</p>}
          {tab === 'device' && (
            <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}
              className={`h-56 rounded-3xl border-2 border-dashed flex flex-col items-center justify-center gap-3 text-center px-4 cursor-pointer ${over ? 'border-marigold bg-marigold/10' : 'border-slate-600 hover:border-slate-400'}`}>
              <span className="btn-film px-6 py-3 rounded-2xl font-black text-base">{line ? 'Choose videos or photos' : 'Choose a photo or video'}</span>
              <span className="text-sm text-slate-300">or drop {line ? 'them' : 'it'} here. MP4, MOV, JPG, PNG or WEBP, as large as you like.</span>
              <input type="file" accept="image/*,video/*" multiple={line} className="sr-only" disabled={Boolean(busy)} onChange={(e) => { upload([...e.target.files]); e.target.value = ''; }} />
            </label>
          )}
          {tab === 'search' && (
            <>
              <form onSubmit={(e) => { e.preventDefault(); search(); }} className="flex gap-2 max-sm:flex-wrap">
                <input className={field} value={words} onChange={(e) => setWords(e.target.value)} placeholder="Search in English: happy customer, laptop, music" aria-label="What to search for" />
                <button type="submit" disabled={Boolean(busy) || !words.trim()} className="btn-film h-11 px-5 rounded-xl font-black text-sm disabled:opacity-50">Search</button>
              </form>
              <div className="my-3 flex flex-wrap items-center gap-1.5">
                {[['photos', 'Photos'], ['videos', 'Videos']].map(([id, name]) => <button key={id} type="button" aria-pressed={kind === id} onClick={() => { setKind(id); setFound(null); search(words, id); }} className={`h-8 px-3 rounded-full text-xs font-bold cursor-pointer ${kind === id ? 'bg-slate-100 text-slate-950' : 'bg-slate-800 text-slate-200 hover:bg-slate-700'}`}>{name}</button>)}
                {spoken && <button type="button" disabled={Boolean(busy)} onClick={idea} title={spoken} className="h-8 px-3 rounded-full text-xs font-bold bg-ultra/25 text-[#e6daff] border border-ultra/60 hover:bg-ultra/40 cursor-pointer disabled:opacity-50">Suggest from what is said here</button>}
              </div>
              {found && !found.length && !busy && <p className="py-10 text-center text-sm text-slate-300">Nothing was found. Try simpler English words.</p>}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {(found || []).map((o) => (
                  <button key={o.link} type="button" disabled={Boolean(busy)} onClick={() => take({ link: o.link, kind: o.kind, credit: o.credit, thumb: o.kind === 'photos' ? o.thumb : '' }, 'Downloading')} title={o.credit} className="relative aspect-[4/3] rounded-xl overflow-hidden bg-slate-800 border-2 border-transparent hover:border-marigold cursor-pointer disabled:cursor-wait">
                    <img src={o.thumb} alt={`${words}, ${o.kind === 'videos' ? 'video' : 'photo'}`} loading="lazy" className="w-full h-full object-cover" />
                    {o.kind === 'videos' && <span className="absolute left-1.5 bottom-1.5 w-6 h-6 rounded-full bg-slate-950/80 text-white flex items-center justify-center text-[10px]">▶</span>}
                  </button>
                ))}
              </div>
              {found?.length > 0 && <p className="mt-3 text-xs text-slate-400">Free pictures from Pixabay{kind === 'videos' ? ' and Pexels' : ''}.</p>}
            </>
          )}
          {tab === 'ai' && (ready.generate ? (
            <form onSubmit={(e) => { e.preventDefault(); take({ scene, topic: scene.split(/\s+/).slice(0, 4).join(' ') }, 'Creating your picture'); }} className="space-y-3">
              <textarea rows={4} value={scene} onChange={(e) => setScene(e.target.value)} aria-label="What the picture should show" placeholder="A happy customer holding a new laptop in a small shop" className={`${field} !h-auto py-3 resize-none`} />
              <button type="submit" disabled={Boolean(busy) || scene.trim().length < 4} className="btn-film h-11 px-6 rounded-xl font-black text-sm disabled:opacity-50">Create the picture</button>
            </form>
          ) : (
            <div className="py-8 text-center space-y-3">
              <p className="text-base font-bold text-slate-100">Creating pictures needs a free Cloudflare key</p>
              <p className="text-sm text-slate-300 max-w-md mx-auto">Add CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN to the .env file. Until then the free photos and videos work without anything else.</p>
              <button type="button" onClick={() => setTab('search')} className="h-10 px-5 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-bold text-slate-100 cursor-pointer">Search free photos</button>
            </div>
          ))}
          {tab === 'before' && (before && !before.length ? <p className="py-10 text-center text-sm text-slate-300">Pictures you add will be kept here, so you can use them again.</p> : (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {(before || []).map((m) => (
                <button key={m.file} type="button" disabled={Boolean(busy)} onClick={() => again(m.file)} title={m.tags.join(', ') || m.file} className="relative aspect-[4/3] rounded-xl overflow-hidden bg-slate-800 border-2 border-transparent hover:border-marigold cursor-pointer">
                  {isMoving(m.file) ? <video src={`${pictureUrl(project, m.file)}#t=0.5`} crossOrigin="anonymous" muted playsInline preload="metadata" className="w-full h-full object-cover" /> : <img src={pictureUrl(project, m.file)} crossOrigin="anonymous" alt={m.tags.join(', ') || m.file} loading="lazy" className="w-full h-full object-cover" />}
                </button>
              ))}
            </div>
          ))}
        </div>
        {busy && <p role="status" className="px-5 py-3 border-t border-slate-700 text-sm font-bold text-marigold flex items-center gap-2"><span className="w-4 h-4 rounded-full border-2 border-marigold border-t-transparent animate-spin" /><span className="flex-1 truncate">{busy}…</span>{busy.startsWith('Uploading') && <button type="button" onClick={() => stopping.current?.abort()} className="h-8 px-3 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-bold text-slate-100 cursor-pointer">Cancel</button>}</p>}
      </div>
    </div>
  );
}
