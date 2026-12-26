/**
 * REELIX — live roto preview
 *
 * Cuts the person out of the current video frame (MediaPipe selfie segmenter,
 * the same model the export uses) and draws them over the caption, so the text
 * appears to stand behind them. Runs entirely in the browser.
 */

import { useEffect, useRef, useState } from 'react';
import wasmLoader from '@mediapipe/tasks-vision/vision_wasm_internal.js?url';
import wasmBinary from '@mediapipe/tasks-vision/vision_wasm_internal.wasm?url';

const INPUT_SIDE = 384;
let segmenterPromise = null;

function loadSegmenter() {
  segmenterPromise ??= (async () => {
    const { ImageSegmenter } = await import('@mediapipe/tasks-vision');
    const files = { wasmLoaderPath: wasmLoader, wasmBinaryPath: wasmBinary };
    const create = (delegate) => ImageSegmenter.createFromOptions(files, {
      baseOptions: { modelAssetPath: '/models/selfie_segmenter.tflite', delegate },
      runningMode: 'VIDEO',
      outputConfidenceMasks: true,
      outputCategoryMask: false,
    });
    return create('GPU').catch(() => create('CPU'));
  })();
  segmenterPromise.catch(() => { segmenterPromise = null; }); // allow a retry
  return segmenterPromise;
}

export default function RotoCanvas({ videoRef, isPlaying, currentTime, displaySize, faded, headTopRef }) {
  const canvasRef = useRef(null);
  const [status, setStatus] = useState('loading');
  const segmenterRef = useRef(null);

  useEffect(() => {
    let alive = true;
    loadSegmenter()
      .then((s) => { if (alive) { segmenterRef.current = s; setStatus('ready'); } })
      .catch((err) => { console.warn('Roto preview unavailable:', err); if (alive) setStatus('failed'); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (status !== 'ready' || !video || !canvas) return undefined;
    const input = document.createElement('canvas');
    const maskCanvas = document.createElement('canvas');
    let raf = 0;
    let stopped = false;

    const draw = () => {
      if (stopped || !video.videoWidth || video.readyState < 2) return;
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const w = Math.round((displaySize.width || 360) * dpr);
      const h = Math.round((displaySize.height || 640) * dpr);
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      const k = INPUT_SIDE / Math.max(video.videoWidth, video.videoHeight);
      input.width = Math.round(video.videoWidth * k);
      input.height = Math.round(video.videoHeight * k);
      input.getContext('2d').drawImage(video, 0, 0, input.width, input.height);

      segmenterRef.current.segmentForVideo(input, performance.now(), (result) => {
        const masks = result.confidenceMasks;
        const mask = masks?.[masks.length - 1];
        if (!mask) return;
        const data = mask.getAsFloat32Array();
        const { width: mw, height: mh } = mask;
        const image = new ImageData(mw, mh);
        let headTop = null;
        for (let y = 0; y < mh; y++) {
          let person = 0;
          for (let x = 0; x < mw; x++) {
            const m = data[y * mw + x];
            if (m > 0.5) person++;
            image.data[(y * mw + x) * 4 + 3] = Math.max(0, Math.min(1, (m - 0.25) / 0.5)) * 255;
          }
          if (headTop == null && person > mw * 0.05) headTop = (y / mh) * 100;
        }
        if (headTopRef) headTopRef.current = headTop;
        maskCanvas.width = mw;
        maskCanvas.height = mh;
        maskCanvas.getContext('2d').putImageData(image, 0, 0);
        const ctx = canvas.getContext('2d');
        ctx.globalCompositeOperation = 'source-over';
        ctx.clearRect(0, 0, w, h);
        ctx.imageSmoothingQuality = 'high';
        ctx.drawImage(maskCanvas, 0, 0, w, h);
        ctx.globalCompositeOperation = 'source-in';
        ctx.drawImage(video, 0, 0, w, h);
      });
    };

    if (isPlaying) {
      const loop = () => { draw(); if (!stopped) raf = requestAnimationFrame(loop); };
      loop();
    } else {
      draw();
      video.addEventListener('seeked', draw);
      video.addEventListener('loadeddata', draw);
    }
    return () => {
      stopped = true;
      cancelAnimationFrame(raf);
      video.removeEventListener('seeked', draw);
      video.removeEventListener('loadeddata', draw);
    };
  }, [status, isPlaying, isPlaying ? 0 : currentTime, displaySize.width, displaySize.height, videoRef, headTopRef]);

  return (
    <>
      <canvas
        ref={canvasRef}
        data-testid="roto-canvas"
        className="absolute inset-0 w-full h-full pointer-events-none z-[35] transition-opacity"
        style={{ opacity: faded ? 0.35 : 1 }}
      />
      {status !== 'ready' && (
        <span className="absolute top-2 left-2 z-40 text-[10px] font-semibold px-2 py-1 rounded bg-slate-950/80 text-slate-200">
          {status === 'loading' ? 'Loading roto preview…' : 'Roto preview is not supported in this browser. The export still works.'}
        </span>
      )}
    </>
  );
}
