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
      signal: AbortSignal.timeout(6000),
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

/** POSTs a request that starts a background job, then polls until it finishes. Resolves to the job's result. */
export const runJob = async (path, options, onProgress) => {
  const start = await apiFetch(path, { method: 'POST', ...options });
  const body = await start.json().catch(() => ({}));
  if (!start.ok) {
    const error = new Error(typeof body.detail === 'string' ? body.detail : `Server error (${start.status})`);
    error.status = start.status;
    throw error;
  }
  let misses = 0;
  for (;;) {
    await new Promise((r) => setTimeout(r, 700));
    let job;
    try {
      const res = await apiFetch(`/api/jobs/${body.job}`);
      job = await res.json();
      if (res.status === 404) job = { status: 'error', error: job.detail };
      else if (!res.ok) throw new Error(`Server error (${res.status})`);
      misses = 0;
    } catch (err) {
      misses += 1; // a dropped poll is not a failed job
      if (misses > 8) throw new Error(`Lost connection to the backend (${err.message}).`, { cause: err });
      continue;
    }
    onProgress?.(job);
    if (job.status === 'done') return job.result;
    if (job.status === 'error') throw new Error(job.error || 'The job failed.');
  }
};

export const postJson = async (path, data) => {
  const res = await apiFetch(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : `Server error (${res.status})`);
  }
  return res;
};

export const saveBlob = (blob, filename) => {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
};
