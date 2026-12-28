/**
 * REELIX — the first page: what the app does, told by one strip of film while the visitor scrolls, and the way into the studio.
 * Few words on purpose. The scene is in three/landingScene.js; here are the words, the caption styles and the timeline at the bottom.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { TEMPLATE_PRESETS } from '../lib/captionStyle';
import KineticThumb from './KineticThumb';
import Logo from './Logo';
import { wakeEarly } from '../lib/api';

const STEP = 1.5; // heights of the window from one scene to the next
const SCENES = ['Start', 'The problem', 'The cut', 'The words', 'Your style', 'Go'];
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const calm = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const BURN = [4.3, 4.98]; // the film burns between the last two scenes
const SHOWN = ['Sunset Hero', 'Gold Luxe', 'Lime Punch', 'Violet Drive', 'Story Serif', 'Candy Bounce', 'Chrome Wide', 'Neon Night', 'Magazine Mix'];

const Go = ({ onClick, children = 'Open the studio', big }) => (
  <button type="button" onClick={onClick} className={`btn-film pointer-events-auto rounded-2xl font-black cursor-pointer ${big ? 'h-16 px-10 text-lg sm:text-xl' : 'h-13 px-7 text-base'}`}>{children}</button>
);

/** Real caption templates on a ring. It turns by itself, follows a drag, and a click brings a card to the front. */
function StyleRing({ on }) {
  const ring = useRef(null);
  const cards = useMemo(() => SHOWN.map((name) => TEMPLATE_PRESETS.find((t) => t.name === name && t.kinetic)).filter(Boolean), []);
  const spin = useRef({ at: 0, speed: 0.22, held: null, to: null });
  useEffect(() => {
    if (!on) return undefined;
    let raf = 0;
    let last = performance.now();
    const step = (now) => {
      raf = requestAnimationFrame(step);
      const s = spin.current;
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (s.to !== null) { s.at += (s.to - s.at) * (1 - Math.exp(-7 * dt)); if (Math.abs(s.to - s.at) < 0.004) s.to = null; }
      else if (!s.held) { s.speed += ((calm() ? 0 : 0.22) - s.speed) * (1 - Math.exp(-1.6 * dt)); s.at += s.speed * dt; }
      [...(ring.current?.children || [])].forEach((el, i) => {
        const a = ((i / cards.length) * Math.PI * 2 + s.at) % (Math.PI * 2);
        const near = (Math.cos(a) + 1) / 2;
        el.style.transform = `translate(-50%, -50%) translateX(calc(${Math.sin(a).toFixed(4)} * min(38vw, 470px))) translateZ(${((near - 1) * 420).toFixed(1)}px) rotateY(${(Math.sin(a) * -38).toFixed(2)}deg)`;
        el.style.opacity = String(clamp(near * 1.5 - 0.12));
        el.style.zIndex = String(Math.round(near * 100));
        el.style.filter = near > 0.93 ? 'none' : `brightness(${(0.45 + near * 0.55).toFixed(2)})`;
      });
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [on, cards.length]);
  const grab = (e) => {
    const s = spin.current;
    let [x, moved, v] = [e.clientX, 0, 0];
    s.held = true;
    s.to = null;
    const move = (m) => { const d = (m.clientX - x) * 0.0042; x = m.clientX; moved += Math.abs(d); s.at += d; v = d * 60; };
    const up = () => {
      ['pointermove', 'pointerup', 'pointercancel'].forEach((k) => window.removeEventListener(k, k === 'pointermove' ? move : up));
      s.held = null;
      s.speed = clamp(v, -4, 4);
      const i = [...ring.current.children].indexOf(e.target.closest?.('[data-card]'));
      if (moved < 0.03 && i >= 0) { const want = -(i / cards.length) * Math.PI * 2; s.to = want + Math.round((s.at - want) / (Math.PI * 2)) * Math.PI * 2; }
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
  };
  return (
    <div onPointerDown={grab} className="relative w-full h-[230px] sm:h-[280px] cursor-grab active:cursor-grabbing pointer-events-auto touch-pan-y" style={{ perspective: 1100 }} aria-label="Caption styles, drag to turn">
      <div ref={ring} className="absolute inset-0" style={{ transformStyle: 'preserve-3d' }}>
        {cards.map((tpl) => (
          <div key={tpl.id} data-card className="absolute left-1/2 top-1/2 w-[230px] sm:w-[300px] p-2.5 rounded-2xl panel-3d will-change-transform">
            {on && <KineticThumb tpl={tpl} />}
            <p className="mt-2 text-sm font-bold text-slate-100 text-center">{tpl.name}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function Landing({ onEnter }) {
  const page = useRef(null);
  const canvas = useRef(null);
  const fire = useRef(null);
  const scene = useRef(null);
  const burn = useRef(null);
  const layers = useRef([]);
  const head = useRef(null);
  const [act, setAct] = useState(0);
  const [plain, setPlain] = useState(false);
  const leaving = useRef(0); // when the way into the studio was taken

  useEffect(() => { wakeEarly(); }, []); // for whoever works here: ready by the time the button is pressed
  const position = useCallback(() => { const el = page.current; return el ? el.scrollTop / (el.clientHeight * STEP) : 0; }, []);
  const goTo = (n) => page.current.scrollTo({ top: n * page.current.clientHeight * STEP, behavior: calm() ? 'auto' : 'smooth' });

  useEffect(() => {
    let gone = false;
    import('../three/landingScene').then(({ createLanding }) => {
      if (gone) return;
      scene.current = createLanding(canvas.current, { calm: calm(), onReady: () => { if (canvas.current) canvas.current.style.opacity = 1; } });
      scene.current.jump(position());
    }).catch(() => { if (!gone) setPlain(true); });
    import('../three/burn').then(({ createBurn }) => { if (!gone) burn.current = createBurn(fire.current); }).catch(() => {});
    return () => { gone = true; scene.current?.dispose(); burn.current?.dispose(); scene.current = null; burn.current = null; };
  }, [position]);

  // Everything that depends on how far the page is scrolled, once per frame
  useEffect(() => {
    let raf = 0;
    let shown = -1;
    let seen = 0;
    const step = () => {
      raf = requestAnimationFrame(step);
      const s = position();
      seen += (s - seen) * 0.16;
      scene.current?.set(s);
      const swap = (BURN[0] + BURN[1]) / 2;
      layers.current.forEach((el, i) => {
        if (!el) return;
        const d = seen - i;
        let v = clamp(1 - (Math.abs(d) - 0.24) / 0.2);
        if (i === 4) v = d < 0 ? v : seen < swap ? 1 : 0; // it burns away
        if (i === 5) v = seen >= swap ? 1 : 0;
        if (i === 0 && d < 0) v = 1;
        el.style.opacity = v;
        el.style.transform = `translateY(${(clamp(-d, -1, 1) * (i === 4 && d > 0 ? 0 : i === 5 ? 0 : 90)).toFixed(1)}px)`;
        el.style.visibility = v > 0.01 ? 'visible' : 'hidden';
      });
      if (head.current) head.current.style.left = `${clamp(seen / 5) * 100}%`;
      const out = leaving.current ? clamp((performance.now() - leaving.current) / 620) : 0;
      const x = clamp((seen - BURN[0]) / (BURN[1] - BURN[0]));
      burn.current?.set(out ? Math.sin((out * Math.PI) / 2) : Math.sin(x * Math.PI) ** 1.4, out ? 2 + out : x * 1.2);
      const now = Math.round(seen >= swap ? 5 : Math.min(4, seen));
      if (now !== shown) { shown = now; setAct(now); }
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [position]);

  const enter = () => {
    if (leaving.current) return;
    if (calm() || !burn.current) { onEnter(); return; }
    leaving.current = performance.now();
    setTimeout(onEnter, 640);
  };
  const share = (e) => { const r = page.current.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]; };
  const layer = (i, className, children) => <div ref={(el) => { layers.current[i] = el; }} data-act={i} className={`absolute inset-0 px-5 sm:px-10 lg:px-20 flex pointer-events-none will-change-transform ${className}`} style={{ visibility: i ? 'hidden' : 'visible', opacity: i ? 0 : 1 }}>{children}</div>;
  const line = 'font-display font-black tracking-[-0.03em] leading-[1.04] text-balance text-slate-50 [text-shadow:0_4px_40px_rgb(14_8_12/0.9)]';
  const under = 'mt-5 text-lg sm:text-xl font-medium leading-snug text-slate-200 text-balance [text-shadow:0_2px_18px_rgb(14_8_12)]';
  const beside = 'max-lg:flex-col max-lg:justify-start max-lg:pt-24 max-lg:text-center lg:items-center';

  return (
    <div ref={page} data-landing onPointerMove={(e) => scene.current?.point(...share(e))} onClick={(e) => { if (!e.target.closest('button, [data-card]')) scene.current?.tap(...share(e)); }} className="h-dvh overflow-y-auto overflow-x-hidden bg-slate-950">
      <div className="sticky top-0 h-dvh overflow-hidden">
        <div className="absolute inset-0" style={{ background: 'radial-gradient(70vmax 46vmax at 62% 38%, #41162a, transparent 70%), radial-gradient(60vmax 44vmax at 12% 92%, #0a3a38, transparent 70%), #0e080c' }} />
        {plain ? <div className="leaks" /> : <canvas ref={canvas} aria-hidden="true" className="absolute inset-0 w-full h-full transition-opacity duration-1000" style={{ opacity: 0 }} />}

        <main>
          {layer(0, 'items-center justify-center text-center', (
            <div className="pt-24 sm:pt-28">
              <h1 className={`${line} text-[clamp(2.3rem,8.4vw,7.4rem)]`}>You talk.<br /><span className="bg-gradient-to-r from-marigold via-tangerine to-hotpink bg-clip-text text-transparent [text-shadow:none]">REELIX edits.</span></h1>
              <p className={under}>Raw Tamil or Tanglish video in. Finished reel out.</p>
              <div className="mt-8"><Go onClick={enter} big /></div>
            </div>
          ))}
          {layer(1, beside, (
            <div className="lg:max-w-[46%]">
              <h2 className={`${line} text-[clamp(2.2rem,5.6vw,5rem)]`}>One reel.<br />A whole evening gone.</h2>
              <p className={under}>Silences, umms, second takes. And every caption typed by hand.</p>
            </div>
          ))}
          {layer(2, 'justify-center text-center items-start pt-28 sm:pt-32', (
            <div>
              <h2 className={`${line} text-[clamp(2.2rem,6.2vw,5.6rem)]`}>The bad bits fall out.</h2>
              <p className={under}>REELIX listens and cuts every pause, stammer and repeat.</p>
            </div>
          ))}
          {layer(3, beside, (
            <div className="lg:max-w-[46%]">
              <h2 className={`${line} text-[clamp(2.2rem,5.6vw,5rem)]`}>Every word,<br />on time.</h2>
              <p className={under}>Tanglish captions that follow your voice.<br /><span className="text-marigold font-bold">Tap the phone to change the style.</span></p>
            </div>
          ))}
          {layer(4, 'flex-col items-center justify-center text-center gap-5 sm:gap-8 pb-10', (
            <>
              <div>
                <h2 className={`${line} text-[clamp(2.1rem,5.4vw,4.8rem)]`}>Then make it yours.</h2>
                <p className={`${under} !mt-3`}>{TEMPLATE_PRESETS.length} caption styles. Film burns, music, your own voice. Up to 4K.</p>
              </div>
              <StyleRing on={act === 4 || act === 3} />
            </>
          ))}
          {layer(5, 'items-center justify-center text-center', (
            <div>
              <h2 className={`${line} text-[clamp(2.5rem,7.6vw,6.8rem)]`}>Your next reel<br />is one take away.</h2>
              <div className="mt-10"><Go onClick={enter} big /></div>
            </div>
          ))}
        </main>

        <header className="absolute top-0 inset-x-0 z-20 px-4 sm:px-8 pt-4 sm:pt-6 flex items-center justify-between">
          <button type="button" onClick={() => goTo(0)} aria-label="REELIX, back to the start" className="cursor-pointer"><Logo /></button>
          <button type="button" onClick={enter} className="h-11 px-5 rounded-full border border-slate-500 bg-slate-950/60 backdrop-blur hover:bg-slate-50 hover:text-slate-950 text-sm font-bold text-slate-50 cursor-pointer transition-colors">Open the studio</button>
        </header>

        {/* The page is a timeline as well: the playhead shows where you are, a click goes there */}
        <nav aria-label="Parts of this page" className="absolute z-20 bottom-4 sm:bottom-6 left-1/2 -translate-x-1/2 w-[min(560px,calc(100vw-48px))]">
          <div className="relative h-9 rounded-lg border border-slate-600/80 bg-slate-950/70 backdrop-blur flex overflow-visible">
            {SCENES.map((name, i) => <button key={name} type="button" onClick={() => goTo(i)} aria-label={name} aria-current={act === i ? 'step' : undefined} title={name} className={`flex-1 m-[3px] rounded-[5px] text-[11px] font-bold truncate px-1 cursor-pointer transition-colors ${act === i ? 'bg-marigold text-slate-950' : 'bg-slate-800/80 text-slate-300 hover:bg-slate-700'}`}><span className="max-sm:hidden">{name}</span></button>)}
            <i ref={head} aria-hidden="true" className="absolute -top-1.5 -bottom-1.5 w-0.5 -ml-px bg-white shadow-[0_0_10px_#ff7a1a] pointer-events-none" style={{ left: 0 }} />
          </div>
        </nav>
        <canvas ref={fire} aria-hidden="true" className="absolute inset-0 w-full h-full z-30 pointer-events-none" style={{ visibility: 'hidden' }} />
      </div>
      <div style={{ height: `${5 * STEP * 100}dvh` }} aria-hidden="true" />
    </div>
  );
}
