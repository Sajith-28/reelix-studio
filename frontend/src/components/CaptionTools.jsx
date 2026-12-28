/**
 * What appears around a caption that was clicked: handles to resize, turn and align it, and its options, for one word or the whole text.
 * Drawn over the whole player area instead of inside the video, so nothing is cut off at the edge of the picture.
 */
import { useLayoutEffect, useRef, useState } from 'react';
import { FONT_LIBRARY } from '../lib/captionStyle';

const clamp = (v, a, b) => Math.max(a, Math.min(Math.max(a, b), v));
const LINES = { left: 'M4 6h16M4 12h10M4 18h13', center: 'M4 6h16M7 12h10M5.5 18h13', right: 'M4 6h16M10 12h10M7 18h13' };
const NAMES = { left: 'Left', center: 'Center', right: 'Right' };

const Icon = ({ d }) => <svg viewBox="0 0 24 24" className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;

export default function CaptionTools({ area, frame, target, each, moving, style, x, y, sizeRange, grid, onGrid, onSize, onStyle, onPlace, onResizeStart, onStretchStart, onClose,
  level, canWords, onLevel, word, adding, onAdding, onWordSize, onWordFont, onWordText, onWordCenter, onWordReset, onTurnStart, em = false, onEmphasize }) {
  const panel = useRef(null);
  const [box, setBox] = useState(null); // the caption, in pixels of the player area
  const [marks, setMarks] = useState([]); // each word, when several are chosen
  const [size, setSize] = useState([420, 90]);
  const [more, setMore] = useState(false); // little room: the rarer options wait behind a button

  // Measured after every change: the caption moves, grows, and is another one a moment later
  useLayoutEffect(() => {
    const [a, c] = [area.current?.getBoundingClientRect(), target()];
    const f = frame.current?.getBoundingClientRect();
    const next = a && c && f ? { x: c.left - a.left, y: c.top - a.top, w: c.width, h: c.height, W: a.width, H: a.height, L: f.left - a.left, R: a.right - f.right } : null;
    setBox((b) => (b && next && Object.keys(next).every((k) => Math.abs(b[k] - next[k]) < 0.5) ? b : next));
    const list = a ? each().map((m) => [m.left - a.left, m.top - a.top, m.width, m.height].map(Math.round)) : [];
    setMarks((old) => (JSON.stringify(old) === JSON.stringify(list) ? old : list));
    if (panel.current) {
      const { offsetWidth: w, offsetHeight: h } = panel.current;
      setSize((s) => (s[0] === w && s[1] === h ? s : [w, h]));
    }
  });
  if (!box) return null;

  const align = style.textAlign || 'center';
  const words = style.maxWordsPerLine ?? 3;
  const tight = box.W < 480;
  const font = style.fontSize || 28;
  // Handles stay inside the area even when the text reaches over the edge of the picture
  const at = (px, py) => ({ left: clamp(px, 19, box.W - 19), top: clamp(py, 19, box.H - 19) });
  const middle = box.y + box.h / 2;
  const above = box.y - size[1] - 46;
  const below = box.y + box.h + 20;
  // Beside the video when there is room, so nothing of it is covered; else above the text, below it, beside it
  const right = box.x + box.w + 44 < box.W - box.R || box.x - 44 < box.L;
  const beside = (right ? box.R : box.L) >= 226;
  const fits = [beside && [right ? box.W - box.R + 10 : box.L - size[0] - 10, middle - size[1] / 2], above >= 6 && [null, above], below + size[1] <= box.H - 6 && [null, below],
    box.W - box.x - box.w > size[0] + 50 && [box.x + box.w + 44, middle - size[1] / 2], box.x > size[0] + 50 && [box.x - size[0] - 44, middle - size[1] / 2]].find(Boolean)
    || [null, middle > box.H / 2 ? 6 : box.H - size[1] - 6];
  const top = clamp(fits[1], 6, box.H - size[1] - 6);
  const left = clamp(fits[0] ?? box.x + box.w / 2 - size[0] / 2, 6, box.W - size[0] - 6);

  const round = 'absolute -translate-x-1/2 -translate-y-1/2 grid place-items-center pointer-events-auto touch-none';
  const side = (which, px) => (
    <button type="button" key={which} aria-label={`Text to the ${which}. Drag to fit more or fewer words in a line`} title={`Click: text to the ${which}${align === which ? ' (click again: center)' : ''}. Drag: words per line`}
      onPointerDown={(e) => onStretchStart(e, which)} style={at(px, middle)} className={`${round} w-9 h-9 cursor-ew-resize`}>
      <span className={`w-7 h-7 rounded-full grid place-items-center border-2 shadow-lg ${align === which ? 'bg-marigold border-marigold text-slate-950' : 'bg-slate-950 border-marigold text-marigold hover:bg-slate-800'}`}>
        <Icon d={which === 'left' ? 'M14 6l-6 6 6 6' : 'M10 6l6 6-6 6'} />
      </span>
    </button>
  );
  const chip = (on) => `h-8 min-w-8 px-2 rounded-lg grid place-items-center text-xs font-bold cursor-pointer whitespace-nowrap ${on ? 'bg-emerald-400 text-slate-950' : 'bg-slate-800 text-slate-100 hover:bg-slate-700'}`;
  const group = 'flex flex-wrap items-center gap-1';
  const label = 'text-xs font-semibold text-slate-400 mr-0.5 whitespace-nowrap';

  return (
    <div className="absolute inset-0 z-40 pointer-events-none" data-caption-tools onClick={(e) => e.stopPropagation()}>
      <div className="absolute rounded-md border-2 border-emerald-400" style={{ left: box.x - 3, top: box.y - 3, width: box.w + 6, height: box.h + 6 }} />

      {marks.map(([l, t, w, h], i) => <div key={i} data-mark className="absolute rounded-sm border border-emerald-300 bg-emerald-300/10" style={{ left: l, top: t, width: w, height: h }} />)}

      {[[0, 0], [1, 0], [0, 1], [1, 1]].map(([cx, cy]) => (
        <div key={`${cx}${cy}`} data-corner={`${cx}${cy}`} role="presentation" title="Drag to make the text larger or smaller" onPointerDown={onResizeStart}
          style={{ ...at(box.x + cx * box.w + (cx ? 3 : -3), box.y + cy * box.h + (cy ? 3 : -3)), cursor: cx === cy ? 'nwse-resize' : 'nesw-resize' }} className={`${round} w-9 h-9`}>
          <span className="w-4 h-4 rounded-full bg-emerald-400 border-2 border-slate-950 shadow" />
        </div>
      ))}
      {!word && side('left', box.x - 20)}
      {!word && side('right', box.x + box.w + 20)}
      {word && (
        <div data-turn role="presentation" title={word.count > 1 ? 'Drag to turn these words' : 'Drag to turn this word'} onPointerDown={onTurnStart} style={{ ...at(box.x + box.w / 2, box.y - 22), cursor: 'grab' }} className={`${round} w-9 h-9`}>
          <span className="w-7 h-7 rounded-full grid place-items-center bg-slate-950 border-2 border-marigold text-marigold shadow-lg"><Icon d="M20 11a8 8 0 1 0-2.3 6.2M20 4v7h-7" /></span>
        </div>
      )}
      {!word && <button type="button" aria-label="Center the text" title="Center: lines and place" onPointerDown={(e) => e.stopPropagation()} onClick={() => onPlace({ textAlign: 'center', xPercent: 50 })}
        style={at(box.x + box.w / 2, box.y - 20)} className={`${round} w-9 h-9 cursor-pointer`}>
        <span className={`w-7 h-7 rounded-full grid place-items-center border-2 shadow-lg ${align === 'center' && x === 50 ? 'bg-marigold border-marigold text-slate-950' : 'bg-slate-950 border-marigold text-marigold hover:bg-slate-800'}`}>
          <Icon d="M12 4v16M7 9h10M9 15h6" />
        </span>
      </button>}

      {moving ? (
        <div className="absolute px-2.5 py-1 rounded-lg bg-slate-950/90 text-slate-50 text-xs font-bold tabular-nums whitespace-nowrap -translate-x-1/2" style={{ left: clamp(box.x + box.w / 2, 60, box.W - 60), top: clamp(box.y + box.h + 12, 4, box.H - 30) }}>{moving}</div>
      ) : (
        <div ref={panel} data-caption-options role="toolbar" aria-label="Caption options" onPointerDown={(e) => e.stopPropagation()} onClick={(e) => e.stopPropagation()}
          className="absolute panel-3d rounded-2xl p-2 flex flex-wrap items-center gap-x-3 gap-y-2 pointer-events-auto w-max" style={{ left, top, maxWidth: beside ? Math.min(300, (right ? box.R : box.L) - 16) : Math.min(470, box.W - 12) }}>
          <div className={group} role="group" aria-label="What to change">
            <button type="button" aria-pressed={level === 'word'} disabled={!canWords} title={canWords ? 'Change one word of this caption' : 'This style is drawn as one picture, so its words stay together'} className={`${chip(level === 'word')} disabled:opacity-40`} onClick={() => onLevel('word')}>Word</button>
            <button type="button" aria-pressed={level === 'text'} title="Change the style of all captions" className={chip(level === 'text')} onClick={() => onLevel('text')}>All text</button>
          </div>
          {word && (
            <>
              {word.count > 1 ? <span className="h-8 px-2.5 grid place-items-center rounded-lg bg-emerald-400/15 text-sm font-bold text-emerald-200">{word.count} words chosen</span>
                : <WordField key={word.text} value={word.text} onDone={onWordText} />}
              {word.all > 1 && <button type="button" aria-pressed={adding} title="Click more words to change them together. On a keyboard: hold Shift and click." className={chip(adding)} onClick={onAdding}>{adding ? 'Click a word' : 'Add word'}<span className="sr-only"> to the selection</span></button>}
              <button type="button" aria-pressed={em} title="Gives it the special style of this template" className={chip(em)} onClick={onEmphasize}>✦ Emphasize</button>
              <div className={group} role="group" aria-label="Size of this word">
                <span className={label}>Size</span>
                <button type="button" aria-label="Smaller word" className={chip(false)} onClick={() => onWordSize(-0.1)}>−</button>
                {word.count === 1 && <span className="w-11 text-center text-sm font-bold tabular-nums text-slate-50">{Math.round(word.look.size * 100)}%</span>}
                <button type="button" aria-label="Larger word" className={chip(false)} onClick={() => onWordSize(0.1)}>+</button>
              </div>
              <label className={group}><span className={label}>Font</span>
                <select aria-label="Font of this word" value={word.font} onChange={(e) => onWordFont(e.target.value || null)} className="h-8 max-w-40 bg-slate-800 border border-slate-600 rounded-lg px-2 text-xs font-bold text-slate-100 cursor-pointer">
                  {word.font === 'mixed' && <option value="mixed" disabled>Different fonts</option>}
                  <option value="">Same as the text</option>
                  {FONT_LIBRARY.map((f) => <option key={f.family} value={f.family} style={{ fontFamily: f.family }}>{f.family}</option>)}
                </select>
              </label>
              <div className={group}>
                <button type="button" title="Middle of the video, left to right" className={chip(false)} onClick={onWordCenter}>Center</button>
                <button type="button" disabled={!word.changed} title="Back into the line, in the style of the text" className={`${chip(false)} disabled:opacity-40`} onClick={onWordReset}>Reset</button>
                <button type="button" className={chip(false)} onClick={onClose}>Done</button>
              </div>
            </>
          )}
          {!word && <>
          <div className={group} role="group" aria-label="Text size">
            <span className={label}>Size</span>
            <button type="button" aria-label="Smaller text" className={chip(false)} disabled={font <= sizeRange[0]} onClick={() => onSize(font - 2)}>−</button>
            <span className="w-7 text-center text-sm font-bold tabular-nums text-slate-50">{font}</span>
            <button type="button" aria-label="Larger text" className={chip(false)} disabled={font >= sizeRange[1]} onClick={() => onSize(font + 2)}>+</button>
          </div>
          <div className={group} role="group" aria-label="Align the lines">
            <span className={label}>Align</span>
            {Object.keys(LINES).map((k) => <button key={k} type="button" aria-label={`Align ${k}`} title={NAMES[k]} aria-pressed={align === k} className={chip(align === k)} onClick={() => onStyle('textAlign', k)}><Icon d={LINES[k]} /></button>)}
          </div>
          {tight && <div className={group}>
            <button type="button" aria-expanded={more} className={chip(more)} onClick={() => setMore(!more)}>{more ? 'Less' : 'More'}</button>
            <button type="button" className={chip(false)} onClick={onClose}>Done</button>
          </div>}
          {(!tight || more) && <>
          <div className={group} role="group" aria-label="Words in a line">
            <span className={label}>Words per line</span>
            <button type="button" aria-label="Fewer words per line" className={chip(false)} disabled={words <= 1} onClick={() => onStyle('maxWordsPerLine', words - 1)}>−</button>
            <span className="w-5 text-center text-sm font-bold tabular-nums text-slate-50">{words}</span>
            <button type="button" aria-label="More words per line" className={chip(false)} disabled={words >= 10} onClick={() => onStyle('maxWordsPerLine', words + 1)}>+</button>
          </div>
          <div className={group} role="group" aria-label="Place in the video">
            <span className={label}>Place</span>
            {[['Top', 15, 'top'], ['Middle', 50, 'center'], ['Bottom', 82, 'bottom']].map(([name, v, position]) => (
              <button key={name} type="button" aria-pressed={x === 50 && y === v} className={chip(x === 50 && y === v)} onClick={() => onPlace({ xPercent: 50, yPercent: v, position })}>{name}</button>
            ))}
          </div>
          <div className={group} role="group" aria-label="Space between lines">
            <span className={label}>Line gap</span>
            {[[1, 'Tight'], [1.05, 'Normal'], [1.3, 'Loose'], [1.6, 'Airy']].map(([v, name]) => <button key={name} type="button" aria-pressed={Math.abs((style.lineHeight ?? 1.05) - v) < 0.025} className={chip(Math.abs((style.lineHeight ?? 1.05) - v) < 0.025)} onClick={() => onStyle('lineHeight', v)}>{name}</button>)}
          </div>
          <div className={group}>
            <button type="button" aria-pressed={grid} title="Guides and the area that Reels does not cover" className={chip(grid)} onClick={onGrid}>Guides</button>
            {!tight && <button type="button" className={chip(false)} onClick={onClose}>Done</button>}
          </div>
          </>}
          </>}
        </div>
      )}
    </div>
  );
}

/** Retypes the word when the field is left or Enter is pressed, so half-typed words never reach the caption. */
export function WordField({ value, onDone, focus = false }) {
  const [text, setText] = useState(value);
  const done = () => { if (text.trim() && text !== value) onDone(text); else setText(value); };
  return (
    <input aria-label="This word" autoFocus={focus} onFocus={(e) => focus && e.target.select()} value={text} maxLength={40} onChange={(e) => setText(e.target.value.replace(/\s+/g, ''))} onBlur={done}
      onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter') e.currentTarget.blur(); }}
      className="h-8 w-32 bg-slate-950 border border-slate-600 rounded-lg px-2.5 text-sm font-bold text-slate-50 focus:outline-none focus:border-marigold" />
  );
}
