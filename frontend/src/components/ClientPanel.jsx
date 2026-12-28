/**
 * REELIX — titles and pictures of a client edit.
 * Every change shows on the video at once, and the export is drawn from the same plan.
 */

import { useEffect, useState } from 'react';
import { apiFetch, resolveMediaUrl, runJob } from '../lib/api';
import { canEmphasize, canSplit, emphasize, isEmphasized, lineBeside, linesOf, lookOf, piecesOf, singles, splitLine, textOf, retype } from '../lib/clientStage';
import { slotName, slotOf, withFont } from './ClientStage';
import ClipTrimmer from './ClipTrimmer';
import FontMenu from './FontMenu';
import CameraPanel from './CameraPanel';
import LookChoice, { OWN_LOOK } from './LookChoice';

const KINDS = {
  pair: 'Two-line title', accent: 'Lime title', price: 'Price jump', model: 'Model name', specs: 'Specs', best: 'Gold title',
  media: 'Picture', follow: 'Follow button', bye: 'Goodbye',
};
const LAYOUTS = { behind: 'Top, behind', full: 'Full screen', card: 'Place freely' };
const NEW_FILE = { unsure: false, enabled: true, px: 0, py: 0, pz: 1, c0: null, c1: null };
const input = 'w-full bg-slate-950 border border-slate-700 rounded-md px-2 py-1.5 text-sm text-slate-100 focus:outline-none focus:border-emerald-500';

export default function ClientPanel({ project, plan, options, times, selected, onSelect, also = [], onChoose, onMoveWords, onElement, onFontSaved, onPlan, onOptions, onSeek, moments, hand, onHand, onAddMedia }) {
  const [library, setLibrary] = useState([]);
  const [sources, setSources] = useState({});
  const [working, setWorking] = useState(null);
  const [error, setError] = useState(null);
  const base = `/api/clients/${project.client}/library`;

  useEffect(() => {
    apiFetch(base).then((r) => (r.ok ? r.json() : [])).then(setLibrary).catch(() => setLibrary([]));
  }, [base, plan]);
  useEffect(() => {
    apiFetch('/api/pictures/sources').then((r) => (r.ok ? r.json() : {})).then(setSources).catch(() => setSources({}));
  }, []);
  const [open, part] = (selected || '').split('/');
  const [more, setMore] = useState(false); // choosing more words without a Shift key
  useEffect(() => { if (!selected) setMore(false); }, [selected]);
  const chosen = [selected, ...also].filter((id) => id?.startsWith(`${open}/`)).map((id) => id.split('/')[1]); // words or lines of the open title
  /** Shift + click adds a word of the same title, or takes it out again. */
  const pickWord = (e, line, key, add) => {
    const x = !e.split?.includes(line) && key.includes('.') ? { ...e, ...splitLine(e, line) } : e;
    if (x !== e) onElement(e.id, { split: x.split, parts: x.parts });
    const words = e.id === open && part !== undefined ? [...new Set(chosen.flatMap((k) => (k.includes('.') ? [k] : piecesOf(x, k))))] : [];
    if (add && words.length) onChoose((words.includes(key) && words.length > 1 ? words.filter((k) => k !== key) : [...new Set([...words, key])]).map((k) => `${e.id}/${k}`));
    else onSelect(`${e.id}/${!add && !also.length && part === key ? line : key}`);
  };
  const setOpen = onSelect;
  const [fontFor, setFontFor] = useState(null); // "e4/top" while its font list is open

  // Something picked on the video is brought into view here
  useEffect(() => { if (open) document.getElementById(`title-${open}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }, [open]);
  const change = onElement;
  const time = (id) => times.find((t) => t.id === id);
  /** All means all: a title with a style or a font of its own takes the new one as well. Ctrl + Z brings them back. */
  const allWear = (look) => {
    onOptions({ ...options, look: look || OWN_LOOK });
    if (plan.some((e) => e.look || Object.values(e.parts || {}).some((q) => q?.font))) {
      onPlan(plan.map((e) => (e.type === 'media' ? e : { ...e, look: null, ...(e.parts ? { parts: Object.fromEntries(Object.entries(e.parts).map(([k, q]) => [k, { ...q, font: null }])) } : {}) })));
    }
  };

  const send = async (id, path, options_) => {
    setWorking(id);
    setError(null);
    try {
      const res = await apiFetch(path, options_);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'That did not work.');
      change(id, { ...NEW_FILE, file: data.file, source: 'own' });
    } catch (err) {
      setError(err.message);
    } finally {
      setWorking(null);
    }
  };
  const upload = (e, file) => {
    const form = new FormData();
    form.append('file', file);
    form.append('tags', e.query || '');
    form.append('layout', e.layout);
    send(e.id, base, { method: 'POST', body: form });
  };
  // Real footage, a generated picture or a free photo, chosen for what the sentence means.
  const find = async (e, source) => {
    setWorking(e.id);
    setError(null);
    try {
      const got = await runJob(`/api/clients/${project.client}/picture`, { topic: e.query, search: e.search || '', scene: e.scene || '', meaning: e.meaning || '', source });
      change(e.id, { ...NEW_FILE, file: got.file, source: got.source, unsure: !got.checked });
    } catch (err) {
      setError(err.message);
    } finally {
      setWorking(null);
    }
  };
  // New elements start on the word under the playhead.
  const add = (type) => {
    const words = (project.transcript || []).filter((w) => !w.cut);
    const now = onSeek();
    const at = words.reduce((best, w, i) => (Math.abs(w.at - now) < Math.abs(words[best].at - now) ? i : best), 0);
    const id = `n${Date.now()}`;
    const span = { w0: words[at]?.i ?? 0, w1: words[Math.min(words.length - 1, at + 3)]?.i ?? 0, enabled: true, id };
    onPlan([...plan, type === 'model' ? { ...span, type, text: 'M1 Air', behind: options.spec_style === 'gold' } : type === 'media' ? { ...span, type, layout: 'behind', query: '', scene: '', file: null } : { ...span, type, top: 'Top', bottom: 'Bottom' }]);
    setOpen(id);
  };

  const sorted = [...plan].sort((a, b) => a.w0 - b.w0);
  const missing = plan.filter((e) => e.type === 'media' && e.enabled !== false && !e.file).length;

  return (
    <aside className="w-80 xl:w-96 bg-slate-900 border-l border-slate-800 flex flex-col shrink-0 overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-800">
        <h2 className="text-base font-bold text-slate-100">{project.clientName} style</h2>
        <p className="text-xs text-slate-400 mt-0.5">{plan.filter((e) => e.enabled !== false).length} titles and pictures</p>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-2">
        <details className="rounded-xl border border-slate-700 bg-slate-950/40" open>
          <summary className="px-3 py-2.5 text-sm font-bold text-slate-100 cursor-pointer">Title style for all titles</summary>
          <div className="px-2.5 pb-2.5 max-h-72 overflow-y-auto">
            <LookChoice client={project.client} value={options.look} onChange={allWear} label="Title style for all titles" />
          </div>
        </details>
        <CameraPanel moments={moments} options={options} onOptions={onOptions} onSeek={onSeek} hand={hand} onHand={onHand} />
        {error && <p role="alert" className="text-xs text-amber-200 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">{error}</p>}
        {missing > 0 && <p className="text-xs text-amber-200">{missing} picture{missing > 1 ? 's' : ''} still empty. Empty pictures are left out.</p>}
        {sorted.map((e) => {
          const t = time(e.id);
          const on = e.enabled !== false;
          const label = e.type === 'media' ? e.query || 'Choose a picture' : e.type === 'specs' ? e.lines.map((l) => l.text).join(', ')
            : e.type === 'follow' ? 'FOLLOW' : e.text || [e.top, e.bottom].filter(Boolean).join(' ');
          return (
            <div key={e.id} id={`title-${e.id}`} className={`rounded-xl border ${open === e.id ? 'border-emerald-500/60 bg-slate-950/60' : 'border-slate-800 bg-slate-950/40'} ${on ? '' : 'opacity-50'}`}>
              <div className="flex items-center gap-2 p-2.5">
                <input type="checkbox" className="accent-emerald-400" checked={on} aria-label={`Show ${label}`} onChange={(ev) => change(e.id, { enabled: ev.target.checked })} />
                <button className="flex-1 min-w-0 text-left cursor-pointer" aria-expanded={open === e.id}
                  onClick={() => { setOpen(open === e.id ? null : e.id); if (t) onSeek(Math.min(t.start + 0.6, (t.start + t.end) / 2)); }}>
                  <span className="block text-sm font-semibold text-slate-100 truncate">{label}</span>
                  <span className="block text-xs text-slate-400">{KINDS[e.type]}{e.type === 'media' ? `, ${LAYOUTS[e.layout].toLowerCase()}` : ''}{e.type === 'media' && !e.file ? ', empty' : ''}{e.unsure && <b className="text-amber-300"> · check the picture</b>}{e.check && <b className="text-amber-300"> · check the numbers</b>}</span>
                </button>
                <span className="text-xs tabular-nums text-slate-400">{t ? `${t.start.toFixed(1)}s` : times.length || !on ? 'off' : '…'}</span>
              </div>
              {open === e.id && (
                <div className="px-3 pb-3 space-y-2.5">
                  {e.type !== 'media' && linesOf(e).map((line, n) => {
                    const several = canSplit(e, line);
                    const keys = piecesOf(e, line);
                    const look = lookOf(e, options);
                    const mine = part === line ? line : keys.includes(part) ? part : null; // the line or the word that is picked
                    const id = `${e.id}/${mine}`;
                    const q = e.parts?.[mine === line && keys.length > 1 ? keys[0] : mine] || {};
                    return (
                      <div key={line} className={`rounded-xl p-2 border ${mine ? 'border-sky-400/60 bg-sky-500/10' : 'border-slate-700 bg-slate-950/40'}`}>
                        <label className="block text-xs text-slate-400">{linesOf(e).length > 1 ? `Line ${n + 1}` : 'Text'}
                          <input className={input} value={textOf(e, line)} maxLength={24} onFocus={() => (linesOf(e).length > 1 || several) && onSelect(`${e.id}/${line}`)}
                            onChange={(ev) => change(e.id, retype(e, line, ev.target.value))} />
                        </label>
                        <div className="flex flex-wrap items-center gap-1.5 mt-2">
                          {several && textOf(e, line).trim().split(/\s+/).map((word, i) => {
                            const key = `${line}.${i}`;
                            const on = chosen.includes(key);
                            return (
                              <button key={key} type="button" data-word={key} aria-pressed={on} title={`Change only "${word}". Shift + click chooses more words`}
                                onClick={(ev) => pickWord(e, line, key, ev.shiftKey || ev.ctrlKey || ev.metaKey || more)}
                                className={`max-w-full truncate px-2.5 h-8 rounded-lg text-sm font-bold border cursor-pointer ${on ? 'bg-sky-400 border-sky-300 text-slate-950' : 'bg-slate-800 border-slate-600 text-slate-100 hover:border-sky-400'}`}>{canEmphasize(e) && isEmphasized(e, key, look) ? <span className={on ? '' : 'text-marigold'}>✦ </span> : null}{word}</button>
                            );
                          })}
                          <button type="button" aria-expanded={Boolean(mine) && fontFor === id} onClick={() => { const at = mine || line; if (!mine) onSelect(`${e.id}/${at}`); setFontFor(fontFor === `${e.id}/${at}` ? null : `${e.id}/${at}`); }}
                            className={`ml-auto px-2.5 h-8 rounded-lg text-xs font-bold border cursor-pointer ${mine && fontFor === id ? 'border-sky-400 text-sky-200' : 'border-slate-600 text-slate-100 hover:border-slate-400'}`}>
                            {mine && chosen.length > 1 ? 'Font of these words' : mine && mine !== line ? 'Font of this word' : several ? 'Font of the line' : 'Font'}
                          </button>
                        </div>
                        {mine && canEmphasize(e) && textOf(e, line).trim() && (
                          <WordMenu e={e} keys={chosen} line={line} look={look} more={more} onMore={() => setMore((v) => !v)} several={linesOf(e).some((l) => canSplit(e, l))}
                            to={(way) => lineBeside(plan, times, e.id, line, way)} onEmphasize={(on) => change(e.id, emphasize(e, chosen, on, look))} onMove={(way) => onMoveWords(e.id, chosen, way)} />
                        )}
                        {mine && fontFor === id && (
                          <div className="pt-2">
                            <FontMenu client={project.client} clientName={project.clientName} value={q.font || ''} slot={slotOf(e, mine)} slotName={slotName(e)} onSaved={onFontSaved}
                              onPick={(font) => change(e.id, { parts: withFont(e, chosen.length > 1 ? chosen : [mine], font) })} />
                          </div>
                        )}
                        {mine && chosen.length < 2 && keys.includes(mine) && (
                          <div className="pt-2 space-y-2">
                            {mine !== line && (
                              <label className="block text-xs text-slate-400">This word
                                <input className={input} value={textOf(e, mine)} maxLength={24} onChange={(ev) => change(e.id, retype(e, mine, ev.target.value.replace(/\s+/g, '') || '_'))} />
                              </label>
                            )}
                            <Slider label={mine === line ? 'Size of this line' : 'Size of this word'} value={Math.round((q.size || 1) * 100)} min={20} max={400} unit="%" onChange={(v) => change(e.id, { parts: { ...e.parts, [mine]: { ...q, size: v / 100 } } })} />
                            <Slider label={mine === line ? 'Angle of this line' : 'Angle of this word'} value={Math.round(q.rot || 0)} min={-180} max={180} unit="°" onChange={(v) => change(e.id, { parts: { ...e.parts, [mine]: { ...q, rot: v } } })} />
                          </div>
                        )}
                      </div>
                    );
                  })}
                  {e.type !== 'media' && e.type !== 'follow' && linesOf(e).some((l) => canSplit(e, l)) && (
                    <p className="text-xs text-slate-400">Tap a word here or on the video. Drag it on the video to move only that word. Shift + click chooses several. ✦ marks the words in the special style.</p>
                  )}
                  {e.type !== 'media' && e.type !== 'follow' && (
                    <details className="rounded-xl border border-slate-700 bg-slate-950/40">
                      <summary className="px-3 py-2 text-xs font-bold text-slate-200 cursor-pointer">Style of only this title</summary>
                      <div className="px-2 pb-2 max-h-64 overflow-y-auto">
                        <LookChoice client={project.client} value={e.look} inherit label="Style of only this title"
                          onChange={(look) => change(e.id, { look: look || null, ...(e.parts ? { parts: Object.fromEntries(Object.entries(e.parts).map(([k, q]) => [k, { ...q, font: null }])) } : {}) })} />
                      </div>
                    </details>
                  )}
                  {(e.type === 'media' ? e.layout === 'card' : e.type !== 'follow') && (
                    <label className="flex items-center gap-2 text-sm text-slate-200 cursor-pointer">
                      <input type="checkbox" className="accent-emerald-400" checked={Boolean(e.behind)} onChange={(ev) => change(e.id, { behind: ev.target.checked })} />
                      Behind the person
                    </label>
                  )}
                  {e.type === 'media' && (
                    <>
                      <div className="grid grid-cols-3 gap-1.5">
                        {Object.entries(LAYOUTS).map(([k, name]) => (
                          <button key={k} onClick={() => change(e.id, { layout: k, ...(k === 'card' && e.behind === undefined ? { behind: true, cx: 0.5, cy: 0.2 } : {}) })}
                            className={`px-1 py-1.5 rounded-md text-xs font-semibold border cursor-pointer ${e.layout === k ? 'border-emerald-500 text-emerald-300 bg-emerald-500/10' : 'border-slate-700 text-slate-300 hover:border-slate-500'}`}>
                            {name}
                          </button>
                        ))}
                      </div>
                      {e.file && (/\.(mp4|mov|webm|m4v)$/i.test(e.file) ? (
                        <ClipTrimmer key={e.file} src={resolveMediaUrl(`/api/clients/${project.client}/proxy/${encodeURIComponent(e.file)}`)} c0={e.c0} c1={e.c1} spoken={t?.spoken || 2}
                          onChange={(c0, c1) => change(e.id, { c0, c1, t1: null })} />
                      ) : <img src={resolveMediaUrl(`${base}/${encodeURIComponent(e.file)}`)} alt="" className="w-full h-28 object-cover rounded-lg bg-black" />)}
                      {e.file && (
                        <Slider label="Zoom into the picture" value={e.pz || 1} min={1} max={4} step={0.05} unit="×" onChange={(v) => change(e.id, { pz: v })} />
                      )}
                      {e.file && e.layout === 'behind' && <Slider label="Height" value={Math.round((e.h || 0.315) * 100)} min={16} max={60} unit="%" onChange={(v) => change(e.id, { h: v / 100 })} />}
                      {e.file && e.layout === 'card' && <Slider label="Size" value={Math.round((e.cw || 0.76) * 100)} min={20} max={100} unit="%" onChange={(v) => change(e.id, { cw: v / 100 })} />}
                      <label className="block text-xs text-slate-400">Topic
                        <input className={input} value={e.query} placeholder="video editing" onChange={(ev) => change(e.id, { query: ev.target.value })} />
                      </label>
                      <label className="block text-xs text-slate-400">What the picture should show
                        <textarea rows={3} className={`${input} resize-none`} value={e.scene || ''} placeholder="a delighted customer buying a laptop on the spot"
                          onChange={(ev) => change(e.id, { scene: ev.target.value, meaning: ev.target.value, search: '' })} />
                      </label>
                      <div className="grid grid-cols-2 gap-2">
                        {[['video', 'Find real video'], ['generate', 'Generate picture']].map(([k, name]) => (
                          <button key={k} onClick={() => find(e, k)} disabled={!e.query || working === e.id} title={sources[k] ? '' : 'Needs a free key in the .env file'}
                            className="py-2 rounded-lg text-xs font-bold bg-emerald-500 hover:bg-emerald-400 text-slate-950 cursor-pointer disabled:opacity-40">
                            {working === e.id ? 'Working…' : name}
                          </button>
                        ))}
                        <label className="text-center py-2 rounded-lg text-xs font-bold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 cursor-pointer">
                          Use my own
                          <input type="file" accept="image/*,video/*" className="hidden" disabled={working === e.id}
                            onChange={(ev) => ev.target.files?.[0] && upload(e, ev.target.files[0])} />
                        </label>
                        <button onClick={() => find(e, 'photo')} disabled={!e.query || working === e.id}
                          className="py-2 rounded-lg text-xs font-bold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 cursor-pointer disabled:opacity-40">
                          Free photo
                        </button>
                      </div>
                      {library.length > 0 && (
                        <label className="block text-xs text-slate-400">From the library
                          <select className={input} value={e.file || ''} onChange={(ev) => change(e.id, { ...NEW_FILE, file: ev.target.value || null })}>
                            <option value="">None</option>
                            {library.map((m) => <option key={m.file} value={m.file}>{m.tags.join(', ') || m.file}</option>)}
                          </select>
                        </label>
                      )}
                    </>
                  )}
                  {t && (
                    <div className="grid grid-cols-2 gap-2">
                      {[['t0', 'Starts', t.start], ['t1', 'Ends', t.end]].map(([k, name, auto]) => (
                        <label key={k} className="text-xs text-slate-400">{name} (s)
                          <input type="number" step="0.1" min="0" className={input} value={e[k] ?? Math.round(auto * 100) / 100} onChange={(ev) => change(e.id, { [k]: ev.target.value === '' ? null : Number(ev.target.value) })} />
                        </label>
                      ))}
                    </div>
                  )}
                  {e.type !== 'media' && (
                    <Slider label="Size of the whole title" value={Math.round((e.size || 1) * 100)} min={20} max={400} unit="%" onChange={(v) => change(e.id, { size: v / 100 })} />
                  )}
                  {(e.type !== 'media' || e.layout === 'card') && (
                    <Slider label="Angle" value={Math.round(e.rot || 0)} min={-180} max={180} unit="°" onChange={(v) => change(e.id, { rot: v })} />
                  )}
                  {[e.dx, e.dy, e.px, e.py, e.cx, e.cy, e.rot, ...Object.values(e.parts || {}).flatMap((q) => [q.dx, q.dy, q.rot])].some((v) => v) && (
                    <button onClick={() => change(e.id, { dx: 0, dy: 0, px: 0, py: 0, cx: null, cy: null, rot: 0, ...(e.parts ? { parts: Object.fromEntries(Object.entries(e.parts).map(([k, q]) => [k, { font: q.font, size: q.size, em: q.em }])) } : {}) })} className="mr-4 text-xs font-semibold text-slate-300 hover:text-white cursor-pointer">Original position</button>
                  )}
                  <button onClick={() => onPlan(plan.filter((x) => x.id !== e.id))} className="text-xs font-semibold text-rose-300 hover:text-rose-200 cursor-pointer">Delete</button>
                </div>
              )}
            </div>
          );
        })}
        <div className="flex gap-2 pt-1">
          {[['pair', 'Add title'], ['model', 'Add model'], ['media', 'Add picture']].map(([k, name]) => (
            <button key={k} onClick={() => (k === 'media' ? onAddMedia() : add(k))} className="flex-1 py-2 rounded-lg text-xs font-bold text-slate-200 border border-dashed border-slate-600 hover:border-emerald-500 cursor-pointer">{name}</button>
          ))}
        </div>

        <fieldset className="mt-3 pt-3 border-t border-slate-800 space-y-2 text-sm text-slate-200">
          <legend className="sr-only">Look</legend>
          <div className="grid grid-cols-2 gap-2">
            {[['gold', 'Premium look'], ['lime', 'Budget look']].map(([k, name]) => (
              <button key={k} onClick={() => { onOptions({ ...options, spec_style: k, dark_edges: k === 'gold' }); onPlan(plan.map((e) => (e.type === 'model' ? { ...e, behind: k === 'gold' } : e))); }}
                className={`py-2 rounded-lg text-xs font-bold border cursor-pointer ${options.spec_style === k ? 'border-emerald-500 text-emerald-300 bg-emerald-500/10' : 'border-slate-700 text-slate-300'}`}>
                {name}
              </button>
            ))}
          </div>
          {[['grade', 'Colour grade'], ['dark_edges', 'Dark edges'], ['logo', 'Logo'], ['endcard', 'Contact card at the end']].map(([k, name]) => (
            <label key={k} className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" className="accent-emerald-400" checked={options[k] !== false} onChange={(ev) => onOptions({ ...options, [k]: ev.target.checked })} />
              {name}
            </label>
          ))}
          {options.logo !== false && (
            <div className="space-y-1">
              <Slider label="Logo size" value={Math.round((options.logo_w || 0.215) * 100)} min={6} max={90} unit="%" onChange={(v) => onOptions({ ...options, logo_w: v / 100 })} />
              {(options.logo_x != null || options.logo_rot) && (
                <button onClick={() => onOptions({ ...options, logo_x: null, logo_y: null, logo_w: null, logo_rot: 0 })} className="text-xs font-semibold text-slate-300 hover:text-white cursor-pointer">Original logo position</button>
              )}
            </div>
          )}
          <p className="text-xs text-slate-400 leading-relaxed">Click a word on the video to move, resize or turn it. Choose Line or Title under it to take more. Double-click to retype. Hold Ctrl to switch off snapping.</p>
        </fieldset>
      </div>

    </aside>
  );
}

/** For the chosen words of a title: over to the line before or after, and the special style. */
function WordMenu({ e, keys, line, look, more, onMore, several, to, onEmphasize, onMove }) {
  const words = singles(e, keys);
  const on = words.length > 0 && words.every((k) => isEmphasized(e, k, look));
  const oneLine = keys.every((k) => k.split('.')[0] === line);
  const them = words.length > 1 ? 'these words' : 'this word';
  const move = 'h-8 px-1 rounded-lg border border-slate-600 bg-slate-800 text-xs font-bold text-slate-100 hover:border-slate-400 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed';
  const step = (way, name) => {
    const goal = oneLine ? to(way) : null;
    const where = goal?.id === e.id ? 'the other line' : way === 'previous' ? 'the title before' : 'the next title';
    return (
      <button type="button" disabled={!goal} onClick={() => onMove(way)} className={move} data-way={way}
        title={!oneLine ? 'Choose words of one line to move them' : goal ? `Move ${them}, and what stands ${way === 'previous' ? 'before' : 'behind'}, to ${where}` : `There is no title ${way === 'previous' ? 'before' : 'after'} this one`}>{goal?.id === e.id ? (way === 'previous' ? '↑ Line above' : 'Line below ↓') : name}</button>
    );
  };
  return (
    <div data-word-menu role="toolbar" aria-label="The chosen words" className="mt-2 p-1 rounded-xl bg-slate-950 border border-emerald-500/80">
      <div className="grid grid-cols-[1fr_auto_1fr] gap-1">
        {step('previous', '← Previous')}
        <button type="button" aria-pressed={on} onClick={() => onEmphasize(!on)} title={on ? 'Back to the normal style of this title' : `Gives ${them} the special style of this title`}
          className={`h-8 px-2.5 whitespace-nowrap rounded-lg border text-xs font-black cursor-pointer ${on ? 'bg-marigold text-slate-950 border-marigold' : 'bg-slate-800 text-marigold border-marigold/60 hover:bg-marigold/20'}`}>✦ Emphasize</button>
        {step('forward', 'Forward →')}
      </div>
      {several && (
        <button type="button" aria-pressed={more} onClick={onMore} className={`w-full mt-1 py-1 rounded-md text-xs font-semibold cursor-pointer ${more ? 'bg-emerald-500/20 text-emerald-200' : 'text-slate-400 hover:text-slate-200'}`}>
          {more ? 'Click more words, then press here' : words.length > 1 ? `${words.length} words chosen` : 'Shift + click for more words'}
        </button>
      )}
    </div>
  );
}

function Slider({ label, value, min, max, step = 1, unit, onChange }) {
  return (
    <label className="block text-xs text-slate-400">
      <span className="flex justify-between"><span>{label}</span><span className="tabular-nums text-slate-200">{Math.round(value * 100) / 100}{unit}</span></span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(ev) => onChange(Number(ev.target.value))} className="w-full accent-emerald-400 cursor-pointer" />
    </label>
  );
}
