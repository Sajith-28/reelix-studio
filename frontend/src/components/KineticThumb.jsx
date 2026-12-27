/** A template card that plays its own caption, over and over, while it can be seen. */
import { useEffect, useRef, useState } from 'react';
import KineticCaption from './KineticCaption';

const LINES = {
  hero: [['Welcome', 0], ['to', 0.28], ['REELIX', 0.5]],
  one: [['Edit', 0], ['less', 0.5], ['post', 1.0], ['MORE', 1.5]],
  duo: [['Make', 0], ['it', 0.35], ['Beautiful', 0.7]],
  mix: [['Make', 0], ['it', 0.3], ['beautiful', 0.6], ['today', 1.15]],
  rows: [['Make', 0], ['every', 0.35], ['word', 0.75], ['count', 1.15]],
};
const LENGTH = 2.5;
const REST = 0.25;
const WIDE = 268;

export default function KineticThumb({ tpl }) {
  const box = useRef(null);
  const [time, setTime] = useState(1.3);
  const words = LINES[tpl.kineticLayout] || LINES.rows;
  const [list] = useState(() => words.map(([word, start]) => ({ word, start })));

  useEffect(() => {
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return undefined;
    let raf = 0;
    let drawn = 0;
    const from = performance.now();
    const tick = (now) => {
      raf = requestAnimationFrame(tick);
      if (now - drawn < 30) return;
      drawn = now;
      setTime(((now - from) / 1000) % (LENGTH + REST));
    };
    const seen = new IntersectionObserver(([entry]) => {
      cancelAnimationFrame(raf);
      if (entry.isIntersecting) raf = requestAnimationFrame(tick);
    });
    seen.observe(box.current);
    return () => { seen.disconnect(); cancelAnimationFrame(raf); };
  }, []);

  const card = tpl.backgroundColor && tpl.backgroundColor !== 'transparent';
  const zoom = tpl.kineticLayout === 'hero' ? 0.62 : tpl.kineticLayout === 'one' ? 0.95 : tpl.kineticLayout === 'stack' ? 0.62 : tpl.kineticLayout === 'duo' ? 0.72 : 0.78;
  return (
    <div ref={box} className="relative h-[104px] rounded-lg overflow-hidden flex items-center justify-center bg-[radial-gradient(120%_120%_at_30%_10%,#4a4453_0%,#211d28_55%,#121016_100%)]">
      {time < LENGTH && (
        <div style={{ transform: `scale(${zoom})`, fontSize: `${tpl.fontSize}px`, textAlign: 'center', fontSynthesisWeight: 'none', flexShrink: 0,
          ...(tpl.flipH && { transform: `scale(${zoom}) scaleX(-1)` }),
          ...(card && { background: tpl.backgroundColor, borderRadius: `${tpl.bgRadius}px`, padding: `${tpl.bgPadding}px ${tpl.bgPadding * 1.6}px`, ...(tpl.cardShadow && { boxShadow: '0 4px 20px rgba(0, 0, 0, 0.38)' }) }) }}>
          <KineticCaption words={list} style={tpl} start={0} end={LENGTH} time={time} limit={(WIDE * 0.95) / zoom / tpl.fontSize} />
        </div>
      )}
    </div>
  );
}
