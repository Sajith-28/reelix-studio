/** REELIX — tells the user that a video is ready while they are in another tab or program. */

/** 'granted', 'denied', 'default' (not asked yet), or 'none' when this browser has no notifications for websites. */
export const notifyState = () => (typeof window !== 'undefined' && 'Notification' in window ? Notification.permission : 'none');

const helper = () => (navigator.serviceWorker ? navigator.serviceWorker.register('/sw.js').then(() => navigator.serviceWorker.ready) : Promise.reject(new Error('none')));

/** Asks for permission. Browsers only allow the question right after a click. */
export async function askToNotify() {
  if (notifyState() === 'default') {
    try { await Notification.requestPermission(); } catch { /* the question was closed */ }
  }
  if (notifyState() === 'granted') helper().catch(() => {});
  return notifyState();
}

const looking = () => !document.hidden && document.hasFocus();

/** Shows a notification, and marks the tab, unless the user is looking at the page anyway. */
export async function notify(title, body) {
  if (looking()) return;
  const before = document.title;
  document.title = `✓ ${title}`;
  const seen = () => {
    if (!looking()) return;
    document.title = before;
    window.removeEventListener('focus', seen);
    document.removeEventListener('visibilitychange', seen);
  };
  window.addEventListener('focus', seen);
  document.addEventListener('visibilitychange', seen);
  if (notifyState() !== 'granted') return;
  const what = { body, icon: '/notify.png', badge: '/notify.png', tag: 'reelix', renotify: true, requireInteraction: true, data: { page: window.location.href } };
  try {
    await (await helper()).showNotification(title, what); // phones allow only this way
  } catch {
    try {
      const n = new Notification(title, { body, icon: what.icon });
      n.onclick = () => { window.focus(); n.close(); };
    } catch { /* the marked tab has to do */ }
  }
}

/**
 * A pause that stays exact in a background tab. Browsers slow the timers of a hidden page down to one a minute,
 * so the news would come late; timers of a worker keep their pace.
 */
let clock = null;
const waiting = new Map();
export function steadyWait(ms) {
  if (typeof Worker === 'undefined') return new Promise((r) => { setTimeout(r, ms); });
  if (!clock) {
    try {
      clock = new Worker(URL.createObjectURL(new Blob(['onmessage=(e)=>setTimeout(()=>postMessage(e.data[0]),e.data[1])'], { type: 'text/javascript' })));
      clock.onmessage = (e) => { waiting.get(e.data)?.(); waiting.delete(e.data); };
      clock.onerror = () => { clock = false; waiting.forEach((r) => r()); waiting.clear(); };
    } catch { clock = false; }
  }
  if (!clock) return new Promise((r) => { setTimeout(r, ms); });
  return new Promise((r) => {
    const id = Math.random();
    waiting.set(id, r);
    clock.postMessage([id, ms]);
  });
}
