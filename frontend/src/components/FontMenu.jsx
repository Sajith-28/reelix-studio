/**
 * REELIX — font list for one line of a title: the client's own fonts first, then every font in the app, each shown in itself.
 * A font is stored as "client:Heavy" or "Poppins:900:i"; an empty choice means the client's style.
 */

import { useEffect, useState } from 'react';
import { apiFetch, resolveMediaUrl } from '../lib/api';
import { FONT_CATEGORIES, FONT_LIBRARY } from '../lib/captionStyle';

const loaded = new Map(); // client → promise of { own, saved }

function clientFonts(client) {
  if (!loaded.has(client)) {
    loaded.set(client, apiFetch(`/api/clients/${client}/fonts`).then((r) => r.json()).then((data) => {
      data.own.forEach((f) => {
        const face = new FontFace(faceOf(f.id), `url("${resolveMediaUrl(f.url)}")`);
        document.fonts.add(face);
        face.load().catch(() => {});
      });
      return data;
    }).catch((e) => { loaded.delete(client); throw e; }));
  }
  return loaded.get(client);
}
const faceOf = (id) => `client-font-${id.replace(/\W/g, '-')}`;
const NAMES = { 500: 'Medium', 600: 'Semi bold', 700: 'Bold', 800: 'Extra bold', 900: 'Black', 400: 'Regular' };

/** Readable name of a stored font. */
export function fontName(id, own = []) {
  if (!id) return 'Client style';
  if (id.startsWith('client:')) return own.find((f) => f.id === id)?.name || 'Client font';
  const [family, weight, slant] = id.split(':');
  return [family, NAMES[weight], slant === 'i' && 'italic'].filter(Boolean).join(' ');
}

export default function FontMenu({ client, clientName, value, slot, slotName, onPick, onSaved }) {
  const [data, setData] = useState({ own: [], saved: {} });
  const [search, setSearch] = useState('');
  const [message, setMessage] = useState('');
  useEffect(() => { let on = true; clientFonts(client).then((d) => on && setData({ ...d })).catch(() => {}); return () => { on = false; }; }, [client]);

  const chosen = value || data.saved[slot] || '';
  const [family, weight, slant] = chosen.split(':');
  const fits = (name) => name.toLowerCase().includes(search.trim().toLowerCase());
  const save = async (font) => {
    try {
      const res = await apiFetch(`/api/clients/${client}/fonts`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ slot, font }) });
      const out = await res.json();
      if (!res.ok) throw new Error(out.detail);
      const next = { ...data, saved: out.saved };
      loaded.set(client, Promise.resolve(next));
      setData(next);
      setMessage(font ? `Saved for every ${slotName}.` : 'Back to the client style.');
      onSaved?.();
    } catch (e) {
      setMessage(e.message || 'Could not save.');
    }
  };
  const row = (id, name, style, on) => (
    <button key={id} type="button" role="option" aria-selected={on} onClick={() => { setMessage(''); onPick(id); }}
      className={`w-full text-left px-2.5 py-1.5 rounded-md text-[17px] leading-tight truncate cursor-pointer ${on ? 'bg-sky-500 text-white' : 'text-slate-100 hover:bg-slate-700/70'}`} style={style}>
      {name}
    </button>
  );
  const own = data.own.filter((f) => fits(f.name));

  return (
    <div className="space-y-1.5">
      <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search fonts" aria-label="Search fonts"
        className="w-full bg-slate-950 border border-slate-700 rounded-md px-2 py-1.5 text-sm text-slate-100 focus:outline-none focus:border-sky-400" />
      <div role="listbox" aria-label="Fonts" className="max-h-56 overflow-y-auto pr-1 space-y-0.5">
        {!search && (
          <button type="button" role="option" aria-selected={!chosen} onClick={() => onPick('')}
            className={`w-full text-left px-2.5 py-1.5 rounded-md text-sm font-semibold cursor-pointer ${!chosen ? 'bg-sky-500 text-white' : 'text-slate-100 hover:bg-slate-700/70'}`}>
            {clientName} style (default)
          </button>
        )}
        {own.length > 0 && <p className="px-2.5 pt-2 text-xs text-slate-400">{clientName} fonts</p>}
        {own.map((f) => row(f.id, f.name, { fontFamily: faceOf(f.id) }, chosen === f.id))}
        {FONT_CATEGORIES.map((c) => {
          const list = FONT_LIBRARY.filter((f) => f.category === c.id && fits(f.family));
          return list.length > 0 && (
            <div key={c.id}>
              <p className="px-2.5 pt-2 text-xs text-slate-400">{c.label}</p>
              {list.map((f) => {
                const on = family === f.family;
                const styles = [...f.weights.map((w) => [w, '']), ...f.italics.map((w) => [w, 'i'])];
                return (
                  <div key={f.family}>
                    {row(`${f.family}:${f.defaultWeight}:`, f.family, { fontFamily: `'${f.family}'`, fontWeight: f.defaultWeight }, on)}
                    {on && styles.length > 1 && (
                      <div className="flex flex-wrap gap-1 px-1 py-1.5">
                        {styles.map(([w, i]) => (
                          <button key={`${w}${i}`} type="button" onClick={() => onPick(`${f.family}:${w}:${i}`)}
                            className={`px-2 py-0.5 rounded text-xs cursor-pointer border ${String(w) === weight && i === (slant || '') ? 'border-sky-400 text-sky-200 bg-sky-500/20' : 'border-slate-600 text-slate-300 hover:border-slate-400'}`}>
                            {NAMES[w] || w}{i && ' italic'}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          );
        })}
      </div>
      <div className="flex items-center gap-3 text-xs">
        {value && value !== data.saved[slot] && <button type="button" onClick={() => save(value)} className="font-semibold text-sky-300 hover:text-sky-200 cursor-pointer text-left">Use for every {slotName} of {clientName}</button>}
        {data.saved[slot] && <button type="button" onClick={() => { save(''); onPick(''); }} className="font-semibold text-slate-300 hover:text-white cursor-pointer text-left">Forget the saved font</button>}
        {message && <span role="status" className="text-emerald-300">{message}</span>}
      </div>
    </div>
  );
}
