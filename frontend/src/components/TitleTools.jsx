/**
 * The options that appear beside a title of a client's edit: the same buttons, with the same names, as CaptionTools has for ordinary
 * captions, for a word, a line, a title or all titles. ClientStage says what each of them does.
 */
import { useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { WordField } from './CaptionTools';

const clamp = (v, a, b) => Math.max(a, Math.min(Math.max(a, b), v));
const LINES = { left: 'M4 6h16M4 12h10M4 18h13', center: 'M4 6h16M7 12h10M5.5 18h13', right: 'M4 6h16M10 12h10M7 18h13' };
const NAMES = { left: 'Left', center: 'Center', right: 'Right' };
export const PLACES = [['Top', 0.15], ['Middle', 0.5], ['Bottom', 0.82]];
export const GAPS = [[-0.008, 'Tight'], [0, 'Normal'], [0.014, 'Loose'], [0.028, 'Airy']];

const chip = (on, extra = '') => `h-8 min-w-8 px-2 rounded-lg grid place-items-center text-xs font-bold cursor-pointer whitespace-nowrap disabled:opacity-40 disabled:cursor-not-allowed ${on ? 'bg-emerald-400 text-slate-950' : 'bg-slate-800 text-slate-100 hover:bg-slate-700'} ${extra}`;
const group = 'flex flex-wrap items-center gap-1';
const label = 'text-xs font-semibold text-slate-400 mr-0.5 whitespace-nowrap';

/**
 * `box`: the selection on the screen { left, top, right, bottom }; `video`: the picture; `area`: everything around it that is free.
 * Whatever is not given is not offered.
 */
export default function TitleTools({ box, video, area, levels, level, onLevel, count, word, onWord, fields, onField, onFieldDone, typing, adding, onAdding, em, onEmphasize, size, onSize,
  fontName, fontOpen, onFont, children, onCenter, align, onAlign, place, onPlace, words, onWords, gap, onGap, grid, onGrid, behind, onBehind, onReset, onDuplicate, onDelete, deleteName = 'Delete', onClose }) {
  const panel = useRef(null);
  const [[w, h], setSize] = useState([300, 160]);
  const [more, setMore] = useState(false); // little room: the rarer options wait behind a button
  useLayoutEffect(() => {
    const { offsetWidth: a, offsetHeight: b } = panel.current;
    setSize((s) => (s[0] === a && s[1] === b ? s : [a, b]));
  });
  const tight = area.right - area.left < 480 || (Boolean(fields && onPlace) && area.bottom - area.top < 560);
  const all = !tight || more;
  // Beside the video when there is room, so nothing of it is covered; else under the selection, or over it
  const rooms = [area.right - video.right, video.left - area.left];
  const right = rooms[0] >= rooms[1];
  const room = Math.max(...rooms);
  const beside = room >= 226;
  const under = box.bottom + 40;
  const over = box.top - h - 44;
  const left = beside ? (right ? video.right + 10 : video.left - w - 10) : (box.left + box.right - w) / 2;
  const top = beside ? (box.top + box.bottom - h) / 2 : under + h < area.bottom - 6 ? under : over > area.top ? over : (box.top + box.bottom) / 2 > (area.top + area.bottom) / 2 ? area.top + 6 : area.bottom - h - 6;
  const stop = (e) => e.stopPropagation();

  return createPortal(
    <div ref={panel} data-tools role="toolbar" aria-label="Title options" onPointerDown={stop} onClick={stop} onDoubleClick={stop} onWheel={stop}
      className="fixed z-[45] panel-3d rounded-2xl p-2 flex flex-wrap items-center gap-x-3 gap-y-2 w-max max-h-[calc(100dvh-12px)] overflow-y-auto"
      style={{ cursor: 'default', left: clamp(left, area.left + 6, area.right - w - 6), top: clamp(top, area.top + 6, Math.min(window.innerHeight, Math.max(area.bottom, area.top + h + 12)) - h - 6), maxWidth: beside ? Math.min(300, room - 16) : Math.min(470, area.right - area.left - 12) }}>
      {levels && (
        <div className={group} role="group" aria-label="What to change">
          {levels.map(([id, name, hint]) => <button key={id} type="button" aria-pressed={level === id} title={hint} className={chip(level === id)} onClick={() => onLevel(id)}>{name}</button>)}
        </div>
      )}
      {count > 1 && <span className="h-8 px-2.5 grid place-items-center rounded-lg bg-emerald-400/15 text-sm font-bold text-emerald-200">{count} words chosen</span>}
      {word !== undefined && <WordField key={`${word} ${typing}`} value={word} focus={typing} onDone={onWord} />}
      {fields && <div className="flex flex-col gap-1.5 w-full min-w-44">{fields.map(({ key, value }, i) => <Field key={`${key} ${typing}`} first={typing && i === 0} value={value} onChange={(v) => onField(key, v)} onDone={onFieldDone} />)}</div>}
      {onAdding && <button type="button" aria-pressed={adding} title="Click more words to change them together. On a keyboard: hold Shift and click." className={chip(adding)} onClick={onAdding}>{adding ? 'Click a word' : 'Add word'}</button>}
      {onEmphasize && <button type="button" aria-pressed={em} title={em ? 'Back to the normal style of the title' : 'Gives it the special style of this title'} className={chip(em)} onClick={onEmphasize}>✦ Emphasize</button>}
      {onSize && (
        <div className={group} role="group" aria-label="Size">
          <span className={label}>Size</span>
          <button type="button" aria-label="Smaller" className={chip(false)} onClick={() => onSize(-0.1)}>−</button>
          {size !== undefined && <span className="w-11 text-center text-sm font-bold tabular-nums text-slate-50">{size}%</span>}
          <button type="button" aria-label="Larger" className={chip(false)} onClick={() => onSize(0.1)}>+</button>
        </div>
      )}
      {onFont && (
        <div className={group}><span className={label}>Font</span>
          <button type="button" aria-label="Change the font" aria-expanded={fontOpen} className={chip(fontOpen)} onClick={onFont}><span className="max-w-36 truncate">{fontName} ▾</span></button>
        </div>
      )}
      {fontOpen && <div className="basis-full w-0 min-w-0 overflow-hidden">{children}</div>}
      {all && <>
        {onAlign && (
          <div className={group} role="group" aria-label="Place left to right">
            <span className={label}>Align</span>
            {Object.keys(LINES).map((k) => <button key={k} type="button" aria-label={`Align ${k}`} title={NAMES[k]} aria-pressed={align === k} className={chip(align === k)} onClick={() => onAlign(k)}>
              <svg viewBox="0 0 24 24" className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true"><path d={LINES[k]} /></svg></button>)}
          </div>
        )}
        {onWords && (
          <div className={group} role="group" aria-label="Words in the first line">
            <span className={label}>Words in line 1</span>
            <button type="button" aria-label="Fewer words in the first line" className={chip(false)} disabled={words[0] < 2} onClick={() => onWords(-1)}>−</button>
            <span className="w-5 text-center text-sm font-bold tabular-nums text-slate-50">{words[0]}</span>
            <button type="button" aria-label="More words in the first line" className={chip(false)} disabled={words[1] < 1} onClick={() => onWords(1)}>+</button>
          </div>
        )}
        {onPlace && (
          <div className={group} role="group" aria-label="Place in the video">
            <span className={label}>Place</span>
            {PLACES.map(([name, v]) => <button key={name} type="button" aria-pressed={place === v} className={chip(place === v)} onClick={() => onPlace(v)}>{name}</button>)}
          </div>
        )}
        {onGap && (
          <div className={group} role="group" aria-label="Space between lines">
            <span className={label}>Line gap</span>
            {GAPS.map(([v, name]) => <button key={name} type="button" aria-pressed={gap === v} className={chip(gap === v)} onClick={() => onGap(v)}>{name}</button>)}
          </div>
        )}
      </>}
      <div className={group}>
        {all && <>
          {onCenter && <button type="button" title="Middle of the video, left to right" className={chip(false)} onClick={onCenter}>Center</button>}
          {onGrid && <button type="button" aria-pressed={grid} title="Guides and the area that Reels does not cover" className={chip(grid)} onClick={onGrid}>Guides</button>}
          {onBehind && <button type="button" aria-pressed={behind} title={behind ? 'Bring it in front of the person' : 'Put it behind the person'} className={chip(behind)} onClick={onBehind}>Behind</button>}
          {onReset && <button type="button" title="Back to the original place and size" className={chip(false)} onClick={onReset}>Reset</button>}
          {onDuplicate && <button type="button" title="Duplicate (Ctrl + D)" className={chip(false)} onClick={onDuplicate}>Duplicate</button>}
          {onDelete && <button type="button" className={chip(false, 'text-rose-300')} onClick={onDelete}>{deleteName}</button>}
        </>}
        {tight && <button type="button" aria-expanded={more} className={chip(more)} onClick={() => setMore(!more)}>{more ? 'Less' : 'More'}</button>}
        <button type="button" className={chip(false)} onClick={onClose}>Done</button>
      </div>
    </div>, document.fullscreenElement || document.body);
}

function Field({ value, onChange, onDone, first }) {
  return (
    <input autoFocus={first} value={value} maxLength={Math.max(24, value.length)} aria-label="Title text" onFocus={(ev) => first && ev.target.select()}
      onChange={(ev) => onChange(ev.target.value)} onKeyDown={(ev) => { if (ev.key === 'Enter') { ev.currentTarget.blur(); onDone(); } }}
      className="w-full h-8 bg-slate-950 border border-slate-600 rounded-lg px-2.5 text-sm font-bold text-slate-50 focus:outline-none focus:border-marigold" />
  );
}
