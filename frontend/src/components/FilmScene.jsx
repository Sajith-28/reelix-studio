/** The 3D film helix as a component. three.js is loaded only when it is needed; without WebGL the still logo stands in. */
import { useEffect, useRef, useState } from 'react';
import { LogoMark } from './Logo';

const calm = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

export default function FilmScene({ mood = 'idle', progress = 0, energy = 0, playSize = 1, onPop, className = '' }) {
  const canvas = useRef(null);
  const scene = useRef(null);
  const wanted = useRef({});
  const pop = useRef(onPop);
  const [plain, setPlain] = useState(false);
  const [ready, setReady] = useState(false);
  wanted.current = { mood, progress, energy, playSize };
  useEffect(() => { pop.current = onPop; });
  useEffect(() => { scene.current?.set({ mood, progress, energy, playSize }); }, [mood, progress, energy, playSize]);

  const plays = Boolean(onPop);
  useEffect(() => {
    let gone = false;
    import('../three/filmHelix').then(({ createFilmHelix }) => {
      if (gone || !canvas.current) return;
      scene.current = createFilmHelix(canvas.current, { onPop: plays ? () => pop.current?.() : undefined, onReady: () => setReady(true), calm: calm() });
      scene.current.set(wanted.current);
    }).catch(() => { if (!gone) setPlain(true); });
    return () => { gone = true; scene.current?.dispose(); scene.current = null; };
  }, [plays]);

  if (plain) return <div className={`${className} flex items-center justify-center`} aria-hidden="true"><LogoMark className="w-24 h-24 logo-breathe" /></div>;
  return <canvas ref={canvas} aria-hidden="true" className={`${className} block w-full h-full transition-opacity duration-700 ${ready ? '' : '!opacity-0'} ${plays ? 'cursor-grab active:cursor-grabbing touch-none' : 'pointer-events-none'}`} />;
}
