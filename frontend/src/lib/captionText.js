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
  if (caption.own) return retimed({ ...caption, translated_text: text, words: next.map((word, i) => ({ ...(old.length === next.length ? old[i] : old.find((w) => w.word === word) || {}), word })) });
  if (next.length === old.length) {
    return { ...caption, translated_text: text, words: next.map((word, i) => ({ ...old[i], word })) };
  }
  // Words that are still there keep the look they were given
  const looks = old.filter((w) => w.look || w.em).map((w) => ({ key: cleanWord(w.word).toLowerCase(), own: { ...(w.look && { look: w.look }), ...(w.em && { em: true }) } }));
  const lookFor = (word) => {
    const i = looks.findIndex((l) => l.key === cleanWord(word).toLowerCase());
    return i === -1 ? {} : looks.splice(i, 1)[0].own;
  };
  const total = next.reduce((n, w) => n + w.length + 1, 0) || 1;
  let t = caption.start;
  const words = next.map((word) => {
    const start = t;
    t += ((caption.end - caption.start) * (word.length + 1)) / total;
    return { word, start: round3(start), end: round3(t), ...lookFor(word) };
  });
  return { ...caption, translated_text: text, words };
}

/** A text the editor wrote was never spoken: its words come in one right after the other, and then it stands. */
export function retimed(caption) {
  const n = (caption.words || []).length;
  const pace = Math.min(0.12, Math.max(0, caption.end - caption.start) / Math.max(1, n * 2));
  return { ...caption, words: (caption.words || []).map((w, i) => ({ ...w, start: round3(caption.start + i * pace), end: round3(caption.start + (i + 1) * pace) })) };
}

const number = (v, usual, lo, hi) => (Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : usual);

/**
 * { dx, dy, size, rot, font } of a word that was moved or restyled on its own, or null when it stands where the line puts it.
 * dx and dy are shares of the video's width and height, away from that place. Mirrors word_look() in rendering.py.
 */
export function lookOf(word) {
  const q = word?.look;
  if (!q || typeof q !== 'object') return null;
  const look = { dx: number(q.dx, 0, -1.5, 1.5), dy: number(q.dy, 0, -1.5, 1.5), size: number(q.size, 1, 0.2, 5), rot: number(q.rot, 0, -360, 360), font: typeof q.font === 'string' && q.font ? q.font : null };
  return look.font || look.dx || look.dy || look.rot || look.size !== 1 ? look : null;
}

/** The caption with a look for one word; null puts it back into its line. */
export function withLook(caption, index, look) {
  const aligned = (caption.words || []).length === splitWords(caption.translated_text).length ? caption : withText({ ...caption, words: [] }, caption.translated_text);
  return { ...aligned, words: aligned.words.map((w, i) => {
    if (i !== index) return w;
    const { look: _old, ...rest } = w;
    return look && lookOf({ look }) ? { ...rest, look } : rest;
  }) };
}

/** The caption with one word retyped. */
export function withWord(caption, index, text) {
  const words = splitWords(caption.translated_text);
  const next = text.trim().replace(/\s+/g, '');
  return next ? withText(caption, words.map((w, i) => (i === index ? next : w)).join(' ')) : caption;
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

/**
 * Words of caption `at` go over to the caption before or after it. The order of the talk stays, so everything in front of the last chosen
 * word goes along to the caption before, and everything behind the first one to the caption after. Each caption is then on screen while its own
 * words are said. `special(caption)`: the numbers of its special words now, which go along too.
 * Returns { captions, at: where the words are now, picked: their numbers there }, or null when there is no such caption.
 */
export function moveWords(captions, at, chosen, direction, special = () => []) {
  const back = direction === 'previous';
  const to = at + (back ? -1 : 1);
  if (!captions[at] || !captions[to] || !chosen.length) return null;
  const count = (c) => splitWords(c.translated_text).length;
  const own = [at, to].some((i) => captions[i].chosen || (captions[i].words || []).some((w) => w.em));
  const [from, goal] = [at, to].map((i) => {
    const c0 = captions[i];
    const c1 = (c0.words || []).length === count(c0) ? c0 : withText({ ...c0, words: [] }, c0.translated_text);
    const now = new Set(own ? special(c0) : []);
    return own ? { ...c1, chosen: true, words: c1.words.map((w, k) => { const { em: _, ...rest } = w; return now.has(k) ? { ...rest, em: true } : rest; }) } : c1;
  });
  const cut = back ? Math.max(...chosen) + 1 : Math.min(...chosen);
  const [first, last] = [from.words.slice(0, cut), from.words.slice(cut)];
  const [moved, rest] = back ? [first, last] : [last, first];
  if (!moved.length) return null;
  const together = back ? [...goal.words, ...moved] : [...moved, ...goal.words];
  const text = (words) => words.map((w) => w.word).join(' ');
  const names = [...(from.keywords || []), ...(goal.keywords || [])];
  const keys = (words) => [...new Set(own ? words.filter((w) => w.em).map((w) => cleanWord(w.word)).filter(Boolean) : names.filter((k) => words.some((w) => cleanWord(w.word).toLowerCase() === cleanWord(String(k)).toLowerCase())))];
  const next = { ...goal, words: together, translated_text: text(together), keywords: keys(together) };
  const left = { ...from, words: rest, translated_text: text(rest), keywords: keys(rest) };
  // The caption that gets them begins earlier or stays longer; the other one makes room
  if (back) {
    const border = rest.length ? rest[0].start : from.end;
    if (border > goal.start && border <= from.end) { next.end = Math.max(goal.end, border); left.start = Math.max(from.start, Math.min(border, from.end - 0.1)); }
  } else {
    const border = rest.length ? moved[0].start : from.start;
    if (border < goal.end && border >= from.start) { next.start = Math.min(goal.start, border); left.end = Math.min(from.end, Math.max(border, from.start + 0.1)); }
  }
  const list = captions.map((c, i) => (i === to ? next : i === at ? left : c)).filter((_, i) => i !== at || rest.length);
  return { captions: list.map((c, i) => (c.id === i + 1 ? c : { ...c, id: i + 1 })), at: list.indexOf(next), picked: [...chosen].sort((a, b) => a - b).map((i) => (back ? goal.words.length + i : i - cut)) };
}
