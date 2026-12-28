/**
 * SUBLYX — Video Preview Component
 * Center panel with video player, live styled caption overlay with kinetic word highlight, and transport controls
 */

import { useRef, useEffect, useMemo, useState } from 'react';
import { TAMIL_FONTS,
  buildShadowFilter,
  buildWordStyle, emphasisGlow, emphasisOf,
  applyTextTransform,
  captionRows,
  isDuo,
  fitFontSize,
  nearestFontWeight,
  tamilSafeStyle,
} from '../lib/captionStyle';
import { lookOf } from '../lib/captionText';
import { around, clicked, groupLooks } from '../lib/wordGroup';
import CaptionTools from './CaptionTools';
import NegativeTextCanvas from './NegativeTextCanvas';
import RotoCanvas from './RotoCanvas';
import { heroStyle, toRotoUpdates } from '../lib/roto';
import { cleanWord as toCleanWord } from '../lib/captionText';
import { refScale } from '../lib/negativeText';
import { isKinetic } from '../lib/kinetic';
import KineticCaption from './KineticCaption';
import { lifted, wordsOf } from '../lib/timeline';
import { useSounds } from '../lib/useSounds';
import { preview as treatPreview } from '../lib/treat';
import PictureLayer, { isBackPicture } from './PictureLayer';

// Entry transitions — the same numbers the exporter uses (TRANSITIONS in rendering.py).
const TRANSITIONS = {
  'Fade In + Slide Up': { fade: true, slide: true, scaleFrom: 1, seconds: 0.18 },
  'Slide Up': { fade: false, slide: true, scaleFrom: 1, seconds: 0.18 },
  'Fade In': { fade: true, slide: false, scaleFrom: 1, seconds: 0.18 },
  'Pop Up': { fade: true, slide: false, scaleFrom: 0.7, seconds: 0.18 },
  'Zoom Kinetic': { fade: true, slide: false, scaleFrom: 0.6, seconds: 0.22 },
  None: { fade: false, slide: false, scaleFrom: 1, seconds: 0 },
};
const SLIDE_UP_PIXELS = 22;

// Snap targets (percent of the frame) while dragging the caption: centre,
// rule-of-thirds and the Reels / Shorts caption positions.
const X_GUIDES = [50, 33.3, 66.7];
const Y_GUIDES = [50, 33.3, 66.7, 15, 72, 82];
const SNAP_PCT = 1.5;
// Shorts / Reels UI overlays: the top bar, the right-hand action rail and the
// bottom caption / audio strip. Text inside this box stays readable on-platform.
const SAFE_AREA = { left: 4, right: 86, top: 8, bottom: 80 };
const FONT_MIN = 12;
const FONT_MAX = 160;
const TIP_KEY = 'reelix_tip_caption_dismissed';

const NOTHING = [];

export default function VideoPreview({
  videoUrl,
  currentTime: parentTime,
  duration,
  isPlaying,
  playbackRate = 1,
  volume,
  isMuted,
  styleConfig: givenStyle,
  captions = [],
  matteUrl = null,
  stage = null, // client edits: ({ videoRef, width, height }) => the live layer over the video
  fps = 30,
  onVideoError,
  onTimeUpdate,
  onLoadedMetadata,
  onTogglePlay,
  onSeek,
  onVolumeChange,
  onToggleMute,
  onPlaybackRateChange,
  onSplitCaption,
  onTrimStart,
  onTrimEnd,
  onOpenShortcuts,
  onUpdateStyle: updateBase,
  onEmphasize,
  onWord,
  onUpdateStyleBatch: updateBaseBatch,
  selectedId = null, // the caption chosen in the list or on the timeline: it is the one that can be edited when several are on screen
  onPick,
  clockRef,
  clipLook = null, // { start, end, ...}: zoom and colour of a clip while they are being chosen
  skips = NOTHING, // [[start, end]]: clips that will be removed are jumped over
  project,
  pictures = NOTHING, // added pictures and clips of an ordinary project; a client's stage draws its own
  picture = null, // the chosen one
  onPicture,
  onPictureChange,
  sounds = NOTHING, // everything added that can be heard
  busy = null, // { text, progress }: something that is being prepared for the video
  levels = NOTHING, // [[start, end, loudness]]: parts of the sound that are quieter
}) {
  const videoRef = useRef(null);
  // While playing, follow the video every frame (timeupdate only fires ~4×/s, too coarse for karaoke).
  const [liveTime, setLiveTime] = useState(parentTime);
  const currentTime = isPlaying ? liveTime : parentTime;
  const skipsRef = useRef(skips);
  skipsRef.current = skips;
  const loudRef = useRef(null);
  loudRef.current = (v) => {
    const level = levels.find(([a, b]) => v.currentTime >= a && v.currentTime < b)?.[2] ?? 1;
    const want = Math.max(0, Math.min(1, volume * level));
    if (Math.abs(v.volume - want) > 0.001) v.volume = want;
  };
  const loud = (v) => loudRef.current(v);
  useEffect(() => {
    if (!clockRef) return undefined;
    clockRef.current = () => videoRef.current?.currentTime;
    return () => { clockRef.current = null; };
  }, [clockRef]);
  useEffect(() => {
    if (!isPlaying) return undefined;
    let raf = 0;
    const tick = () => {
      const v = videoRef.current;
      if (v) {
        const over = skipsRef.current.find(([a, b]) => v.currentTime >= a - 0.01 && v.currentTime < b - 0.02);
        if (over && !v.seeking) v.currentTime = Math.min(over[1], v.duration || over[1]);
        setLiveTime(v.currentTime);
        loud(v);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [isPlaying]);
  // Texts on several lines can be on screen together. The chosen one, else the first line, is the one with the handles.
  const onScreen = captions.filter((c) => currentTime >= c.start && currentTime < c.end).sort((a, b) => (a.line || 0) - (b.line || 0));
  const currentCaption = onScreen.find((c) => c.id === selectedId) || onScreen[0] || null;

  // A text can have a style of its own. One the editor wrote gets it with the first change on the video, so the captions stay as they are.
  const baseStyle = useMemo(() => currentCaption?.style || (currentCaption?.own ? lifted(givenStyle, currentCaption.line) : givenStyle), [currentCaption, givenStyle]);
  const ownId = currentCaption?.style || currentCaption?.own ? currentCaption.id : null;
  const canvasStyle = useMemo(() => tamilSafeStyle(givenStyle, captions.filter((c) => !c.behind && !c.style)), [givenStyle, captions]);

  // A caption behind the person uses the roto style; editing it on the video edits that style.
  const isHero = Boolean(currentCaption?.behind);
  const frontCaptions = useMemo(() => captions.filter((c) => !c.behind && !c.style), [captions]);
  const styleConfig = useMemo(
    () => (isHero ? tamilSafeStyle(heroStyle(baseStyle), captions.filter((c) => c.behind)) : tamilSafeStyle(baseStyle, currentCaption?.style ? [currentCaption] : frontCaptions)),
    [isHero, baseStyle, captions, frontCaptions, currentCaption],
  );
  const onUpdateStyleBatch = (updates) => updateBaseBatch?.(isHero ? toRotoUpdates(updates) : updates, isHero ? null : ownId);
  const onUpdateStyle = (key, value) => (isHero ? onUpdateStyleBatch({ [key]: value }) : updateBase?.(key, value, ownId));
  useSounds(videoRef, { sounds, isPlaying, volume, muted: isMuted, rate: playbackRate });
  const painter = useRef(null);
  const backNow = pictures.some((e) => isBackPicture(e) && currentTime >= e.start && currentTime < e.end);
  const containerRef = useRef(null);
  const reportedRef = useRef(null);
  // The shape of the video is known from its project, so the box is right before the video itself has answered
  const [videoDimensions, setVideoDimensions] = useState(() => { const [w, h] = String(project?.resolution || '').split('x').map(Number); return w && h ? { width: w, height: h, aspect: `${w} / ${h}` } : { width: 0, height: 0, aspect: '' }; });
  const [isDragging, setIsDragging] = useState(false);
  const [isResizing, setIsResizing] = useState(false);
  const [isStretching, setIsStretching] = useState(false);
  const [isSelected, setIsSelected] = useState(false);
  const [moved, setMoved] = useState(false); // the drag has really begun
  const [level, setLevel] = useState('word'); // a click takes hold of one word, or of the whole text
  const [picked, setPicked] = useState(null); // { id, list }: the chosen words and their caption
  const [adding, setAdding] = useState(false); // every click adds a word, like holding Shift
  const [live, showLive] = useState(null); // { index: look } while they are being dragged
  const liveRef = useRef(null);
  const setLive = (looks) => { liveRef.current = looks; showLive(looks); };
  const [turning, setTurning] = useState(false);
  const turnRef = useRef(null);
  const settled = useRef(0); // when the last drag ended: the click that follows it is not a click
  const [showGrid, setShowGrid] = useState(false);
  const [snapGuides, setSnapGuides] = useState({ x: null, y: null });
  const [displaySize, setDisplaySize] = useState({ width: 0, height: 0 });
  const [showTip, setShowTip] = useState(() => {
    try { return localStorage.getItem(TIP_KEY) !== '1'; } catch { return true; }
  });
  const dragRef = useRef(null);
  const resizeRef = useRef(null);
  const stretchRef = useRef(null);
  const captionRef = useRef(null);
  const areaRef = useRef(null);

  const [full, setFull] = useState(false);
  useEffect(() => {
    const onChange = () => setFull(Boolean(document.fullscreenElement) && document.fullscreenElement === areaRef.current);
    document.addEventListener('fullscreenchange', onChange);
    return () => document.removeEventListener('fullscreenchange', onChange);
  }, []);

  useEffect(() => { if (isSelected && showTip) dismissTip(); }); // whoever has clicked a word knows it
  const dismissTip = () => {
    setShowTip(false);
    try { localStorage.setItem(TIP_KEY, '1'); } catch { /* private mode */ }
  };
  const clampSize = (v) => Math.max(FONT_MIN, Math.min(FONT_MAX, Math.round(v)));
  // The exporter sizes text as fontSize × (videoH / 520) (portrait) or
  // (videoW / 640) (landscape). Scaling the overlay by the same rule for the
  // *displayed* video size keeps the preview identical to the burned-in MP4 at
  // any window size.
  const previewScale = displaySize.width && displaySize.height ? refScale(displaySize.width, displaySize.height) : 1;

  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver((entries) => {
      const r = entries[0]?.contentRect;
      if (r && r.width && r.height) setDisplaySize({ width: r.width, height: r.height });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [videoDimensions.aspect]);
  // The Negative Text template composites in a canvas over the video; the DOM
  // caption below stays as an invisible drag / resize handle.
  const isNegative = styleConfig.renderer === 'negative';
  const [negativeFallback, setNegativeFallback] = useState(false);
  const effectiveNegative = isNegative && !negativeFallback;
  // Blend and negative styles are drawn as one picture, so their words cannot leave the line
  const canWords = !isNegative && (styleConfig.mixBlendMode || 'normal') === 'normal';
  const words = canWords && level === 'word' && picked && picked.id === currentCaption?.id ? picked.list : [];
  const word = words.length ? words[0] : null;

  useEffect(() => {
    setNegativeFallback(false);
  }, [styleConfig.renderer, videoUrl]);

  // Sync Video playback with react state
  useEffect(() => {
    if (!videoRef.current) return;
    if (isPlaying && videoRef.current.paused) {
      videoRef.current.play().catch(() => {});
    } else if (!isPlaying && !videoRef.current.paused) {
      videoRef.current.pause();
    }
  }, [isPlaying]);

  // Seeks made through state (timeline clicks, ±3s, caption selection) move the
  // <video> too, so the frame under the caption is the one the editor shows.
  // While playing only large jumps count — timeupdate lag must never seek back.
  useEffect(() => {
    const v = videoRef.current;
    // Our own time reports come back as a prop; only a different value is a real seek.
    if (!v || !Number.isFinite(parentTime) || parentTime === reportedRef.current) return;
    const diff = Math.abs(v.currentTime - parentTime);
    if ((!isPlaying && diff > 0.005) || diff > 0.75) {
      v.currentTime = parentTime;
    }
  }, [parentTime, isPlaying]);

  useEffect(() => {
    if (videoRef.current) {
      loud(videoRef.current);
      videoRef.current.muted = isMuted;
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [volume, isMuted, videoUrl, levels]);

  // Sync Playback Rate
  useEffect(() => {
    if (videoRef.current) {
      videoRef.current.playbackRate = playbackRate || 1;
    }
  }, [playbackRate]);

  const handleLoadedMetadata = () => {
    if (videoRef.current) {
      const w = videoRef.current.videoWidth;
      const h = videoRef.current.videoHeight;
      if (w && h) {
        setVideoDimensions({ width: w, height: h, aspect: `${w} / ${h}` });
      }
      onLoadedMetadata(videoRef.current.duration || 0);
    }
  };

  // A video from the cache can be ready before this page listens to it: then it is asked. One that cannot be loaded, because the studio
  // is just waking up, is loaded again.
  const tries = useRef(0);
  const again = useRef(0);
  useEffect(() => {
    tries.current = 0;
    if (videoRef.current?.readyState >= 1) handleLoadedMetadata();
    return () => clearTimeout(again.current);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [videoUrl]);
  const handleVideoError = (e) => {
    if (!videoUrl) return;
    const v = e.currentTarget;
    if (tries.current >= 8) return;
    tries.current += 1;
    if (tries.current === 3) onVideoError?.(v.error?.code || 0); // by now it is not just a studio that is waking up
    clearTimeout(again.current);
    again.current = setTimeout(() => { if (videoRef.current === v && v.error) v.load(); }, Math.min(8000, 1000 * tries.current));
  };

  const handleSeekChange = (e) => {
    const newTime = parseFloat(e.target.value);
    if (videoRef.current) {
      videoRef.current.currentTime = newTime;
    }
    onSeek(newTime);
  };

  const handleToggleFullscreen = () => {
    if (!areaRef.current) return;
    if (!document.fullscreenElement) {
      // The area around the video, not the video's own box: that box must keep the shape of the video, for the text is measured and cut off by it
      areaRef.current.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen().catch(() => {});
    }
  };

  // Active X & Y percent coordinates (0% to 100%)
  const xPercent = styleConfig.xPercent ?? 50;
  const yPercent = styleConfig.yPercent ?? (
    styleConfig.position === 'top' ? 15 : styleConfig.position === 'center' ? 50 : 82
  );

  // Drag position handlers
  const handleMouseDownDrag = (e) => {
    if (e.button) return;
    e.stopPropagation();
    if (!containerRef.current) return;
    if (isPlaying) onTogglePlay(); // the text under the pointer must not run away
    setMoved(false);
    const i = canWords && level === 'word' ? wordAt(e.clientX, e.clientY) : null;
    const { now, later } = i === null ? { now: [] } : clicked(words, i, e.shiftKey || adding);
    if (i !== null) setPicked({ id: currentCaption.id, list: now });
    const rect = containerRef.current.getBoundingClientRect();
    setIsDragging(true);
    setIsSelected(true);
    dragRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      containerWidth: rect.width,
      containerHeight: rect.height,
      initialX: xPercent,
      initialY: yPercent,
      ...(i === null ? {} : { items: itemsOf(now, rect), later, ...centerOf(now, rect) }),
    };
  };

  // ── single words ──
  const spanOf = (i) => captionRef.current?.querySelector(`[data-word="${i}"]`);
  /** The word under the pointer, else the closest one: letters are thin, and rows overlap. */
  const wordAt = (x, y) => {
    const list = [...(captionRef.current?.querySelectorAll('[data-word]:not([data-off])') || [])].map((el) => {
      const b = el.getBoundingClientRect();
      const out = Math.hypot(Math.max(b.left - x, 0, x - b.right), Math.max(b.top - y, 0, y - b.bottom));
      return { i: Number(el.dataset.word), d: out * 10 + Math.hypot((x - b.left - b.width / 2) / Math.max(1, b.width), (y - b.top - b.height / 2) / Math.max(1, b.height)) };
    });
    return list.length ? list.sort((a, b) => a.d - b.d)[0].i : null;
  };
  /** While words are being added, a handle lying over another word must not catch the click. */
  const addsWord = (e) => {
    if (!words.length || !(e.shiftKey || adding)) return false;
    const i = wordAt(e.clientX, e.clientY);
    const b = i === null || words.includes(i) ? null : spanOf(i).getBoundingClientRect();
    if (!b || e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) return false;
    e.preventDefault();
    handleMouseDownDrag(e);
    return true;
  };
  const lookFor = (i) => ({ dx: 0, dy: 0, size: 1, rot: 0, font: null, ...lookOf(currentCaption?.words?.[i]) });
  const boxOf = (list) => around(list.map((i) => spanOf(i)?.getBoundingClientRect()));
  /** The chosen words with their middles, in pixels of the video on screen. */
  const itemsOf = (list, rect) => list.map((i) => ({ i, box: spanOf(i)?.getBoundingClientRect(), look: lookFor(i) })).filter((w) => w.box)
    .map(({ i, box, look }) => ({ i, look, at: [box.left + box.width / 2 - rect.left, box.top + box.height / 2 - rect.top] }));
  const centerOf = (list, rect) => { const b = boxOf(list); return { center: b ? [b.left + b.width / 2 - rect.left, b.top + b.height / 2 - rect.top] : [0, 0] }; };
  const tidyLook = (q) => ({ dx: Math.round(q.dx * 1e4) / 1e4, dy: Math.round(q.dy * 1e4) / 1e4, size: Math.round(q.size * 100) / 100, rot: Math.round((((q.rot + 180) % 360) + 360) % 360 - 180), ...(q.font ? { em: q.em === true, font: q.font } : {}) });
  const tidyLooks = (looks) => Object.fromEntries(Object.entries(looks).map(([i, q]) => [i, tidyLook(q)]));
  const mirror = styleConfig.flipH ? -1 : 1;
  /** Moves, scales or turns the chosen words as one. */
  const changed = (items, change, W, H) => tidyLooks(groupLooks(items, change, { W, H, mirror }));
  const giveLooks = (make) => {
    if (!words.length) return;
    const rect = containerRef.current.getBoundingClientRect();
    onWord?.(currentCaption.id, { looks: make(itemsOf(words, rect), centerOf(words, rect).center, rect) });
  };
  const changeWords = (change) => giveLooks((items, center, rect) => changed(items, { about: center, ...change }, rect.width, rect.height));
  const centerWords = () => giveLooks((items, center, rect) => changed(items, { about: center, dx: rect.width / 2 - center[0] }, rect.width, rect.height));
  const handleTurn = (e) => {
    if (addsWord(e)) return;
    e.stopPropagation();
    e.preventDefault();
    const rect = containerRef.current.getBoundingClientRect();
    const { center } = centerOf(words, rect);
    const [cx, cy] = [center[0] + rect.left, center[1] + rect.top];
    turnRef.current = { cx, cy, from: Math.atan2(e.clientY - cy, e.clientX - cx), items: itemsOf(words, rect), center, W: rect.width, H: rect.height };
    setTurning(true);
  };

  // Resize corner handle handler. The text scales with the distance between the
  // pointer and the caption's centre, so pulling any corner outwards grows it
  // and pushing inwards shrinks it — like a zoom handle in a real editor.
  const handleMouseDownResize = (e) => {
    if (addsWord(e)) return;
    e.stopPropagation();
    e.preventDefault();
    const rect = containerRef.current.getBoundingClientRect();
    const box = word === null ? captionRef.current?.getBoundingClientRect() : boxOf(words);
    const cx = box ? box.left + box.width / 2 : e.clientX;
    const cy = box ? box.top + box.height / 2 : e.clientY - 40;
    setIsResizing(true);
    setIsSelected(true);
    resizeRef.current = {
      cx,
      cy,
      startDist: Math.max(8, Math.hypot(e.clientX - cx, e.clientY - cy)),
      initialSize: styleConfig.fontSize || 28,
      ...(word === null ? {} : { items: itemsOf(words, rect), ...centerOf(words, rect), W: rect.width, H: rect.height }),
    };
  };

  const handleMouseDownStretch = (e, side) => {
    e.stopPropagation();
    e.preventDefault();
    setIsStretching(true);
    setIsSelected(true);
    stretchRef.current = {
      side,
      startX: e.clientX,
      initialWords: Math.max(1, Number(styleConfig.maxWordsPerLine) || 3),
      hasMoved: false,
    };
  };

  // Ctrl / ⌘ + scroll over the caption zooms the text (native listener: React's
  // wheel handler is passive, so the browser would also zoom the page).
  useEffect(() => {
    const el = captionRef.current;
    if (!el) return undefined;
    const onWheel = (e) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      const step = (e.deltaY < 0 ? 1 : -1) * (e.shiftKey ? 4 : 1);
      onUpdateStyle?.('fontSize', clampSize((styleConfig.fontSize || 28) + step));
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [currentCaption, styleConfig.fontSize, onUpdateStyle]);

  // Window mouse move listener for smooth drag, resize & side-stretching
  useEffect(() => {
    const handleMouseMove = (e) => {
      if (dragRef.current) {
        const deltaX = e.clientX - dragRef.current.startX;
        const deltaY = e.clientY - dragRef.current.startY;
        if (!dragRef.current.on && Math.hypot(deltaX, deltaY) < 4) return; // a click with a slightly shaky hand moves nothing
        dragRef.current.on = true;
        setMoved(true);
        if (dragRef.current.items) {
          const { items, center, containerWidth: W, containerHeight: H } = dragRef.current;
          let x = Math.max(0, Math.min(W, center[0] + deltaX)); // never out of reach
          let y = Math.max(0, Math.min(H, center[1] + deltaY));
          let guide = null;
          if (!e.shiftKey) {
            if (Math.abs(x / W - 0.5) < 0.018) { x = W / 2; guide = 50; }
            const [homeX, homeY] = [center[0] - items[0].look.dx * W * mirror, center[1] - items[0].look.dy * H];
            if (items.length === 1 && Math.hypot((x - homeX) / W, (y - homeY) / H) < 0.018) { x = homeX; y = homeY; guide = null; } // back in its line
          }
          setSnapGuides({ x: guide, y: null });
          setLive(changed(items, { dx: x - center[0], dy: y - center[1] }, W, H));
          return;
        }
        const deltaXPct = (deltaX / dragRef.current.containerWidth) * 100;
        const deltaYPct = (deltaY / dragRef.current.containerHeight) * 100;
        const rawX = Math.max(5, Math.min(95, dragRef.current.initialX + deltaXPct));
        const rawY = Math.max(8, Math.min(92, dragRef.current.initialY + deltaYPct));
        // Snap to the guides unless Shift is held; snapped values keep the
        // guide's exact position (33.3 / 66.7) instead of rounding to integers.
        let newX = Math.round(rawX);
        let newY = Math.round(rawY);
        let gx = null;
        let gy = null;
        if (!e.shiftKey) {
          gx = X_GUIDES.find((g) => Math.abs(rawX - g) <= SNAP_PCT) ?? null;
          gy = Y_GUIDES.find((g) => Math.abs(rawY - g) <= SNAP_PCT) ?? null;
          if (gx != null) newX = gx;
          if (gy != null) newY = gy;
        }
        setSnapGuides({ x: gx, y: gy });
        if (onUpdateStyleBatch) {
          onUpdateStyleBatch({ xPercent: newX, yPercent: newY, position: 'custom' });
        } else if (onUpdateStyle) {
          onUpdateStyle('xPercent', newX);
          onUpdateStyle('yPercent', newY);
        }
      } else if (resizeRef.current) {
        const { cx, cy, startDist, initialSize } = resizeRef.current;
        const dist = Math.hypot(e.clientX - cx, e.clientY - cy);
        if (resizeRef.current.items) {
          const { items, center, W, H } = resizeRef.current;
          let factor = dist / startDist;
          if (items.length === 1 && Math.abs(items[0].look.size * factor - 1) < 0.03) factor = 1 / items[0].look.size;
          setLive(changed(items, { about: center, scale: factor }, W, H));
          return;
        }
        const newSize = clampSize(initialSize * (dist / startDist));
        if (newSize !== (styleConfig.fontSize || 28) && onUpdateStyle) {
          onUpdateStyle('fontSize', newSize);
        }
      } else if (turnRef.current) {
        const { cx, cy, from, items, center, W, H } = turnRef.current;
        const had = items.length === 1 ? items[0].look.rot * mirror : 0; // one word stops at upright, a group at eighths of a turn
        const angle = had + ((Math.atan2(e.clientY - cy, e.clientX - cx) - from) * 180) / Math.PI;
        const step = e.shiftKey ? 15 : 45;
        const round = Math.round(angle / step) * step;
        const turn = (e.shiftKey || Math.abs(angle - round) < 4 ? round : angle) - had;
        turnRef.current.shown = Math.round(((had + turn + 540) % 360) - 180);
        setLive(changed(items, { about: center, turn }, W, H));
      } else if (stretchRef.current) {
        const { side, startX, initialWords } = stretchRef.current;
        const deltaX = e.clientX - startX;
        if (Math.abs(deltaX) > 4) {
          stretchRef.current.hasMoved = true;
        }
        // Outward drag = wider / more words per line
        // Inward drag = narrower / fewer words per line (forcing wrapping to new lines)
        const directionalDelta = side === 'right' ? deltaX : -deltaX;
        const step = Math.round(directionalDelta / 40);
        const newWords = Math.max(1, Math.min(10, initialWords + step));
        if (newWords !== (styleConfig.maxWordsPerLine ?? 3) && onUpdateStyle) {
          onUpdateStyle('maxWordsPerLine', newWords);
        }
      }
    };

    // The refs are set the moment the pointer goes down, so even the quickest click is seen to end
    const handleMouseUp = () => {
      if (!dragRef.current && !resizeRef.current && !stretchRef.current && !turnRef.current) return;
      settled.current = performance.now();
      if (liveRef.current && currentCaption) onWord?.(currentCaption.id, { looks: liveRef.current });
      const drag = dragRef.current;
      if (drag?.later && !drag.on && currentCaption) setPicked({ id: currentCaption.id, list: drag.later }); // a click, not a drag
      // Quick click on a side arrow: align to that side; the same arrow again brings the text back to the center
      const stretch = stretchRef.current;
      if (stretch && !stretch.hasMoved) onUpdateStyle?.('textAlign', (styleConfig.textAlign || 'center') === stretch.side ? 'center' : stretch.side);
      dragRef.current = null;
      resizeRef.current = null;
      stretchRef.current = null;
      turnRef.current = null;
      setLive(null);
      setSnapGuides({ x: null, y: null });
      setIsDragging(false);
      setIsResizing(false);
      setIsStretching(false);
      setTurning(false);
    };

    window.addEventListener('pointermove', handleMouseMove);
    window.addEventListener('pointerup', handleMouseUp);
    window.addEventListener('pointercancel', handleMouseUp);
    return () => {
      window.removeEventListener('pointermove', handleMouseMove);
      window.removeEventListener('pointerup', handleMouseUp);
      window.removeEventListener('pointercancel', handleMouseUp);
    };
  });

  // Esc closes the options; the arrow keys move the chosen text (Shift: further) instead of the playhead
  const chosenKeys = useRef(null);
  chosenKeys.current = (e) => {
    if (!isSelected || isPlaying || !currentCaption || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
    const step = e.shiftKey ? 5 : 1;
    const [dx, dy] = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key] || [0, 0];
    if (e.key === 'Escape') setIsSelected(false);
    else if ((dx || dy) && word !== null) { const { width, height } = containerRef.current.getBoundingClientRect(); changeWords({ dx: (dx * width) / 200, dy: (dy * height) / 200 }); }
    else if (dx || dy) onUpdateStyleBatch({ xPercent: Math.max(5, Math.min(95, Math.round(xPercent + dx))), yPercent: Math.max(8, Math.min(92, Math.round(yPercent + dy))), position: 'custom' });
    else return;
    e.preventDefault();
    e.stopImmediatePropagation();
  };
  useEffect(() => {
    const on = (e) => chosenKeys.current(e);
    window.addEventListener('keydown', on, true);
    return () => window.removeEventListener('keydown', on, true);
  }, []);

  // Extract active word list for the current caption.
  // IMPORTANT: When the user edits translated_text in the CaptionsPanel, the
  // words[] array (Whisper word-level timestamps) becomes stale. We detect
  // this mismatch by comparing word counts and always fall back to splitting
  // translated_text so the preview reflects edits immediately.
  const wordsList = wordsOf(currentCaption);

  /** The style a caption is drawn in: one behind the person has the roto style. */
  const styleOf = (c) => (c.behind ? tamilSafeStyle(heroStyle(givenStyle), captions.filter((x) => x.behind)) : c.style || c.own ? tamilSafeStyle(c.style || lifted(givenStyle, c.line), [c]) : tamilSafeStyle(givenStyle, frontCaptions));

  /** One caption on the video. `main`: the one with the handles; the others are chosen by a click. */
  const drawCaption = (currentCaption, main, styleConfig, wordsList, live) => {
    const isNegative = styleConfig.renderer === 'negative';
    const effectiveNegative = isNegative && !negativeFallback;
    const canWords = !isNegative && (styleConfig.mixBlendMode || 'normal') === 'normal';
    const elapsed = Math.max(0, currentTime - currentCaption.start);
    const plan = TRANSITIONS[styleConfig.transition] || TRANSITIONS['Fade In + Slide Up'];
    const progress = plan.seconds > 0 ? Math.min(1, elapsed / plan.seconds) : 1;
    const opacity = plan.fade ? progress : 1;
    const slideY = plan.slide ? (1 - progress) * SLIDE_UP_PIXELS : 0;
    const scale = plan.scaleFrom + (1 - plan.scaleFrom) * progress;
    const k = previewScale;
    // Fit the widest line to the 85% caption box (measured in unscaled
    // CSS px, since the box is scaled by k afterwards).
    const kinetic = isKinetic(styleConfig) && !effectiveNegative;
    const fittedSize = displaySize.width && !kinetic
      ? fitFontSize(wordsList, styleConfig, ((styleConfig.maxWidth || 0.85) * displaySize.width) / k, currentCaption.keywords)
      : styleConfig.fontSize || 28;
    // A fitted caption scales as a whole — letter spacing shrinks with the size.
    const fitScale = fittedSize / (styleConfig.fontSize || 28);
    const fitStyle = fitScale < 1
      ? { ...styleConfig, letterSpacing: (Number(styleConfig.letterSpacing) || 0) * fitScale }
      : styleConfig;

    return (
      <div
        key={main ? 'main' : currentCaption.id}
        ref={main ? captionRef : undefined}
        data-caption={currentCaption.id}
        onPointerDown={main ? handleMouseDownDrag : (e) => { if (e.button) return; e.stopPropagation(); if (isPlaying) onTogglePlay(); setPicked(null); setIsSelected(true); onPick?.(currentCaption.id); }}
        onClick={(e) => {
          e.stopPropagation();
          setIsSelected(true);
        }}
        className={`absolute ${currentCaption.behind ? 'z-[15]' : 'z-30'} cursor-grab active:cursor-grabbing select-none touch-none ${isSelected && main ? '' : 'hover:ring-2 hover:ring-emerald-400/70 rounded-sm'}`}
        style={{
          left: `${styleConfig.xPercent ?? 50}%`,
          top: `${lifted({ ...styleConfig, yPercent: styleConfig.yPercent ?? (styleConfig.position === 'top' ? 15 : styleConfig.position === 'center' ? 50 : 82) }, currentCaption.style || currentCaption.own ? 0 : currentCaption.line).yPercent}%`,
          transform: `translate(-50%, calc(-50% + ${slideY * k}px)) scale(${scale * k}) ${styleConfig.flipH ? 'scaleX(-1)' : ''}`,
          opacity: opacity,
          maxWidth: 'none',
          textAlign: styleConfig.textAlign || 'center',
          fontFamily: styleConfig.fontFamily || 'Montserrat',
          fontWeight: nearestFontWeight(styleConfig.fontFamily, styleConfig.fontWeight),
          fontSize: `${fittedSize}px`,
          // Never let the browser fake a weight the family does not ship —
          // the export renders the real file, so the preview must too.
          fontSynthesisWeight: 'none',
          fontKerning: 'normal',
          fontFeatureSettings: '"kern" 1, "liga" 1',
          textRendering: 'geometricPrecision',
          color: styleConfig.color || '#ffffff',
          backgroundColor: effectiveNegative ? 'transparent' : (styleConfig.backgroundColor || 'transparent'),
          padding: `${styleConfig.bgPadding ?? 6}px ${(styleConfig.bgPadding ?? 6) * 1.6}px`,
          borderRadius: `${styleConfig.bgRadius ?? 12}px`,
          ...(kinetic && styleConfig.cardShadow && { boxShadow: '0 4px 20px rgba(0, 0, 0, 0.38)' }),
          mixBlendMode: effectiveNegative ? 'normal' : (isNegative ? 'difference' : (styleConfig.mixBlendMode || 'normal')),
          willChange: 'transform, opacity',
        }}
      >
      {/* Subtitle Words Content */}
      {kinetic ? (
        <div className="pointer-events-none">
          <KineticCaption words={wordsList} style={styleConfig} keywords={currentCaption.keywords} start={currentCaption.start} end={currentCaption.end} time={currentTime}
            limit={displaySize.width ? ((styleConfig.maxWidth || 0.85) * displaySize.width) / k / (styleConfig.fontSize || 28) : undefined}
            lookAt={(i) => lookOf(live?.[i] ? { look: live[i] } : wordsList[i])} width={displaySize.width / k} height={displaySize.height / k} ghost={main && isSelected && !isPlaying} />
        </div>
      ) : (() => {
        const rows = captionRows(wordsList, styleConfig, currentCaption?.keywords);

        return (
          <div
            className="pointer-events-none"
            style={{
              filter: effectiveNegative || isDuo(styleConfig) ? 'none' : buildShadowFilter(styleConfig),
              lineHeight: styleConfig.lineHeight ?? 1.05,
              visibility: effectiveNegative ? 'hidden' : 'visible',
            }}
          >
            {rows.map(({ words: line, first, lower }, lineIdx) => {
              const justify =
                styleConfig.textAlign === 'left' ? 'flex-start'
                : styleConfig.textAlign === 'right' ? 'flex-end'
                : 'center';
              return (
              <div
                key={lineIdx}
                className="flex flex-nowrap items-baseline gap-x-[0.26em] gap-y-[0.08em] whitespace-nowrap"
                style={{
                  justifyContent: justify,
                  // each row of a two-line caption has its own shadow, so the lower one also falls on the upper
                  ...(isDuo(styleConfig) && { filter: buildShadowFilter(styleConfig) }),
                  ...(lower && { columnGap: `${0.26 * (styleConfig.accentScale || 1)}em`, marginTop: lineIdx ? `${-(styleConfig.duoPull || 0)}em` : 0 }),
                }}
              >
                {line.map((wObj, i) => {
                  const rawWord = (typeof wObj === 'string' ? wObj : wObj?.word) || '';
                  if (!rawWord) return null;
                  const cleanWord = toCleanWord(rawWord);

                  const isActive =
                    wObj?.start != null &&
                    wObj?.end != null &&
                    currentTime >= wObj.start &&
                    currentTime <= wObj.end;

                  const isKeyword =
                    Array.isArray(currentCaption?.keywords) &&
                    cleanWord.length > 0 &&
                    currentCaption.keywords.some(
                      (kw) => typeof kw === 'string' && kw.toLowerCase() === cleanWord.toLowerCase()
                    );

                  const look = canWords ? lookOf(live?.[first + i] ? { look: live[first + i] } : wObj) : null;
                  const em = look?.em ? emphasisOf(styleConfig) : null;
                  const css = buildWordStyle(fitStyle, { isActive, isKeyword: isKeyword || Boolean(em), isLower: lower });
                  if (em) Object.assign(css, em.box ? {} : { color: em.colour, filter: emphasisGlow(em) });
                  const shownText = applyTextTransform(rawWord, styleConfig.textTransform);
                  if (!look) return <span key={first + i} data-word={first + i} style={css}>{shownText}</span>;
                  // Its place in the line stays empty, so the other words do not move. own_word() in rendering.py does the same.
                  const own = look.font && (TAMIL_FONTS.includes(look.font) || !/[\u0B80-\u0BFF]/.test(rawWord))
                    ? { fontFamily: look.font, fontWeight: nearestFontWeight(look.font, styleConfig.fontWeight), fontStyle: 'normal' } : {};
                  return (
                    <span key={first + i} style={{ ...css, transform: 'none', visibility: 'hidden', position: 'relative' }}>
                      {shownText}
                      <span data-word={first + i} style={{ ...css, ...own, fontSize: '1em', position: 'absolute', left: '50%', top: '50%', visibility: effectiveNegative ? 'hidden' : 'visible', whiteSpace: 'nowrap', pointerEvents: 'auto', transition: 'none',
                        transform: `translate(-50%, -50%) translate(${(look.dx * displaySize.width) / k}px, ${(look.dy * displaySize.height) / k}px) rotate(${look.rot}deg) scale(${look.size * (em?.grow || 1)}) ${css.transform || ''}` }}>
                        {shownText}
                      </span>
                    </span>
                  );
                })}
              </div>
            ); })}

          </div>
        );
      })()}
    </div>
    );
  };

  return (
    <main className="studio-video flex-1 min-w-0 bg-slate-950 flex flex-col justify-between items-center relative overflow-hidden select-none">
      {/* First-run tip */}
      {showTip && currentCaption && (
        <div className="absolute top-3 left-3 z-20 max-lg:hidden w-44 flex items-start gap-2 bg-slate-900/95 border border-emerald-500/40 text-slate-100 text-xs font-semibold px-4 py-2 rounded-2xl shadow-xl">
          <span>Click a word on the video to change it, drag to move it. Shift + click picks more words.</span>
          <button onClick={dismissTip} className="text-slate-400 hover:text-slate-100 font-bold cursor-pointer" title="Dismiss" aria-label="Dismiss">✕</button>
        </div>
      )}

      {/* Video Container Area with True Video Aspect Ratio */}
      <div ref={areaRef} onClick={() => { if (performance.now() - settled.current > 250) setIsSelected(false); }} className={`flex-1 w-full flex items-center justify-center relative overflow-hidden min-h-0 ${full ? 'bg-black' : 'p-2 sm:p-3'}`}>
        <div
          ref={containerRef}
          className={`relative max-h-full max-w-full flex items-center justify-center overflow-hidden bg-black group ${full ? '' : 'rounded-2xl shadow-2xl border border-slate-800/90 transition-all duration-150'}`}
          style={{
            aspectRatio: videoDimensions.aspect || 'auto',
            maxHeight: '100%',
            // as large as the screen allows, also for a small video
            ...(full && videoDimensions.width > 0 && { width: `min(100vw, ${(100 * videoDimensions.width) / videoDimensions.height}vh)` }),
          }}
        >
          {/* HTML5 Video Element */}
          <video
            ref={videoRef}
            src={videoUrl || undefined}
            crossOrigin="anonymous"
            onTimeUpdate={() => {
              reportedRef.current = videoRef.current?.currentTime || 0;
              onTimeUpdate(reportedRef.current);
            }}
            onLoadedMetadata={handleLoadedMetadata}
            onClick={() => { if (!isSelected && performance.now() - settled.current > 250) onTogglePlay(); }} // with options open, a click beside the text only closes them
            onEnded={() => isPlaying && onTogglePlay()}
            onError={handleVideoError}
            playsInline
            className="w-full h-full object-contain cursor-pointer block"
            style={clipLook && currentTime >= clipLook.start - 0.02 && currentTime < clipLook.end ? treatPreview(clipLook) : undefined}
          />

          {givenStyle.renderer === 'negative' && !negativeFallback && !stage && (
            <NegativeTextCanvas
              videoRef={videoRef}
              captions={frontCaptions}
              styleConfig={canvasStyle}
              fps={fps}
              currentTime={currentTime}
              isPlaying={isPlaying}
              videoDimensions={videoDimensions}
              displaySize={displaySize}
              onFallback={() => setNegativeFallback(true)}
              under={painter}
            />
          )}

          {/* Real-time Interactive & Draggable Reels Subtitle Overlay */}
          {onScreen.map((shownCaption) => { const main = shownCaption === currentCaption; return drawCaption(shownCaption, main, main ? styleConfig : styleOf(shownCaption), main ? wordsList : wordsOf(shownCaption), main ? live : null); })}
          {pictures.length > 0 && ['back', 'front'].map((layer) => (
            <PictureLayer key={layer} layer={layer} project={project} pictures={pictures} time={currentTime} isPlaying={isPlaying} rate={playbackRate} width={displaySize.width} height={displaySize.height}
              selected={picture} onSelect={(id) => { if (isPlaying) onTogglePlay(); setIsSelected(false); onPicture(id); }} onChange={onPictureChange} painter={layer === 'front' ? painter : null} hidden={effectiveNegative && layer === 'front'} raised={effectiveNegative} />
          ))}

          {matteUrl && (
            <RotoCanvas videoRef={videoRef} matteUrl={matteUrl} active={isHero || backNow} width={displaySize.width} height={displaySize.height} />
          )}

          {stage && displaySize.width > 0 && stage({ videoRef, width: displaySize.width, height: displaySize.height })}

          {busy && <p role="status" className="absolute z-40 left-1/2 -translate-x-1/2 bottom-3 px-3 py-1.5 rounded-xl bg-slate-950/90 text-xs font-bold text-slate-50 whitespace-nowrap pointer-events-none">{busy.text}{busy.progress > 0.01 ? ` ${Math.round(busy.progress * 100)}%` : '…'}</p>}

          <AlignmentGuides
            visible={isDragging || showGrid}
            dragging={isDragging}
            x={xPercent}
            y={yPercent}
            snap={snapGuides}
          />
        </div>

        {isSelected && currentCaption && !isPlaying && !stage && (
          <CaptionTools area={areaRef} frame={containerRef} target={() => (word === null ? captionRef.current?.getBoundingClientRect() : boxOf(words))}
            each={() => (words.length > 1 ? words.map((i) => spanOf(i)?.getBoundingClientRect()).filter(Boolean) : [])} style={styleConfig} x={xPercent} y={yPercent} sizeRange={[FONT_MIN, FONT_MAX]}
            level={word === null ? 'text' : 'word'} canWords={canWords}
            onLevel={(to) => { setLevel(to); if (to === 'word' && picked?.id !== currentCaption.id) setPicked({ id: currentCaption.id, list: [Number(captionRef.current?.querySelector('[data-word]:not([data-off])')?.dataset.word) || 0] }); }}
            word={word === null ? null : { count: words.length, all: wordsList.length, text: (typeof wordsList[word] === 'string' ? wordsList[word] : wordsList[word]?.word) || '', look: live?.[word] || lookFor(word),
              font: new Set(words.map((i) => lookFor(i).font)).size === 1 ? lookFor(word).font || '' : 'mixed', changed: words.some((i) => lookOf(currentCaption.words?.[i])) }}
            adding={adding} onAdding={() => setAdding((v) => !v)}
            onWordSize={(by) => changeWords({ scale: words.length === 1 ? Math.max(0.2, Math.min(5, lookFor(word).size + by)) / lookFor(word).size : 1 + by })}
            onWordFont={(font) => giveLooks((items) => tidyLooks(Object.fromEntries(items.map(({ i, look }) => [i, { ...look, font }]))))}
            onWordText={(text) => onWord?.(currentCaption.id, { index: word, text })} onWordCenter={centerWords}
            em={words.length > 0 && words.every((i) => lookFor(i).em)} onEmphasize={() => onEmphasize?.(currentCaption.id, words, !words.every((i) => lookFor(i).em))}
            onWordReset={() => onWord?.(currentCaption.id, { looks: Object.fromEntries(words.map((i) => [i, null])) })} onTurnStart={handleTurn}
            moving={turning && live ? `${turnRef.current?.shown ?? 0}°` : isDragging && moved && word !== null ? (words.length > 1 ? `Moving ${words.length} words` : 'Moving this word') : isResizing && live ? (words.length > 1 ? `Sizing ${words.length} words` : `${Math.round(live[word].size * 100)}%`)
              : isDragging && moved ? `${Math.round(xPercent)}% across, ${Math.round(yPercent)}% down${snapGuides.x != null || snapGuides.y != null ? ', on the guide' : ''}`
                : isResizing ? `Size ${styleConfig.fontSize || 28}` : isStretching ? `${styleConfig.maxWordsPerLine ?? 3} words per line` : null}
            grid={showGrid} onGrid={() => setShowGrid((v) => !v)}
            onSize={(v) => onUpdateStyle?.('fontSize', clampSize(v))}
            onStyle={(key, v) => onUpdateStyle?.(key, v)}
            onPlace={(v) => onUpdateStyleBatch?.({ position: 'custom', ...v })}
            onResizeStart={handleMouseDownResize} onStretchStart={handleMouseDownStretch} onClose={() => { setIsSelected(false); setAdding(false); }} />
        )}
      </div>

      {/* Rich Transport Controls Bar */}
      <div className="w-full bg-slate-900 border-t border-slate-700 px-2 sm:px-4 py-1 flex items-center justify-between gap-2 sm:gap-3 shrink-0">
        {/* Left: Playback & Step Controls */}
        <div className="flex items-center gap-2">
          {/* Start from beginning */}
          <button
            onClick={() => onSeek(0)}
            title="Start from beginning (Home)" aria-label="Back to the start"
            className="max-sm:hidden w-9 h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 flex items-center justify-center transition-all cursor-pointer"
          >
            <svg className="w-4 h-4 fill-current" viewBox="0 0 24 24">
              <path d="M6 6h2v12H6zm3.5 6 8.5 6V6z" />
            </svg>
          </button>

          {/* Jump -3s */}
          <button
            onClick={() => onSeek(Math.max(0, currentTime - 3))}
            title="Jump back 3 seconds"
            className="w-8 h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 flex items-center justify-center text-xs font-bold transition-all cursor-pointer"
          >
            -3s
          </button>

          {/* Play/Pause Button */}
          <button
            onClick={onTogglePlay}
            title="Play / Pause (Tab or Space)" aria-label={isPlaying ? 'Pause' : 'Play'}
            className="w-10 h-10 rounded-2xl btn-film btn-film-sm flex items-center justify-center cursor-pointer"
          >
            {isPlaying ? (
              <svg className="w-5 h-5 fill-current" viewBox="0 0 24 24">
                <path d="M6 19h4V5H6v14zm8-14v14h4V5h-4z" />
              </svg>
            ) : (
              <svg className="w-5 h-5 fill-current ml-0.5" viewBox="0 0 24 24">
                <path d="M8 5v14l11-7z" />
              </svg>
            )}
          </button>

          {/* Jump +3s */}
          <button
            onClick={() => onSeek(Math.min(duration, currentTime + 3))}
            title="Jump forward 3 seconds"
            className="w-8 h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 flex items-center justify-center text-xs font-bold transition-all cursor-pointer"
          >
            +3s
          </button>

          {/* Caption tools */}
          {!stage && (
            <div className="hidden 2xl:flex items-center gap-2">
          {/* Cut / Split at Playhead */}
          <button
            onClick={onSplitCaption}
            title="Cut/Split Caption at Playhead (C or S key)"
            className="px-2.5 h-8 rounded-lg bg-slate-800 hover:bg-emerald-500/20 text-slate-300 hover:text-emerald-400 border border-slate-700 hover:border-emerald-500/50 flex items-center gap-1.5 text-xs font-bold transition-all cursor-pointer"
          >
            <span>✂️</span> Cut
          </button>

          {/* Trim Start */}
          <button
            onClick={onTrimStart}
            title="Trim Start to Playhead ([ key)"
            className="px-2 h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 text-xs font-bold transition-all cursor-pointer"
          >
            [ Trim In
          </button>

          {/* Trim End */}
          <button
            onClick={onTrimEnd}
            title="Trim End to Playhead (] key)"
            className="px-2 h-8 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 text-xs font-bold transition-all cursor-pointer"
          >
            Trim Out ]
          </button>
            </div>
          )}
        </div>

        {/* Center: Scrubber & Timecode */}
        <div className="flex-1 min-w-0 flex items-center gap-2 sm:gap-3">
          <div className="text-xs font-bold tabular-nums text-slate-200 whitespace-nowrap max-sm:hidden">
            {formatTimecode(currentTime)} / {formatTimecode(duration)}
          </div>
          <input
            type="range"
            min="0"
            max={duration || 100}
            step="0.02"
            value={currentTime}
            onChange={handleSeekChange}
            aria-label="Position in the video"
            className="flex-1 min-w-0 h-2 bg-slate-700 rounded-lg appearance-none cursor-pointer"
          />
        </div>

        {/* Right: Speed, Volume, Shortcuts, Fullscreen */}
        <div className="flex items-center gap-2">
          {/* Speed Selector */}
          <select
            value={playbackRate}
            onChange={(e) => onPlaybackRateChange(parseFloat(e.target.value))}
            className="bg-slate-800 border border-slate-700 text-slate-300 text-xs font-bold rounded-lg px-2 py-1 cursor-pointer max-sm:hidden"
            title="Playback Speed" aria-label="Playback speed"
          >
            <option value="0.5">0.5x</option>
            <option value="0.75">0.75x</option>
            <option value="1">1.0x</option>
            <option value="1.25">1.25x</option>
            <option value="1.5">1.5x</option>
            <option value="2">2.0x</option>
          </select>

          {/* Volume & Mute */}
          <button
            onClick={onToggleMute}
            title="Toggle Mute (M key)"
            aria-label={isMuted ? 'Sound on' : 'Sound off'}
            className="text-slate-300 hover:text-slate-50 p-1 cursor-pointer max-sm:hidden"
          >
            {isMuted || volume === 0 ? (
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z" />
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M17 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2" />
              </svg>
            ) : (
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M15.536 8.464a5 5 0 010 7.072m2.828-9.9a9 9 0 010 12.728M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z" />
              </svg>
            )}
          </button>
          <input
            type="range"
            min="0"
            max="1"
            step="0.05"
            value={isMuted ? 0 : volume}
            onChange={(e) => onVolumeChange(parseFloat(e.target.value))}
            aria-label="Volume" className="w-14 h-1 bg-slate-700 rounded-lg appearance-none cursor-pointer hidden xl:block"
          />

          {/* Shortcuts Modal Button */}
          <button
            onClick={onOpenShortcuts}
            title="Keyboard Shortcuts (? key)" aria-label="Keyboard shortcuts"
            className="max-lg:hidden p-1.5 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-lg text-xs font-bold transition-all cursor-pointer"
          >
            ⌨️
          </button>

          {/* Fullscreen Button */}
          <button
            onClick={handleToggleFullscreen}
            title="Full screen (Esc to leave)" aria-label="Full screen"
            className="p-1.5 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-lg text-xs font-bold transition-all cursor-pointer"
          >
            ⛶
          </button>
        </div>
      </div>
    </main>
  );
}

function formatTimecode(sec) {
  if (!sec || isNaN(sec)) return '00:00.0';
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  const ms = Math.floor((sec - Math.floor(sec)) * 10);
  return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}.${ms}`;
}


/**
 * Alignment overlay: rule-of-thirds + centre grid, the Shorts / Reels safe
 * area, and a crosshair through the caption's anchor. A guide the caption has
 * snapped to lights up so the alignment is unambiguous while dragging.
 */
function AlignmentGuides({ visible, dragging, x, y, snap }) {
  if (!visible) return null;
  const line = (pos, axis, tone) => {
    const base = axis === 'x'
      ? { left: `${pos}%`, top: 0, bottom: 0, width: 0 }
      : { top: `${pos}%`, left: 0, right: 0, height: 0 };
    const border = axis === 'x' ? 'borderLeft' : 'borderTop';
    const styles = {
      grid: { [border]: '1px dashed rgba(255,255,255,0.28)' },
      snap: { [border]: '1px solid rgba(52,211,153,0.95)', boxShadow: '0 0 6px rgba(52,211,153,0.8)' },
      cross: { [border]: '1px dashed rgba(34,211,238,0.85)' },
    };
    return <div key={`${axis}${pos}${tone}`} className="absolute" style={{ ...base, ...styles[tone] }} />;
  };
  return (
    <div className="absolute inset-0 pointer-events-none z-40 select-none">
      {X_GUIDES.map((g) => line(g, 'x', snap.x === g ? 'snap' : 'grid'))}
      {Y_GUIDES.map((g) => line(g, 'y', snap.y === g ? 'snap' : 'grid'))}
      {/* Safe area */}
      <div
        className="absolute rounded-md"
        style={{
          left: `${SAFE_AREA.left}%`,
          top: `${SAFE_AREA.top}%`,
          width: `${SAFE_AREA.right - SAFE_AREA.left}%`,
          height: `${SAFE_AREA.bottom - SAFE_AREA.top}%`,
          border: '1px dashed rgba(250,204,21,0.55)',
        }}
      >
        <span className="absolute -top-4 left-0 text-[9px] font-bold uppercase tracking-wider text-amber-300/90 bg-slate-950/70 px-1 rounded">
          Shorts / Reels safe area
        </span>
      </div>
      {/* Crosshair through the caption anchor while dragging */}
      {dragging && snap.x == null && line(x, 'x', 'cross')}
      {dragging && snap.y == null && line(y, 'y', 'cross')}
      {dragging && (
        <span
          className="absolute text-[10px] font-mono font-bold text-cyan-200 bg-slate-950/80 px-1.5 py-0.5 rounded"
          style={{ left: `${x}%`, top: `${y}%`, transform: 'translate(12px, 12px)' }}
        >
          {x}% , {y}%{snap.x != null || snap.y != null ? ' · snapped' : ''}
        </span>
      )}
    </div>
  );
}
