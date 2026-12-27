/**
 * REELIX — asks once per device for the password of the private studio: client styles, saved projects, full quality.
 */

import { useState } from 'react';
import { enterCode } from '../lib/api';

export default function StudioCode({ info, onOpen }) {
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (!info.hosted || info.private) return null;

  if (info.hasPass) {
    return (
      <p className="mt-4 text-sm text-amber-200 bg-amber-500/10 border border-amber-500/30 rounded-xl px-4 py-3 leading-relaxed">
        {info.note || 'The private studio does not answer.'} Until then videos get subtitles in 720p, without client styles.{' '}
        <button type="button" onClick={onOpen} className="underline font-semibold cursor-pointer">Try again</button>
      </p>
    );
  }

  const submit = async () => {
    if (!code.trim() || busy) return;
    setBusy(true);
    setError('');
    const said = await enterCode(code);
    setBusy(false);
    if (said) setError(said);
    else onOpen();
  };

  return (
    <div className="mt-4 border border-emerald-500/40 bg-emerald-500/5 rounded-xl px-4 py-3">
      <label htmlFor="studio-code" className="block text-sm font-semibold text-emerald-200">Password for client styles, saved projects and full quality</label>
      <div className="mt-2 flex gap-2">
        <input id="studio-code" type="password" value={code} onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && submit()} disabled={busy}
          autoComplete="current-password" autoCapitalize="none" spellCheck={false} placeholder="Your password"
          className="min-w-0 flex-1 bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-emerald-500" />
        <button type="button" onClick={submit} disabled={busy || !code.trim()}
          className="px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:bg-slate-700 disabled:text-slate-400 text-slate-950 text-sm font-bold cursor-pointer disabled:cursor-not-allowed">
          {busy ? 'Opening...' : 'Unlock'}
        </button>
      </div>
      <p className="mt-2 text-xs text-slate-400">{busy ? 'Waking the studio, this can take up to a minute.' : 'Asked once on this device.'}</p>
      {error && <p role="alert" className="mt-1 text-sm text-rose-300">{error}</p>}
    </div>
  );
}
