/** One kinetic caption at one moment (see lib/kinetic.js). Used on the video and, in small, on the template cards. */
import { useEffect, useMemo, useState } from 'react';
import { TAMIL_FONTS, buildShadowFilter, hexToRgba, nearestFontWeight } from '../lib/captionStyle';
import { BLOCK_STEPS, GAP, faceOf, isKey, kineticLayout, shown, wordState, wordTimes } from '../lib/kinetic';

const PAD = 0.24; // em around the letters, so that a gradient also reaches the parts that stick out of their box

const fontCss = (face) => ({ fontFamily: face.fontFamily, fontWeight: nearestFontWeight(face.fontFamily, face.fontWeight), fontStyle: face.italic ? 'italic' : 'normal' });

/** Colour or gradient of the letters. A gradient across runs over the whole row, `left` and `width` in em. */
function paint([a, b, dir], line, left, width) {
  if (!b) return { color: a };
  const stops = dir === 'x' ? `90deg, ${a} ${PAD - left}em, ${b} ${PAD - left + width}em` : `180deg, ${a} ${PAD + line * 0.2}em, ${b} ${PAD + line * 0.8}em`;
  return { color: 'transparent', backgroundImage: `linear-gradient(${stops})`, WebkitBackgroundClip: 'text', backgroundClip: 'text' };
}

export default function KineticCaption({ words, style, keywords, start, end, time, limit, lookAt, width = 0, height = 0, ghost = false }) {
  const [fonts, setFonts] = useState(0);
  useEffect(() => {
    const again = () => setFonts((n) => n + 1);
    document.fonts?.addEventListener?.('loadingdone', again);
    return () => document.fonts?.removeEventListener?.('loadingdone', again);
  }, []);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- `fonts`: measured again once a font has arrived
  const { rows, height: high } = useMemo(() => kineticLayout(words, style, limit, keywords), [words, style, limit, keywords, fonts]);
  const times = wordTimes(words, start, end);
  const heroic = style.kineticLayout === 'hero';
  const single = style.kineticLayout === 'one';
  const line = Number(style.lineHeight) || 1.05;
  const shadow = buildShadowFilter(style);
  const stroke = Number(style.strokeWidth) || 0;
  const block = style.shadowType === 'block' ? Number(style.shadowDistance) || 0 : 0;
  const side = style.textAlign === 'left' ? 'start' : style.textAlign === 'right' ? 'end' : 'center';
  const nowAt = times.findLastIndex((w) => time >= w.start);

  return (
    <div style={{ display: 'grid', height: `${high}em`, lineHeight: line, filter: heroic ? 'none' : shadow, isolation: 'isolate' }}>
      {rows.map((r) => {
        const face = faceOf(style, r.role);
        const rowTimes = { start: r.first === 0 ? start : times[r.first].start, next: times[r.first + r.words.length - 1].next, last: r.first + r.words.length === words.length };
        const spacing = r.role === 'small' ? 0 : (Number(style.letterSpacing) || 0) / (Number(style.fontSize) || 28);
        return (
          <div key={r.first} style={{
            gridArea: '1 / 1', justifySelf: side, alignSelf: 'start', display: 'flex', alignItems: 'baseline', whiteSpace: 'nowrap', columnGap: `${GAP}em`,
            fontSize: `${r.scale}em`, marginTop: `${r.y / r.scale}em`, height: `${line}em`, letterSpacing: `${spacing}em`, zIndex: r.role === 'small' ? 1 : 0,
            filter: heroic ? shadow : 'none', ...fontCss(face),
          }}>
            {r.words.map((w, j) => {
              const i = r.first + j;
              const off = single && i !== Math.max(0, nowAt);
              const s = wordState(style, { ...times[i], row: rowTimes, hero: r.role === 'hero', key: isKey(w, keywords), last: i === words.length - 1 }, start, time);
              const text = shown(w, style, r.role);
              const colours = s.boxed ? [style.highlightTextColor || '#0b0b0b']
                : s.strong ? [style.highlightColor || '#facc15', style.highlightColor2, style.gradientDir]
                : [!s.said && style.futureColor ? style.futureColor : r.role === 'small' && style.accentColor ? style.accentColor : style.color || '#ffffff', r.role === 'small' ? null : style.color2, style.gradientDir];
              const glow = s.strong && style.glowSize ? style.glowColor || style.highlightColor : null;
              const filter = [s.blur > 0.001 && `blur(${s.blur}em)`, glow && `drop-shadow(0 0 ${style.glowSize}px ${hexToRgba(glow, 0.9)}) drop-shadow(0 0 ${style.glowSize * 2}px ${hexToRgba(glow, 0.55)})`].filter(Boolean).join(' ');
              const motion = `translateY(${s.drop}em) rotate(${s.turn}deg) scale(${s.scale})`;
              const opacity = ghost && !off ? Math.max(0.35, s.opacity) : s.opacity;
              const padded = { display: 'inline-block', padding: `${PAD}em`, margin: `${-PAD}em` };
              const under = (stroke > 0 || block > 0) && !s.boxed;
              const inside = (
                <>
                  {s.boxed && <span aria-hidden="true" style={{ position: 'absolute', inset: '-0.03em -0.17em', zIndex: -1, background: style.highlightBg || '#facc15', borderRadius: `${style.bgRadius ?? 8}px` }} />}
                  {under && (
                    <span aria-hidden="true" style={{
                      ...padded, position: 'absolute', left: 0, top: 0, zIndex: -1, color: style.strokeColor || '#000000', WebkitTextStroke: `${stroke}px ${style.strokeColor || '#000000'}`, strokeLinejoin: 'round',
                      textShadow: block > 0 ? Array.from({ length: BLOCK_STEPS }, (_, n) => `${(block * 0.6 * (n + 1)) / BLOCK_STEPS}px ${(block * (n + 1)) / BLOCK_STEPS}px 0 ${style.shadowColor || '#000000'}`).join(', ') : 'none',
                    }}>{text}</span>
                  )}
                  <span style={{ ...padded, ...paint(colours, line, r.lefts[j], r.width) }}>{text}</span>
                </>
              );
              const word = { position: 'relative', display: 'inline-block', opacity, filter: filter || 'none', visibility: off ? 'hidden' : 'visible', isolation: 'isolate' };
              const mark = lookAt ? { 'data-word': i, ...(off && { 'data-off': '' }) } : {}; // only the caption on the video can be edited
              const look = lookAt?.(i);
              if (!look) return <span key={i} {...mark} style={{ ...word, transform: motion }}>{inside}</span>;
              // Its place in the line stays empty, so the other words do not move.
              const own = look.font && (TAMIL_FONTS.includes(look.font) || !/[\u0B80-\u0BFF]/.test(text)) ? fontCss({ fontFamily: look.font, fontWeight: face.fontWeight }) : {};
              return (
                <span key={i} style={{ position: 'relative', display: 'inline-block' }}>
                  <span style={{ visibility: 'hidden' }}>{text}</span>
                  <span {...mark} style={{ ...word, ...own, position: 'absolute', left: '50%', top: '50%', pointerEvents: 'auto',
                    transform: `translate(-50%, -50%) translate(${look.dx * width}px, ${look.dy * height}px) rotate(${look.rot}deg) scale(${look.size}) ${motion}` }}>
                    {inside}
                  </span>
                </span>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
