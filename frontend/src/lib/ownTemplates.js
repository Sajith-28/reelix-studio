/** REELIX — the editor's own templates. They are kept in the studio, so every device has them. */
import { useEffect, useState } from 'react';
import { apiFetch } from './api';

let known = null; // stays while the page is open, so the tab does not flicker

const ask = async (path, options) => {
  const res = await apiFetch(path, options);
  const data = await res.json().catch(() => null);
  if (!res.ok || !Array.isArray(data)) throw new Error(typeof data?.detail === 'string' ? data.detail : 'Your templates cannot be reached right now.');
  known = data;
  return data;
};

/** { list, save(name, style), remove(id) }; `list` in the form of the built-in templates. */
export function useOwnTemplates() {
  const [rows, setRows] = useState(known || []);
  useEffect(() => { let here = true; ask('/api/templates').then((d) => here && setRows(d)).catch(() => {}); return () => { here = false; }; }, []);
  return {
    list: rows.map((t) => ({ ...t.style, id: t.id, name: t.name, category: 'own' })),
    save: async (name, style) => {
      const { templateId: _, ...look } = style;
      setRows(await ask('/api/templates', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, style: look }) }));
    },
    remove: async (id) => setRows(await ask(`/api/templates/${id}/delete`, { method: 'POST' })),
  };
}
