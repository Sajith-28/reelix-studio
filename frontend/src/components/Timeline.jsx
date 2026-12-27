/**
 * SUBLYX — Timeline Component
 * Bottom multi-track editor timeline (Captions Track, Video Track, Audio Track) with interactive playhead
 */

import { useRef, useState } from 'react';

export default function Timeline({
  captions = [],
  currentTime = 0,
  duration = 0,
  selectedCaptionId,
  onSelectCaption,
  onSeek,
  onSplitCaption,
  onTrimStart,
  onTrimEnd,
  peaks = [],
  joints = [],
  titles = false, // a client edit: titles and pictures instead of captions
}) {
  const timelineRef = useRef(null);
  const [zoomLevel, setZoomLevel] = useState(1); // 1x to 3x horizontal zoom
  const safeCaptions = Array.isArray(captions) ? captions : [];

  const handleTimelineClick = (e) => {
    if (!timelineRef.current || !duration) return;
    const rect = timelineRef.current.getBoundingClientRect();
    const clickX = e.clientX - rect.left;
    const newTime = Math.max(0, Math.min(duration, (clickX / rect.width) * duration));
    onSeek(newTime);
  };

  const playheadPercent = duration ? (currentTime / duration) * 100 : 0;

  return (
    <div className="h-40 bg-slate-900 border-t border-slate-700 flex flex-col shrink-0 select-none">
      {/* Timeline Controls Header */}
      <div className="h-8 px-4 border-b border-slate-800 flex items-center justify-between text-xs text-slate-400 bg-slate-950/40">
        <span className="hidden sm:block font-bold text-slate-200">Timeline</span>

        {/* Action buttons & Zoom */}
        <div className="flex-1 sm:flex-none flex items-center justify-between sm:justify-end gap-3 whitespace-nowrap">
          <div className={titles ? 'hidden' : 'flex items-center gap-1'}>
            <button
              onClick={onSplitCaption}
              title="Split at playhead (C or S)"
              className="px-2 py-0.5 rounded bg-slate-800 hover:bg-emerald-500/20 text-slate-300 hover:text-emerald-300 text-[11px] font-bold border border-slate-700 cursor-pointer"
            >
              ✂️ Cut
            </button>
            <button
              onClick={onTrimStart}
              title="Trim start to playhead ([)"
              className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] font-bold border border-slate-700 cursor-pointer"
            >
              [ In
            </button>
            <button
              onClick={onTrimEnd}
              title="Trim end to playhead (])"
              className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] font-bold border border-slate-700 cursor-pointer"
            >
              Out ]
            </button>
          </div>

          <div className="flex items-center gap-1 border-l border-slate-800 pl-3">
            <button
              onClick={() => setZoomLevel((z) => Math.max(1, z - 0.5))}
              className="w-6 h-6 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-100 flex items-center justify-center font-bold text-xs cursor-pointer"
              title="Zoom out" aria-label="Zoom out"
            >
              -
            </button>
            <span className="text-[10px] text-slate-400 font-bold">{zoomLevel}x</span>
            <button
              onClick={() => setZoomLevel((z) => Math.min(3, z + 0.5))}
              className="w-6 h-6 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-100 flex items-center justify-center font-bold text-xs cursor-pointer"
              title="Zoom in" aria-label="Zoom in"
            >
              +
            </button>
          </div>

          <div className="text-marigold font-bold text-xs tabular-nums whitespace-nowrap">
            {formatTime(currentTime)} / {formatTime(duration)}
          </div>
        </div>
      </div>

      {/* The labels stand still; everything on the right shares one ruler */}
      <div className="flex-1 min-h-0 flex bg-slate-950">
        <div className="shrink-0 w-[68px] sm:w-20 py-2 px-2 space-y-1.5 text-xs font-bold border-r border-slate-700 bg-slate-900">
          <div className="h-8 flex items-center text-emerald-300">{titles ? 'Titles' : 'Captions'}</div>
          <div className="h-8 flex items-center text-indigo-300">Video</div>
          <div className="h-8 flex items-center text-cyan-300">Audio</div>
        </div>
      <div className="flex-1 min-w-0 overflow-x-auto overflow-y-hidden relative">
        <div
          ref={timelineRef}
          onClick={handleTimelineClick}
          className="h-full relative cursor-crosshair py-2 space-y-1.5"
          style={{ width: `${zoomLevel * 100}%`, minWidth: '100%' }}
        >
          {/* Playhead */}
          <div className="absolute top-0 bottom-0 w-0.5 -ml-px bg-marigold z-20 pointer-events-none shadow-[0_0_12px_#ff7a1a]" style={{ left: `${playheadPercent}%` }}>
            <div className="w-3.5 h-3.5 bg-marigold -translate-x-1.5 rotate-45 rounded-sm shadow-md" />
          </div>

          {/* Track 1: captions or titles */}
          <div className="h-8 bg-slate-900 relative overflow-hidden flex items-center">
            {safeCaptions.map((cap) => {
              const leftPct = duration ? (cap.start / duration) * 100 : 0;
              const widthPct = duration ? ((cap.end - cap.start) / duration) * 100 : 0;
              const isSelected = cap.id === selectedCaptionId;
              const isPlayingNow = currentTime >= cap.start && currentTime <= cap.end;

              return (
                <div
                  key={cap.id}
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectCaption(cap.id, cap.start);
                  }}
                  className={`absolute h-6 rounded px-1.5 text-[10px] font-bold flex items-center truncate transition-all cursor-pointer ${
                    isPlayingNow
                      ? 'bg-amber-400 text-slate-950 border border-amber-200 shadow-lg z-15'
                      : isSelected
                      ? 'bg-emerald-500 text-slate-950 font-bold border border-emerald-300 shadow-md z-10'
                      : 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 hover:bg-emerald-500/30'
                  }`}
                  style={{
                    left: `${leftPct}%`,
                    width: `${Math.max(widthPct, 0.8)}%`,
                  }}
                  title={`${cap?.translated_text || ''} (${cap?.start ?? 0}s - ${cap?.end ?? 0}s)`}
                >
                  {cap?.translated_text || ''}
                </div>
              );
            })}
          </div>

          {/* Track 2: the clips of the cut */}
          <div className="h-8 bg-slate-900 relative overflow-hidden flex items-center">
            {duration > 0 && joints.map((t) => (
              <div key={t} className="absolute top-1 bottom-1 w-0.5 -ml-px bg-slate-950 z-10 pointer-events-none" style={{ left: `${(t / duration) * 100}%` }} />
            ))}
            <div className="flex-1 h-6 bg-indigo-400/30 border-y border-indigo-300/60 flex items-center justify-between px-2 text-xs text-indigo-100 font-semibold tabular-nums">
              <span className="relative z-10 bg-[#33305e] px-1 rounded">{joints.length + 1} clips</span>
              <span className="relative z-10 bg-[#33305e] px-1 rounded">{formatTime(duration)}</span>
            </div>
          </div>

          {/* Track 3: real waveform of the edited audio */}
          <div className="h-8 bg-slate-900 relative overflow-hidden flex items-center">
            {/* One drawing instead of hundreds of boxes: those had no width left on a phone */}
            <svg className="w-full h-6 bg-cyan-400/10 text-cyan-300" viewBox={`0 0 ${Math.max(1, peaks.length)} 100`} preserveAspectRatio="none" aria-hidden="true">
              <path fill="currentColor" d={peaks.map((p, i) => { const h = Math.max(3, p * 100); return `M${i} ${50 - h / 2}h.62v${h}h-.62z`; }).join('')} />
            </svg>
          </div>
        </div>
      </div>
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
