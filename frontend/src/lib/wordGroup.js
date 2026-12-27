/** REELIX — several words changed as one: they move together, and grow and turn around their common middle. */

export const spin = (x, y, degrees) => {
  const a = (degrees * Math.PI) / 180;
  return [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
};

/** Where a point ends up when its group is moved by (dx, dy), scaled and turned around `about`. */
export function follow([x, y], { dx = 0, dy = 0, scale = 1, turn = 0, about = [x, y] }) {
  const [vx, vy] = spin((x - about[0]) * scale, (y - about[1]) * scale, turn);
  return [about[0] + vx + dx, about[1] + vy + dy];
}

/** The scale all of these sizes can take without one of them leaving lo…hi, so the group keeps its proportions. */
export const sharedScale = (sizes, scale, lo, hi) => Math.max(...sizes.map((s) => lo / s), Math.min(...sizes.map((s) => hi / s), scale));

/** The box around several boxes { left, top, right, bottom }, or null. */
export function around(boxes) {
  const list = boxes.filter(Boolean);
  if (!list.length) return null;
  const [left, top] = [Math.min(...list.map((b) => b.left)), Math.min(...list.map((b) => b.top))];
  const [right, bottom] = [Math.max(...list.map((b) => b.right)), Math.max(...list.map((b) => b.bottom))];
  return { left, top, right, bottom, width: right - left, height: bottom - top };
}

/** Caption words [{ i, look, at: [x, y] in pixels }] after a change → { i: look }. W, H: the video on screen; mirror: -1 when it is flipped. */
export function groupLooks(words, change, { W, H, mirror = 1 }) {
  const scale = sharedScale(words.map((w) => w.look.size), change.scale ?? 1, 0.2, 5);
  return Object.fromEntries(words.map(({ i, look, at }) => {
    const [x, y] = follow(at, { about: at, ...change, scale });
    return [i, { ...look, dx: look.dx + ((x - at[0]) / W) * mirror, dy: look.dy + (y - at[1]) / H, size: look.size * scale, rot: look.rot + (change.turn || 0) * mirror }];
  }));
}

/** What a click does to a selection. With `add` it adds a word or takes it out; without, a word of the group keeps the group until the pointer is let go. */
export function clicked(list, item, add) {
  const inside = list.includes(item);
  if (add) return { now: inside ? list : [...list, item], later: inside && list.length > 1 ? list.filter((x) => x !== item) : null };
  return { now: inside ? list : [item], later: inside && list.length > 1 ? [item] : null };
}
