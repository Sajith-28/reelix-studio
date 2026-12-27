/**
 * REELIX — the camera of a client edit. Mirrors backend/services/camera.py, which draws the export: change both together.
 * The server sends the automatic zooms (keys and moments, with the heads that have to stay in view); what the editor changes
 * is worked out here, so the picture follows at once.
 */

const EDGE = 0.06;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const number = (v, usual, low, high) => (v === null || v === undefined || v === '' || Number.isNaN(Number(v)) ? usual : clamp(Number(v), low, high));

/** The zoom nearest to the wished one that keeps every head in the picture. */
export function aim(z, x, y, box) {
  if (!box || z <= 1.001) return [z, x, y];
  const [left, right, top] = box;
  const zoom = Math.min(z, Math.max(1, 1 / Math.min(1, right - left + 2 * EDGE)));
  if (zoom <= 1.004) return [1, 0.5, 0.5];
  const free = 1 - 1 / zoom; // how far the view can travel
  const [lo, hi] = [right + EDGE - 1 / zoom, left - EDGE];
  const at = lo <= hi ? clamp(x * free, lo, hi) : (lo + hi) / 2;
  return [zoom, clamp(at / free, 0, 1), clamp(Math.min(y * free, Math.max(0, top - EDGE)) / free, 0, 1)];
}

export const ownOf = (moment, options) => (options?.zooms || []).find((o) => Math.abs(Number(o.at ?? -99) - moment.at) < 0.6) || {};

/** [zoom, x, y] of a moment after the editor's wishes. */
export function settled(moment, options) {
  const own = ownOf(moment, options);
  if (own.off) return [1, 0.5, 0.5];
  let [z, x, y] = [1 + (moment.z - 1) * number(options?.zoom_amount, 1, 0, 3), moment.x, moment.y];
  if (options?.keep_people !== false) [z, x, y] = aim(z, x, y, moment.box);
  return [number(own.z, z, 1, 3), number(own.x, x, 0, 1), number(own.y, y, 0, 1)];
}

export const frameOf = (options) => {
  const f = options?.frame || {};
  return { z: number(f.z, 1, 1, 3), x: number(f.x, 0.5, 0, 1), y: number(f.y, 0.5, 0, 1) };
};

/** [zoom, left, top]: the picture is drawn `zoom` times as large with its corner at (left, top), in shares of the frame. */
export function viewAt(keys, moments, options, t) {
  let [z, ox, oy] = [1, 0, 0];
  if (options?.zoom !== false && keys?.length) {
    const at = (k) => {
      const m = moments?.[k[4]];
      if (!m) return [1, 0, 0];
      const [top, x, y] = settled(m, options);
      const zoom = 1 + ((k[1] - 1) * (top - 1)) / (m.z - 1);
      return [zoom, (1 - zoom) * x, (1 - zoom) * y];
    };
    const after = keys.findIndex((k) => t < k[0]);
    if (after === 0 || after === -1) [z, ox, oy] = at(after === 0 ? keys[0] : keys[keys.length - 1]);
    else {
      const [a, b] = [keys[after - 1], keys[after]];
      let f = clamp((t - a[0]) / Math.max(1e-6, b[0] - a[0]), 0, 1);
      f = f * f * (3 - 2 * f);
      const [u, v] = [at(a), at(b)];
      [z, ox, oy] = u.map((n, i) => n + (v[i] - n) * f);
    }
  }
  const f = frameOf(options);
  if (f.z > 1) [ox, oy, z] = [z * (1 - f.z) * f.x + ox, z * (1 - f.z) * f.y + oy, z * f.z];
  return [z, ox, oy];
}

const round = (v) => Math.round(v * 1000) / 1000;

/** The automatic zoom that is on screen at a time, or null. */
export function momentAt(layers, options, t) {
  if (options?.zoom === false) return null;
  return (layers?.moments || []).find((m) => m && t >= m.start - 0.02 && t <= m.end + 0.02 && settled(m, options)[0] > 1.01) || null;
}

/** The options with one zoom changed. `change` null: automatic again. */
export function withZoom(options, moment, change) {
  const rest = (options.zooms || []).filter((o) => Math.abs(Number(o.at ?? -99) - moment.at) >= 0.6);
  if (!change) return { ...options, zooms: rest };
  const [z, x, y] = settled(moment, options);
  const own = ownOf(moment, options);
  const next = { at: moment.at, z: own.off ? moment.z : z, x, y, ...own, off: false, ...change };
  return { ...options, zooms: [...rest, { ...next, z: round(next.z), x: round(next.x), y: round(next.y), at: moment.at }] };
}

export const withFrame = (options, change) => {
  const f = { ...frameOf(options), ...change };
  return { ...options, frame: { z: round(clamp(f.z, 1, 3)), x: round(clamp(f.x, 0, 1)), y: round(clamp(f.y, 0, 1)) } };
};

/** The options after pulling the picture by (dx, dy) shares of the frame, or zooming it by `factor`: the zoom on screen, else the whole video. */
export function pulled(options, layers, t, { dx = 0, dy = 0, factor = 1 }) {
  const m = momentAt(layers, options, t);
  if (m) {
    const [z0, x, y] = settled(m, options);
    const z = clamp(z0 * factor, 1.02, 3);
    return withZoom(options, m, { z, x: clamp(x - dx / (z - 1), 0, 1), y: clamp(y - dy / (z - 1), 0, 1) });
  }
  const f = frameOf(options);
  const z = clamp((f.z < 1.02 && (dx || dy) ? 1.2 : f.z) * factor, 1, 3); // a picture that fills the frame exactly cannot be moved: come a little closer first
  return withFrame(options, { z, x: z > 1.001 ? f.x - dx / (z - 1) : 0.5, y: z > 1.001 ? f.y - dy / (z - 1) : 0.5 });
}
