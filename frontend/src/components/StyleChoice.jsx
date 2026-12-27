/** Which look the video gets: own subtitles, or one of the client styles. One tap instead of a menu. */
export default function StyleChoice({ clients, value, onChange }) {
  const cards = [
    { id: '', name: 'My own subtitles', hint: 'Every word captioned, any template', sample: <><b className="text-slate-50">make it</b> <b className="px-1.5 rounded bg-marigold text-slate-950">viral</b></> },
    ...clients.map((c) => ({ id: c.id, name: c.name, hint: 'Titles, pictures and logo of this client', sample: <><b className="text-slate-50 uppercase tracking-tight">{c.name.split(' ')[0]}</b><i className="ml-0.5 font-['Playfair_Display'] font-black text-[#b6ff48]">style</i></> })),
  ];
  return (
    <fieldset className="mt-4">
      <legend className="text-sm font-bold text-slate-200 mb-2">Client style</legend>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3" role="radiogroup" aria-label="Client style">
        {cards.map((c) => {
          const on = value === c.id;
          return (
            <button key={c.id || 'own'} type="button" role="radio" aria-checked={on} data-style-choice={c.id || 'own'} onClick={() => onChange(c.id)}
              className={`tilt relative flex items-center gap-3 p-2.5 pr-4 rounded-2xl border text-left cursor-pointer ${on ? 'border-emerald-400 bg-emerald-400/10' : 'border-slate-700 bg-slate-950/50 hover:border-slate-500'}`}>
              <span className="shrink-0 w-28 h-14 rounded-xl grid place-items-center text-[15px] overflow-hidden bg-[linear-gradient(130deg,#5b2036,#a8431f_55%,#23303f)] shadow-[inset_0_1px_0_rgb(255_255_255/0.2)]">
                <span className="whitespace-nowrap">{c.sample}</span>
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-bold text-slate-100 truncate">{c.name}</span>
                <span className="block text-xs text-slate-400 leading-snug">{c.hint}</span>
              </span>
              <span aria-hidden="true" className={`absolute top-2 right-2 w-5 h-5 rounded-full grid place-items-center text-xs font-black ${on ? 'bg-emerald-400 text-slate-950' : 'border border-slate-600'}`}>{on ? '✓' : ''}</span>
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}
