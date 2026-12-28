import { steadyWait } from './notify';

export const cleanUrl = (url) => {
  if (!url) return '';
  return url.trim().replace(/[)\]};:,'"\s]+$/, '').replace(/\/$/, '');
};

const CLOUD = 'https://reelix-studio-api.onrender.com';
const hosted = typeof window !== 'undefined' && !/^(localhost|127\.|192\.168\.|10\.|\[::1\])/.test(window.location.hostname);
const standard = cleanUrl(import.meta.env.VITE_API_URL || (hosted ? CLOUD : ''));
// The website passes /backend on to the server (vercel.json), for networks that block the server's own address.
const DETOUR = '/backend';

let working = null; // the address that answered, for as long as this page is open
let studio = null; // {url, pass} of the private studio while it is the one in use
// Where the open project lives: 'studio' or 'open'. It cannot move, its video is there. Remembered in this tab, also over a refresh.
const HOME = 'reelix_home';
let home = (() => { try { return sessionStorage.getItem(HOME) || null; } catch { return null; } })();
const setHome = (where) => { home = where; try { if (where) sessionStorage.setItem(HOME, where); else sessionStorage.removeItem(HOME); } catch { /* private window */ } };
/** A device that may use the studio and whose project is not on the backup server: nothing may go anywhere else. */
const studioFirst = () => hosted && !studio && (home === 'studio' || (home === null && working === null)) && Boolean(session() || savedPass());
let studioNote = '';

const PASS = 'reelix_pass';
const savedPass = () => { try { return localStorage.getItem(PASS) || ''; } catch { return ''; } };
const keepPass = (pass) => { try { if (pass) localStorage.setItem(PASS, pass); else localStorage.removeItem(PASS); } catch { /* private window */ } };

/** What the upload page tells about the server: {private, hasPass, note}. */
export const serverInfo = () => ({ hosted, private: Boolean(studio), hasPass: Boolean(savedPass() || session()), note: studioNote });

// ── signing in: with it on, a device keeps a session of its own, and every server wants a pass ──
const SESSION = 'reelix_session';
const session = () => { try { return localStorage.getItem(SESSION) || ''; } catch { return memory; } };
let memory = ''; // a private window that keeps nothing
let ticket = ''; // the pass for the servers
const keepSession = (s) => { memory = s; try { if (s) localStorage.setItem(SESSION, s); else localStorage.removeItem(SESSION); } catch { /* private window */ } };
export const signedIn = () => Boolean(session());
/** The address this device is signed in with, 'password', or ''. */
export const whoAmI = () => { try { return JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(session().split('.')[0].replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0)))).email; } catch { return ''; } };
export function signOut() {
  [memory, ticket, studio] = ['', '', null];
  setHome(null);
  keepSession('');
  keepPass('');
  try { ['reelix_project', 'reelix_projectName'].forEach((k) => sessionStorage.removeItem(k)); } catch { /* private window */ } // the next person does not see this one's video
  try { window.google?.accounts.id.disableAutoSelect(); } catch { /* it was never loaded */ }
  window.dispatchEvent(new Event('reelix-signed-out'));
}
/** What the front door needs: { gate, google, password }, or null when the website does not answer. */
export const doorInfo = () => (hosted ? fetch('/api/studio', { cache: 'no-store', signal: AbortSignal.timeout(20000) }).then((r) => (r.ok ? r.json() : null)).catch(() => null) : Promise.resolve({ gate: false }));
/** Signs this device in with Google's answer or the password. Returns an error text, or ''. */
export async function signIn(what) {
  try {
    const res = await fetch('/api/studio', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(what), signal: AbortSignal.timeout(30000) });
    const said = await res.json().catch(() => ({}));
    if (!res.ok || !said.session) return said.detail || 'Signing in did not work. Please try again.';
    keepSession(said.session);
    keepPass('');
    ticket = said.pass;
    setHome(null);
    return '';
  } catch {
    return 'The website does not answer. Check the internet connection and try again.';
  }
}

const savedBase = () => {
  try { return cleanUrl(localStorage.getItem('reelix_custom_api_url') || ''); } catch { return ''; }
};

export const getApiBase = () => working ?? (savedBase() || standard);

export const setApiBase = (url) => {
  working = null;
  if (typeof window !== 'undefined') {
    const cleaned = cleanUrl(url);
    if (cleaned) {
      localStorage.setItem('reelix_custom_api_url', cleaned);
    } else {
      localStorage.removeItem('reelix_custom_api_url');
    }
  }
};

/** The pass for a server: only our own servers are given one. */
const passAt = (base) => (studio && base === studio.url ? studio.pass : hosted && (base === standard || base === DETOUR) ? ticket : '');

export const apiUrl = (path) => {
  if (!path) return '';
  const base = getApiBase();
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  // Pictures and videos cannot send a header, so the pass travels in the address.
  const mine = passAt(base);
  const pass = mine ? `${normalizedPath.includes('?') ? '&' : '?'}k=${mine}` : '';
  return `${base}${normalizedPath}${pass}`;
};

export const apiFetch = async (path, options = {}) => {
  const headers = {
    'Bypass-Tunnel-Reminder': 'true',
    'ngrok-skip-browser-warning': '1',
    ...(options.headers || {}),
  };
  const send = () => fetch(apiUrl(path), { ...options, headers });
  if (studioFirst() && !(await connect())) throw new Error(studioNote || 'The studio does not answer.'); // the first call after a refresh
  if (!studio) return send();
  // The studio's session ends after 45 minutes at most. It is woken again and nobody has to notice.
  const first = await send().catch((e) => { if (e.name === 'AbortError') throw e; return null; });
  if (first && ![401, 410, 502, 503, 504].includes(first.status)) return first; // 401: the pass of an earlier day
  if (!(await connect())) throw new Error(studioNote || 'The studio does not answer.');
  return send();
};

export const resolveMediaUrl = (url) => {
  if (!url) return '';
  if (url.startsWith('http://') || url.startsWith('https://') || url.startsWith('blob:') || url.startsWith('data:')) {
    return url;
  }
  return apiUrl(url);
};

export const checkBackendHealth = async (overrideBase = null, patience = 90000) => {
  try {
    const base = overrideBase !== null ? cleanUrl(overrideBase) || standard : getApiBase();
    const res = await fetch(`${base}/api/jobs${passAt(base) ? `?k=${passAt(base)}` : ''}`, {
      headers: { 'Bypass-Tunnel-Reminder': 'true', 'ngrok-skip-browser-warning': '1' },
      cache: 'no-store',
      signal: AbortSignal.timeout(patience),
    });
    // A dead tunnel or a web page may also answer "200": only REELIX itself knows how many jobs are running.
    const data = res.ok ? await res.json().catch(() => null) : null;
    if (typeof data?.running === 'number') return { online: true, data: { ...data, service: 'REELIX Studio' } };
    return { online: false, status: res.status };
  } catch (err) {
    return { online: false, error: err.message };
  }
};

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let connecting = null;

/** Wakes the private studio. Returns 'ok', 'wrong' (code), or 'down'. */
async function openStudio(ask) {
  try {
    const res = await fetch('/api/studio', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(ask), signal: AbortSignal.timeout(125000),
    });
    const said = await res.json().catch(() => ({}));
    if (res.status === 401) return 'wrong';
    if (said.pass) ticket = said.pass; // the open server wants one too when the studio cannot be used
    if (said.session) keepSession(said.session);
    if (!res.ok || !said.url) {
      studioNote = said.detail || 'The studio does not answer.';
      return said.used ? 'used' : 'down';
    }
    studio = { url: said.url, pass: said.pass };
    working = said.url;
    studioNote = '';
    keepPass(said.session ? '' : said.keep || said.pass);
    return 'ok';
  } catch {
    studioNote = 'The studio does not answer.';
    return 'down';
  }
}

/** Unlocks the private studio on this device. Returns an error text, or '' when it is open. */
export async function enterCode(code) {
  const said = await openStudio({ code });
  if (said === 'ok') setHome(null);
  return said === 'ok' ? '' : said === 'wrong' ? 'That password is not right. Capital letters matter.' : studioNote;
}

async function findBackend(fresh = false) {
  if (hosted && (session() || savedPass()) && (home !== 'open' || !ticket)) {
    for (let tries = 0; tries < 2; tries += 1) {
      if (tries) await wait(3000);
      const said = await openStudio(session() ? { session: session(), fresh } : { pass: savedPass(), fresh });
      if (said === 'ok') return true;
      if (said === 'used') break; // no use in asking again
      if (said === 'wrong') { if (session()) { signOut(); return false; } keepPass(''); break; }
    }
    if (home === 'studio') return false;
  }
  studio = null;
  const saved = savedBase();
  const until = Date.now() + (hosted ? 180000 : 20000);
  // An address saved in this browser goes first, but an old one must never lock anybody out.
  if (saved && saved !== standard && (await checkBackendHealth(saved, 8000)).online) {
    working = saved;
    return true;
  }
  do {
    if ((await checkBackendHealth(standard, 40000)).online) {
      working = standard;
      return true;
    }
    if (hosted && (await checkBackendHealth(DETOUR, 40000)).online) {
      working = (await checkBackendHealth(standard, 6000)).online ? standard : DETOUR; // it may just have been waking up
      return true;
    }
    await wait(2500);
  } while (Date.now() < until);
  return false;
}

/** Finds a server that answers and waits while a sleeping one wakes up. */
export const connect = ({ anew = false, fresh = false } = {}) => {
  if (anew) setHome(null);
  connecting ??= findBackend(fresh).finally(() => { connecting = null; });
  return connecting;
};

// ── staying awake, but only for somebody who is there ── The studio has a limited number of free hours a month.
const QUIET = 12 * 60000; // it falls asleep 15 minutes after the last call
let lastSeen = Date.now(); // the last sign of the person at this page
let lastCall = Date.now(); // the last time the studio was asked to stay
const returned = new Set();
if (typeof window !== 'undefined') {
  const here = () => {
    const now = Date.now();
    const away = now - Math.max(lastSeen, lastCall);
    lastSeen = now;
    if (away > QUIET && !document.hidden) { lastCall = now; returned.forEach((f) => f()); } // back after a while: woken before anything is clicked
  };
  ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart'].forEach((k) => window.addEventListener(k, here, { passive: true, capture: true }));
  document.addEventListener('visibilitychange', () => { if (!document.hidden) here(); });
}
/** Keeps the server awake while somebody works on this page, and wakes it when they come back. `onReturn` hears of that. */
export const stayAwake = (onReturn) => {
  if (!hosted) return () => {};
  const back = onReturn || (() => { connect(); });
  returned.add(back);
  const timer = setInterval(() => { if (Date.now() - lastSeen > QUIET) return; lastCall = Date.now(); if (studio) connect(); else checkBackendHealth(); }, 4 * 60000);
  return () => { clearInterval(timer); returned.delete(back); };
};
/** After a refresh in the editor: finds the server again on which the project lives. True when it answers. */
export const backHome = () => (hosted ? connect() : Promise.resolve(true));
/** Whether something sent right now would reach the project's own server. */
export const atHome = () => !studioFirst();
/** For a page that comes before the studio: a device that may go in finds it awake. */
export const wakeEarly = () => { if (hosted && (session() || savedPass())) connect().catch(() => {}); };
/** On the backup server although this device may use the studio: asks once more, quietly. True when the studio is there now. */
export const studioAgain = async () => {
  if (!hosted || studio || home || connecting || !(session() || savedPass())) return false;
  return (await openStudio(session() ? { session: session() } : { pass: savedPass() })) === 'ok';
};

const PART = 8 * 1024 * 1024;

const cancelled = () => new DOMException('Cancelled.', 'AbortError');

/** Waits for something, but not a moment longer once the user has cancelled. */
const unless = (signal, promise) => {
  if (!signal) return promise;
  if (signal.aborted) return Promise.reject(cancelled());
  return new Promise((resolve, reject) => {
    const quit = () => reject(cancelled());
    signal.addEventListener('abort', quit, { once: true });
    promise.then(resolve, reject).finally(() => signal.removeEventListener('abort', quit));
  });
};

/** Removes a project that was cancelled while it was being made. */
export const discardProject = (id) => apiFetch(`/api/projects/${id}/discard`, { method: 'POST' }).catch(() => {});

/**
 * Sends a file in pieces, three at a time, so it can be as large as it likes. A piece that fails is sent again, so a weak connection
 * does not start over. Returns { uploaded, name, size } for the request that uses the file.
 */
export async function sendFile(file, onProgress, signal) {
  if (hosted && !await unless(signal, studio ? connect({ fresh: true }) : connect())) throw new Error(studioNote || 'The server does not answer. Check the internet connection and try again.');
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
  let next = 0;
  let sent = 0;
  const worker = async () => {
    while (next < file.size && !signal?.aborted) {
      const from = next;
      next += PART;
      const piece = file.slice(from, from + PART);
      for (let tries = 1; ; tries += 1) {
        let status = 0;
        try {
          const res = await apiFetch(`/api/upload-part/${id}?offset=${from}`, { method: 'POST', body: piece, headers: { 'Content-Type': 'application/octet-stream' }, signal });
          status = res.status;
          if (res.ok) break;
        } catch { /* sent again below */ }
        if (signal?.aborted) return;
        if (tries >= 6 || (status >= 400 && status < 500 && status !== 429)) throw new Error('The upload broke off. Check the internet connection and try again.');
        await wait(1500 * tries);
      }
      sent += piece.size;
      onProgress?.({ stage: 'Uploading', progress: sent / file.size });
    }
  };
  await Promise.all([worker(), worker(), worker()]);
  if (signal?.aborted) {
    apiFetch(`/api/upload-part/${id}/drop`, { method: 'POST' }).catch(() => {});
    throw cancelled();
  }
  return { uploaded: id, name: file.name, size: file.size };
}

async function sendInParts(form, onProgress, signal) {
  const got = await sendFile(form.get('file'), onProgress, signal);
  form.delete('file');
  form.append('uploaded', got.uploaded);
  form.append('filename', got.name);
  form.append('size', got.size);
}

/**
 * Starts a backend job and polls it to the end. `onProgress({stage, progress})` gets real progress.
 * `signal` cancels it: the server stops working on it too, and an AbortError is thrown.
 */
export async function runJob(path, body, onProgress, signal) {
  const isForm = body instanceof FormData;
  const starting = path === '/api/process-video';
  if (starting) setHome(null);
  if (hosted) {
    if (starting) onProgress?.({ stage: 'Waking the studio', progress: 0 });
    // The studio is renewed before long work; a sleeping server is woken before a big upload.
    const ready = await unless(signal, studio ? connect({ fresh: true }) : studioFirst() ? connect() : checkBackendHealth(null, 10000).then((r) => r.online || connect()));
    if (!ready) throw new Error(studioNote || 'The server does not answer. Check the internet connection and try again.');
    if (starting && body.get('file') instanceof File) await sendInParts(body, onProgress, signal);
  }
  if (signal?.aborted) throw cancelled();
  if (starting || /^\/api\/projects\/[^/]+\/open$/.test(path)) setHome(studio ? 'studio' : 'open');
  let over = false; // a job that has ended is not cancelled any more
  let res;
  const stopIt = (job) => apiFetch(`/api/jobs/${job}/cancel`, { method: 'POST' }).catch(() => {});
  try {
    const asked = apiFetch(path, {
      method: 'POST',
      body: isForm ? body : JSON.stringify(body),
      headers: isForm ? {} : { 'Content-Type': 'application/json' },
    });
    // Cancelled in the very moment it starts: the job is stopped as soon as its number is known.
    if (signal) asked.then((r) => r.clone().json()).then((j) => { if (signal.aborted && j.job) stopIt(j.job); }).catch(() => {});
    res = await unless(signal, asked);
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new Error(hosted ? 'The connection to the server broke off. Check the internet connection and try again.'
      : 'Cannot reach the REELIX backend. Start it with START-LOCAL.bat, or set its address in Backend Settings.');
  }
  const started = await res.json().catch(() => ({}));
  if (signal && started.job) {
    if (signal.aborted) throw cancelled();
    signal.addEventListener('abort', () => { if (!over) stopIt(started.job); }, { once: true });
  }
  if (!res.ok || !started.job) {
    const detail = typeof started.detail === 'string' ? started.detail : `Backend error (${res.status}).`;
    throw new Error(detail);
  }
  let answered = Date.now();
  let kept = Date.now();
  const began = Date.now();
  for (;;) {
    // Quick answers for quick jobs; on long ones the server needs its strength for the video.
    await unless(signal, steadyWait(Date.now() - began > 15000 ? 1500 : 400));
    let job;
    if (studio && Date.now() - kept > 4 * 60000) {
      kept = Date.now();
      await connect(); // long work must not run into the studio's bedtime
    }
    try {
      const poll = await apiFetch(`/api/jobs/${started.job}`);
      job = await poll.json();
      if (!poll.ok) throw Object.assign(new Error(job.detail || 'The job was lost.'), { fatal: poll.status === 404 });
      answered = Date.now();
    } catch (e) {
      if (studio && !e.fatal && Date.now() - answered > 15000) await connect();
      if (e.fatal || Date.now() - answered > (hosted ? 120000 : 10000)) throw new Error(e.fatal ? e.message : 'Lost connection to the backend.', { cause: e });
      continue;
    }
    if (signal?.aborted) throw cancelled();
    if (job.status === 'cancelled') throw cancelled();
    if (job.status === 'error') { over = true; throw new Error(job.error); }
    onProgress?.({ stage: job.stage, progress: job.progress });
    if (job.status === 'done') { over = true; return job.result; }
  }
}
