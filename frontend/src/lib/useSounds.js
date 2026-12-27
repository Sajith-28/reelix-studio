import { useEffect, useRef } from 'react';

/** Plays the added sounds along with the video. Each has a player of its own that is kept in step. */
export function useSounds(videoRef, { sounds, isPlaying, volume, muted, rate }) {
  const players = useRef(new Map());
  const now = useRef(null);
  now.current = { sounds, isPlaying, volume, muted, rate };
  useEffect(() => {
    const all = players.current;
    const wanted = new Set(sounds.map((s) => `${s.id} ${s.url}`));
    all.forEach((a, key) => { if (!wanted.has(key)) { a.pause(); a.removeAttribute('src'); a.load(); all.delete(key); } });
    sounds.forEach((s) => {
      const key = `${s.id} ${s.url}`;
      if (all.has(key)) return;
      const a = new Audio();
      Object.assign(a, { crossOrigin: 'anonymous', preload: 'auto', src: s.url });
      all.set(key, a);
    });
  }, [sounds]);
  useEffect(() => {
    const all = players.current;
    const step = () => {
      const { sounds: list, isPlaying: on, volume: v, muted: m, rate: r } = now.current;
      const video = videoRef.current;
      const t = video?.currentTime ?? 0;
      list.forEach((s) => {
        const a = all.get(`${s.id} ${s.url}`);
        if (!a) return;
        const heard = on && video && !video.paused && t >= s.start && t < s.end && s.vol > 0;
        if (!heard) { if (!a.paused) a.pause(); return; }
        const want = s.from + t - s.start;
        const half = (s.end - s.start) / 2;
        const fade = Math.min(s.fadeIn ? (t - s.start) / Math.min(s.fadeIn, half) : 1, s.fadeOut ? (s.end - t) / Math.min(s.fadeOut, half) : 1, 1);
        a.volume = Math.max(0, Math.min(1, v * s.vol * fade));
        a.muted = m;
        a.playbackRate = r || 1;
        if (Math.abs(a.currentTime - want) > 0.2 && !a.seeking) a.currentTime = want;
        if (a.paused) a.play().catch(() => {});
      });
    };
    if (!isPlaying) { step(); return undefined; }
    const timer = setInterval(step, 40);
    return () => { clearInterval(timer); all.forEach((a) => a.pause()); };
  }, [isPlaying, videoRef]);
  useEffect(() => { const all = players.current; return () => { all.forEach((a) => { a.pause(); a.removeAttribute('src'); }); all.clear(); }; }, []);
}
