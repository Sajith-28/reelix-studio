/** REELIX logo: an R folded from one strip of film, with a play button where the letter is open. */
import { useId } from 'react';

export function LogoMark({ className = 'w-8 h-8' }) {
  const id = useId();
  const g = (n) => `${id}${n}`;
  return (
    <svg viewBox="0 0 64 64" className={className} role="img" aria-label="REELIX">
      <defs>
        <linearGradient id={g('a')} x1="0" y1="0" x2="0.25" y2="1"><stop stopColor="#ffd75e" /><stop offset="1" stopColor="#ff8a1f" /></linearGradient>
        <linearGradient id={g('b')} x1="0" y1="0.1" x2="1" y2="0.9"><stop stopColor="#ffb02e" /><stop offset="0.45" stopColor="#ff6a2b" /><stop offset="1" stopColor="#ff2f7d" /></linearGradient>
        <linearGradient id={g('c')} x1="0.1" y1="0" x2="0.75" y2="1"><stop stopColor="#9c123f" /><stop offset="0.38" stopColor="#ff2f7d" /><stop offset="1" stopColor="#a25bff" /></linearGradient>
        <linearGradient id={g('d')} x1="0" y1="0" x2="1" y2="0"><stop stopColor="#5e1b0a" stopOpacity="0.55" /><stop offset="1" stopColor="#5e1b0a" stopOpacity="0" /></linearGradient>
      </defs>
      {/* the leg comes out from behind the bowl */}
      <path d="M27 34h17.5l14 20.6a2.9 2.9 0 0 1-2.4 4.5H42.6a4 4 0 0 1-3.4-1.9Z" fill={`url(#${g('c')})`} />
      <path d="M46.2 44.6l3.7-.2 2.4 3.7-3.7.2ZM51 51.8l3.7-.2 2 3.2-3.7.2Z" fill="#1a0b12" fillOpacity="0.72" />
      {/* the bowl */}
      <path fillRule="evenodd" d="M18 5h20.5a18.2 18.2 0 0 1 0 36.4H18Zm12.8 9.7a2.2 2.2 0 0 0-3.3 1.9v13.2a2.2 2.2 0 0 0 3.3 1.9l11.9-6.6a2.2 2.2 0 0 0 0-3.8Z" fill={`url(#${g('b')})`} />
      <path d="M24 5h5v36.4h-5z" fill={`url(#${g('d')})`} />
      <path d="M30.8 14.7a2.2 2.2 0 0 0-3.3 1.9v13.2a2.2 2.2 0 0 0 3.3 1.9l11.9-6.6a2.2 2.2 0 0 0 0-3.8Z" fill="#fff6ea" />
      {/* the stem, with its perforation */}
      <path d="M9.5 5H20a4 4 0 0 1 4 4v46.1a4 4 0 0 1-4 4H9.5a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4Z" fill={`url(#${g('a')})`} />
      {[10.6, 20, 29.4, 38.8, 48.2].map((y) => <rect key={y} x="11" y={y} width="7.6" height="5" rx="1.7" fill="#1a0b12" fillOpacity="0.86" />)}
    </svg>
  );
}

/** The word, its X made of two strips of film that cross. */
export function Wordmark({ className = 'text-xl' }) {
  const id = useId();
  return (
    <span className={`inline-flex items-center font-['Unbounded'] font-black leading-none tracking-[-0.03em] text-slate-50 ${className}`} aria-hidden="true">
      REELI
      <svg viewBox="0 0 40 34" className="h-[0.74em] w-auto ml-[0.05em] overflow-visible">
        <defs>
          <linearGradient id={`${id}x`} x1="0" y1="0" x2="1" y2="1"><stop stopColor="#ffc53d" /><stop offset="0.55" stopColor="#ff7a1a" /><stop offset="1" stopColor="#ff2f7d" /></linearGradient>
          <linearGradient id={`${id}y`} x1="1" y1="0" x2="0" y2="1"><stop stopColor="#2ee6c9" /><stop offset="1" stopColor="#4aa8ff" /></linearGradient>
        </defs>
        <path d="M27.5 0H40L12.5 34H0Z" fill={`url(#${id}y)`} />
        <path d="M0 0h12.5L40 34H27.5Z" fill={`url(#${id}x)`} />
        {[0.14, 0.38, 0.62, 0.86].map((t) => <rect key={t} x={4.2 + t * 27.5} y={t * 34 - 1.6} width="4.2" height="3.2" rx="1" fill="#1a0b12" fillOpacity="0.8" />)}
      </svg>
    </span>
  );
}

export default function Logo({ size = 'md' }) {
  const [mark, word] = { sm: ['w-7 h-7', 'text-base'], md: ['w-10 h-10', 'text-xl'], lg: ['w-14 h-14', 'text-3xl'] }[size];
  return <span className="inline-flex items-center gap-2.5"><LogoMark className={mark} /><Wordmark className={word} /></span>;
}
