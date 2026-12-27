/** REELIX — pictures, clips and sounds that were added on the timeline. backend/services/inserts.py draws and mixes the same things. */
import { apiFetch, resolveMediaUrl, sendFile } from './api';

export const isMoving = (file) => /\.(mp4|mov|webm|m4v)$/i.test(file || '');
const FADE = 0.18;
const RISE = 0.05;
const RISE_TIME = 0.3;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

/** Where a picture can be. `band` is the client's own look: across the top behind the speaker, over the waving line. */
export const PLACES = [['band', 'Top band'], ['behind', 'Behind person'], ['front', 'In front'], ['full', 'Full screen']];
export const SPOTS = [['Top', 0.2], ['Center', 0.5], ['Bottom', 0.78]];
export const placeOf = (e) => (e.layout === 'full' ? 'full' : e.layout === 'behind' ? 'band' : e.behind ? 'behind' : 'front');
export const placeValues = (place) => ({ band: { layout: 'behind' }, behind: { layout: 'card', behind: true }, front: { layout: 'card', behind: false }, full: { layout: 'full', behind: false } })[place];

/** The size a new picture starts with: as large as it can be without covering everything. */
export function startSize(ratio) {
  const ar = clamp(ratio || 1.5, 0.2, 5);
  return { ar, cw: Math.round(clamp(Math.min(0.8, 0.62 * ar), 0.25, 0.8) * 100) / 100 }; // a tall one is limited by its height
}

/** What an overlay can come in or go out with. backend/services/inserts.py (motion) moves it the same way in the export. */
export const OVERLAY_MOVES = (side) => [['Simple', [['usual', 'Soft'], ['fade', 'Fade'], ['pop', 'Pop'], ['zoomout', side === 'in' ? 'From large' : 'Grow'], ['spin', 'Spin']]],
  ['Slide', [['left', side === 'in' ? 'From left' : 'To the left'], ['right', side === 'in' ? 'From right' : 'To the right'], ['up', side === 'in' ? 'From above' : 'Upwards'], ['down', side === 'in' ? 'From below' : 'Downwards']]]];

/** One side of it. `p` runs from 0 (not there) to 1 (in place). */
function sideOf(kind, p) {
  const k = (1 - p) ** 3;
  const show = clamp(p / 0.35, 0, 1);
  return { none: {}, fade: { opacity: p }, pop: { opacity: show, scale: Math.max(0.02, 1 + 2.2 * (p - 1) ** 3 + 1.2 * (p - 1) ** 2) }, zoomout: { opacity: show, scale: 1 + 0.9 * k }, spin: { opacity: show, scale: 1 - 0.75 * k, turn: -200 * k },
    left: { dx: -k }, right: { dx: k }, up: { dy: -k }, down: { dy: k } }[kind] || {};
}

/** What a picture looks like `t` seconds after its start: { opacity, rise, dx: shares of the frame, scale, turn: degrees }. */
export function entrance(t, life, full, e = {}) {
  const fade = Math.min(FADE, life / 3);
  const usual = (kind) => !kind || kind === 'usual';
  const come = usual(e.ain) ? { opacity: clamp(t / fade, 0, 1), dy: full ? 0 : RISE * (1 - clamp(t / RISE_TIME, 0, 1)) ** 3 } : sideOf(e.ain, clamp(t / Math.min(e.ainT || 0.5, life / 2), 0, 1));
  const go = usual(e.aout) ? { opacity: clamp((life - t) / fade, 0, 1) } : sideOf(e.aout, clamp((life - t) / Math.min(e.aoutT || 0.5, life / 2), 0, 1));
  return { opacity: Math.min(come.opacity ?? 1, go.opacity ?? 1), rise: (come.dy || 0) + (go.dy || 0), dx: (come.dx || 0) + (go.dx || 0), scale: (come.scale ?? 1) * (go.scale ?? 1), turn: (come.turn || 0) + (go.turn || 0) };
}

/** Which second of a clip is on screen: the chosen part, again and again when its block is longer. */
export function clipTime(e, t, seconds) {
  const all = seconds || e.seconds || 8;
  const from = e.c1 != null ? Math.min(e.c0 || 0, Math.max(0, all - 0.2)) : 0;
  return from + (Math.max(0, t) % Math.max(0.2, (e.c1 != null ? Math.min(e.c1, all) : all) - from));
}

export const pictureUrl = (project, file) => resolveMediaUrl(project.client ? `/api/clients/${project.client}/proxy/${encodeURIComponent(file)}` : `/api/pictures/${project.job_id}/file/${encodeURIComponent(file)}`);

/** Everything added that can be heard: [{ id, sound, url, start, end, from, vol, main }]. `main`: how loud the video itself stays meanwhile. */
export function soundsOf(project, clips = []) {
  const url = (name) => resolveMediaUrl(`/uploads/media_${project.job_id}/sound/${encodeURIComponent(name)}`);
  return [...(project.audio || []).map((a) => ({ ...a, from: a.from || 0 })), ...clips.filter((c) => c.sound).map((c) => ({ ...c, from: c.c0 || 0, end: Math.min(c.end, c.start + (c.seconds || 1e6) - (c.c0 || 0)) }))]
    .filter((s) => s.end > s.start).map((s) => ({ id: s.id, sound: s.sound, url: url(s.sound), start: s.start, end: s.end, from: s.from, vol: s.vol ?? 1, main: s.main ?? 1, fadeIn: s.fadeIn || 0, fadeOut: s.fadeOut || 0 }));
}

async function send(path, file, fields, onProgress, signal) {
  const sent = await sendFile(file, onProgress, signal);
  const form = new FormData();
  Object.entries({ uploaded: sent.uploaded, filename: sent.name, size: sent.size }).forEach(([k, v]) => form.append(k, v));
  Object.entries(fields).forEach(([k, v]) => form.append(k, v));
  const res = await apiFetch(path, { method: 'POST', body: form });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The file could not be added.');
  return data;
}
export const sendPicture = (project, file, onProgress, signal) => send('/api/pictures/upload', file, { job_id: project.job_id, client: project.client || '' }, onProgress, signal);
export const sendAudio = (project, file, onProgress, signal) => send('/api/audio/upload', file, { job_id: project.job_id }, onProgress, signal);
export const isSoundFile = (file) => file.type.startsWith('audio/') || /\.(mp3|m4a|wav|aac|ogg|opus|flac|amr)$/i.test(file.name);
