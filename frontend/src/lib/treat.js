/** REELIX — speed, zoom, colour and fades of one clip. backend/services/reel.py (treated) makes the real thing; here it is shown while it is chosen. */
export const PLAIN = { speed: 1, zoom: 1, x: 0.5, y: 0.5, colour: '', fade_in: '', fade_out: '' };
export const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3];
export const COLOURS = [['', 'Original', 'none'], ['warm', 'Warm', 'sepia(.22) saturate(1.2)'], ['cool', 'Cool', 'hue-rotate(8deg) saturate(1.04) brightness(1.02)'], ['vivid', 'Vivid', 'saturate(1.35) contrast(1.08)'],
  ['film', 'Film', 'saturate(.82) contrast(1.06) sepia(.1)'], ['bright', 'Bright', 'brightness(1.12) saturate(1.05)'], ['mono', 'Black and white', 'grayscale(1) contrast(1.08)']];
export const same = (a, b) => Object.keys(PLAIN).every((k) => (a[k] ?? PLAIN[k]) === (b[k] ?? PLAIN[k]));
/** How the player shows a clip while its settings are being chosen. */
export const preview = (how) => ({ filter: COLOURS.find(([id]) => id === how.colour)?.[2] || 'none', transform: `scale(${how.zoom})`, transformOrigin: `${how.x * 100}% ${how.y * 100}%` });
