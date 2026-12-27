/** Where the video goes in: the film helix, which wakes up when a file comes near, and the chosen video itself so a wrong one is seen at once. */
import { useEffect, useState } from 'react';
import FilmScene from './FilmScene';

const size = (bytes) => (bytes > 1e9 ? `${(bytes / 1e9).toFixed(2)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`);

export default function DropStage({ file, dragActive, onPick, ...drop }) {
  const [hover, setHover] = useState(false);
  const [url, setUrl] = useState('');
  const [seen, setSeen] = useState(false); // some phone formats cannot be shown by the browser
  useEffect(() => {
    setSeen(false);
    if (!file) { setUrl(''); return undefined; }
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);

  return (
    <div {...drop} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}
      className={`relative h-[clamp(200px,29vh,320px)] rounded-3xl overflow-hidden border-2 transition-colors duration-200 bg-[radial-gradient(80%_120%_at_50%_0%,#3b1626,#150b11_70%)] ${dragActive ? 'border-marigold' : file ? 'border-emerald-400/70' : 'border-dashed border-slate-600 hover:border-tangerine'}`}>
      <FilmScene mood={dragActive ? 'upload' : 'idle'} progress={1} energy={dragActive ? 1 : file ? 0.12 : hover ? 0.3 : 0} playSize={dragActive ? 1.5 : 1} className={file && !dragActive ? 'absolute inset-y-0 right-0 !w-full opacity-25 sm:!w-[56%] sm:opacity-100 sm:[mask-image:linear-gradient(90deg,transparent,#000_22%)]' : 'absolute inset-0'} />
      <button type="button" onClick={onPick} aria-label={file ? `Chosen: ${file.name}. Choose another video` : 'Choose a video'}
        className="absolute inset-0 w-full h-full cursor-pointer flex items-end sm:items-center text-left bg-[linear-gradient(0deg,#0e080ce6,#0e080c00_62%)] focus-visible:outline-offset-[-6px] rounded-3xl">
        {file ? (
          <span className="flex items-center gap-4 sm:gap-6 p-5 sm:p-7 w-full rise-in">
            <span className="shrink-0 h-[clamp(140px,23vh,250px)] aspect-[9/16] rounded-2xl overflow-hidden bg-slate-950 border border-white/20 shadow-[0_18px_40px_-10px_#000] sm:[transform:perspective(800px)_rotateY(14deg)] grid place-items-center">
              {url && <video src={url} muted loop autoPlay playsInline onLoadedData={() => setSeen(true)} className={`w-full h-full object-cover ${seen ? '' : 'hidden'}`} />}
              {!seen && <span className="text-4xl" aria-hidden="true">🎞️</span>}
            </span>
            <span className="min-w-0 sm:max-w-[34%] self-end sm:self-center">
              <span className="block text-lg sm:text-2xl font-black text-slate-50 break-words line-clamp-2 drop-shadow">{file.name}</span>
              <span className="block mt-1 text-sm text-slate-200">{size(file.size)}, ready to go</span>
              <span className="inline-block mt-3 px-3.5 py-1.5 rounded-full text-sm font-bold bg-slate-950/70 border border-white/25 text-slate-100">Choose another</span>
            </span>
          </span>
        ) : (
          <span className="w-full self-end p-5 sm:p-6 text-center">
            <span className="block text-xl sm:text-2xl font-black text-slate-50 drop-shadow-[0_2px_10px_#000]">{dragActive ? 'Let go, I have it' : 'Drop your video here'}</span>
            <span className="block mt-1 text-sm text-slate-200 drop-shadow-[0_1px_6px_#000]">or click to choose: MP4, MOV, WEBM or MKV from your phone or camera</span>
          </span>
        )}
      </button>
    </div>
  );
}
