/**
 * REELIX — small pictures of the video along its track. The server makes them as one image; only when it cannot, a player of its own
 * reads them from the video, which loads all of it once more.
 */
import { memo, useEffect, useRef, useState } from 'react';
import { resolveMediaUrl } from '../lib/api';
import { loadImage } from '../lib/clientStage';

const COUNT = 80;
const TALL = 76;

export default memo(function FilmStrip({ url, duration, width, height }) {
  const canvas = useRef(null);
  const [shots, setShots] = useState({ url: null, list: [] });

  useEffect(() => {
    if (!url || !(duration > 0)) return undefined;
    let on = true;
    const list = [];
    const v = document.createElement('video');
    const wait = (name, ms = 4000) => new Promise((ok, no) => {
      const t = setTimeout(() => no(new Error('slow')), ms);
      v.addEventListener(name, () => { clearTimeout(t); ok(); }, { once: true });
      v.addEventListener('error', () => { clearTimeout(t); no(new Error('broken')); }, { once: true });
    });
    const n = Math.min(COUNT, Math.max(8, Math.ceil(duration)));
    /** All pictures at once, from the server. */
    const whole = async () => {
      const name = url.match(/\/uploads\/([^/?#]+)/)?.[1];
      if (!name) return false;
      const im = await loadImage(resolveMediaUrl(`/api/strip/${name}?n=${n}`)).catch(() => null);
      if (!im) return false;
      const wide = im.naturalWidth / n;
      const cut = Array.from({ length: n }, (_, i) => { const c = document.createElement('canvas'); [c.width, c.height] = [Math.round(wide), TALL]; c.getContext('2d').drawImage(im, i * wide, 0, wide, im.naturalHeight, 0, 0, c.width, TALL); return c; });
      if (on) setShots({ url, list: cut, n });
      return true;
    };
    const run = async () => {
      if (await whole() || !on) return;
      v.muted = true;
      v.crossOrigin = 'anonymous';
      v.preload = 'auto';
      const ready = wait('loadeddata', 20000);
      v.src = url;
      await ready;
      const wide = Math.max(8, Math.round((TALL * v.videoWidth) / Math.max(1, v.videoHeight)));
      // Coarse first, then in between: the whole track fills at once and gets finer
      const order = [...Array(n).keys()].sort((a, b) => (a % 4 !== 0) - (b % 4 !== 0) || a - b);
      for (const i of order) {
        if (!on) return;
        const seen = wait('seeked');
        v.currentTime = Math.min(duration - 0.05, ((i + 0.5) / n) * duration);
        await seen;
        const c = document.createElement('canvas');
        [c.width, c.height] = [wide, TALL];
        c.getContext('2d').drawImage(v, 0, 0, wide, TALL);
        list[i] = c;
        if (on && (list.filter(Boolean).length % 8 === 0 || i === order.at(-1))) setShots({ url, list: [...list], n });
      }
    };
    const timer = setTimeout(() => run().catch(() => {}).finally(() => { v.removeAttribute('src'); v.load(); }), 900);
    return () => { on = false; clearTimeout(timer); v.removeAttribute('src'); v.load(); };
  }, [url, duration]);

  useEffect(() => {
    const el = canvas.current;
    const list = shots.url === url ? shots.list : [];
    const first = list.find(Boolean);
    if (!el || !first) return;
    const k = Math.min(1, 8000 / Math.max(1, width)) * (width < 4000 ? 2 : 1);
    el.width = Math.max(1, Math.round(width * k));
    el.height = Math.round(height * k);
    const ctx = el.getContext('2d');
    const step = (first.width * el.height) / first.height;
    for (let x = 0; x < el.width; x += step) {
      const at = Math.min(shots.n - 1, Math.floor(((x + step / 2) / el.width) * shots.n));
      let shot = null;
      for (let d = 0; d < shots.n && !shot; d += 1) shot = list[at - d] || list[at + d];
      if (shot) ctx.drawImage(shot, x, 0, step + 0.5, el.height);
    }
  }, [shots, url, width, height]);

  return <canvas ref={canvas} aria-hidden="true" className="absolute inset-0 w-full h-full opacity-80" />;
});
