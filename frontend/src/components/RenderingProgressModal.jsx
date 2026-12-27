/** The export while it runs: the same film helix, filling up with the real progress. */
import ProgressCard from './ProgressCard';

export default function RenderingProgressModal({ isDifferenceMode, resolution, stage, progress = 0, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/85 p-4" role="dialog" aria-modal="true" aria-label="Exporting your video">
      <div className="panel-3d rounded-[28px] p-4 sm:p-5 w-full max-w-xl rise-in">
        <ProgressCard title="Exporting your reel" stage={stage || 'Starting the export'} progress={progress} />
        <p className="mt-1 text-sm text-slate-400">
          Size: {!resolution || resolution === 'original' || resolution === 'full' ? 'full quality' : resolution}.{isDifferenceMode ? ' This caption style is drawn frame by frame, so it takes longer.' : ''} You can use other tabs meanwhile.
        </p>
        <button type="button" onClick={onCancel} className="mt-3 h-10 px-5 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-bold text-slate-100 cursor-pointer">Cancel the export</button>
      </div>
    </div>
  );
}
