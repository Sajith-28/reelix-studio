/**
 * SUBLYX — Captions Panel Component
 * Left panel displaying numbered subtitle list, word keyword chips, inline text editor, and segment controls.
 * It shows the titles of a client's edit as well (`titles`): those come with their special words (`special`) and number (`no`) worked out.
 */

import { useEffect, useState } from 'react';
import { cleanWord as toCleanWord } from '../lib/captionText';
import { keysOf } from '../lib/captionStyle';
import { specialNow } from '../lib/kinetic';

export default function CaptionsPanel({
  captions = [],
  selectedCaptionId,
  selectedWord,
  onSelectWord,
  onMoveWord,
  currentTime = 0,
  onSelectCaption,
  onUpdateCaptionText,
  onUpdateCaptionTiming,
  onAddCaptionLine,
  onDeleteCaptionLine,
  onEmphasize,
  styleConfig,
  onSplitCaption,
  onTrimStart,
  onTrimEnd,
  onToggleBehind,
  onRegroup,
  regrouping = false,
  onReplace,
  onJoin,
  titles = false,
}) {
  const noun = titles ? 'title' : 'caption';
  const [searchTerm, setSearchTerm] = useState('');
  const [other, setOther] = useState('');
  const [adding, setAdding] = useState(false); // every click chooses one more word, for screens without a Shift key
  useEffect(() => { if (!selectedWord) setAdding(false); }, [selectedWord]);
  // What is chosen on the timeline or on the video is brought into view here
  useEffect(() => { if (selectedCaptionId) document.getElementById(`caption-${selectedCaptionId}`)?.scrollIntoView({ block: 'nearest' }); }, [selectedCaptionId]);

  const safeCaptions = Array.isArray(captions) ? captions : [];

  const filteredCaptions = safeCaptions.filter(
    (c) =>
      (c?.translated_text || '').toLowerCase().includes(searchTerm.toLowerCase()) ||
      (c?.source_text && c.source_text.toLowerCase().includes(searchTerm.toLowerCase()))
  );

  return (
    <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
      {/* Panel Header */}
      <div className="p-3 border-b border-slate-800 flex items-center justify-between gap-2 bg-slate-950/40">
        <div className="flex items-center gap-2">
          <h2 className="text-xs font-bold text-slate-100 uppercase tracking-wider">
            Captions
          </h2>
          <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-800 text-emerald-400">
            {safeCaptions.length} {titles ? 'titles' : 'lines'}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            onClick={onSplitCaption}
            title={titles ? 'Split the title at the playhead' : 'Split Active Line at Playhead (C or S)'}
            className="text-[11px] bg-slate-800 hover:bg-emerald-500/20 text-slate-300 hover:text-emerald-300 px-2 py-1 rounded-md border border-slate-700 font-semibold flex items-center gap-1 transition-all cursor-pointer"
          >
            <span>✂️</span> Split
          </button>
          <button
            onClick={onAddCaptionLine}
            title={titles ? 'A new title at the playhead' : 'Add New Line (+)'}
            className="text-[11px] bg-emerald-500 hover:bg-emerald-400 text-slate-950 px-2.5 py-1 rounded-md font-bold flex items-center gap-1 transition-all cursor-pointer shadow-sm"
          >
            <span>+</span> {titles ? 'Add title' : 'Add Line'}
          </button>
        </div>
      </div>

      {!titles && <div className="px-3 pt-2.5">
        <button type="button" onClick={onRegroup} disabled={regrouping || !safeCaptions.length} title="Puts every complete thought on the screen as one caption. Ctrl + Z takes it back."
          className="w-full py-2 rounded-lg text-xs font-bold bg-slate-800 hover:bg-slate-700 border border-emerald-500/50 text-emerald-300 cursor-pointer disabled:opacity-60 disabled:cursor-wait">
          {regrouping ? 'Reading the sentences...' : 'Group captions by meaning'}
        </button>
      </div>}

      {/* Search Input */}
      <div className="p-2.5 border-b border-slate-800/80 bg-slate-950/20">
        <div className="relative">
          <input
            type="text"
            placeholder="Find a word" aria-label="Find a word in the captions"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full bg-slate-800/70 border border-slate-700/60 rounded-lg pl-8 pr-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
          />
          <svg className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
          </svg>
        </div>
        {searchTerm.trim() && (
          <form onSubmit={(e) => { e.preventDefault(); onReplace(searchTerm.trim(), other.trim()); setSearchTerm(other.trim()); setOther(''); }} className="mt-1.5 flex gap-1.5">
            <input value={other} onChange={(e) => setOther(e.target.value)} placeholder="Write instead" aria-label="Write this instead" className="flex-1 min-w-0 bg-slate-800/70 border border-slate-700/60 rounded-lg px-3 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-emerald-500" />
            <button type="submit" disabled={!other.trim() || !filteredCaptions.length} className="px-2.5 rounded-lg bg-emerald-500 text-slate-950 text-xs font-bold whitespace-nowrap cursor-pointer disabled:opacity-40">Replace all</button>
          </form>
        )}
      </div>

      {/* Caption List */}
      <div className="flex-1 overflow-y-auto p-2.5 space-y-2.5">
        {filteredCaptions.map((cap) => {
          const isSelected = cap.id === selectedCaptionId;
          const chosen = selectedWord?.captionId === cap.id ? (selectedWord.list || []).filter((k) => k < (cap.translated_text || '').split(/\s+/).filter(Boolean).length) : []; // its words that are chosen
          const isCurrentlyActive = currentTime >= cap.start && currentTime <= cap.end;

          return (
            <div
              key={cap.id}
              id={`caption-${cap.id}`}
              onClick={() => onSelectCaption(cap.id, cap.start)}
              className={`p-3 rounded-xl border transition-all cursor-pointer ${
                isCurrentlyActive
                  ? 'bg-slate-800/95 border-emerald-400 ring-1 ring-emerald-400/40 shadow-lg'
                  : isSelected
                  ? 'bg-slate-800 border-emerald-500/80 shadow-md'
                  : 'bg-slate-950/60 border-slate-800/80 hover:border-slate-700 hover:bg-slate-850'
              }`}
            >
              {/* Top metadata row with precise timing nudge controls */}
              <div className="flex flex-wrap items-center justify-between gap-y-1 mb-2 text-[11px] text-slate-400 font-mono">
                <div className="flex items-center gap-1.5">
                  <span
                    className={`w-5 h-5 rounded-md font-bold flex items-center justify-center text-[10px] ${
                      isCurrentlyActive
                        ? 'bg-emerald-400 text-slate-950 animate-pulse'
                        : 'bg-emerald-500/20 text-emerald-400'
                    }`}
                  >
                    {cap.no ?? cap.id}
                  </span>

                  {/* Start time with nudge */}
                  <div className="flex items-center bg-slate-900 px-1 py-0.5 rounded border border-slate-800 gap-0.5">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onUpdateCaptionTiming(cap.id, 'start', Math.max(0, cap.start - 0.1));
                      }}
                      title="Nudge start -0.1s"
                      className="px-1 hover:text-emerald-400 font-bold"
                    >
                      -
                    </button>
                    <span className="font-semibold text-slate-300">{formatTime(cap.start)}</span>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onUpdateCaptionTiming(cap.id, 'start', cap.start + 0.1);
                      }}
                      title="Nudge start +0.1s"
                      className="px-1 hover:text-emerald-400 font-bold"
                    >
                      +
                    </button>
                  </div>

                  <span>→</span>

                  {/* End time with nudge */}
                  <div className="flex items-center bg-slate-900 px-1 py-0.5 rounded border border-slate-800 gap-0.5">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onUpdateCaptionTiming(cap.id, 'end', Math.max(cap.start + 0.1, cap.end - 0.1));
                      }}
                      title="Nudge end -0.1s"
                      className="px-1 hover:text-emerald-400 font-bold"
                    >
                      -
                    </button>
                    <span className="font-semibold text-slate-300">{formatTime(cap.end)}</span>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onUpdateCaptionTiming(cap.id, 'end', cap.end + 0.1);
                      }}
                      title="Nudge end +0.1s"
                      className="px-1 hover:text-emerald-400 font-bold"
                    >
                      +
                    </button>
                  </div>
                </div>

                <div className="flex items-center gap-1">
                  <button onClick={(e) => { e.stopPropagation(); onJoin(cap.id); }} title={`Join with the next ${noun}`} className="px-1.5 py-0.5 rounded font-sans font-semibold cursor-pointer text-slate-400 hover:text-slate-100">Join</button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onToggleBehind(cap.id);
                    }}
                    aria-pressed={Boolean(cap.behind)}
                    title="Place this line behind the person (roto text)"
                    className={`px-1.5 py-0.5 rounded font-sans font-semibold cursor-pointer border ${
                      cap.behind ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/50' : 'text-slate-400 border-transparent hover:text-slate-200'
                    }`}
                  >
                    Behind
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteCaptionLine(cap.id);
                    }}
                    title={`Delete this ${noun}`}
                    className="p-1 hover:text-red-400 text-slate-500 rounded transition-colors"
                  >
                    <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                    </svg>
                  </button>
                </div>
              </div>

              {/* Editable Translated Text */}
              <textarea
                rows={Math.max(2, (cap.translated_text || '').split('\n').length)}
                value={cap.translated_text}
                onChange={(e) => onUpdateCaptionText(cap.id, e.target.value)}
                onClick={(e) => e.stopPropagation()}
                onSelect={(e) => { // text marked in the field: the words it touches are chosen
                  const { selectionStart: a, selectionEnd: b, value } = e.target;
                  if (a >= b || !value.slice(a, b).trim()) return;
                  const list = [...value.matchAll(/\S+/g)].flatMap((m, k) => (m.index < b && m.index + m[0].length > a ? [k] : []));
                  onSelectWord({ captionId: cap.id, list });
                }}
                className="w-full bg-slate-900/90 border border-slate-700/60 rounded-lg p-2 text-xs text-slate-100 font-medium leading-relaxed resize-none focus:outline-none focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500"
              />

              {/* Original Source Text Sub-row */}
              {cap.source_text && cap.source_text !== cap.translated_text && (
                <div className="mt-1 text-[11px] text-slate-500 italic truncate">
                  Source: {cap.source_text}
                </div>
              )}

                {/* Highlighted Keyword Chips & Word Navigation Controls */}
              <div className="mt-2.5 flex flex-wrap gap-1.5 items-center">
                {(() => {
                  const every = (cap.translated_text || '').split(/\s+/).filter(Boolean).flatMap((w, k) => (toCleanWord(w) ? [k] : []));
                  const all = every.length > 0 && every.every((k) => chosen.includes(k));
                  return every.length > 1 ? (
                    <button type="button" aria-pressed={all} title={all ? 'Let go of all words' : `Choose all words of this ${noun}`} onClick={(e) => { e.stopPropagation(); onSelectWord(all ? null : { captionId: cap.id, list: every }); }}
                      className={`text-[10px] px-2 py-0.5 rounded font-bold cursor-pointer border ${all ? 'bg-emerald-400 text-slate-950 border-emerald-300' : 'border-dashed border-slate-600 text-slate-300 hover:border-emerald-400 hover:text-emerald-300'}`}>All</button>
                  ) : null;
                })()}
                {(cap?.translated_text || '').split(/\s+/).filter(Boolean).map((word, wIdx, all) => {
                  const special = wIdx ? all.special : (all.special = cap.special || specialNow(cap, cap.style || styleConfig, keysOf(cap)));
                  const cleanWord = toCleanWord(word);
                  if (!cleanWord) return null;
                  const strong = special.includes(wIdx);
                  const isWordSelected = chosen.includes(wIdx);

                  return (
                    <div key={wIdx} className="relative inline-flex flex-col items-center">
                      {/* Word Chip */}
                      <button
                        type="button"
                        aria-pressed={isWordSelected}
                        onMouseDown={(e) => { if (e.shiftKey) e.preventDefault(); }} // no text is marked by it
                        onClick={(e) => {
                          e.stopPropagation();
                          const add = adding || e.shiftKey || e.ctrlKey || e.metaKey;
                          const list = add ? (isWordSelected ? chosen.filter((x) => x !== wIdx) : [...chosen, wIdx]) : isWordSelected && chosen.length === 1 ? [] : [wIdx];
                          onSelectWord(list.length ? { captionId: cap.id, list } : null);
                        }}
                        className={`text-[10px] px-2 py-0.5 rounded font-bold transition-all cursor-pointer border ${
                          isWordSelected
                            ? 'bg-emerald-400 text-slate-950 border-emerald-300 ring-2 ring-emerald-400/50 shadow-md scale-105 z-10'
                            : strong
                            ? 'bg-marigold text-slate-950 border-marigold'
                            : 'bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-700/50 hover:border-slate-600'
                        }`}
                      >
                        {strong ? `✦ ${word}` : word}
                      </button>
                    </div>
                  );
                })}
                {chosen.length > 0 && (() => { // under the words, so it never hides one
                  const place = safeCaptions.findIndex((c) => c.id === cap.id);
                  const special = cap.special || specialNow(cap, cap.style || styleConfig, keysOf(cap));
                  const on = chosen.every((k) => special.includes(k));
                  const them = chosen.length > 1 ? 'these words' : 'this word';
                  const move = 'h-8 px-1 whitespace-nowrap rounded-lg bg-slate-800 border border-slate-600 text-xs font-bold text-slate-100 enabled:hover:bg-slate-700 enabled:cursor-pointer disabled:opacity-35';
                  return (
                    <div data-word-menu role="toolbar" aria-label="The chosen words" onClick={(e) => e.stopPropagation()} className="basis-full mt-1 p-1 rounded-xl bg-slate-950 border border-emerald-500/80">
                      <div className="grid grid-cols-[1fr_auto_1fr] gap-1">
                        <button type="button" disabled={place === 0} onClick={() => onMoveWord(cap.id, chosen, 'previous')} title={place === 0 ? `This is the first ${noun}` : `Move ${them}, and what stands before, to the ${noun} before`} className={move}>← Previous</button>
                        <button type="button" aria-pressed={on} onClick={() => onEmphasize(cap.id, chosen, !on)} title={on ? `Back to the normal style of the ${titles ? 'title' : 'template'}` : `Gives ${them} the special style of ${titles ? 'this title' : 'your template'}`} className={`h-8 px-2.5 whitespace-nowrap rounded-lg border text-xs font-black cursor-pointer ${on ? 'bg-marigold text-slate-950 border-marigold' : 'bg-slate-800 text-marigold border-marigold/60 hover:bg-marigold/20'}`}>✦ Emphasize</button>
                        <button type="button" disabled={place === safeCaptions.length - 1} onClick={() => onMoveWord(cap.id, chosen, 'forward')} title={place === safeCaptions.length - 1 ? `This is the last ${noun}` : `Move ${them}, and what stands behind, to the next ${noun}`} className={move}>Forward →</button>
                      </div>
                      <button type="button" aria-pressed={adding} onClick={() => setAdding(!adding)} title="On a keyboard: hold Shift and click" className={`mt-1 w-full h-7 rounded-lg text-xs font-semibold cursor-pointer ${adding ? 'bg-emerald-400 text-slate-950' : 'text-slate-300 hover:bg-slate-800'}`}>{adding ? 'Click more words, then press here' : chosen.length > 1 ? `${chosen.length} words chosen` : 'Shift + click for more words'}</button>
                    </div>
                  );
                })()}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function formatTime(sec) {
  if (sec == null || isNaN(sec)) return '00:00.0';
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  const ms = Math.floor((sec - Math.floor(sec)) * 10);
  return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}.${ms}`;
}

