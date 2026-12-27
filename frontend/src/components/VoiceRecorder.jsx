/** REELIX — speaking over the video: it plays without sound from the playhead while the microphone records. */
import { useEffect, useRef, useState } from 'react';
import { clock } from '../lib/timeline';

const WHY = {
  NotAllowedError: 'The browser may not use your microphone. Click the icon left of the address, allow the microphone, and try again.',
  NotFoundError: 'No microphone was found. Plug one in and try again.',
  NotReadableError: 'Another program is using your microphone. Close it and try again.',
};
const quiet = 'h-10 px-4 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-bold text-slate-100 cursor-pointer';
const loud = 'btn-film btn-film-sm h-10 px-5 rounded-xl text-sm font-black';

export default function VoiceRecorder({ start, name, isPlaying, onRoll, onHalt, onUse, onClose }) {
  const [at, setAt] = useState('ready'); // ready → asking → 3, 2, 1 → recording → take
  const [problem, setProblem] = useState('');
  const [take, setTake] = useState(null); // { file, url }
  const [seconds, setSeconds] = useState(0);
  const meter = useRef(null);
  const gear = useRef({});
  const rolled = useRef(false); // the video has started to play for this take

  const letGo = () => {
    const g = gear.current;
    gear.current = {};
    clearInterval(g.timer);
    cancelAnimationFrame(g.raf);
    if (g.recorder && g.recorder.state !== 'inactive') { g.recorder.onstop = null; g.recorder.stop(); }
    g.stream?.getTracks().forEach((t) => t.stop());
    g.sound?.close().catch(() => {});
  };
  const stop = () => { const r = gear.current.recorder; if (r && r.state !== 'inactive') r.stop(); };
  const close = () => { letGo(); onHalt(); onClose(); };
  useEffect(() => () => letGo(), []);
  useEffect(() => () => { if (take) URL.revokeObjectURL(take.url); }, [take]);

  const roll = () => {
    const g = gear.current;
    const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find((t) => MediaRecorder.isTypeSupported(t));
    const parts = [];
    g.recorder = new MediaRecorder(g.stream, type ? { mimeType: type } : undefined);
    g.recorder.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
    g.recorder.onstop = () => {
      const kind = g.recorder.mimeType || type || 'audio/webm';
      const file = new File(parts, `${name}.${kind.includes('mp4') ? 'm4a' : 'webm'}`, { type: kind.split(';')[0] });
      letGo();
      onHalt();
      setTake({ file, url: URL.createObjectURL(file) });
      setAt('take');
    };
    g.recorder.onstart = () => {
      const began = performance.now();
      const ear = g.ear;
      const data = ear && new Uint8Array(ear.fftSize);
      const draw = () => {
        setSeconds((performance.now() - began) / 1000);
        if (ear && meter.current) { ear.getByteTimeDomainData(data); meter.current.style.width = `${Math.min(100, data.reduce((m, v) => Math.max(m, Math.abs(v - 128)), 0) * 1.4)}%`; }
        g.raf = requestAnimationFrame(draw);
      };
      draw();
      onRoll();
    };
    rolled.current = false;
    setAt('recording');
    g.recorder.start(500);
  };

  const begin = async () => {
    setProblem('');
    setTake(null);
    setSeconds(0);
    setAt('asking');
    const g = {};
    gear.current = g;
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw new Error('This browser cannot record. Open REELIX in Chrome.');
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (gear.current !== g) { stream.getTracks().forEach((t) => t.stop()); return; } // closed while the browser was asking
      g.stream = stream;
      try {
        g.sound = new AudioContext();
        g.ear = g.sound.createAnalyser();
        g.sound.createMediaStreamSource(stream).connect(g.ear);
      } catch { /* no level is shown then */ }
      let n = 3;
      setAt(n);
      g.timer = setInterval(() => { n -= 1; if (n) setAt(n); else { clearInterval(g.timer); roll(); } }, 800);
    } catch (err) {
      letGo();
      setProblem(WHY[err.name] || err.message);
      setAt('ready');
    }
  };

  // The end of the video, or a click on pause, ends the take as well
  useEffect(() => {
    if (at !== 'recording') return;
    if (isPlaying) rolled.current = true;
    else if (rolled.current) stop();
  }, [isPlaying, at]);
  useEffect(() => {
    const key = (e) => { if (e.key === 'Escape') { e.stopImmediatePropagation(); close(); } };
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  });

  return (
    <section data-voice aria-label="Record your voice" className="fixed z-[65] left-1/2 -translate-x-1/2 bottom-4 lg:bottom-6 w-[min(26rem,calc(100vw-24px))] p-4 rounded-2xl bg-slate-900 border border-slate-600 shadow-2xl space-y-3">
      <div className="flex items-center justify-between gap-2"><h3 className="text-sm font-black text-slate-50">Record your voice</h3><button type="button" onClick={close} aria-label="Close" className="w-7 h-7 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold cursor-pointer">✕</button></div>
      {problem && <p role="alert" className="p-2.5 rounded-xl bg-hotpink/15 border border-hotpink/60 text-xs leading-relaxed text-[#ffd9e6]">{problem}</p>}
      {(at === 'ready' || at === 'asking') && <>
        <p className="text-xs leading-relaxed text-slate-300">The video plays without sound from {clock(start)} while you speak. Your voice is put on the timeline right there.</p>
        <button type="button" onClick={begin} disabled={at === 'asking'} className={`${loud} disabled:opacity-60`}>{at === 'asking' ? 'Allow the microphone in your browser' : '● Start recording'}</button>
      </>}
      {typeof at === 'number' && <p role="status" className="text-center text-6xl font-black text-marigold tabular-nums">{at}</p>}
      {at === 'recording' && <>
        <div role="status" className="flex items-center gap-2 text-sm font-bold text-slate-50"><span className="w-3 h-3 rounded-full bg-hotpink animate-pulse" />Recording <span className="tabular-nums text-marigold">{seconds.toFixed(1)}s</span></div>
        <div className="h-2.5 rounded-full bg-slate-800 overflow-hidden" aria-hidden="true"><div ref={meter} className="h-full rounded-full bg-gradient-to-r from-emerald-400 via-marigold to-hotpink" style={{ width: 0 }} /></div>
        <button type="button" onClick={stop} className={loud}>■ Stop</button>
      </>}
      {at === 'take' && take && <>
        <audio controls src={take.url} className="w-full h-10" />
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => { onClose(); onUse(take.file); }} className={loud}>Use it</button>
          <button type="button" onClick={begin} className={quiet}>Record again</button>
          <button type="button" onClick={close} className={quiet}>Throw away</button>
        </div>
      </>}
    </section>
  );
}
