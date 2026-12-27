/**
 * REELIX — a panel that is only drawn again when something it shows has changed.
 * The editor hands its panels new functions on every step of the playhead. Here a panel gets functions that stay the same and always
 * call the newest ones, so moving through the video no longer redraws the whole page. The panel must not call them while it is drawn.
 */
import { memo, useRef } from 'react';

const plain = (v) => v !== null && typeof v === 'object' && Object.getPrototypeOf(v) === Object.prototype && !v.$$typeof;
const same = (a, b) => { const k = Object.keys(a); return k.length === Object.keys(b).length && k.every((x) => Object.is(a[x], b[x])); };

/** `now` with steady functions; the object of last time when nothing in it is different. `kept` remembers them. */
function settled(now, kept, deep) {
  kept.now = now;
  kept.calls ||= {};
  kept.inner ||= {};
  const out = {};
  for (const [k, v] of Object.entries(now)) {
    if (typeof v === 'function') out[k] = kept.calls[k] ||= (...a) => kept.now[k](...a);
    else out[k] = deep && plain(v) && Object.values(v).some((x) => typeof x === 'function') ? settled(v, kept.inner[k] ||= {}, false) : v;
    if (deep && plain(v) && out[k] === v && kept.was && plain(kept.was[k]) && same(kept.was[k], v)) out[k] = kept.was[k];
  }
  if (kept.was && same(kept.was, out)) return kept.was;
  kept.was = out;
  return out;
}

export function steady(Panel) {
  const Still = memo(Panel);
  return function Steady(props) {
    const kept = useRef(null);
    kept.current ||= {};
    return <Still {...settled(props, kept.current, true)} />;
  };
}
