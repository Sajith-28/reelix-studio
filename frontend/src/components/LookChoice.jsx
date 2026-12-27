/** The look of a client's titles: fonts, colours and shadows. The pictures are drawn by the exporter, so they show the real thing. */
import { useEffect, useState } from 'react';
import { apiFetch, resolveMediaUrl } from '../lib/api';

export const OWN_LOOK = 'ameen';

/** `inherit`: offers "Same as all" first, for a single title. */
export default function LookChoice({ client, value, onChange, inherit = false, label, wide = false }) {
  const [looks, setLooks] = useState([]);
  useEffect(() => {
    let on = true;
    apiFetch(`/api/clients/${client}/looks`).then((r) => (r.ok ? r.json() : [])).then((l) => on && setLooks(l)).catch(() => {});
    return () => { on = false; };
  }, [client]);
  if (!looks.length) return null;
  const now = value || (inherit ? '' : OWN_LOOK);
  const items = inherit ? [{ id: '', name: 'Same as all' }, ...looks] : looks;
  return (
    <div role="radiogroup" aria-label={label} className={`grid gap-2 ${wide ? 'grid-cols-2 sm:grid-cols-3 lg:grid-cols-4' : 'grid-cols-2'}`}>
      {items.map((l) => {
        const on = now === l.id;
        return (
          <button key={l.id || 'same'} type="button" role="radio" aria-checked={on} data-look={l.id || 'same'} onClick={() => onChange(l.id)}
            className={`relative rounded-xl border p-1.5 text-left cursor-pointer ${on ? 'border-emerald-400 bg-emerald-400/10' : 'border-slate-700 bg-slate-950/50 hover:border-slate-500'}`}>
            <span className="grid place-items-center h-24 rounded-lg overflow-hidden bg-[radial-gradient(120%_120%_at_30%_10%,#5a5265_0%,#2a2531_60%,#17141c_100%)]">
              {l.id ? <img src={resolveMediaUrl(`/api/clients/${client}/looks/${l.id}.png?v=2`)} alt="" loading="lazy" className="max-w-[90%] max-h-[86%] object-contain" />
                : <span className="text-xs font-bold text-slate-200">Same as all</span>}
            </span>
            <span className="block mt-1 px-0.5 text-xs font-bold text-slate-100 truncate">{l.name}{!inherit && l.id === OWN_LOOK && <span className="font-medium text-slate-400"> (usual)</span>}</span>
            {on && <span aria-hidden="true" className="absolute top-2.5 right-2.5 w-5 h-5 rounded-full grid place-items-center text-xs font-black bg-emerald-400 text-slate-950">✓</span>}
          </button>
        );
      })}
    </div>
  );
}
