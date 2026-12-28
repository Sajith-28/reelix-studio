/** One kinetic caption at one moment (see lib/kinetic.js). Used on the video and, in small, on the template cards. */
import { useEffect, useMemo, useState } from 'react';
import { lookOf } from '../lib/captionText';
import { TAMIL_FONTS, buildShadowFilter, emphasisGlow, emphasisOf, hexToRgba, nearestFontWeight } from '../lib/captionStyle';
import { BLOCK_STEPS, GAP, faceOf, heroIndex, highlightSteps, isKey, kineticLayout, mix, shown, studioShadow, wordState, wordTimes } from '../lib/kinetic';

const INNER = { fontSize: '1em', marginTop: 0, marginBottom: 0 };
const CLIP = 0.28; // em below the baseline where a word that slides up comes into sight
const PAD = 0.3; // em around the letters, so that a gradient also reaches the parts that stick out of their box

const fontCss = (face) => ({ fontFamily: face.fontFamily, fontWeight: nearestFontWeight(face.fontFamily, face.fontWeight, face.italic), fontStyle: face.italic ? 'italic' : 'normal' });

/** Colour or gradient of the letters. A gradient across runs over the whole row, `left` and `width` in em. */
function paint(steps, dir, [top, end], left, width) {
  if (steps.length < 2) return { color: steps[0] };
  const [from, to] = dir === 'x' ? [PAD - left, PAD - left + width] : [PAD + top, PAD + end];
  const stops = steps.map((c, i) => `${c} ${from + ((to - from) * i) / (steps.length - 1)}em`).join(', ');
  return { color: 'transparent', backgroundImage: `linear-gradient(${dir === 'x' ? '90deg' : '180deg'}, ${stops})`, WebkitBackgroundClip: 'text', backgroundClip: 'text' };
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
  const heroic = style.kineticLayout === 'hero' || style.kineticLayout === 'duo';
  const underlined = style.highlightMode === 'underline';
  const single = style.kineticLayout === 'one';
  const line = Number(style.lineHeight) || 1.05;
  const shadow = style.shadowType === 'studio'
    ? studioShadow(style).map(([down, blur, opacity]) => `drop-shadow(0 ${down}px ${blur}px ${hexToRgba(style.shadowColor || '#000000', opacity)})`).join(' ')
    : buildShadowFilter(style);
  const bevel = Number(style.bevel) || 0;
  const pickedAt = style.kineticLayout === 'mix' ? heroIndex(words, keywords) : -1;
  const stroke = Number(style.strokeWidth) || 0;
  const block = style.shadowType === 'block' ? Number(style.shadowDistance) || 0 : 0;
  const side = style.textAlign === 'left' ? 'start' : style.textAlign === 'right' ? 'end' : 'center';
  const nowAt = times.findLastIndex((w) => time >= w.start);

  return (
    <div style={{ display: 'grid', height: `${high}em`, lineHeight: line, filter: heroic ? 'none' : shadow, isolation: 'isolate' }}>
      {rows.map((r) => {
        const rowFace = faceOf(style, r.role);
        const rowTimes = { start: r.first === 0 ? start : times[r.first].start, next: times[r.first + r.words.length - 1].next, last: r.first + r.words.length === words.length };
        const spacing = r.role === 'small' ? 0 : (Number(style.letterSpacing) || 0) / (Number(style.fontSize) || 28);
        return (
          <div key={r.first} style={{
            gridArea: '1 / 1', justifySelf: side, alignSelf: 'start', display: 'flex', alignItems: 'baseline', whiteSpace: 'nowrap', columnGap: `${style.wordGap ?? GAP}em`,
            fontSize: `${r.scale}em`, marginTop: `${r.y / r.scale}em`, height: `${line}em`, letterSpacing: `${spacing}em`, zIndex: r.role === 'small' ? 1 : 0,
            filter: heroic ? shadow : 'none', ...fontCss(rowFace),
          }}>
            {r.words.map((w, j) => {
              const i = r.first + j;
              const off = single && i !== Math.max(0, nowAt);
              const pick = i === pickedAt;
              const small = r.role === 'small' || pick;
              const face = r.faces[j];
              const size = r.sizes[j];
              const base = (r.base - r.tops[j]) / size; // from the top of the word's box to its baseline, in its own em
              const s = wordState(style, { ...times[i], row: rowTimes, hero: r.role === 'hero', pick: small, key: isKey(w, keywords), last: i === words.length - 1 }, start, end, time);
              const look = lookAt ? lookAt(i) : lookOf(w);
              const calm = small && style.accentColor ? style.accentColor : style.color || '#ffffff'; // what it would be without
              const em = look?.em ? emphasisOf(style, calm) : null;
              if (em) Object.assign(s, { strong: true, ...(em.box && { boxed: true, lit: 1 }) });
              const grow = em && r.role !== 'hero' && !pick ? em.grow : 1;
              const text = shown(w, style, small ? 'small' : r.role);
              const colours = s.boxed ? [style.highlightTextColor || '#0b0b0b']
                : em ? (em.colour === (style.highlightColor || '#facc15') ? highlightSteps(style) : [em.colour])
                : s.strong ? highlightSteps(style)
                : [!s.said && style.futureColor ? style.futureColor : s.past && style.pastColor ? style.pastColor : small && style.accentColor ? style.accentColor : style.color || '#ffffff', small ? null : style.color2].filter(Boolean);
              const ink = [base - (r.role === 'hero' ? r.up : 0.74), base + (r.role === 'hero' ? Math.min(r.down, 0.1) : 0.02)]; // a gradient runs over the letters, not over the empty space around them
              const glow = !em && s.strong && style.glowSize ? style.glowColor || style.highlightColor : null;
              const filter = [s.blur > 0.001 && `blur(${s.blur}em)`, em?.glowSize && emphasisGlow(em), glow && `drop-shadow(0 0 ${style.glowSize}px ${hexToRgba(glow, 0.9)}) drop-shadow(0 0 ${style.glowSize * 2}px ${hexToRgba(glow, 0.55)})`].filter(Boolean).join(' ');
              const motion = `translateY(${s.drop}em) rotate(${s.turn}deg) scale(${s.scale})`;
              const opacity = ghost && !off ? Math.max(0.35, s.opacity) : s.opacity;
              const padded = { display: 'inline-block', padding: `${PAD}em`, margin: `${-PAD}em` };
              const under = (stroke > 0 || block > 0) && !s.boxed;
              const edge = (key, colour, shift) => <span key={key} aria-hidden="true" style={{ ...padded, position: 'absolute', left: 0, top: 0, zIndex: -1, color: colour, transform: `translateY(${shift}em)` }}>{text}</span>;
              const inside = (
                <>
                  {s.boxed && <span aria-hidden="true" style={{ position: 'absolute', inset: '-0.03em -0.17em', zIndex: -1, background: style.highlightBg || '#facc15', borderRadius: `${style.bgRadius ?? 8}px`,
                    transform: `scale(${0.8 + 0.2 * s.lit})`, ...(style.boxEdge && { boxShadow: `0 ${style.boxEdge}em 0 ${mix(style.highlightBg || '#facc15', '#000000', 0.35)}` }) }} />}
                  {underlined && s.active && <span aria-hidden="true" style={{ position: 'absolute', left: 0, right: 0, top: `${base + 0.13}em`, height: '0.12em', borderRadius: '0.06em', background: style.highlightBg || style.highlightColor, transform: `scaleX(${s.lit})`, transformOrigin: 'left center' }} />}
                  {under && (
                    <span aria-hidden="true" style={{
                      ...padded, position: 'absolute', left: 0, top: 0, zIndex: -1, color: style.strokeColor || '#000000', WebkitTextStroke: `${stroke}px ${style.strokeColor || '#000000'}`, strokeLinejoin: 'round',
                      textShadow: block > 0 ? Array.from({ length: BLOCK_STEPS }, (_, n) => `${(block * 0.6 * (n + 1)) / BLOCK_STEPS}px ${(block * (n + 1)) / BLOCK_STEPS}px 0 ${style.shadowColor || '#000000'}`).join(', ') : 'none',
                    }}>{text}</span>
                  )}
                  {bevel > 0 && !s.boxed && [edge('dark', mix(colours[colours.length - 1], '#000000', 0.45), bevel), edge('light', mix(colours[0], '#ffffff', 0.75), -bevel)]}
                  <span style={{ ...padded, ...paint(colours, style.gradientDir, ink, r.lefts[j] / size, r.width / size) }}>{text}</span>
                </>
              );
              const apart = pick ? { fontSize: `${size}em`, ...fontCss(face), letterSpacing: 0, marginTop: `${Math.min(0, r.tops[j]) / size}em`, marginBottom: '-0.5em' } : {};
              const word = { ...apart, position: 'relative', display: 'inline-block', opacity, filter: filter || 'none', visibility: off ? 'hidden' : 'visible', isolation: 'isolate' };
              const mark = lookAt ? { 'data-word': i, ...(off && { 'data-off': '' }) } : {}; // only the caption on the video can be edited
              if (!look) {
                const clipped = style.motion === 'reveal';
                const plain = <span key={i} {...mark} style={{ ...word, ...(pick && clipped && INNER), transform: motion }}>{inside}</span>;
                if (!clipped) return plain;
                // It comes up from behind an invisible edge just below the letters
                return <span key={i} style={{ display: 'inline-block', ...apart, clipPath: s.drop > 0.001 ? `inset(-1em -1em ${line - base - CLIP}em -1em)` : 'none' }}>{plain}</span>;
              }
              // Its place in the line stays empty, so the other words do not move.
              const own = look.font && (TAMIL_FONTS.includes(look.font) || !/[\u0B80-\u0BFF]/.test(text)) ? fontCss({ fontFamily: look.font, fontWeight: face.fontWeight }) : {};
              return (
                <span key={i} style={{ position: 'relative', display: 'inline-block', ...apart }}>
                  <span style={{ visibility: 'hidden' }}>{text}</span>
                  <span {...mark} style={{ ...word, ...(pick && INNER), ...own, position: 'absolute', left: '50%', top: '50%', pointerEvents: 'auto',
                    transform: `translate(-50%, -50%) translate(${look.dx * width}px, ${look.dy * height}px) rotate(${look.rot}deg) scale(${look.size * grow}) ${motion}` }}>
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
