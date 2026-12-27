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

export const apiUrl = (path) => {
  if (!path) return '';
  const base = getApiBase();
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${base}${normalizedPath}`;
};

export const apiFetch = (path, options = {}) => {
  const url = apiUrl(path);
  const headers = {
    'Bypass-Tunnel-Reminder': 'true',
    'ngrok-skip-browser-warning': '1',
    ...(options.headers || {}),
  };
  return fetch(url, { ...options, headers });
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
    const res = await fetch(`${base}/api/jobs`, {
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

async function findBackend() {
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
export const connect = () => {
  connecting ??= findBackend().finally(() => { connecting = null; });
  return connecting;
};

/** The free server sleeps after 15 quiet minutes and forgets the videos: call it now and then while somebody is editing. */
export const stayAwake = () => {
  if (!hosted) return () => {};
  const timer = setInterval(() => { checkBackendHealth(); }, 4 * 60000);
  return () => clearInterval(timer);
};

/** Starts a backend job and polls it to the end. `onProgress({stage, progress})` gets real progress. */
export async function runJob(path, body, onProgress) {
  const isForm = body instanceof FormData;
  if (hosted && !(await checkBackendHealth(null, 10000)).online) await connect(); // wake it before a big upload starts
  let res;
  try {
    res = await apiFetch(path, {
      method: 'POST',
      body: isForm ? body : JSON.stringify(body),
      headers: isForm ? {} : { 'Content-Type': 'application/json' },
    });
  } catch {
    throw new Error(hosted ? 'The connection to the server broke off. Check the internet connection and try again.'
      : 'Cannot reach the REELIX backend. Start it with START-LOCAL.bat, or set its address in Backend Settings.');
  }
  const started = await res.json().catch(() => ({}));
  if (!res.ok || !started.job) {
    const detail = typeof started.detail === 'string' ? started.detail : `Backend error (${res.status}).`;
    throw new Error(detail);
  }
  let answered = Date.now();
  const began = Date.now();
  for (;;) {
    // Quick answers for quick jobs; on long ones the server needs its strength for the video.
    await new Promise((r) => setTimeout(r, Date.now() - began > 15000 ? 1500 : 400));
    let job;
    try {
      const poll = await apiFetch(`/api/jobs/${started.job}`);
      job = await poll.json();
      if (!poll.ok) throw Object.assign(new Error(job.detail || 'The job was lost.'), { fatal: poll.status === 404 });
      answered = Date.now();
    } catch (e) {
      if (e.fatal || Date.now() - answered > (hosted ? 120000 : 10000)) throw new Error(e.fatal ? e.message : 'Lost connection to the backend.', { cause: e });
      continue;
    }
    if (job.status === 'error') throw new Error(job.error);
    onProgress?.({ stage: job.stage, progress: job.progress });
    if (job.status === 'done') return job.result;
  }
}
