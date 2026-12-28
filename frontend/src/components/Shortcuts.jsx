/** REELIX — every key of the editor, in groups. */
import { useEffect } from 'react';

const GROUPS = [
  ['Play', [['Space', 'Play or pause'], ['J  K  L', 'Back, stop, forward. Press J or L again to go faster'], ['← / →', 'One frame back or forward'], ['Shift + ← / →', 'One second back or forward'], ['↑ / ↓', 'Previous or next cut'], ['Home / End', 'Start or end of the video'], ['M', 'Sound on or off']]],
  ['Cut', [['S', 'Split what is chosen at the playhead'], ['Shift + S', 'Split everything at the playhead'], ['B', 'Blade: click anywhere to cut there'], ['V', 'Back to the pointer'], ['Q / W', 'Trim the start or end to the playhead'], ['Del', 'Delete what is chosen']]],
  ['Move', [['Drag', 'Move a block, in time or to another line'], ['Alt + drag', 'Drag a copy away'], ['Alt + ← / →', 'Move it by one frame. With Shift by ten'], ['Alt + ↑ / ↓', 'One line up or down'], ['Shift + pull an edge', 'Move the cut between two blocks that touch'], ['N', 'Snapping on or off. Hold Ctrl to pause it']]],
  ['Choose and copy', [['Shift + click', 'Choose more blocks, or more words, in the list and on the video'], ['Drag on an empty place', 'Draw a box around blocks'], ['Ctrl + A', 'Choose all blocks'], ['Ctrl + C / X / V', 'Copy, cut out, paste'], ['Ctrl + D', 'Duplicate'], ['Ctrl + Z', 'Undo. With Shift: redo']]],
  ['See', [['+ / −', 'Zoom the timeline'], ['Ctrl + scroll', 'Zoom at the pointer. On the video: size of the text'], ['Shift + Z', 'Show the whole video'], ['?', 'This list']]],
];

export default function Shortcuts({ onClose }) {
  useEffect(() => {
    const key = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); onClose(); } };
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  });
  return (
    <div className="fixed inset-0 bg-slate-950/80 backdrop-blur-md z-[80] flex items-center justify-center p-3" onPointerDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div role="dialog" aria-label="Keyboard shortcuts" className="panel-3d rounded-2xl p-4 sm:p-6 max-w-4xl w-full max-h-[90dvh] overflow-y-auto">
        <div className="flex items-center justify-between mb-4"><h2 className="text-lg font-black text-slate-50">Keyboard shortcuts</h2><button type="button" onClick={onClose} aria-label="Close" className="w-9 h-9 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-100 font-bold cursor-pointer">✕</button></div>
        <div className="sm:columns-2 gap-8">
          {GROUPS.map(([name, keys]) => (
            <section key={name} className="break-inside-avoid mb-5">
              <h3 className="text-sm font-black text-marigold mb-1.5">{name}</h3>
              <dl className="space-y-1.5">{keys.map(([k, what]) => <div key={k} className="grid grid-cols-[8.5rem_1fr] gap-3 text-xs items-baseline"><dt><kbd className="inline-block px-1.5 py-0.5 rounded-md bg-slate-800 border border-slate-600 font-bold text-slate-50">{k}</kbd></dt><dd className="text-slate-300 leading-snug">{what}</dd></div>)}</dl>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
