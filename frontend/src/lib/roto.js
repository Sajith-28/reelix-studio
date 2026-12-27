/**
 * REELIX — roto text: captions placed behind the person.
 * heroStyle() mirrors hero_style() in backend/services/roto.py, so preview and export match.
 */

export const ROTO_FONTS = ['Anton', 'Archivo Expanded', 'Bebas Neue', 'Poppins', 'Unbounded', 'League Spartan', 'Playfair Display', 'Luckiest Guy'];
const HERO_BASE = 30;

export function heroStyle(style) {
  return {
    ...style,
    renderer: 'dom', mixBlendMode: 'normal', fontFamily: style.rotoFont || 'Anton', fontWeight: 900, accentFontFamily: null, captionLayout: null, kinetic: false,
    fontSize: Math.round(HERO_BASE * (style.rotoScale || 2.4)), color: style.rotoColor || '#ffffff',
    xPercent: style.rotoX ?? 50, yPercent: style.rotoY ?? 30, position: 'custom',
    maxWordsPerLine: style.rotoWords || 2, textTransform: 'uppercase', letterSpacing: 0, lineHeight: 1.05,
    highlightMode: 'none', karaoke: false, activeScale: 1, italic: false, flipH: false, backgroundColor: 'transparent',
    borderStyle: 1, bgPadding: 0, strokeWidth: 0, textAlign: 'center', shadowType: 'cinematic', shadowBlur: 16,
    shadowOpacity: 0.35, shadowDistance: 3, shadowColor: '#000000', maxWidth: 0.96, transition: 'Fade In + Slide Up',
  };
}

/** Dragging / resizing a roto caption on the video edits the roto settings, not the normal caption style. */
export function toRotoUpdates(updates) {
  const out = {};
  for (const [k, v] of Object.entries(updates)) {
    if (k === 'xPercent') out.rotoX = v;
    else if (k === 'yPercent') out.rotoY = v;
    else if (k === 'fontSize') out.rotoScale = Math.round((v / HERO_BASE) * 100) / 100;
    else if (k === 'maxWordsPerLine') out.rotoWords = v;
  }
  return out;
}

/** Flags short, punchy lines at least `spacing` seconds apart. */
export function pickHeroLines(captions, spacing = 4) {
  let last = -Infinity;
  return captions.map((c) => {
    const words = (c.translated_text || '').split(/\s+/).filter(Boolean);
    const good = (c.keywords || []).length > 0 && words.length <= 3 && c.end - c.start >= 0.45 && c.start - last >= spacing;
    if (good) last = c.start;
    return { ...c, behind: good };
  });
}

/** Changes whenever the set of roto ranges changes, i.e. when the matte must be rebuilt. */
export const rotoKey = (videoUrl, captions) =>
  `${videoUrl}|${captions.filter((c) => c.behind).map((c) => `${c.start}-${c.end}`).join(',')}`;
