/** REELIX — caption text helpers that keep word timings and visible text in agreement. */

/** Letters, digits and combining marks only (Tamil vowel signs are marks, which \w misses). */
export const cleanWord = (word) => (word || '').replace(/[^\p{L}\p{M}\p{N}_]/gu, '');

export const splitWords = (text) => (text || '').trim().split(/\s+/).filter(Boolean);

/**
 * Sets a caption's text. Same number of words: each keeps its exact spoken time. Otherwise the
 * caption's time is shared out by word length, so karaoke still works.
 */
export function withText(caption, text) {
  const next = splitWords(text);
  const old = caption.words || [];
  if (next.length === old.length) {
    return { ...caption, translated_text: text, words: next.map((word, i) => ({ ...old[i], word })) };
  }
  const total = next.reduce((n, w) => n + w.length + 1, 0) || 1;
  let t = caption.start;
  const words = next.map((word) => {
    const start = t;
    t += ((caption.end - caption.start) * (word.length + 1)) / total;
    return { word, start: round3(start), end: round3(t) };
  });
  return { ...caption, translated_text: text, words };
}

/** Splits a caption before word `index`, at that word's real start time (or at `time`). */
export function splitCaption(caption, index, time) {
  const tokens = splitWords(caption.translated_text);
  const aligned = (caption.words || []).length === tokens.length ? caption : withText(caption, caption.translated_text);
  const at = round3(time ?? aligned.words[index].start);
  const part = (a, b, start, end) => ({
    ...aligned, start, end, translated_text: tokens.slice(a, b).join(' '),
    words: aligned.words.slice(a, b).map((w) => ({ ...w, start: Math.max(start, w.start), end: Math.min(end, Math.max(w.end, w.start)) })),
  });
  return [part(0, index, caption.start, at), part(index, tokens.length, at, caption.end)];
}

const round3 = (v) => Math.round(v * 1000) / 1000;
