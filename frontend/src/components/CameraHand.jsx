/** Lies over the video while "Move the video by hand" is on: drag moves the picture, the wheel or two fingers zoom it. */
import { useEffect, useRef } from 'react';
import { momentAt, pulled, viewAt } from '../lib/camera';

export default function CameraHand({ width, height, videoRef, layers, options, onOptions, onPause, onDone }) {
  const box = useRef(null);
  const live = useRef({});
  live.current = { options, layers };
  const fingers = useRef(new Map());
  const now = () => videoRef.current?.currentTime || 0;
  const change = (by) => {
    const next = pulled(live.current.options, live.current.layers, now(), by);
    live.current.options = next;
    onOptions(next);
  };
  const changeRef = useRef(change);
  changeRef.current = change;
  useEffect(() => {
    const el = box.current;
    const wheel = (e) => { e.preventDefault(); e.stopPropagation(); changeRef.current({ factor: Math.exp(-e.deltaY * 0.0012) }); };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }, []);
  const down = (e) => {
    e.stopPropagation();
    onPause?.();
    e.currentTarget.setPointerCapture(e.pointerId);
    fingers.current.set(e.pointerId, [e.clientX, e.clientY]);
  };
  const move = (e) => {
    const was = fingers.current.get(e.pointerId);
    if (!was) return;
    const spread = () => { const [a, b] = [...fingers.current.values()]; return b ? Math.hypot(a[0] - b[0], a[1] - b[1]) : 0; };
    const before = spread();
    fingers.current.set(e.pointerId, [e.clientX, e.clientY]);
    const n = fingers.current.size;
    change({ dx: (e.clientX - was[0]) / width / n, dy: (e.clientY - was[1]) / height / n, factor: before > 20 ? spread() / before : 1 });
  };
  const up = (e) => fingers.current.delete(e.pointerId);
  const m = momentAt(layers, options, now());
  const [z] = viewAt(layers?.zoom, layers?.moments, options, now());
  return (
    <div ref={box} data-camera-hand className="absolute inset-0 z-40 cursor-grab active:cursor-grabbing touch-none ring-2 ring-inset ring-emerald-400" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
      <span aria-hidden="true" className="absolute inset-y-0 left-1/3 w-px bg-white/30" /><span aria-hidden="true" className="absolute inset-y-0 left-2/3 w-px bg-white/30" />
      <span aria-hidden="true" className="absolute inset-x-0 top-1/3 h-px bg-white/30" /><span aria-hidden="true" className="absolute inset-x-0 top-2/3 h-px bg-white/30" />
      <p className="absolute top-2 inset-x-2 text-center text-xs font-bold text-white bg-slate-950/85 rounded-lg px-2 py-1.5 pointer-events-none">
        {m ? 'Moving this zoom' : 'Moving the whole video'} · {Math.round(z * 100)}%<br /><span className="font-medium text-slate-300">Drag to move, scroll to zoom</span>
      </p>
      <button type="button" onPointerDown={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); onDone(); }} className="absolute bottom-3 left-1/2 -translate-x-1/2 px-5 py-2 rounded-xl btn-film text-sm font-black cursor-pointer">Done</button>
    </div>
  );
}
