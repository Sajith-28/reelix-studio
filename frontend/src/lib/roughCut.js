/**
 * REELIX — rough-cut and roto helpers for the live preview.
 *
 * Mirrors backend/services/timeline.py (and roto_style() in roto.py) so the
 * preview skips exactly the frames and words the export removes.
 * Held together by backend/tests/test_roughcut_parity.py. Pure, no DOM.
 */

const SPEECH_KINDS = new Set(['stutter', 'retake', 'filler', 'noise', 'manual']);
const MIN_KEEP_FRAMES = 3;

export const CUT_KINDS = {
  silence: { label: 'Silence', color: '#64748b' },
  stutter: { label: 'Stammer', color: '#f97316' },
  retake: { label: 'Retake', color: '#ef4444' },
  filler: { label: 'Filler', color: '#eab308' },
  noise: { label: 'Unclear sound', color: '#a855f7' },
  manual: { label: 'Manual', color: '#22d3ee' },
};

const isOn = (c) => c.enabled !== false;

/** [[firstFrame, endFrameExclusive]] of the source that survives the enabled cuts. */
export function keepRanges(cuts, duration, fps) {
  const total = Math.round(duration * fps);
  const spans = (cuts || []).filter(isOn)
    .map((c) => [Math.max(0, Math.round(c.start * fps)), Math.min(total, Math.round(c.end * fps))])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const keeps = [];
  let cursor = 0;
  for (const [a, b] of spans) {
    if (b <= a) continue;
    if (a - cursor >= MIN_KEEP_FRAMES) keeps.push([cursor, a]);
    cursor = Math.max(cursor, b);
  }
  if (total - cursor >= MIN_KEEP_FRAMES || !keeps.length) keeps.push([cursor, Math.max(total, cursor)]);
  return keeps.filter(([a, b]) => b > a);
}

export function editedDuration(keeps, fps) {
  return keeps.reduce((sum, [a, b]) => sum + b - a, 0) / fps;
}

/** Where playback should jump from `t`: null = keep playing, Infinity = nothing left to play. */
export function skipTarget(t, keeps, fps) {
  const f = t * fps + 0.01;
  for (const [a, b] of keeps) {
    if (f < a) return a / fps + 0.001;
    if (f < b) return null;
  }
  return Infinity;
}

export function wordIsCut(word, cuts) {
  if (word?.start == null || word?.end == null) return false;
  const mid = (word.start + word.end) / 2;
  return (cuts || []).some((c) => isOn(c) && SPEECH_KINDS.has(c.kind) && c.start <= mid && mid < c.end);
}

const textWords = (c) => (c.translated_text || '').split(/\s+/).filter(Boolean);

/** Captions minus the words that were cut, still on source time. */
export function visibleCaptions(captions, cuts) {
  const out = [];
  for (const c of captions || []) {
    const words = c.words || [];
    if (c.estimated || !words.length || words.length !== textWords(c).length) {
      if (!wordIsCut(c, cuts)) out.push(c);
      continue;
    }
    const kept = words.filter((w) => !wordIsCut(w, cuts));
    if (kept.length === words.length) {
      out.push(c);
    } else if (kept.length) {
      out.push({
        ...c,
        words: kept,
        translated_text: kept.map((w) => w.word).join(' '),
        start: words[0] !== kept[0] ? Math.max(c.start, kept[0].start) : c.start,
        end: words[words.length - 1] !== kept[kept.length - 1] ? Math.min(c.end, kept[kept.length - 1].end) : c.end,
      });
    }
  }
  return out;
}

/** New settings return a fresh cut list; anything the user decided by hand is carried over. */
export function mergeCuts(previous, next) {
  const touched = (previous || []).filter((c) => c.touched && c.kind !== 'manual');
  const merged = next.map((c) => {
    const mine = touched.find((t) => t.kind === c.kind && t.start < c.end && c.start < t.end);
    return mine ? { ...c, enabled: mine.enabled, touched: true } : c;
  });
  return [...merged, ...(previous || []).filter((c) => c.kind === 'manual')]
    .sort((a, b) => a.start - b.start || a.end - b.end)
    .map((c, i) => ({ ...c, id: i + 1 }));
}

/** Gives edited text word timings: same word count keeps the real ones, otherwise they are shared out by length. */
export function retimeWords(caption, text) {
  const tokens = text.split(/\s+/).filter(Boolean);
  const old = caption.words || [];
  if (old.length === tokens.length && old.every((w) => w && typeof w === 'object')) {
    return { words: old.map((w, i) => ({ ...w, word: tokens[i] })), estimated: !!caption.estimated };
  }
  const total = tokens.reduce((n, t) => n + t.length + 1, 0) || 1;
  const span = caption.end - caption.start;
  let t = caption.start;
  const words = tokens.map((word) => {
    const start = t;
    t += (span * (word.length + 1)) / total;
    return { word, start: Math.round(start * 1000) / 1000, end: Math.round(t * 1000) / 1000 };
  });
  return { words, estimated: true };
}

// ───────────────────────────── Roto ─────────────────────────────

export function isBehindPerson(caption, style) {
  return style?.rotoMode === 'all' || (style?.rotoMode === 'picked' && !!caption?.roto);
}

/** The style behind-the-person captions use. */
export function rotoStyle(style) {
  return {
    ...style,
    yPercent: style.rotoYPercent ?? 30,
    position: 'custom',
    fontSize: Math.round((Number(style.fontSize) || 32) * (style.rotoScale ?? 1.5)),
    maxWordsPerLine: style.rotoWordsPerLine ?? 2,
  };
}
