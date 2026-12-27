/** A page that stays open keeps running the version it was opened with. This notices a newer one and offers it with one click. */
import { useEffect, useState } from 'react';

const scriptIn = (html) => html.match(/\/assets\/index-[\w-]+\.js/)?.[0];

export default function NewVersion({ busy = false }) {
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const mine = scriptIn([...document.scripts].map((s) => s.src).join(' '));
    if (!mine) return undefined; // on the developer's PC there is no built version
    let last = 0;
    const look = async () => {
      if (document.hidden || Date.now() - last < 60000) return;
      last = Date.now();
      try {
        const live = scriptIn(await (await fetch(`/?v=${last}`, { cache: 'no-store' })).text());
        if (live && live !== mine) setReady(true);
      } catch { /* offline: ask again later */ }
    };
    look();
    const timer = setInterval(look, 5 * 60000);
    window.addEventListener('focus', look);
    document.addEventListener('visibilitychange', look);
    return () => { clearInterval(timer); window.removeEventListener('focus', look); document.removeEventListener('visibilitychange', look); };
  }, []);

  if (!ready || busy) return null; // never in the middle of an upload or an export
  return (
    <div role="status" className="fixed left-1/2 -translate-x-1/2 top-16 z-[70] w-max max-w-[94vw] flex items-center gap-3 pl-4 pr-2 py-2 rounded-2xl bg-slate-950 border border-emerald-400 text-sm font-semibold text-slate-50 shadow-2xl">
      <span>A new version of REELIX is ready. Your work is saved.</span>
      <button type="button" onClick={() => window.location.reload()} className="btn-film px-4 py-2 rounded-xl font-black cursor-pointer whitespace-nowrap">Update now</button>
    </div>
  );
}
