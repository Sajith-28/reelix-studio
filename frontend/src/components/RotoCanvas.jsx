/**
 * REELIX — draws the person back on top of a roto caption in the live preview.
 * Colour comes from the playing video, transparency from the small matte video built by the backend.
 */

import { useEffect, useRef } from 'react';

export default function RotoCanvas({ videoRef, matteUrl, active, width, height }) {
  const canvasRef = useRef(null);
  const matteRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const matte = matteRef.current;
    const video = videoRef.current;
    if (!active || !canvas || !matte || !video || !width) return undefined;
    const ctx = canvas.getContext('2d');
    const mask = document.createElement('canvas');
    const mctx = mask.getContext('2d', { willReadFrequently: true });
    let raf = 0;
    const draw = () => {
      raf = requestAnimationFrame(draw);
      if (matte.readyState < 2 || video.readyState < 2) return;
      const drift = matte.currentTime - video.currentTime;
      if (video.paused) {
        if (!matte.paused) matte.pause();
        if (Math.abs(drift) > 0.01 && !matte.seeking) matte.currentTime = video.currentTime;
      } else {
        if (matte.paused) matte.play().catch(() => {});
        // Gentle speed trim keeps the two in step; a hard seek only after a jump.
        if (Math.abs(drift) > 0.25 && !matte.seeking) matte.currentTime = video.currentTime;
        matte.playbackRate = video.playbackRate * (Math.abs(drift) > 0.015 ? 1 - Math.max(-0.2, Math.min(0.2, drift * 2)) : 1);
      }
      const w = matte.videoWidth;
      const h = matte.videoHeight;
      if (mask.width !== w) { mask.width = w; mask.height = h; }
      mctx.globalCompositeOperation = 'copy';
      mctx.drawImage(matte, 0, 0);
      const img = mctx.getImageData(0, 0, w, h);
      for (let i = 0; i < img.data.length; i += 4) img.data[i + 3] = img.data[i];
      mctx.putImageData(img, 0, 0);
      ctx.globalCompositeOperation = 'copy';
      ctx.drawImage(mask, 0, 0, canvas.width, canvas.height);
      ctx.globalCompositeOperation = 'source-in';
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    };
    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      matte.pause();
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    };
  }, [active, matteUrl, width, height, videoRef]);

  const dpr = Math.min(2, window.devicePixelRatio || 1);
  return (
    <>
      <video ref={matteRef} src={matteUrl} crossOrigin="anonymous" muted playsInline preload="auto" className="hidden" />
      <canvas
        ref={canvasRef}
        width={Math.max(2, Math.round((width || 2) * dpr))}
        height={Math.max(2, Math.round((height || 2) * dpr))}
        className="absolute inset-0 w-full h-full pointer-events-none z-20"
        style={{ visibility: active ? 'visible' : 'hidden' }}
      />
    </>
  );
}
