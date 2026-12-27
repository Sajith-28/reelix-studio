/**
 * REELIX — the front door: nothing of the app is shown before this device is signed in. On a PC, and as long as Google sign-in has not
 * been set up for the website, there is no door. The servers check every request themselves (api/_door.js).
 */
import { useEffect, useRef, useState } from 'react';
import { doorInfo, serverInfo, signedIn, signIn } from '../lib/api';
import Logo from './Logo';

let loading = null;
const loadGoogle = () => {
  loading ??= new Promise((ok, no) => {
    if (window.google?.accounts?.id) { ok(); return; }
    const s = document.createElement('script');
    Object.assign(s, { src: 'https://accounts.google.com/gsi/client', async: true, onload: ok, onerror: () => { loading = null; s.remove(); no(new Error('blocked')); } });
    document.head.append(s);
  });
  return loading;
};

function SignIn({ door, onIn }) {
  const place = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [withPassword, setWithPassword] = useState(false);
  const [password, setPassword] = useState('');
  const [again, setAgain] = useState(0);
  const go = async (what) => {
    setBusy(true);
    setError('');
    const said = await signIn(what);
    setBusy(false);
    if (said) setError(said); else onIn();
  };
  const answer = useRef(null);
  answer.current = go;
  useEffect(() => {
    let here = true;
    loadGoogle().then(() => {
      if (!here || !place.current) return;
      const { id } = window.google.accounts;
      id.initialize({ client_id: door.google, callback: (r) => answer.current({ google: r.credential }), auto_select: false, cancel_on_tap_outside: true });
      place.current.replaceChildren();
      id.renderButton(place.current, { theme: 'filled_black', size: 'large', shape: 'pill', text: 'continue_with', width: Math.min(300, window.innerWidth - 80), locale: 'en' });
    }).catch(() => { if (here) setError('Google sign-in could not be loaded. Check the internet connection, or switch off the ad blocker for this page.'); });
    return () => { here = false; };
  }, [door.google, again]);

  return (
    <main className="min-h-dvh grid place-items-center p-5 bg-slate-950 text-slate-100" style={{ backgroundImage: 'radial-gradient(60vmax 40vmax at 50% 35%, #3a1522, transparent 70%)' }}>
      <section className="panel-3d rounded-[28px] p-7 sm:p-9 w-full max-w-sm text-center" aria-busy={busy}>
        <div className="flex justify-center mb-6"><Logo size="lg" /></div>
        <h1 className="text-2xl font-black text-slate-50">Sign in to your studio</h1>
        <p className="mt-2 text-sm leading-relaxed text-slate-300">Only invited Google accounts can open this app.</p>
        <div className="relative mt-6 min-h-11">
          <div ref={place} data-google className={`flex justify-center ${busy ? 'opacity-30 pointer-events-none' : ''}`} style={{ colorScheme: 'light' }} />
          {busy && <p role="status" className="absolute inset-0 grid place-items-center text-sm font-bold text-marigold">Signing you in…</p>}
        </div>
        {error && <div role="alert" className="mt-4 p-3 rounded-xl bg-hotpink/15 border border-hotpink/60 text-sm leading-relaxed text-[#ffd9e6]">{error}{/could not be loaded/.test(error) && <button type="button" onClick={() => { setError(''); setAgain((n) => n + 1); }} className="block mx-auto mt-2 underline font-bold cursor-pointer">Try again</button>}</div>}
        {door.password && (withPassword ? (
          <form className="mt-6 pt-5 border-t border-slate-700 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (password.trim() && !busy) go({ code: password }); }}>
            <input autoFocus type="password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="Backup password" placeholder="Backup password" autoComplete="current-password" autoCapitalize="none" spellCheck={false} className="min-w-0 flex-1 h-11 px-3 rounded-xl bg-slate-950 border border-slate-600 text-sm text-slate-50 focus:outline-none focus:border-emerald-400" />
            <button type="submit" disabled={busy || !password.trim()} className="btn-film btn-film-sm h-11 px-5 rounded-xl text-sm font-black disabled:opacity-50">Open</button>
          </form>
        ) : <button type="button" onClick={() => setWithPassword(true)} className="mt-6 text-sm font-semibold text-slate-400 hover:text-slate-100 underline underline-offset-4 cursor-pointer">Use the backup password</button>)}
      </section>
    </main>
  );
}

export default function FrontDoor({ children }) {
  const { hosted } = serverInfo();
  const [inside, setInside] = useState(() => !hosted || signedIn());
  const [door, setDoor] = useState(null); // null: not known yet, false: the website did not answer
  const look = () => { setDoor(null); doorInfo().then((d) => { if (d && !d.gate) setInside(true); setDoor(d || false); }); };
  useEffect(() => {
    if (!hosted) return undefined;
    if (!inside) look();
    const out = () => { setInside(false); look(); };
    window.addEventListener('reelix-signed-out', out);
    return () => window.removeEventListener('reelix-signed-out', out);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (inside) return children;
  if (door?.gate) return <SignIn door={door} onIn={() => setInside(true)} />;
  return (
    <main className="min-h-dvh grid place-items-center p-5 bg-slate-950 text-slate-100 text-center">
      {door === false ? <div><p className="text-lg font-bold">The website does not answer.</p><p className="mt-1 text-sm text-slate-300">Check the internet connection.</p><button type="button" onClick={look} className="btn-film btn-film-sm mt-4 h-11 px-6 rounded-xl text-sm font-black">Try again</button></div> : <p role="status" className="text-sm font-semibold text-slate-300">Opening REELIX…</p>}
    </main>
  );
}
