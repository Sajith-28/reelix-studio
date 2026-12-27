export const cleanUrl = (url) => {
  if (!url) return '';
  return url.trim().replace(/[)\]};:,'"\s]+$/, '').replace(/\/$/, '');
};

export const getApiBase = () => {
  if (typeof window !== 'undefined') {
    const custom = localStorage.getItem('reelix_custom_api_url');
    if (custom && custom.trim()) {
      return cleanUrl(custom);
    }
  }
  return cleanUrl(import.meta.env.VITE_API_URL || '');
};

export const setApiBase = (url) => {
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

export const checkBackendHealth = async (overrideBase = null) => {
  try {
    const raw = overrideBase !== null ? overrideBase : getApiBase();
    const base = cleanUrl(raw);
    const url = `${base}/`;
    const res = await fetch(url, {
      method: 'GET',
      headers: {
        'Bypass-Tunnel-Reminder': 'true',
        'ngrok-skip-browser-warning': '1',
      },
      signal: AbortSignal.timeout(90000), // a free online server sleeps when unused and needs up to a minute to wake
    });
    if (res.ok) {
      const data = await res.json().catch(() => ({}));
      return { online: true, data };
    }
    return { online: false, status: res.status };
  } catch (err) {
    return { online: false, error: err.message };
  }
};

/** Starts a backend job and polls it to the end. `onProgress({stage, progress})` gets real progress. */
export async function runJob(path, body, onProgress) {
  const isForm = body instanceof FormData;
  let res;
  try {
    res = await apiFetch(path, {
      method: 'POST',
      body: isForm ? body : JSON.stringify(body),
      headers: isForm ? {} : { 'Content-Type': 'application/json' },
    });
  } catch {
    throw new Error('Cannot reach the REELIX backend. Start it with START-LOCAL.bat, or set its address in Backend Settings.');
  }
  const started = await res.json().catch(() => ({}));
  if (!res.ok || !started.job) {
    const detail = typeof started.detail === 'string' ? started.detail : `Backend error (${res.status}).`;
    throw new Error(detail);
  }
  let misses = 0;
  const began = Date.now();
  for (;;) {
    // Quick answers for quick jobs; on long ones the server needs its strength for the video.
    await new Promise((r) => setTimeout(r, Date.now() - began > 15000 ? 1500 : 400));
    let job;
    try {
      const poll = await apiFetch(`/api/jobs/${started.job}`);
      job = await poll.json();
      if (!poll.ok) throw Object.assign(new Error(job.detail || 'The job was lost.'), { fatal: true });
      misses = 0;
    } catch (e) {
      if (e.fatal || ++misses > 10) throw new Error(e.fatal ? e.message : 'Lost connection to the backend.', { cause: e });
      continue;
    }
    if (job.status === 'error') throw new Error(job.error);
    onProgress?.({ stage: job.stage, progress: job.progress });
    if (job.status === 'done') return job.result;
  }
}
