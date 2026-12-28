/**
 * SUBLYX — Studio Editor Main Application
 * AI Video Captioning, Translation & Studio Editor
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import UploadScreen from './components/UploadScreen';
import CameraHand from './components/CameraHand';
import NewVersion from './components/NewVersion';
import EditorHeader from './components/EditorHeader';
import CaptionsPanelNow from './components/CaptionsPanel';
import VideoPreview from './components/VideoPreview';
import VoiceRecorder from './components/VoiceRecorder';
import Timeline from './components/Timeline';
import StyleInspectorNow from './components/StyleInspector';
import RenderingProgressModal from './components/RenderingProgressModal';
import { keysOf, TEMPLATE_PRESETS, templateToStyle } from './lib/captionStyle';
import ProgressCard from './components/ProgressCard';
import ClientStage from './components/ClientStage';
import ClientPanelNow from './components/ClientPanel';
import RoughCutPanelNow from './components/RoughCutPanel';
import { apiFetch, atHome, backHome, discardProject, resolveMediaUrl, runJob, sendFile, stayAwake } from './lib/api';
import { askToNotify, notify } from './lib/notify';
import AddMedia from './components/AddMedia';
import { isSoundFile, placeOf, placeValues, sendAudio, sendPicture, soundsOf, startSize } from './lib/inserts';
import FilmScene from './components/FilmScene';
import { isKinetic, specialNow } from './lib/kinetic';
import { cleanWord, moveWords, retimed, splitCaption, splitWords, withLook, withText, withWord } from './lib/captionText';
import { pickHeroLines, rotoKey } from './lib/roto';
import { canEmphasize, eachWordOf, emphasize, flipped, isBlank, layersKey, linesOf, lookOf, moveCardWords, moveTitleWords, onlyPart, opened, replaceWords, retype, splitTitle, textOf, titleCards, typeCard, wordsOfTitle } from './lib/clientStage';
import { discarded, frameAt, lifted, marksAfterSplit, moveClip, pendingOf, piecesOf, quieter, renumber, setLevel, settle, shifted, soundOf, splitAt, timeOf, toEdit, toggleClip, trimClip, trimSound, wordsOf } from './lib/timeline';
import { steady } from './lib/steady';
import Shortcuts from './components/Shortcuts';
import './App.css';

const DEFAULT_TEMPLATE = TEMPLATE_PRESETS.find((t) => t.id === 'trend_editorial_mix') || TEMPLATE_PRESETS[0];
const DEFAULT_STYLE = { ...templateToStyle(DEFAULT_TEMPLATE), templateId: DEFAULT_TEMPLATE.id };

const NO_CAPTIONS = [];
/** Which clean video a client edit plays: one per cut, with or without the colour grade. */
const plateKeyOf = (p) => `${p.job_id}|${p.server_video_url || p.video_url}|${p.options?.grade !== false}`;
const CLIENT_EXPORTS = [
  { id: '1080p', label: 'Full HD, 60 fps (Instagram size)', badge: '1080p' },
  { id: '4k', label: 'From your original 4K footage, 60 fps (slower)', badge: '4K' },
];
const NOT_PENDING = { dirty: false, skips: [] };
const NO_DRAFT = { enabled: {}, overrides: {}, settings: {} };

const [CaptionsPanelStill, StyleInspectorStill, ClientPanelStill, RoughCutPanelStill] = [CaptionsPanelNow, StyleInspectorNow, ClientPanelNow, RoughCutPanelNow].map(steady);

export default function App() {
  // ── Session Persistence: restore from sessionStorage on mount ──
  const [project, setProject] = useState(() => {
    try {
      const saved = sessionStorage.getItem('reelix_project') || sessionStorage.getItem('sublyx_project');
      if (!saved) return null;
      const parsed = JSON.parse(saved);
      if (parsed && Array.isArray(parsed.captions) && parsed.captions.length > 0) {
        return parsed;
      }
      // Clear corrupt or empty saved state
      sessionStorage.removeItem('reelix_project');
      sessionStorage.removeItem('sublyx_project');
      return null;
    } catch {
      return null;
    }
  });
  const [projectName, setProjectName] = useState(() => {
    return sessionStorage.getItem('reelix_projectName') || sessionStorage.getItem('sublyx_projectName') || 'Untitled edit';
  });

  // Video Playback State
  const [currentTime, setCurrentTime] = useState(() => {
    try {
      const saved = sessionStorage.getItem('reelix_currentTime') || sessionStorage.getItem('sublyx_currentTime');
      return saved ? parseFloat(saved) : 0;
    } catch { return 0; }
  });
  const [duration, setDuration] = useState(() => {
    try {
      const saved = sessionStorage.getItem('reelix_duration') || sessionStorage.getItem('sublyx_duration');
      return saved ? parseFloat(saved) : project?.duration || 0;
    } catch { return 0; }
  });
  const [isPlaying, setIsPlaying] = useState(false);
  const [volume, setVolume] = useState(1);
  const [isMuted, setIsMuted] = useState(false);

  // Active Subtitle Line & Styling State
  const [selectedCaptionId, setSelectedCaptionId] = useState(() => {
    try {
      const saved = sessionStorage.getItem('reelix_selectedCaptionId') || sessionStorage.getItem('sublyx_selectedCaptionId');
      return saved ? parseInt(saved) : null;
    } catch { return null; }
  });
  const [selectedWord, setSelectedWord] = useState(null); // { captionId, list: numbers of its words }
  const [styleConfig, setStyleConfig] = useState(() => {
    try {
      const saved = sessionStorage.getItem('reelix_styleConfig') || sessionStorage.getItem('sublyx_styleConfig');
      return saved ? JSON.parse(saved) : DEFAULT_STYLE;
    } catch { return DEFAULT_STYLE; }
  });

  // Sync state to sessionStorage whenever project or key settings change
  useEffect(() => {
    try {
      if (project && Array.isArray(project.captions) && project.captions.length > 0) {
        sessionStorage.setItem('reelix_project', JSON.stringify(project));
        // Without these two a refresh would come back with a default name and look, and save them over the real ones.
        sessionStorage.setItem('reelix_projectName', projectName);
        sessionStorage.setItem('reelix_styleConfig', JSON.stringify(styleConfig));
      }
    } catch (e) {
      console.warn('Session persistence notice:', e);
    }
  }, [project, projectName, styleConfig]);

  // Upload Processing & Export States
  const [isProcessingUpload, setIsProcessingUpload] = useState(false);
  const [uploadJob, setUploadJob] = useState({ stage: '', progress: 0 });
  const [exportJob, setExportJob] = useState({ stage: '', progress: 0 });
  const [uploadError, setUploadError] = useState(null);
  const [isExportingVideo, setIsExportingVideo] = useState(false);
  const [exportedVideoUrl, setExportedVideoUrl] = useState(null);

  // Rough cut: pending changes are collected in a draft and rendered together
  const [leftTab, setLeftTab] = useState('captions');
  const [sheet, setSheet] = useState('cut'); // small screens show one of: cut, style, timeline
  const [cutDraft, setCutDraft] = useState(() => ({ ...NO_DRAFT, overrides: project?.overrides || {} }));
  const [cutJob, setCutJob] = useState(null);
  const [cutError, setCutError] = useState(null);

  // Roto text: the person matte for the lines flagged `behind`
  const [matte, setMatte] = useState(null); // { key, url, notice }
  const [rotoJob, setRotoJob] = useState(null);
  const editing = Boolean(project);
  useEffect(() => (editing ? stayAwake() : undefined), [editing]);

  // After a refresh the addresses kept in this tab can be of an earlier day: they are made anew once the server is found
  useEffect(() => {
    if (!project) return;
    backHome().then((ok) => { if (ok) setProject((p) => { const url = p?.server_video_url && resolveMediaUrl(p.server_video_url); return !url || url === p.video_url ? p : { ...p, video_url: url }; }); }).catch(() => {});
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Client edits play one clean video; titles, pictures and logo are drawn over it live, so nothing has to be re-rendered.
  const isClient = Boolean(project?.client);
  const [plate, setPlate] = useState(null); // { key, url }
  const [clientJob, setClientJob] = useState(null);
  const [layers, setLayers] = useState(null); // what the backend knows about the plan: timing, lettering, camera
  const [chosenElements, chooseElements] = useState([]); // of a client edit: "e4", "e4/line0" for one line of it, "e4/top.1" for a word, or "logo"; more than one with Shift + click
  const selectedElement = chosenElements[0] ?? null;
  const alsoElements = useMemo(() => chosenElements.slice(1), [chosenElements]);
  const setSelectedElement = useCallback((id) => chooseElements(id ? [id] : []), []);
  const [fontsVersion, setFontsVersion] = useState(0);
  const [hand, setHand] = useState(false); // the picture itself is being moved, not the titles on it
  const plateKey = isClient ? plateKeyOf(project) : '';
  const preparing = useRef('');

  const repaired = useRef('');
  const preparePlate = async (p, report, fresh = false, signal = undefined) => {
    const key = plateKeyOf(p);
    preparing.current = key;
    const out = await runJob('/api/client-prepare', { job_id: p.job_id, plan: p.plan, options: p.options, fresh }, report, signal);
    if (preparing.current === key) setPlate({ key, url: resolveMediaUrl(out.url) });
  };
  useEffect(() => {
    if (!plateKey || plate?.key === plateKey || preparing.current === plateKey) return;
    // Without titles, so the video opens at once; the stage has the person cut out while the editor already works.
    setClientJob({ stage: 'Starting', progress: 0 });
    preparePlate({ ...project, plan: [] }, setClientJob).catch((err) => setCutError(err.message)).finally(() => setClientJob(null));
  // plateKey stands for everything the clean video depends on
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plateKey, plate]);

  // A preview the browser cannot play is made again, once; the cut itself is never touched.
  const repairPlate = (code) => {
    // 3 and 4: the file itself cannot be played. Anything else (leaving the page, a file replaced by a newer cut) is no damage.
    if (code < 3 || !isClient || cutJob || plate?.key !== plateKey || repaired.current === plate.url) return;
    const again = repaired.current.startsWith(`${plateKey}|`);
    repaired.current = again ? plate.url : `${plateKey}|${plate.url}`;
    if (again) { setCutError('The preview could not be played. Reload the page to try again; your edit is safe.'); return; }
    setClientJob({ stage: 'Repairing the preview', progress: 0 });
    preparePlate({ ...project, plan: [] }, setClientJob, true).catch((err) => setCutError(err.message)).finally(() => setClientJob(null));
  };

  // Only words, timing and looks are asked for again; moving, resizing and turning are drawn here at once.
  const wantedLayers = isClient ? `${project.job_id}|${project.server_video_url || project.video_url}|${fontsVersion}|${layersKey(project.plan, project.options)}` : '';
  useEffect(() => {
    if (!wantedLayers) { setLayers(null); return undefined; }
    let on = true;
    const timer = setTimeout(async () => {
      for (let tries = 0; on && tries < 3; tries += 1) {
        try {
          // First the finished lettering, which is there in a blink, then the same with its animation.
          for (const quick of [true, false]) {
            const res = await apiFetch('/api/client-layers', {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ job_id: project.job_id, plan: project.plan, options: project.options, quick }),
            });
            const out = await res.json();
            if (!res.ok) throw new Error(typeof out.detail === 'string' ? out.detail : 'The titles could not be drawn.');
            if (!on) return;
            setLayers(out);
            if (out.complete) return;
          }
          return;
        } catch (err) {
          if (tries === 2 && on) setCutError(err.message);
          await new Promise((next) => { setTimeout(next, 700); });
        }
      }
    }, 60);
    return () => { on = false; clearTimeout(timer); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantedLayers]);
  const clientDuration = layers ? layers.duration + (project?.options?.endcard !== false ? layers.card_seconds : 0) : 0;
  useEffect(() => { if (clientDuration) setDuration(clientDuration); }, [clientDuration]);

  // New or retyped titles: every word stays a piece of its own
  useEffect(() => {
    if (!isClient) return;
    const plan = eachWordOf(project.plan);
    if (plan !== project.plan) setProject((p) => ({ ...p, plan: eachWordOf(p.plan) }));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project?.plan]);

  const updateElement = useCallback((id, values) => setProject((p) => ({ ...p, plan: p.plan.map((e) => (e.id === id ? { ...e, ...values } : e)) })), []);
  const updateOptions = useCallback((values) => setProject((p) => ({ ...p, options: { ...p.options, ...values } })), []);
  const pause = useCallback(() => setIsPlaying(false), []);
  const deleteElement = (id) => {
    const [base, key] = id.split('/');
    if (id === 'logo') updateOptions({ logo: false });
    else setProject((p) => ({ ...p, plan: p.plan.map((e) => (e.id === base && key !== undefined ? { ...e, ...retype(e, key, '') } : e)).filter((e) => e.id !== base || (key !== undefined && !isBlank(e))) }));
    setSelectedElement(null);
  };
  const duplicateElement = (selection) => {
    const [id, key] = selection.split('/');
    const copy = `n${Date.now()}`;
    setProject((p) => {
      const e = p.plan.find((x) => x.id === id);
      const t = layers?.elements.find((x) => x.id === id);
      const place = e.type === 'media' && e.layout === 'card' ? { cx: (e.cx ?? 0.5) + 0.04, cy: (e.cy ?? 0.7395) - 0.05 } : { dx: (e.dx || 0) + 0.04, dy: (e.dy || 0) - 0.05 };
      // Titles take turns unless they have times of their own, so both copies keep the time they are shown at now.
      const times = t ? { t0: Math.round(t.start * 100) / 100, t1: Math.round(t.end * 100) / 100 } : {};
      return { ...p, plan: [...p.plan.map((x) => (x.id === id ? { ...x, ...times } : x)), { ...e, ...(key === undefined ? {} : onlyPart(e, key)), ...times, ...place, id: copy }] };
    });
    setSelectedElement(copy);
  };

  // Undo and redo for everything that is edited: words, times, places and style, or the titles, pictures and look of a client edit.
  // A step is stored once the hand has rested for a moment, so a whole drag is one step.
  const steps = useRef({ of: null, list: [], at: -1 });
  const [, showSteps] = useState(0);
  // Times belong to one cut. A step remembers which one, and what it was made of (`done`), so going back also brings back an earlier cut.
  const pending = useMemo(() => (project?.segments ? pendingOf(project) : NOT_PENDING), [project]);
  const stepsOf = project?.job_id ?? null;
  const onTimeline = { clips: project?.clips || [], order: project?.order || null, splits: project?.splits || [], joins: project?.joins || [], moves: project?.moves || [], sound: project?.sound || [], lines: project?.lines || 1, rows: project?.rows || {}, pictures: project?.pictures || [], audio: project?.audio || [] };
  const cutNow = project?.server_video_url || project?.video_url;
  const editState = !project ? '' : JSON.stringify({ ...(isClient ? { plan: project.plan, options: project.options } : { captions: project.captions, style: styleConfig }), ...onTimeline });
  const adopt = useRef(false); // the project was just brought to the step it stands on: that step takes its present form
  const keepStep = () => {
    const s = steps.current;
    if (!editState) return;
    const now = { text: editState, cut: cutNow, done: project.done, dirty: pending.dirty };
    if (s.of !== stepsOf) steps.current = { of: stepsOf, list: [now], at: 0 };
    else if (adopt.current) { s.list[s.at] = now; adopt.current = false; }
    else if (s.list[s.at].text !== editState || s.list[s.at].cut !== cutNow) {
      // Clips that waited for this very cut are no step of their own any more
      if (s.list[s.at].cut !== cutNow) while (s.at > 0 && s.list[s.at].dirty) s.at -= 1;
      s.list = [...s.list.slice(Math.max(0, s.at - 98), s.at + 1), now];
      s.at = s.list.length - 1;
    } else return;
    showSteps((n) => n + 1);
  };
  useEffect(() => {
    if (!editState) return undefined;
    const timer = setTimeout(keepStep, steps.current.of === stepsOf ? 350 : 0);
    return () => clearTimeout(timer);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editState, stepsOf]);
  const [said, setSaid] = useState(null); // { text, n }: a short answer to the keys, also when there is nothing left
  useEffect(() => {
    if (!said) return undefined;
    const timer = setTimeout(() => setSaid(null), 1400);
    return () => clearTimeout(timer);
  }, [said]);
  const step = (by) => {
    keepStep(); // a change made just now counts as well
    const s = steps.current;
    const state = s.list[s.at + by];
    if (state && state.cut !== cutNow && state.done) { stepToCut(by); return; }
    setSaid({ text: state ? (by < 0 ? 'Undone' : 'Redone') : by < 0 ? 'Nothing more to undo' : 'Nothing more to redo' });
    if (!state) return;
    s.at += by;
    const { style, ...rest } = JSON.parse(state.text);
    setProject((p) => ({ ...p, ...rest }));
    if (style) setStyleConfig(style);
    showSteps((n) => n + 1);
  };

  /** One step back or forward to another cut: it is put together again, with everything standing where it stood. */
  const stepToCut = async (by) => {
    const s = steps.current;
    const target = s.list[s.at + by];
    const { style, ...rest } = JSON.parse(target.text);
    const was = target.cut;
    setIsPlaying(false);
    setCutError(null);
    setCutJob({ stage: by < 0 ? 'Going back' : 'Going forward', progress: 0, light: true });
    try {
      const { clips, order, rough } = target.done;
      const data = await runJob('/api/recut', { job_id: project.job_id, captions: rest.captions || project.captions, ...rough, clips, order, joins: rest.joins || [], moves: rest.moves || [], splits: rest.splits || [], exact: true,
        pictures: rest.pictures, audio: rest.audio, ...(isClient ? { plan: rest.plan, options: rest.options } : {}) }, (j) => setCutJob({ ...j, light: true }));
      s.at += by;
      s.list.forEach((x) => { if (x.cut === was) x.cut = data.video_url; });
      adopt.current = true;
      openProject({ ...data, ...rest, clientName: project.clientName }, target.done);
      if (style) setStyleConfig(style);
      setClip(null);
      setSaid({ text: by < 0 ? 'Undone' : 'Redone' });
    } catch (err) {
      setCutError(err.message);
    } finally {
      setCutJob(null);
    }
  };

  // Ctrl+Z, Ctrl+Shift+Z and Ctrl+Y, wherever the pointer or the focus is
  const undoKeys = useRef(null);
  const typedFrom = useRef(null); // the text of the field that has the focus, as it was
  undoKeys.current = (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || !project) return;
    const key = /^[a-z]$/i.test(e.key) ? e.key.toLowerCase() : { KeyZ: 'z', KeyY: 'y' }[e.code]; // a Tamil keyboard says another letter
    if (key !== 'z' && key !== 'y') return;
    const el = e.target;
    const writing = el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && !/^(range|checkbox|radio|button|color|file)$/.test(el.type));
    if (writing && typedFrom.current?.el === el && typedFrom.current.value !== el.value) return; // the browser undoes the typing
    e.preventDefault();
    e.stopImmediatePropagation();
    if (isExportingVideo || cutJob) return;
    step(key === 'y' || e.shiftKey ? 1 : -1);
  };
  useEffect(() => {
    const press = (e) => undoKeys.current(e);
    const focus = (e) => { typedFrom.current = { el: e.target, value: e.target.value }; };
    window.addEventListener('keydown', press, true);
    window.addEventListener('focusin', focus);
    return () => { window.removeEventListener('keydown', press, true); window.removeEventListener('focusin', focus); };
  }, []);

  // Playback Rate / Speed
  const [playbackRate, setPlaybackRate] = useState(1);
  const [showShortcutsModal, setShowShortcutsModal] = useState(false);

  // Save & Auto-Save Project States
  const [lastSavedTime, setLastSavedTime] = useState(null);

  // Every change is saved by itself (keepEdits, below); this only does it at once and says so
  const handleSaveProject = () => {
    if (!project) return;
    keepEdits();
    setSaid({ text: 'Everything is saved' });
  };

  // ── keys ── (copying, the blade and choosing several blocks belong to the timeline)
  const rewind = useRef(null); // { timer, speed } while J plays backwards
  const stopRewind = () => { clearInterval(rewind.current?.timer); rewind.current = null; };
  const usual = useRef(null); // the speed before L made it faster
  useEffect(() => { if (!isPlaying && usual.current !== null) { setPlaybackRate(usual.current); usual.current = null; } }, [isPlaying]);
  useEffect(() => { window.addEventListener('pointerdown', stopRewind, true); return () => { window.removeEventListener('pointerdown', stopRewind, true); stopRewind(); }; }, []);
  useEffect(() => {
    const handleKeyDown = (e) => {
      const el = e.target;
      const isInput = /^(TEXTAREA|SELECT)$/.test(el.tagName) || (el.tagName === 'INPUT' && !/^(range|button|color|file)$/.test(el.type)) || el.isContentEditable;
      const wasBack = rewind.current?.speed || 0;
      stopRewind();
      if (!project && e.code !== 'Tab') return;

      // Tab or Space for Play/Pause
      if (e.code === 'Tab' || (e.code === 'Space' && !isInput)) {
        e.preventDefault();
        setIsPlaying((prev) => !prev);
        return;
      }

      if (isInput) return;
      if (el.type === 'range' && /^(Arrow|Home|End|Page)/.test(e.key)) return; // the slider moves
      if (e.ctrlKey || e.metaKey || e.altKey) return; // Ctrl+S must not cut a caption in two

      if (e.code === 'KeyK') {
        e.preventDefault();
        if (!wasBack) setIsPlaying((prev) => !prev);
      } else if (e.code === 'KeyL') {
        e.preventDefault();
        if (e.repeat) return;
        if (!isPlaying) { setIsPlaying(true); return; }
        usual.current ??= playbackRate;
        setPlaybackRate((v) => (v < 1.5 ? 1.5 : 2));
        setSaid({ text: playbackRate < 1.5 ? '1.5× speed' : '2× speed' });
      } else if (e.code === 'KeyJ') {
        e.preventDefault();
        let t = nowAt();
        const speed = wasBack ? Math.min(8, e.repeat ? wasBack : wasBack * 2) : 1;
        setIsPlaying(false);
        rewind.current = { speed, timer: setInterval(() => { t = Math.max(0, t - 0.08 * speed); setCurrentTime(t); if (!t) stopRewind(); }, 80) };
        if (speed > 1) setSaid({ text: `Back at ${speed}×` });
      } else if (e.code === 'ArrowLeft' || e.code === 'ArrowRight') {
        e.preventDefault();
        const by = (e.code === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 1 : 1 / (project?.fps || 30));
        const t = nowAt();
        setIsPlaying(false);
        setCurrentTime(Math.max(0, Math.min(duration - 0.02, t + by)));
      } else if (e.code === 'KeyS' && e.shiftKey) {
        e.preventDefault();
        cutAt(nowAt(), { all: true });
      } else if (e.code === 'KeyC' || e.code === 'KeyS') {
        e.preventDefault();
        handleSplitCaption();
      } else if (e.code === 'ArrowUp' || e.code === 'ArrowDown') {
        e.preventDefault(); // the cut before or after the playhead
        const at = [0, ...(canCut ? piecesOf(project).slice(1).map((p) => p.start) : project?.joints || []), Math.max(0, duration - 0.05)];
        const t = nowAt();
        setCurrentTime(e.code === 'ArrowUp' ? at.findLast((x) => x < t - 0.03) ?? 0 : at.find((x) => x > t + 0.03) ?? at.at(-1));
      } else if (e.key === ',' || e.key === '.') {
        e.preventDefault();
        setIsPlaying(false);
        setCurrentTime(Math.max(0, Math.min(duration, nowAt() + (e.key === ',' ? -1 : 1) / (project?.fps || 30))));
      } else if (e.code === 'KeyQ' || e.code === 'KeyW') {
        e.preventDefault();
        handleTrimHere(e.code === 'KeyQ' ? 'start' : 'end');
      } else if (e.key === '[') {
        e.preventDefault();
        handleTrimStart();
      } else if (e.key === ']') {
        e.preventDefault();
        handleTrimEnd();
      } else if (e.code === 'Home') {
        e.preventDefault();
        setCurrentTime(0);
      } else if (e.code === 'End') {
        e.preventDefault();
        setCurrentTime(Math.max(0, duration - 0.05));
      } else if (e.code === 'KeyM') {
        e.preventDefault();
        setIsMuted((prev) => !prev);
      } else if (e.key === '?' || (e.shiftKey && e.key === '/')) {
        e.preventDefault();
        setShowShortcutsModal((prev) => !prev);
      } else if (e.code === 'Delete' || e.code === 'Backspace') {
        e.preventDefault();
        // the stage deletes a title it is showing itself; this is for one that is not on screen
        if (deleteChosen()) return;
        if (insertId) { handleDeleteBlocks([insertId]); return; }
        if (isClient ? selectedElement : selectedCaptionId) { if (isClient) deleteElement(selectedElement); else handleDeleteCaptionLine(selectedCaptionId); }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  });

  // Takes the backend's view of a project (after upload or re-cut) into the editor
  const openProject = (data, done = null) => {
    const rough = { enabled: Object.fromEntries((data.cuts || []).map((c) => [c.id, c.enabled])), overrides: data.overrides || {}, settings: data.settings || null };
    setProject({ ...data, done: done || (data.segments ? { clips: discarded(data), order: data.order, rough } : null), ...(data.client && data.plan ? { plan: eachWordOf(data.plan) } : {}), video_url: resolveMediaUrl(data.video_url), server_video_url: data.video_url });
    setDuration(data.duration || 0);
    setCutDraft({ ...NO_DRAFT, overrides: data.overrides || {} });
    setSelectedWord(null);
    setIsPlaying(false);
  };

  // Everything the editor does is kept with the project on this computer, so it can be opened again later
  const kept = useRef({ job: null, state: '' });
  const editsOf = (p, style, name) => JSON.stringify({ video: p.server_video_url || p.video_url, captions: p.captions, style, name, clips: p.clips || [], splits: p.splits || [], sound: p.sound || [], lines: p.lines || 1, rows: p.rows || {}, pictures: p.pictures || [], audio: p.audio || [], ...(p.client ? { plan: p.plan, options: p.options } : {}) });
  const edits = project?.job_id ? editsOf(project, styleConfig, projectName) : '';
  const latestEdits = useRef({ job: null, state: '' });
  latestEdits.current = { job: project?.job_id || null, state: edits };
  const keepEdits = (leaving = false) => {
    const { job, state } = latestEdits.current;
    if (!job || (kept.current.job === job && kept.current.state === state)) return;
    kept.current = { job, state };
    const path = `/api/projects/${job}/save`;
    if (leaving && !atHome()) return; // it is still in this tab and is saved after the refresh
    if (leaving && navigator.sendBeacon?.(resolveMediaUrl(path), new Blob([state], { type: 'application/json' }))) return;
    apiFetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: state })
      .then((r) => { if (!r.ok) throw new Error('not saved'); setLastSavedTime(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })); })
      .catch(() => { if (kept.current.state === state) kept.current = { job: null, state: '' }; }); // tried again with the next change
  };
  useEffect(() => {
    if (!edits) return undefined;
    const timer = setTimeout(() => keepEdits(), 900);
    return () => clearTimeout(timer);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [edits]);
  useEffect(() => {
    const leave = () => keepEdits(true);
    window.addEventListener('pagehide', leave);
    return () => window.removeEventListener('pagehide', leave);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Opens a project from the list on the upload page
  const cancelling = useRef(null); // stops the upload or the opening that is running
  const handleCancelLoading = () => cancelling.current?.abort();

  const handleOpenSaved = async (saved) => {
    const { signal } = cancelling.current = new AbortController();
    setIsProcessingUpload(true);
    setUploadError(null);
    setUploadJob({ stage: 'Opening the project', progress: 0, title: saved.name });
    const report = (j) => setUploadJob({ ...j, title: saved.name });
    try {
      const { style, name, ...data } = await runJob(`/api/projects/${saved.id}/open`, {}, report, signal);
      if (data.client) {
        data.plan = eachWordOf(data.plan); // before the comparison below, so opening alone does not count as a change
        const list = await apiFetch('/api/clients').then((r) => r.json()).catch(() => []);
        data.clientName = list.find((c) => c.id === data.client)?.name || data.client;
        await preparePlate({ ...data, plan: [] }, report, false, signal);
      }
      const look = style || DEFAULT_STYLE;
      kept.current = { job: data.job_id, state: editsOf(data, look, name) };
      openProject(data);
      setStyleConfig(look);
      setProjectName(name);
      setCurrentTime(0);
      setLeftTab('cuts');
      setSelectedElement(null);
      setMatte(null);
      setSelectedCaptionId(data.captions[0]?.id ?? null);
    } catch (err) {
      if (err.name !== 'AbortError') setUploadError(err.message || 'This project could not be opened.');
    } finally {
      setIsProcessingUpload(false);
    }
  };

  // Upload → transcript → rough cut → captions
  const handleUploadStart = async (file, spokenLang, targetLang, settings, keyterms, client = '') => {
    const { signal } = cancelling.current = new AbortController();
    let made = null;
    askToNotify(); // asked here, because browsers only allow it right after a click
    setIsProcessingUpload(true);
    setUploadError(null);
    setUploadJob({ stage: 'Uploading', progress: 0 });
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('spoken_language', spokenLang);
      form.append('target_language', targetLang);
      form.append('settings', JSON.stringify(settings));
      form.append('keyterms', keyterms || '');
      form.append('client', client);
      const data = await runJob('/api/process-video', form, setUploadJob, signal);
      made = data.job_id;
      if (data.client) {
        const list = await apiFetch('/api/clients').then((r) => r.json()).catch(() => []);
        data.clientName = list.find((c) => c.id === data.client)?.name || data.client;
        await preparePlate(data, setUploadJob, false, signal);
      }
      if (signal.aborted) throw new DOMException('Cancelled.', 'AbortError');
      openProject(data);
      const title = file.name.replace(/\.[^/.]+$/, '');
      setProjectName(title);
      notify('Your video is ready', `${title} is cut and open in the editor. Click to check it.`);
      setCurrentTime(0);
      setLeftTab('cuts');
      setSelectedCaptionId(data.captions[0]?.id ?? null);
    } catch (err) {
      if (err.name !== 'AbortError') {
        setUploadError(err.message || 'Video processing failed.');
        notify('Your video could not be finished', err.message || 'Click to see what happened.');
      }
      else if (made) discardProject(made);
    } finally {
      setIsProcessingUpload(false);
    }
  };

  const cutDirty = Boolean(project?.cuts) && (
    pending.dirty ||
    project.cuts.some((c) => cutDraft.enabled[c.id] !== undefined && cutDraft.enabled[c.id] !== c.enabled)
    || Object.entries(cutDraft.settings).some(([k, v]) => project.settings?.[k] !== v)
    || JSON.stringify(Object.entries(cutDraft.overrides).sort()) !== JSON.stringify(Object.entries(project.overrides || {}).sort()));

  /** Makes the cut anew with everything that is waiting, and with `more`: another order, or files for the main line. */
  const applyCuts = async ({ more = {}, path = '/api/recut', title = 'Updating the video', light = false, shown = null } = {}) => {
    if (cutJob) return null;
    setCutError(null);
    setIsPlaying(false);
    setCutJob({ stage: 'Starting', progress: 0, title, light });
    const fps = project.fps || 30;
    const here = project.segments ? frameAt(project.segments, nowAt(), fps) : null;
    try {
      const data = await runJob(path, {
        job_id: project.job_id, captions: project.captions, enabled: cutDraft.enabled,
        overrides: cutDraft.overrides, settings: Object.keys(cutDraft.settings).length ? cutDraft.settings : null,
        ...(project.segments ? { clips: project.clips || [], order: project.order || null, joins: project.joins || [], moves: project.moves || [], splits: project.splits || [] } : {}), ...(isClient ? { plan: project.plan, options: project.options } : {}),
        pictures: project.pictures || [], audio: project.audio || [], ...more,
      }, (j) => setCutJob({ ...j, title, light }));
      openProject({ ...data, splits: project.splits || [], sound: project.sound || [], lines: project.lines || 1, rows: project.rows || {}, ...(isClient ? { clientName: project.clientName } : {}) });
      setClip(null);
      const at = shown ? shown(data) : here === null ? nowAt() : timeOf(data.segments, here, fps);
      setCurrentTime(Math.max(0, Math.min(at, data.duration - 0.05)));
      return data;
    } catch (err) {
      setCutError(err.message);
      return null;
    } finally {
      setCutJob(null);
    }
  };
  const handleApplyCuts = () => applyCuts();

  // Once a video is made of pieces, changing its clips takes a moment only: then nobody has to press "Apply cuts".
  // A client's edit needs its person cut out again for every new cut, so there several changes are collected first.
  const quick = !isClient && Boolean(project?.quick);
  useEffect(() => {
    if (!quick || !pending.dirty || cutJob || cutError) return undefined;
    const timer = setTimeout(() => applyCuts({ light: true }), 700);
    return () => clearTimeout(timer);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [quick, pending.dirty, project?.clips, project?.order, cutJob, cutError]);

  /** Clip `from` in front of clip `to`. */
  const handleMoveClip = (from, to) => {
    const pieces = piecesOf(project);
    const order = moveClip(project, pieces, from, to);
    if (!order) return;
    const a = pieces[from].a;
    applyCuts({ more: { order }, title: 'Moving the clip', light: quick, shown: (d) => timeOf(d.segments, a, d.fps || 30) + 0.05 }).then((d) => { if (d) setClip({ track: 'video', a }); });
  };

  /** Another set of transitions. `time`: the one that was changed. */
  const handleJoins = (joins, time) => applyCuts({ more: { joins }, title: 'Making the transition', light: quick, shown: () => Math.max(0, time - 0.8) });
  const handleMoves = (moves, time) => applyCuts({ more: { moves }, title: 'Making the animation', light: quick, shown: () => time });

  /** Videos and photos for the main line. `list`: [{ uploaded, size, name }] or [{ file, client, name }]; `at`: seconds, null for the end. */
  const handleAddToLine = async (list, at, rest = {}) => {
    const known = (project.recordings || []).length;
    const data = await applyCuts({ path: '/api/line/add', more: { files: list, at, ...rest }, title: list.length > 1 ? 'Adding your clips to the video' : 'Adding your clip to the video', shown: (d) => timeOf(d.segments, d.recordings[known]?.first ?? 0, d.fps || 30) + 0.05 });
    if (!data) return;
    setSelectedCaptionId(null);
    setSelectedElement(null);
    setInsertId(null);
    setClip({ track: 'video', a: data.recordings[known]?.first ?? 0 });
    setSaid({ text: 'Added to the main video' });
  };

  /** Writes what is said in a clip of the main line: captions in the chosen template, or titles in a client's edit. */
  const handleClipCaptions = async (piece) => {
    if (busyWith) return;
    setIsPlaying(false);
    setBusyWith({ text: 'Listening to the clip', progress: 0 });
    try {
      const got = await runJob('/api/line/captions', { job_id: project.job_id, first: piece.from, last: piece.to, captions: project.captions }, (j) => setBusyWith({ text: j.stage || 'Listening', progress: j.progress || 0 }));
      if (isClient) setProject((p) => ({ ...p, transcript: got.transcript, recordings: got.recordings, plan: [...p.plan, ...titlesFrom(got.new)] }));
      else setProject((p) => ({ ...p, transcript: got.transcript, recordings: got.recordings, captions: got.captions }));
      setCurrentTime(got.new[0].start + 0.3);
      const made = isClient ? titlesFrom(got.new).length : got.new.length;
      setSaid({ text: `${made} ${isClient ? 'title' : 'caption'}${made > 1 ? 's' : ''} made` });
    } catch (err) {
      setCutError(err.message);
    } finally {
      setBusyWith(null);
    }
  };

  // Plays across a cut so the join can be judged
  const handleAudition = (at) => {
    setCurrentTime(Math.max(0, at - 1));
    setIsPlaying(true);
  };

  const handleExportPremiere = async () => {
    try {
      const res = await apiFetch('/api/export-premiere', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job_id: project.job_id, name: projectName }),
      });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || 'Could not write the XML.');
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement('a');
      a.href = url;
      a.download = `${projectName}.xml`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (err) {
      alert(err.message);
    }
  };

  // ── Roto text ──
  const setBehind = (captions) => {
    setProject({ ...project, captions });
  };
  const behindNow = useMemo(() => [...(project?.captions || []).filter((c) => c.behind), ...(isClient ? [] : project?.pictures || []).filter((e) => e.behind && e.layout !== 'full').map((e) => ({ start: e.start, end: e.end, behind: true }))],
    [project?.captions, project?.pictures, isClient]);
  const currentRotoKey = project ? rotoKey(project.server_video_url, behindNow) : '';
  const matteReady = matte?.key === currentRotoKey;
  const handleBuildRoto = async () => {
    const key = currentRotoKey;
    setRotoJob({ stage: 'Starting', progress: 0 });
    setMatte(null);
    try {
      const out = await runJob('/api/roto', { video_url: project.server_video_url, captions: behindNow }, setRotoJob);
      setMatte({ key, url: resolveMediaUrl(out.matte_url),
        notice: out.person_found ? null : 'No person was found in these shots, so the text will stay fully visible.' });
      // First time: tuck the text behind the top of the head. Never override a position the editor chose.
      if (out.suggest_y != null && project.captions.some((c) => c.behind)) setStyleConfig((prev) => (prev.rotoY == null ? { ...prev, rotoY: out.suggest_y } : prev));
      const first = project.captions.find((c) => c.behind);
      if (first) setCurrentTime(first.start + 0.3);
    } catch (err) {
      setMatte({ key: null, url: null, notice: err.message, failed: key });
      if (behindNow.some((c) => !c.id)) setCutError(err.message);
    } finally {
      setRotoJob(null);
    }
  };

  // A picture behind the person needs the person cut out. It starts by itself once the block has come to rest.
  const picturesBehind = !isClient && (project?.pictures || []).some((e) => e.behind && e.layout !== 'full');
  useEffect(() => {
    if (!picturesBehind || matteReady || rotoJob || matte?.failed === currentRotoKey) return undefined;
    const timer = setTimeout(handleBuildRoto, 1200);
    return () => clearTimeout(timer);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [picturesBehind, matteReady, rotoJob, currentRotoKey, matte]);

  // Update caption text; word timings follow the edit (see withText)
  const handleUpdateCaptionText = (id, newText) => {
    if (!project) return;
    const updatedCaptions = project.captions.map((c) => (c.id === id ? withText(c, newText) : c));
    setProject({ ...project, captions: updatedCaptions });
  };

  // Words of a caption: { looks: { index: look or null } } for place, size, angle and font, or { text, index } to retype one
  const handleWord = (id, change) => {
    if (!project) return;
    const updated = project.captions.map((c) => (c.id !== id ? c : change.text !== undefined ? withWord(c, change.index, change.text)
      : Object.entries(change.looks).reduce((x, [i, look]) => withLook(x, Number(i), look), c)));
    setProject({ ...project, captions: updated });
  };

  /**
   * Gives words the special look of their template, or takes it away. From then on the editor's choice counts in this caption instead of
   * the automatic highlight; the words that were special until now stay so. A template with one huge word can only have one.
   */
  const handleEmphasize = (id, indexes, on) => {
    const captions = project.captions.map((c) => {
      if (c.id !== id) return c;
      const style = c.style || styleConfig;
      const now = new Set(specialNow(c, style, keysOf(c)));
      const one = on && isKinetic(style) && style.kineticLayout === 'hero';
      if (one) now.clear();
      (one ? indexes.slice(-1) : indexes).forEach((i) => (on ? now.add(i) : now.delete(i)));
      const words = withLook(c, -1, null).words.map((w, i) => { const { em: _, ...rest } = w; return now.has(i) ? { ...rest, em: true } : rest; });
      return { ...c, words, chosen: true, keywords: words.filter((w) => w.em).map((w) => cleanWord(w.word)).filter(Boolean) };
    });
    setProject({ ...project, captions });
  };

  // Update Caption Timestamps directly
  const handleUpdateCaptionTiming = (id, field, value) => {
    if (!project) return;
    const num = parseFloat(value);
    if (isNaN(num)) return;
    const updated = project.captions.map((c) => {
      if (c.id === id) {
        return { ...c, [field]: roundTwo(Math.max(0, num)) };
      }
      return c;
    });
    setProject({ ...project, captions: updated });
  };

  // ── the timeline: everything that can be done to a block on it ──
  const [clip, setClip] = useState(null); // { track: 'video' | 'sound', a: a frame of the recording }: the chosen clip
  const clockRef = useRef(null);
  const manyChosen = useRef(0); // how many blocks are chosen on the timeline: with several, its keys come first
  const nowAt = () => (isPlaying ? clockRef.current?.() ?? currentTime : currentTime);
  // The caption list only shows which captions are on screen: its time moves on when another one begins
  const spokenKey = (project?.captions || []).filter((c) => currentTime >= c.start && currentTime <= c.end).map((c) => c.id).join();
  const spokenTime = useMemo(() => currentTime, [spokenKey, project?.captions]); // eslint-disable-line react-hooks/exhaustive-deps
  const setVideo = (values) => setProject((p) => ({ ...p, ...values })); // clips, splits, sound, lines

  /** Captions in order of time, on lines of their own where they overlap. `follow` is the caption that stays chosen. */
  const putCaptions = (list, movedIds = [], follow = selectedCaptionId, more = {}) => {
    const { captions, ids } = renumber(settle(list, movedIds));
    setProject({ ...project, ...more, captions });
    setSelectedCaptionId(ids.get(follow) ?? null);
    return ids;
  };
  // Times typed in the list can overlap as well
  useEffect(() => {
    if (!project || isClient || !Array.isArray(project.captions)) return;
    if (settle(project.captions) !== project.captions) setProject((p) => ({ ...p, captions: settle(p.captions) }));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project?.captions, isClient]);
  // Choosing a text lets go of the clip
  useEffect(() => { if (isClient ? selectedElement : selectedCaptionId) setClip(null); }, [isClient, selectedElement, selectedCaptionId]);

  // ── pictures, clips and sounds that were added ──
  // In a client's edit pictures are part of the plan; in an ordinary project they have a list of their own. Added sounds always do.
  const [insertId, setInsertId] = useState(null); // the chosen sound, or picture of an ordinary project
  useEffect(() => { if (isClient ? selectedElement : selectedCaptionId) setInsertId(null); }, [isClient, selectedElement, selectedCaptionId]);
  const kindOf = (id) => ((project?.audio || []).some((a) => a.id === id) ? 'sound' : (project?.pictures || []).some((a) => a.id === id) ? 'media' : isClient && project?.plan?.find((e) => e.id === id)?.type === 'media' ? 'plan' : 'text');
  const listOf = (kind) => (kind === 'sound' ? 'audio' : kind === 'media' ? 'pictures' : 'plan');
  const changeInsert = (id, values) => { const key = listOf(kindOf(id)); setProject((p) => ({ ...p, [key]: p[key].map((e) => (e.id === id ? { ...e, ...values } : e)) })); };

  const timelineItems = useMemo(() => {
    if (!project || !Array.isArray(project.captions)) return NO_CAPTIONS;
    const texts = isClient ? clientTrack(project.plan, layers?.elements, duration)
      : project.captions.map((c) => ({ id: c.id, start: c.start, end: c.end, line: c.line || 0, rest: c.start + Math.min(0.35, (c.end - c.start) / 2), text: c.translated_text || '', fields: [{ key: 'text', value: c.translated_text || '' }] }));
    const clips = (project.pictures || []).map((e) => ({ id: e.id, kind: e.track === 'video' ? 'video' : 'media', tone: 'picture', start: e.start, end: e.end, line: e.line || 0, text: e.name || 'Picture', rest: e.start + Math.min(0.3, (e.end - e.start) / 2), peaks: e.sound ? e.peaks : null, from: e.c0 || 0, seconds: e.seconds }));
    const sounds = (project.audio || []).map((e) => ({ id: e.id, kind: 'sound', tone: 'sound', start: e.start, end: e.end, line: e.line || 0, text: e.name || 'Audio', peaks: e.peaks, from: e.from || 0, seconds: e.seconds, lo: e.start - (e.from || 0), hi: e.start + e.seconds - (e.from || 0) }));
    return [...texts, ...clips, ...sounds];
  }, [project, isClient, layers, duration]);

  /** A picture that goes to another kind of line: on a video line it fills the frame, as an overlay it lies over it. */
  const ontoLine = (e, kind) => (!kind || kind === 'sound' || (kind === 'video') === (e.track === 'video') ? {} : kind === 'video' ? { track: 'video', ...placeValues('full') } : { track: null, ...placeValues('front'), cx: 0.5, cy: 0.5, ...startSize(e.ar) });

  /** What moving or trimming does to a picture or a sound. Pulling at the start of a clip also starts it later in its file. */
  const placed = (e, c, how, [from, to] = ['start', 'end']) => {
    const [start, end] = [roundThree(c.start), roundThree(c.end)];
    const later = how === 'start' && e.seconds && (e.sound || e.seconds) ? c.by : 0;
    const inner = !later ? {} : from === 'start' && e.from !== undefined ? { from: roundThree(Math.max(0, (e.from || 0) + later)) }
      : { c0: roundThree(Math.max(0, Math.min(e.seconds - 0.2, (e.c0 || 0) + later))), c1: e.c1 ?? e.seconds };
    return { ...e, ...ontoLine(e, c.kind), line: c.line, ...(how !== 'end' ? { [from]: start } : {}), ...(how !== 'start' ? { [to]: end } : {}), ...inner };
  };

  const handleMoveBlocks = (changes, how) => {
    const by = new Map(changes.map((c) => [c.id, c]));
    const still = how === 'move' && changes.every((c) => Math.abs(c.by) < 0.001);
    const inserts = { pictures: (project.pictures || []).map((e) => (by.has(e.id) ? placed(e, by.get(e.id), by.get(e.id).how ?? how) : e)), audio: (project.audio || []).map((e) => (by.has(e.id) ? placed({ from: 0, ...e }, by.get(e.id), by.get(e.id).how ?? how) : e)) };
    if (isClient) {
      setProject((p) => ({ ...p, ...inserts, plan: p.plan.map((e) => {
        const c = by.get(e.id);
        if (!c) return e;
        if (e.type === 'media') return still ? { ...e, ...ontoLine(e, c.kind), line: c.line } : placed(e, c, c.how ?? how, ['t0', 't1']);
        const side = c.how ?? how;
        const [t0, t1] = [roundThree(c.start), roundThree(c.end)];
        return { ...e, line: c.line, ...(side === 'start' ? { t0 } : side === 'end' ? { t1 } : still ? {} : { t0, t1, moved: roundThree((e.moved || 0) + c.by) }) };
      }) }));
      return null;
    }
    if (!project.captions.some((c) => by.has(c.id))) { setVideo(inserts); return null; }
    return putCaptions(project.captions.map((x) => {
      const c = by.get(x.id);
      if (!c) return x;
      const y = { ...(how === 'move' ? shifted(x, c.by) : { ...x, start: roundThree(c.start), end: roundThree(c.end) }), line: c.line };
      return x.own ? retimed(y) : y;
    }), [...by.keys()], selectedCaptionId, inserts);
  };

  const handleBlockText = (id, key, value) => {
    if (!isClient) { handleUpdateCaptionText(id, value); return; }
    setProject((p) => ({ ...p, plan: p.plan.map((e) => (e.id === id ? { ...e, ...retype(e, key, value) } : e)) }));
  };

  const chosenInsert = insertId ?? (isClient && kindOf(selectedElement?.split('/')[0]) === 'plan' ? selectedElement.split('/')[0] : null);
  const insert = (() => {
    const kind = chosenInsert ? kindOf(chosenInsert) : null;
    const e = kind && kind !== 'text' && project[listOf(kind)].find((x) => x.id === chosenInsert);
    return e ? { kind: kind === 'sound' ? 'sound' : 'media', e } : null;
  })();
  const pickInsert = (id) => { setClip(null); setSelectedCaptionId(null); if (kindOf(id) === 'plan') { setInsertId(null); setSelectedElement(id); } else { setSelectedElement(null); setInsertId(id); } };

  const [adding, setAdding] = useState(null); // { time, replace }: the window that adds a picture is open
  const [busyWith, setBusyWith] = useState(null); // { text, progress }: something is being added or listened to
  const wordAt = (t) => {
    const words = (project.transcript || []).filter((w) => !w.cut);
    return words.length ? words.reduce((best, w, i) => (Math.abs(w.at - t) < Math.abs(words[best].at - t) ? i : best), 0) : -1;
  };
  const spokenAt = (t) => (project.transcript || []).filter((w) => !w.cut && w.at > t - 1.5 && w.at < t + 3.5).map((w) => w.text).join(' ');

  /** Puts a stored picture or clip on the timeline. `place`: band, behind, front or full. */
  const putPicture = (got, time, place, name, { kind = 'media', line = 0, film = duration || project.duration, long = null } = {}) => {
    const id = `m${Date.now()}${Math.floor(Math.random() * 90 + 10)}`;
    const start = roundThree(Math.min(time, Math.max(0, film - 0.5)));
    const end = roundThree(Math.min(film, start + (long ?? (got.video ? Math.min(got.seconds || 4, got.sound ? 36000 : 5) : 3))));
    const base = { id, file: got.file, name, line, ...(kind === 'video' ? { track: 'video' } : {}), cx: 0.5, cy: 0.5, rot: 0, pz: 1, px: 0, py: 0, ...startSize(got.ratio), ...placeValues(place),
      ...(got.video ? { seconds: got.seconds } : {}), ...(got.sound ? { sound: got.sound, peaks: got.peaks, vol: 1, main: 1 } : {}) };
    setIsPlaying(false);
    setCurrentTime(start + Math.min(0.7, (end - start) / 2));
    if (isClient) {
      const at = wordAt(start);
      const n = project.transcript?.[0] ? (project.transcript.filter((w) => !w.cut)[at]?.i ?? 0) : 0;
      setProject((p) => ({ ...p, plan: [...p.plan, { ...base, type: 'media', query: got.topic || name, scene: '', source: 'own', enabled: true, w0: n, w1: n, t0: start, t1: end }] }));
      setInsertId(null);
      setSelectedElement(id);
    } else {
      setProject((p) => ({ ...p, pictures: [...(p.pictures || []), { ...base, start, end }] }));
      setSelectedCaptionId(null);
      setInsertId(id);
    }
    setClip(null);
  };
  const nameOf = (file) => file.name.replace(/\.[^.]+$/, '').slice(0, 40);
  const handleAdded = (got, place) => {
    const { time, replace, line } = adding;
    setAdding(null);
    if (line) { handleAddToLine(Array.isArray(got) ? got : [{ file: got.file, client: project.client || '', name: got.topic || got.file.replace(/\.[^.]+$/, '') }], place === 'start' ? 0 : place === 'end' ? null : time); return; }
    if (!replace) { putPicture(got, time, place, got.topic || got.file.replace(/\.[^.]+$/, ''), adding.target); return; }
    const old = project[listOf(kindOf(replace))].find((e) => e.id === replace);
    if (!old) return;
    changeInsert(replace, { file: got.file, name: got.topic || got.file.replace(/\.[^.]+$/, ''), ...(isClient ? { query: got.topic || old.query, source: 'own', unsure: false } : {}), ar: isClient && !old.ar ? old.ar : startSize(got.ratio).ar,
      pz: 1, px: 0, py: 0, c0: null, c1: null, seconds: got.seconds, sound: got.sound || null, peaks: got.peaks || null, vol: 1, main: 1 });
  };
  const putAudio = async (file, time, line = 0, vol = 0.5) => {
    const at = project.job_id;
    setBusyWith({ text: `Adding ${file.name}`, progress: 0 });
    try {
      const got = await sendAudio(project, file, (j) => setBusyWith({ text: `Uploading ${file.name}`, progress: j.progress }));
      const id = `a${Date.now()}${Math.floor(Math.random() * 90 + 10)}`;
      const film = duration || project.duration;
      const start = roundThree(Math.min(time, Math.max(0, film - 0.5)));
      setProject((p) => (p?.job_id !== at ? p : { ...p, audio: [...(p.audio || []), { id, sound: got.file, name: nameOf(file), line, seconds: got.seconds, peaks: got.peaks, from: 0, start, end: roundThree(Math.min(film, start + got.seconds)), vol, main: 1 }] }));
      setClip(null);
      setSelectedCaptionId(null);
      setSelectedElement(null);
      setInsertId(id);
      setSaid({ text: vol < 1 ? 'Audio added at half loudness' : 'Your voice is on the timeline' });
    } catch (err) {
      setCutError(err.message);
    } finally {
      setBusyWith(null);
    }
  };
  const handleAddAudio = (file, line = 0) => putAudio(file, nowAt(), line);

  // ── a voice recorded over the video ──
  const [voice, setVoice] = useState(null); // { time, muted: how the player was before }
  const handleVoice = () => { const t = nowAt(); setIsPlaying(false); setVoice({ time: duration - t < 1 ? 0 : t, muted: isMuted }); };
  const voiceName = `Voice ${1 + (project?.audio || []).reduce((n, a) => Math.max(n, Number(/^Voice (\d+)$/.exec(a.name || '')?.[1] || 0)), 0)}`;

  /** A clip of the main video goes to a line of its own: it lies over the main video there, and what came after it moves up. */
  const handleLift = async (piece, { kind, line, start }) => {
    const clips = toggleClip(project, piece);
    if (!clips) { setSaid({ text: 'At least one clip has to stay on the main line' }); return; }
    if (busyWith) return;
    setIsPlaying(false);
    setBusyWith({ text: 'Taking the clip out', progress: 0 });
    try {
      const m = (project.recordings || []).find((x) => piece.a >= x.first && piece.a < x.first + x.frames);
      const name = m && m.id !== 'main' && m.name ? m.name : 'Clip';
      const got = await runJob('/api/line/lift', { job_id: project.job_id, client: project.client || '', first: piece.from, last: piece.to, name }, () => {});
      setBusyWith(null);
      // What was said and shown in the clip goes with it
      const inside = (c) => (c.start + c.end) / 2 >= piece.start && (c.start + c.end) / 2 < piece.end;
      const texts = isClient ? timelineItems.filter((i) => i.kind === 'text' && inside(i)) : project.captions.filter(inside);
      const data = await applyCuts({ more: { clips }, title: 'Moving the clip to its own line', light: quick });
      if (!data) return;
      const by = start - piece.start;
      putPicture(got, start, kind === 'video' ? 'full' : 'front', name, { kind, line, film: data.duration + (isClient ? clientDuration - project.duration : 0), long: (piece.to - piece.from) / (project.fps || 30) });
      setProject((p) => {
        if (isClient) { const at = new Map(texts.map((i) => [i.id, i])); return { ...p, plan: p.plan.map((e) => (at.has(e.id) && e.type !== 'media' ? { ...e, t0: roundThree(at.get(e.id).start + by), t1: roundThree(at.get(e.id).end + by) } : e)) }; }
        const first = Math.max(0, ...p.captions.map((c) => c.id)) + 1;
        const own = texts.map((c, i) => ({ ...shifted(c, by), id: first + i, words: (c.words || []).map(({ wid: _, ...w }) => ({ ...w, start: roundThree(w.start + by), end: roundThree(w.end + by) })) })).filter((c) => c.start < p.duration - 0.1);
        return { ...p, captions: renumber(settle([...p.captions, ...own], own.map((c) => c.id))).captions };
      });
    } catch (err) {
      setCutError(err.message);
    } finally {
      setBusyWith(null);
    }
  };

  /** An overlay, or a clip of another video line, becomes part of the main video: at `time`, or at the end. */
  const handleToMain = async (id, time) => {
    const kind = kindOf(id);
    const e = project[listOf(kind)]?.find((x) => x.id === id);
    const item = timelineItems.find((x) => x.id === id);
    if (!e?.file || !item) return;
    const from = e.c0 || 0;
    const rest = { [listOf(kind)]: project[listOf(kind)].filter((x) => x.id !== id) };
    await handleAddToLine([{ file: e.file, client: project.client || '', name: `${e.name || e.query || 'clip'}${e.file.match(/\.[^.]+$/)?.[0] || ''}`, from, to: from + item.end - item.start }], time, rest);
  };
  // Files dropped on the timeline land where they were let go
  const handleFiles = async (files, time, lane) => {
    const [kind, line] = [lane?.split('-')[0], Number(lane?.split('-')[1]) || 0];
    if (lane === 'main') {
      const film = files.filter((f) => !isSoundFile(f));
      const sent = [];
      try {
        for (const file of film) sent.push(await sendFile(file, (j) => setBusyWith({ text: `Uploading ${file.name}`, progress: j.progress }))); // one after the other, so the progress can be read
      } catch (err) { setCutError(err.message); } finally { setBusyWith(null); }
      if (sent.length) await handleAddToLine(sent, time);
      files = files.filter(isSoundFile);
    }
    for (const file of files.slice(0, 6)) {
      if (isSoundFile(file)) { await putAudio(file, time, kind === 'sound' ? line : 0); continue; }
      setBusyWith({ text: `Adding ${file.name}`, progress: 0 });
      try { putPicture(await sendPicture(project, file, (j) => setBusyWith({ text: `Uploading ${file.name}`, progress: j.progress })), time, kind === 'video' ? 'full' : 'front', nameOf(file), { kind: kind === 'video' ? 'video' : 'media', line: kind === 'video' || kind === 'media' ? line : 0 }); } catch (err) { setCutError(err.message); } finally { setBusyWith(null); }
    }
  };

  /** What was said as titles of a client's edit, each at its own time. */
  const titlesFrom = (cards) => cards.flatMap((c) => {
    const said = wordsOf(c); // large letters have room for four words: a longer sentence becomes several titles, each while it is said
    const n = Math.ceil(said.length / 4);
    const each = Math.ceil(said.length / n);
    return Array.from({ length: n }, (_, k) => said.slice(k * each, (k + 1) * each)).filter((part) => part.length).map((part, k, all) => ({
      part, start: k ? part[0].start : c.start, end: k + 1 < all.length ? all[k + 1][0].start : c.end }));
  }).map(({ part, start, end }, i) => {
    const words = part.map((w) => w.word);
    const half = Math.ceil(words.length / 2);
    const w = project.transcript?.filter((x) => !x.cut)[wordAt(start)]?.i ?? 0;
    return { id: `n${Date.now()}${i}`, enabled: true, w0: w, w1: w, t0: roundThree(start), t1: roundThree(Math.max(end, start + 0.4)), ...(words.length > 1 ? { type: 'pair', top: words.slice(0, half).join(' '), bottom: words.slice(half).join(' ') } : { type: 'accent', bottom: words[0] }) };
  });

  /** Listens to an added clip or sound and writes what is said: captions, or titles in a client's edit. */
  const handleCaptionsFrom = async () => {
    if (!insert?.e.sound || busyWith) return;
    const { e, kind } = insert;
    const item = timelineItems.find((x) => x.id === e.id);
    const from = kind === 'sound' ? e.from || 0 : e.c0 || 0;
    const seconds = Math.min(item.end - item.start, (e.seconds || 1e6) - from);
    setBusyWith({ text: 'Listening to the added clip', progress: 0 });
    try {
      const { captions } = await runJob('/api/captions-for', { job_id: project.job_id, sound: e.sound, start: from, seconds }, (j) => setBusyWith({ text: j.stage || 'Listening', progress: j.progress || 0 }));
      const cards = captions.map((c) => shifted(c, item.start)).filter((c) => c.start < item.end - 0.1).map((c) => ({ ...c, end: Math.min(c.end, item.end) }));
      if (!cards.length) throw new Error('No clear speech was heard in this clip, so there is nothing to caption.');
      if (isClient) {
        setProject((p) => ({ ...p, plan: [...p.plan, ...titlesFrom(cards)] }));
      } else {
        const free = Math.max(0, ...project.captions.map((c) => c.id)) + 1;
        const own = cards.map((c, i) => ({ ...c, id: free + i, words: (c.words || []).map(({ wid: _, ...w }) => w) })); // these words are not part of the main talk
        putCaptions([...project.captions, ...own], own.map((c) => c.id), null);
      }
      setSaid({ text: `${cards.length} ${isClient ? 'title' : 'caption'}${cards.length > 1 ? 's' : ''} added` });
    } catch (err) {
      setCutError(err.message);
    } finally {
      setBusyWith(null);
    }
  };

  const pickLater = (id, kind) => { if (kind === 'plan') setSelectedElement(id); else setInsertId(id); };

  // A new text at the playhead, on the first line that is free there
  const handleAddText = () => {
    if (!project) return;
    setIsPlaying(false);
    setInsertId(null);
    setClip(null);
    const start = roundThree(Math.min(nowAt(), Math.max(0, duration - 0.5)));
    const end = roundThree(Math.min(start + 2, Math.max(duration, start + 0.5)));
    setCurrentTime(start + Math.min(isClient ? 0.7 : 0.35, (end - start) / 2)); // past its entrance, so it can be seen
    if (isClient) {
      const words = (project.transcript || []).filter((w) => !w.cut);
      const at = words.reduce((best, w, i) => (Math.abs(w.at - start) < Math.abs(words[best].at - start) ? i : best), 0);
      const id = `n${Date.now()}`;
      setProject((p) => ({ ...p, plan: [...p.plan, { id, type: 'pair', top: 'New title', bottom: '', w0: words[at]?.i ?? 0, w1: words[Math.min(words.length - 1, at + 1)]?.i ?? 0, enabled: true, t0: start, t1: end }] }));
      setSelectedElement(id);
      return;
    }
    const id = Math.max(0, ...project.captions.map((c) => c.id)) + 1;
    putCaptions([...project.captions, withText({ id, start, end, source_text: '', own: true, translated_text: '', keywords: [], words: [] }, 'New text')], [id], id);
  };
  const handleAddCaptionLine = handleAddText;

  /** Copies of blocks: [{ kind, e, at: where it stood, start, end, line, onto: another kind of line }]. Returns their new ids; the first one is chosen. */
  const putCopies = (list) => {
    const stamp = Date.now();
    const more = { pictures: [...(project.pictures || [])], audio: [...(project.audio || [])] };
    const [texts, plan, ids] = [[], [], []];
    const free = Math.max(0, ...project.captions.map((c) => c.id)) + 1;
    list.filter((x) => x.start < duration - 0.05).forEach(({ kind, e, at, start, end, line = e.line || 0, onto }, i) => {
      const [from, to] = [roundThree(start), roundThree(Math.min(end, Math.max(duration, start + 0.1)))];
      if (kind === 'sound' || kind === 'media') {
        const id = `${kind === 'sound' ? 'a' : 'm'}${stamp}${i}`;
        more[listOf(kind)].push({ ...e, ...ontoLine(e, onto), id, line, start: from, end: to });
        ids.push(id);
      } else if (isClient) {
        plan.push({ ...e, id: `n${stamp}${i}`, line, t0: from, t1: to, moved: roundThree((e.moved || 0) + start - at) });
        ids.unshift(`n${stamp}${i}`);
      } else texts.push({ ...shifted(e, start - at), id: free + texts.length, line, end: to });
    });
    if (!texts.length && !ids.length) return null;
    setClip(null);
    if (texts.length) {
      const now = putCaptions([...project.captions, ...texts], texts.map((c) => c.id), texts[0].id, more);
      setInsertId(null);
      return [...texts.map((c) => now.get(c.id)), ...ids];
    }
    setProject((p) => ({ ...p, ...more, ...(plan.length ? { plan: [...p.plan, ...plan] } : {}) }));
    if (plan.length) { setInsertId(null); setSelectedElement(ids[0]); } else { setSelectedCaptionId(null); setSelectedElement(null); setInsertId(ids[0]); }
    return ids;
  };
  const taken = (id) => {
    const kind = kindOf(id);
    const { start, end, line } = timelineItems.find((x) => x.id === id);
    return { kind, e: kind === 'text' ? (isClient ? project.plan : project.captions).find((x) => x.id === id) : project[listOf(kind)].find((x) => x.id === id), at: start, start, end, line: line || 0 };
  };

  /** `by`: seconds the copies stand later; `places`: Map(id → { kind, line }) where they were dragged to. */
  const handleDuplicateBlock = (which, by = 0, places = null) => {
    const ids = [].concat(which);
    if (isClient && ids.length === 1 && !places && kindOf(ids[0]) !== 'sound' && kindOf(ids[0]) !== 'media') { duplicateElement(ids[0]); return null; }
    return putCopies(ids.map((id) => { const x = taken(id); const to = places?.get(id); return { ...x, start: x.start + by, end: x.end + by, line: to?.line ?? x.line, onto: to?.kind }; }));
  };

  /** A text and the one after it on the same line become one. */
  const handleJoin = (id) => {
    const c = project.captions.find((x) => x.id === id);
    const next = project.captions.filter((x) => x.id !== id && (x.line || 0) === (c.line || 0) && x.start >= c.start).sort((x, y) => x.start - y.start)[0];
    if (!next) { setSaid({ text: 'There is no text after this one' }); return; }
    const words = [...wordsOf(c), ...wordsOf(next)];
    const joined = { ...c, end: Math.max(c.end, next.end), translated_text: `${c.translated_text} ${next.translated_text}`.trim(), source_text: [c.source_text, next.source_text].filter(Boolean).join(' '), keywords: [...new Set([...(c.keywords || []), ...(next.keywords || [])])], words };
    putCaptions(project.captions.filter((x) => x.id !== next.id).map((x) => (x.id === id ? (c.own ? retimed(joined) : joined) : x)), [], id);
    setSaid({ text: 'Joined' });
  };

  /** Another word for one that is written wrong, wherever it stands. Whole words, whatever their capitals. */
  const handleReplace = (from, to) => {
    const find = splitWords(from).map((w) => cleanWord(w).toLowerCase());
    const put = splitWords(to);
    if (!find.length || !put.length) return;
    let n = 0;
    const captions = project.captions.map((c) => {
      let said = splitWords(c.translated_text);
      let words = [...wordsOf(c)];
      for (let i = 0; i + find.length <= said.length; i += 1) {
        if (!find.every((f, k) => cleanWord(said[i + k]).toLowerCase() === f || (k === find.length - 1 && cleanWord(said[i + k]).toLowerCase() === f))) continue;
        const [first, last] = [words[i], words[i + find.length - 1]];
        const tail = said[i + find.length - 1].match(/[.,!?;:]+$/)?.[0] || '';
        const step = (last.end - first.start) / put.length;
        words = [...words.slice(0, i), ...put.map((word, k) => ({ ...(put.length === find.length ? words[i + k] : { ...first, start: roundThree(first.start + k * step), end: roundThree(first.start + (k + 1) * step) }), word: word + (k === put.length - 1 ? tail : '') })), ...words.slice(i + find.length)];
        said = words.map((w) => w.word);
        i += put.length - 1;
        n += 1;
      }
      return words.length === wordsOf(c).length && said.join(' ') === splitWords(c.translated_text).join(' ') ? c : { ...c, words, translated_text: said.join(' '), keywords: (c.keywords || []).filter((k) => said.some((w) => cleanWord(w).toLowerCase() === String(k).toLowerCase())) };
    });
    if (n) setProject({ ...project, captions });
    setSaid({ text: n ? `Replaced ${n} time${n > 1 ? 's' : ''}` : `“${from}” is not in the captions` });
  };

  // ── a style for one text ──
  const [scopeOf, setScopeOf] = useState(null); // { id, one }: what the editor chose for the text that is selected
  const styled = isClient ? null : (project?.captions || []).find((c) => c.id === selectedCaptionId && !c.behind) || null;
  const oneText = Boolean(styled) && (scopeOf?.id === styled.id ? scopeOf.one : Boolean(styled.style || styled.own));
  const shownStyle = oneText && styled.style ? styled.style : styleConfig;
  /** Changes the style of caption `id`; its own starts as what it looks like now, where it stands now. */
  const styleText = (id, updates) => setProject((p) => ({ ...p, captions: p.captions.map((c) => (c.id === id ? { ...c, style: { ...(c.style || lifted(styleConfig, c.line)), ...updates } } : c)) }));
  const changeStyle = (updates, id = oneText ? styled.id : null) => { if (id !== null) styleText(id, updates); else setStyleConfig((prev) => ({ ...prev, ...updates })); };
  const applyTemplate = (tpl) => {
    if (!oneText) { setStyleConfig((prev) => ({ ...prev, ...tpl })); return; }
    if (tpl.renderer === 'negative' || (tpl.mixBlendMode || 'normal') !== 'normal') { setSaid({ text: 'The inverted templates work for all captions only' }); return; }
    const { xPercent: _x, yPercent: _y, position: _p, ...look } = tpl; // it stays where the editor put it
    styleText(styled.id, look);
  };

  // ── clips ──
  const [clipLook, setClipLook] = useState(null);
  const handleTreat = async (piece, how) => {
    setClipLook(null);
    const data = await applyCuts({ path: '/api/line/treat', more: { first: piece.from, last: piece.to, how }, title: 'Changing the clip', light: quick, shown: (d) => { const m = d.recordings.at(-1); return m.made && how && Object.keys(how).length ? timeOf(d.segments, m.first, d.fps || 30) + 0.05 : piece.start + 0.05; } });
    if (data) { const at = piecesOf(data).find((p) => Math.abs(p.start - piece.start) < 0.05); if (at) setClip({ track: 'video', a: at.a }); }
  };

  /** The picture at the playhead with everything on it, as a JPG. */
  const handleCover = async () => {
    if (busyWith) return;
    setIsPlaying(false);
    setBusyWith({ text: 'Drawing the cover', progress: 0 });
    try {
      const { url } = await runJob('/api/cover', { job_id: project.job_id, t: nowAt(), captions: project.captions, style: styleConfig, ...(isClient ? { plan: project.plan, options: project.options } : { pictures: (project.pictures || []).map(({ peaks: _, ...e }) => e) }) }, () => {});
      const a = document.createElement('a');
      a.href = resolveMediaUrl(url);
      a.download = `${projectName} cover.jpg`;
      a.click();
      setSaid({ text: 'The cover is in your downloads' });
    } catch (err) { setCutError(err.message); } finally { setBusyWith(null); }
  };

  // ── copy and paste ──
  const copied = useRef(null);
  const handleCopy = (ids) => { copied.current = { job: project.job_id, list: ids.map(taken) }; setSaid({ text: ids.length > 1 ? `${ids.length} blocks copied` : 'Copied' }); };
  const handlePaste = () => {
    if (!copied.current) return null;
    const { job, list } = copied.current;
    if (job !== project.job_id) { setSaid({ text: 'Copied in another project' }); return null; }
    const by = Math.min(nowAt(), Math.max(0, duration - 0.3)) - Math.min(...list.map((x) => x.start));
    const ids = putCopies(list.map((x) => ({ ...x, start: x.start + by, end: x.end + by })));
    if (ids) setSaid({ text: 'Pasted' });
    return ids;
  };

  const handleDeleteBlocks = (ids) => {
    const rest = { pictures: (project.pictures || []).filter((e) => !ids.includes(e.id)), audio: (project.audio || []).filter((e) => !ids.includes(e.id)) };
    setInsertId(null);
    if (isClient) { setProject((p) => ({ ...p, ...rest, plan: p.plan.filter((e) => !ids.includes(e.id)) })); setSelectedElement(null); return; }
    putCaptions(project.captions.filter((c) => !ids.includes(c.id)), [], null, rest);
  };

  const canCut = Boolean(project?.segments?.length);
  const toggleClipOf = (piece) => {
    const clips = toggleClip(project, piece);
    if (clips) setVideo({ clips });
    else setSaid({ text: 'At least one clip has to stay' });
  };
  const chosenClip = () => (clip && canCut ? piecesOf(project).findIndex((p) => p.a <= clip.a && p.b > clip.a) : -1);

  // ── cutting ──
  const [snip, setSnip] = useState(null); // { time, n }: where something was just cut, for the flash on the timeline
  /** One text as two. A single word stays in both halves. */
  const cutText = (c, time) => {
    const words = splitWords(c.translated_text);
    if (words.length < 2) {
      const [w] = wordsOf(c);
      const { wid: _, ...bare } = w || { word: '' };
      return [{ ...c, end: time, words: w ? [{ ...w, end: Math.min(w.end, time) }] : [] }, { ...c, start: time, words: w ? [{ ...bare, start: time, end: Math.max(w.end, time + 0.05) }] : [] }];
    }
    const aligned = (c.words || []).length === words.length ? c : withText(c, c.translated_text);
    const next = aligned.words.findIndex((w) => (w.start + w.end) / 2 >= time);
    return splitCaption(aligned, Math.max(1, Math.min(words.length - 1, next === -1 ? words.length - 1 : next)), time);
  };
  /** Cuts at `time`: the blocks with these `ids`, the clip of the main video there, or everything. The second half is chosen. */
  const cutAt = (at, { ids = [], onClip = false, all = false, track = 'video' }) => {
    if (!project) return false;
    const time = roundThree(at);
    const stamp = Date.now();
    let n = 0;
    let last = null;
    const halves = (kind, e) => {
      const item = (all || ids.includes(e.id)) && timelineItems.find((x) => x.id === e.id);
      if (!item || time < item.start + 0.1 || time > item.end - 0.1) return [e];
      const names = kind === 'plan' ? ['t0', 't1'] : ['start', 'end'];
      const c = { by: 0, line: item.line, start: item.start, end: item.end };
      const whole = placed(kind === 'sound' ? { from: 0, ...e } : e, c, 'move', names);
      last = { kind, id: `${kind === 'sound' ? 'a' : 'm'}${stamp}${n}` };
      n += 1;
      return [{ ...placed(whole, { ...c, end: time }, 'end', names), ...(e.fadeOut ? { fadeOut: 0 } : {}) }, { ...placed(whole, { ...c, by: time - item.start, start: time }, 'start', names), ...(e.fadeIn ? { fadeIn: 0 } : {}), id: last.id }];
    };
    const more = {};
    if (project.pictures?.length) more.pictures = project.pictures.flatMap((e) => halves('media', e));
    if (project.audio?.length) more.audio = project.audio.flatMap((e) => halves('sound', e));
    let captions = null;
    let text = null;
    if (isClient) more.plan = project.plan.flatMap((e) => (e.type === 'media' ? halves('plan', e) : [e]));
    else {
      let free = Math.max(0, ...project.captions.map((c) => c.id));
      const list = project.captions.flatMap((c) => {
        if (!(all || ids.includes(c.id)) || time < c.start + 0.05 || time > c.end - 0.05) return [c];
        const [a, b] = cutText(c, time);
        free += 1;
        n += 1;
        text = free;
        return [a, { ...b, id: free }];
      });
      if (text !== null) captions = list;
    }
    const splits = (all || onClip) && canCut ? splitAt(project, time) : null;
    if (!n && !splits) {
      setSaid({ text: ids.length && isClient && kindOf(ids[0]) === 'text' ? 'An Ameen title stays in one piece. Use Duplicate for a second one' : onClip && !canCut ? 'Open this project again to split its clips' : ids.length ? 'Move the playhead into the block first' : 'There is a cut here already' });
      return false;
    }
    if (splits) Object.assign(more, { splits }, marksAfterSplit(project, frameAt(project.segments, time, project.fps || 30)));
    setSnip({ time, n: stamp });
    if (captions) putCaptions(captions, [], all ? null : text, more);
    else setVideo(more);
    if (all) { setSelectedCaptionId(null); setSelectedElement(null); setInsertId(null); setClip(null); setSaid({ text: 'Everything split here' }); return true; }
    if (splits) { setSelectedCaptionId(null); setSelectedElement(null); setInsertId(null); setClip({ track, a: frameAt(project.segments, time, project.fps || 30) }); }
    else if (last) { setClip(null); pickLater(last.id, last.kind); }
    else setClip(null);
    return true;
  };
  // Splits the chosen clip or block at the playhead; with nothing chosen, the text that is on screen
  const handleSplitCaption = () => {
    if (!project) return;
    const time = nowAt();
    if (chosenInsert && !clip) { cutAt(time, { ids: [chosenInsert] }); return; }
    const text = isClient || clip ? null : project.captions.find((c) => c.id === selectedCaptionId && time > c.start && time < c.end) || project.captions.find((c) => time > c.start && time < c.end);
    cutAt(time, text ? { ids: [text.id] } : { onClip: true, track: clip?.track });
  };

  // Puts the start or the end of the chosen block on the playhead
  const handleTrimHere = (side) => {
    if (!project) return;
    const time = roundThree(nowAt());
    const at = chosenClip();
    if (at >= 0) {
      const pieces = piecesOf(project);
      const p = pieces[at];
      if (time <= p.start || time >= p.end) { setSaid({ text: 'Move the playhead into the clip first' }); return; }
      const frame = p.a + Math.round((time - p.start) * (project.fps || 30));
      setVideo(clip.track === 'sound' ? { sound: trimSound(project.sound, p, side, frame) } : trimClip(project, pieces, at, side, frame));
      return;
    }
    const id = insertId ?? (isClient ? selectedElement?.split('/')[0] : selectedCaptionId || currentCaption?.id);
    const item = timelineItems.find((x) => x.id === id);
    if (!item) { // nothing is chosen: the clip under the playhead
      const all = canCut ? piecesOf(project) : [];
      const under = all.findIndex((p) => time > p.start && time < p.end);
      if (under >= 0) setVideo(trimClip(project, all, under, side, all[under].a + Math.round((time - all[under].start) * (project.fps || 30))));
      return;
    }
    if (side === 'start' ? time > item.end - 0.1 : time < item.start + 0.1) { setSaid({ text: `The ${side} has to be ${side === 'start' ? 'before the end' : 'after the start'}` }); return; }
    handleMoveBlocks([{ id, by: side === 'start' ? time - item.start : 0, line: item.line, start: side === 'start' ? time : item.start, end: side === 'end' ? time : item.end }], side);
  };
  const handleTrimStart = () => handleTrimHere('start');
  const handleTrimEnd = () => handleTrimHere('end');

  const deleteChosen = () => {
    const at = chosenClip();
    if (at < 0) return false;
    const piece = piecesOf(project)[at];
    if (clip.track === 'sound') setVideo({ sound: setLevel(project.sound, piece, soundOf(project.sound, piece).silent ? 1 : 0) });
    else toggleClipOf(piece);
    return true;
  };

  // ── a client's titles, edited in the same Captions tab as ordinary captions ──
  const cards = useMemo(() => (isClient ? titleCards(project.plan || [], timelineItems, project.options) : NO_CAPTIONS), [isClient, project?.plan, project?.options, timelineItems]);
  const cardsNow = cards.filter((c) => currentTime >= c.start && currentTime <= c.end).map((c) => c.id).join();
  const cardTime = useMemo(() => currentTime, [cardsNow, cards]); // eslint-disable-line react-hooks/exhaustive-deps
  const cardWords = useMemo(() => {
    const [id, first] = (chosenElements[0] || '').split('/');
    const e = isClient && first !== undefined ? project.plan.find((x) => x.id === id) : null;
    const keys = chosenElements.filter((k) => k.startsWith(`${id}/`)).map((k) => k.split('/')[1]);
    const list = e && canEmphasize(e) ? wordsOfTitle(e).flatMap((w, k) => (keys.includes(w.key) || keys.includes(w.line) ? [k] : [])) : [];
    return list.length ? { captionId: id, list } : null;
  }, [isClient, chosenElements, project?.plan]);
  const putTitle = (id, next) => setProject((p) => ({ ...p, plan: p.plan.map((e) => (e.id === id ? next : e)) }));
  /** Goes to where a title can be seen, unless it is on screen already. */
  const showTitle = (id, always = false) => {
    const t = timelineItems.find((x) => x.id === id);
    if (t && (always || currentTime < t.start || currentTime >= t.end)) { setIsPlaying(false); setCurrentTime(t.rest); }
  };
  const keysOfCard = (e, list) => { const words = wordsOfTitle(e); return list.map((k) => words[k]?.key).filter(Boolean); };
  const handleCardWords = (sel) => {
    if (!sel) { chooseElements(chosenElements[0] ? [chosenElements[0].split('/')[0]] : []); return; }
    const e = project.plan.find((x) => x.id === sel.captionId);
    const keys = keysOfCard(e, sel.list);
    const open = opened(e, keys);
    if (open !== e) putTitle(e.id, open);
    chooseElements(keys.map((k) => `${e.id}/${k}`));
    showTitle(e.id);
  };
  const putMoved = (got, id) => {
    if (!got) { setSaid({ text: 'That title has no room for more words' }); return; }
    setProject((p) => ({ ...p, plan: got.plan }));
    chooseElements(got.picked.map((key) => `${got.id}/${key}`));
    if (got.id !== id) showTitle(got.id);
  };
  const handleMoveTitleWords = (id, keys, direction) => putMoved(moveTitleWords(project.plan, timelineItems, id, keys, direction, project.options), id);
  const handleMoveCardWords = (id, list, direction) => putMoved(moveCardWords(project.plan, timelineItems, id, list, direction, project.options), id);
  const handleJoinTitles = (id) => {
    const next = cards[cards.findIndex((c) => c.id === id) + 1];
    if (!next) { setSaid({ text: 'There is no title after this one' }); return; }
    const all = wordsOfTitle(project.plan.find((e) => e.id === next.id)).map((_, k) => k);
    const got = moveCardWords(project.plan, timelineItems, next.id, all, 'previous', project.options, true);
    if (!got) { setSaid({ text: 'These two are too long for one title' }); return; }
    setProject((p) => ({ ...p, plan: got.plan }));
    setSelectedElement(id);
    setSaid({ text: 'Joined' });
  };
  const handleSplitTitle = () => {
    const time = roundThree(nowAt());
    const inside = (c) => c && time > c.start && time < c.end;
    const card = [cards.find((c) => c.id === selectedElement?.split('/')[0])].find(inside) || cards.find(inside);
    const halves = card && splitTitle(project.plan.find((e) => e.id === card.id), card, time, `n${Date.now()}`);
    if (!halves) { setSaid({ text: 'Move the playhead into a title of two or more words first' }); return; }
    setProject((p) => ({ ...p, plan: p.plan.flatMap((e) => (e.id === card.id ? halves : [e])) }));
    setSelectedElement(halves[1].id);
  };
  const handleReplaceInTitles = (from, to) => {
    const find = splitWords(from).map((w) => cleanWord(w).toLowerCase());
    const put = splitWords(to);
    if (!find.length || !put.length) return;
    let n = 0;
    const plan = project.plan.map((e) => { if (!canEmphasize(e)) return e; const [next, k] = replaceWords(e, find, put, cleanWord); n += k; return k ? next : e; });
    if (n) setProject((p) => ({ ...p, plan }));
    setSaid({ text: n ? `Replaced ${n} time${n > 1 ? 's' : ''}` : `“${from}” is not in the titles` });
  };
  const handleTitleTiming = (id, field, value) => {
    const card = cards.find((c) => c.id === id);
    if (!card || Number.isNaN(Number(value))) return;
    const v = roundTwo(field === 'start' ? clampTo(value, 0, card.end - 0.3) : Math.max(value, card.start + 0.3));
    updateElement(id, field === 'start' ? { t0: v } : { t1: v });
  };

  /** The chosen words of a caption go over to the one before or after it, and stay chosen there. */
  const handleMoveWord = (captionId, indexes, direction) => {
    const got = moveWords(project.captions, project.captions.findIndex((c) => c.id === captionId), indexes, direction, (c) => specialNow(c, c.style || styleConfig, keysOf(c)));
    if (!got) return;
    setProject({ ...project, captions: got.captions });
    const to = got.captions[got.at];
    setSelectedCaptionId(to.id);
    setSelectedWord({ captionId: to.id, list: got.picked });
  };


  // Delete Caption Line
  const handleDeleteCaptionLine = (id) => {
    if (!project) return;
    const updatedCaptions = project.captions
      .filter((c) => c.id !== id)
      .map((c, i) => ({ ...c, id: i + 1 }));
    setProject({ ...project, captions: updatedCaptions });
    setSelectedCaptionId(null); // the next line has its number now
  };

  // AI Magic: Auto-Highlight Viral Keywords on All Captions
  const handleAutoHighlightAll = () => {
    if (!project) return;
    const updated = project.captions.map((c) => {
      const words = (c.translated_text || '').split(/\s+/).map(cleanWord).filter(Boolean);
      if (!words.length) return c;
      const longest = words.reduce((a, b) => (a.length >= b.length ? a : b), words[0]);
      const { chosen: _, ...rest } = c;
      return { ...rest, words: (c.words || []).map(({ em: _em, ...w }) => w), keywords: [longest] };
    });
    setProject({ ...project, captions: updated });
  };

  // Captions of whole thoughts instead of a fixed number of words. Ctrl + Z brings the old ones back.
  const [regrouping, setRegrouping] = useState(false);
  const handleRegroup = async () => {
    if (!project || regrouping) return;
    setRegrouping(true);
    try {
      const { captions } = await runJob('/api/regroup', { job_id: project.job_id, captions: project.captions }, () => {});
      setProject((p) => (p?.job_id === project.job_id ? { ...p, captions } : p));
      setSelectedCaptionId(null);
      setSaid({ text: 'Captions grouped by meaning' });
    } catch (err) {
      setCutError(err.message);
    } finally {
      setRegrouping(false);
    }
  };

  // AI Magic: Auto-Split Long Lines (> 3 words) into snappy Reels
  const handleAutoSplitLong = () => {
    if (!project) return;
    const newCaptions = [];
    for (const c of project.captions) {
      const words = splitWords(c.translated_text);
      if (words.length > 3) {
        newCaptions.push(...splitCaption(c, Math.ceil(words.length / 2)));
      } else {
        newCaptions.push(c);
      }
    }
    const indexed = newCaptions
      .sort((a, b) => a.start - b.start)
      .map((c, i) => ({ ...c, id: i + 1 }));
    setProject({ ...project, captions: indexed });
  };

  // AI Magic: Make All Text UPPERCASE
  const handleUppercaseAll = () => {
    if (!project) return;
    const updated = project.captions.map((c) => withText(c, (c.translated_text || '').toUpperCase()));
    setProject({ ...project, captions: updated });
  };

  // Export SRT Subtitle File
  const handleExportSrt = async () => {
    if (!project) return;
    try {
      const res = await apiFetch('/api/export-srt', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ captions: project.captions }),
      });
      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${projectName}.srt`;
      a.click();
    } catch (err) {
      alert('Failed to download SRT file.');
    }
  };

  // What is heard: the video with its own levels, quieter where something added asks for it, and the added sounds
  const levels = useMemo(() => toEdit(project?.segments, project?.sound, project?.fps || 30), [project?.segments, project?.sound, project?.fps]);
  const sounds = useMemo(() => (!project ? NO_CAPTIONS : soundsOf(project, isClient
    ? (project.plan || []).filter((e) => e.type === 'media' && e.sound && e.enabled !== false && e.t0 != null && e.t1 != null).map((e) => ({ ...e, start: e.t0, end: e.t1 })) : project.pictures || [])),
  // eslint-disable-next-line react-hooks/exhaustive-deps
  [project?.audio, project?.pictures, project?.plan, project?.job_id, isClient]);
  const mainLevels = useMemo(() => quieter(levels, sounds), [levels, sounds]);

  // Export Captioned Video MP4 with Resolution
  const [exportedResolution, setExportedResolution] = useState('original');
  const exporting = useRef(null);
  const handleExportVideo = async (resolution = 'original') => {
    if (!project) return;
    if (cutDirty && !window.confirm('Some of your cuts are not in the video yet. To include them, press Cancel and then "Apply cuts" on the timeline.\n\nExport without them?')) return;
    const sound = mainLevels;
    const audio = sounds.map(({ sound: file, start, end, from, vol }) => ({ sound: file, start, end, from, vol }));
    const { signal } = exporting.current = new AbortController();
    setIsExportingVideo(true);
    setExportedVideoUrl(null);
    setExportedResolution(resolution);

    setExportJob({ stage: 'Starting', progress: 0 });
    try {
      if (isClient) {
        const out = await runJob('/api/client-render', { job_id: project.job_id, plan: project.plan, options: project.options, quality: resolution === '4k' ? '4k' : 'full', sound, audio }, setExportJob, signal);
        setExportedVideoUrl(resolveMediaUrl(out.url));
        notify('Your export is ready', `${projectName} is finished. Click to download it.`);
        return;
      }
      const data = await runJob('/api/export-video', {
        video_url: project.server_video_url || project.video_url, captions: project.captions, style: styleConfig, resolution, sound, audio,
        job_id: project.job_id, pictures: (project.pictures || []).map(({ peaks: _, ...e }) => e),
      }, setExportJob, signal);
      setExportedVideoUrl(resolveMediaUrl(data.export_url));
      notify('Your export is ready', `${projectName} is finished. Click to download it.`);
    } catch (err) {
      if (err.name === 'AbortError') setSaid({ text: 'Export cancelled' });
      else setCutError(err.message || 'The export did not work. Try again.');
    } finally {
      setIsExportingVideo(false);
    }
  };

  // Find active caption matching current video playback time
  const currentCaption = Array.isArray(project?.captions)
    ? project.captions.find((c) => c.id === selectedCaptionId && currentTime >= c.start && currentTime <= c.end) || project.captions.find(
        (c) => c && typeof c.start === 'number' && typeof c.end === 'number' && currentTime >= c.start && currentTime <= c.end
      )
    : null;

  // Render Upload Screen if no valid project is loaded
  if (!project || !Array.isArray(project.captions)) {
    return (
      <>
      <NewVersion busy={isProcessingUpload} />
      <UploadScreen
        onUploadStart={handleUploadStart}
        onOpenSaved={handleOpenSaved}
        onCancel={handleCancelLoading}
        title={uploadJob.title}
        isProcessing={isProcessingUpload}
        currentStage={uploadJob.stage}
        progress={uploadJob.progress}
        error={uploadError}
      />
      </>
    );
  }

  return (
    <div data-sheet={sheet} className="h-dvh w-full flex flex-col bg-slate-950 text-slate-100 overflow-hidden font-['Satoshi']">
      <NewVersion busy={isExportingVideo || Boolean(cutJob || rotoJob || clientJob)} />
      {/* Top Header */}
      <EditorHeader
        projectName={projectName}
        onProjectNameChange={setProjectName}
        canUndo={steps.current.of === stepsOf && (steps.current.at > 0 || steps.current.list[steps.current.at]?.text !== editState)}
        canRedo={steps.current.of === stepsOf && steps.current.at < steps.current.list.length - 1 && steps.current.list[steps.current.at]?.text === editState}
        onUndo={() => step(-1)}
        onRedo={() => step(1)}
        onExportSrt={handleExportSrt}
        onExportVideo={handleExportVideo}
        exportOptions={isClient ? CLIENT_EXPORTS : undefined}
        onExportPremiere={handleExportPremiere}
        isExportingVideo={isExportingVideo}
        onSaveProject={handleSaveProject}
        onCover={handleCover}
        lastSavedTime={lastSavedTime}
        onNewProject={() => {
          if (cutDirty && !window.confirm('You marked clips to remove or restore but have not pressed "Apply changes". Leave without them?')) return;
          keepEdits(); // the last change may be younger than the automatic save
          // Clear session persistence so the user starts fresh
          try {
            ['reelix_project', 'reelix_projectName', 'reelix_currentTime', 'reelix_duration', 'reelix_selectedCaptionId', 'reelix_styleConfig',
             'sublyx_project', 'sublyx_projectName', 'sublyx_currentTime', 'sublyx_duration', 'sublyx_selectedCaptionId', 'sublyx_styleConfig'
            ].forEach((k) => sessionStorage.removeItem(k));
          } catch (e) {
            console.warn('Storage cleanup notice:', e);
          }
          setProject(null);
          setCurrentTime(0);
          setDuration(0);
          setSelectedCaptionId(null);
          setStyleConfig(DEFAULT_STYLE);
          steps.current = { of: null, list: [], at: -1 };
          setMatte(null);
          setPlate(null);
          setLayers(null);
          setSelectedElement(null);
          setInsertId(null);
          setClip(null);
          preparing.current = '';
          setProjectName('Untitled edit');
        }}
      />

      {/* Main Studio 3-Column Workspace */}
      <div className="flex-1 min-h-0 flex max-lg:flex-col overflow-hidden relative">
        {/* Left column: rough cut and captions */}
        <aside className={`w-full lg:w-80 2xl:w-96 max-lg:order-2 max-lg:flex-1 max-lg:min-h-0 bg-slate-900 lg:border-r border-slate-700 flex-col lg:shrink-0 overflow-hidden ${sheet === 'cut' ? 'flex' : 'hidden lg:flex'}`}>
        {project.cuts && (
          <div className="flex shrink-0 border-b border-slate-800 bg-slate-950/40" role="tablist">
            {[['cuts', 'Rough cut'], ['captions', 'Captions']].map(([id, label]) => (
              <button key={id} role="tab" aria-selected={leftTab === id} onClick={() => setLeftTab(id)}
                className={`flex-1 py-2.5 text-sm font-bold cursor-pointer ${leftTab === id ? 'text-slate-950 bg-emerald-400' : 'text-slate-300 hover:bg-slate-800'}`}>
                {label}
              </button>
            ))}
          </div>
        )}
        {(cutError || project.warnings?.length > 0) && (
          <div className="shrink-0 max-h-28 overflow-y-auto px-3 py-2 text-xs text-amber-200 bg-amber-500/10 border-b border-amber-500/30 flex gap-2">
            <div className="flex-1 space-y-1 break-words min-w-0">{(cutError ? [cutError] : project.warnings).map((w) => <p key={w}>{w}</p>)}</div>
            <button aria-label="Dismiss" className="cursor-pointer self-start"
              onClick={() => { setCutError(null); setProject({ ...project, warnings: [] }); }}>✕</button>
          </div>
        )}
        {project.cuts && leftTab === 'cuts' ? (
          <RoughCutPanelStill
            project={project}
            draft={cutDraft}
            dirty={cutDirty}
            busy={Boolean(cutJob)}
            onDraft={(change) => setCutDraft((d) => ({ ...d, ...change }))}
            onApply={handleApplyCuts}
            onAudition={handleAudition}
          />
        ) : isClient ? (
        <CaptionsPanelStill
          key="titles"
          titles
          captions={cards}
          selectedCaptionId={selectedElement?.split('/')[0] ?? null}
          selectedWord={cardWords}
          onSelectWord={handleCardWords}
          onMoveWord={handleMoveCardWords}
          currentTime={cardTime}
          onSelectCaption={(id) => { setSelectedElement(id); showTitle(id, true); }}
          onUpdateCaptionText={(id, value) => putTitle(id, typeCard(project.plan.find((e) => e.id === id), value))}
          onUpdateCaptionTiming={handleTitleTiming}
          onAddCaptionLine={handleAddCaptionLine}
          onDeleteCaptionLine={deleteElement}
          onEmphasize={(id, list, on) => { const e = project.plan.find((x) => x.id === id); updateElement(id, emphasize(e, keysOfCard(e, list), on, lookOf(e, project.options))); }}
          onSplitCaption={handleSplitTitle}
          onToggleBehind={(id) => updateElement(id, flipped(project.plan.find((e) => e.id === id)))}
          onReplace={handleReplaceInTitles}
          onJoin={handleJoinTitles}
        />
        ) : (
        <CaptionsPanelStill
          onReplace={handleReplace}
          onJoin={handleJoin}
          onRegroup={handleRegroup}
          regrouping={regrouping}
          styleConfig={styleConfig}
          captions={project.captions}
          selectedCaptionId={selectedCaptionId}
          selectedWord={selectedWord}
          onSelectWord={setSelectedWord}
          onMoveWord={handleMoveWord}
          currentTime={spokenTime}
          onSelectCaption={(id, start) => {
            setSelectedCaptionId(id);
            setCurrentTime(start);
          }}
          onUpdateCaptionText={handleUpdateCaptionText}
          onUpdateCaptionTiming={handleUpdateCaptionTiming}
          onAddCaptionLine={handleAddCaptionLine}
          onDeleteCaptionLine={handleDeleteCaptionLine}
          onEmphasize={handleEmphasize}
          onSplitCaption={handleSplitCaption}
          onTrimStart={handleTrimStart}
          onTrimEnd={handleTrimEnd}
          onToggleBehind={(id) => setBehind(project.captions.map((c) => (c.id === id ? { ...c, behind: !c.behind } : c)))}
        />
        )}
        </aside>

        {/* Center Column: Video Player & Controls */}
        <VideoPreview
          key={isClient ? `client ${plate?.url}` : 'video'}
          videoUrl={isClient ? plate?.url : project.video_url}
          currentTime={currentTime}
          duration={duration}
          isPlaying={isPlaying}
          playbackRate={playbackRate}
          volume={volume}
          isMuted={isMuted}
          styleConfig={styleConfig}
          captions={isClient ? NO_CAPTIONS : project.captions}
          matteUrl={matteReady ? matte.url : null}
          stage={isClient ? ({ videoRef, width, height, area, grid, onGrid }) => (
            <>
            <ClientStage
              area={area}
              grid={grid}
              onGrid={onGrid}
              videoRef={videoRef}
              width={width}
              height={height}
              isPlaying={isPlaying}
              project={project}
              layers={layers}
              current={plate?.key === plateKey}
              plan={project.plan || []}
              options={project.options || {}}
              selected={selectedElement}
              onSelect={setSelectedElement}
              also={alsoElements}
              onChoose={chooseElements}
              onElement={updateElement}
              onOptions={updateOptions}
              onDuplicate={duplicateElement}
              many={manyChosen}
              onDelete={deleteElement}
              onTogglePlay={() => setIsPlaying((on) => !on)}
              onPause={pause}
              onFontSaved={() => setFontsVersion((v) => v + 1)}
            />
            {hand && <CameraHand width={width} height={height} videoRef={videoRef} layers={layers} options={project.options || {}} onOptions={updateOptions} onPause={pause} onDone={() => setHand(false)} />}
            </>
          ) : null}
          onVideoError={repairPlate}
          fps={project.fps || 30}
          onTimeUpdate={setCurrentTime}
          onLoadedMetadata={(dur) => setDuration(clientDuration || dur || project.duration || 0)}
          onTogglePlay={() => setIsPlaying(!isPlaying)}
          onSeek={setCurrentTime}
          onVolumeChange={setVolume}
          onToggleMute={() => setIsMuted(!isMuted)}
          onPlaybackRateChange={setPlaybackRate}
          onSplitCaption={handleSplitCaption}
          onTrimStart={handleTrimStart}
          onTrimEnd={handleTrimEnd}
          onOpenShortcuts={() => setShowShortcutsModal(true)}
          selectedId={selectedCaptionId}
          onPick={(id) => { setInsertId(null); setSelectedCaptionId(id); }}
          clockRef={clockRef}
          skips={pending.skips}
          levels={mainLevels}
          project={project}
          pictures={isClient ? NO_CAPTIONS : project.pictures || NO_CAPTIONS}
          picture={insertId}
          onPicture={pickInsert}
          onPictureChange={changeInsert}
          sounds={sounds}
          busy={busyWith || (picturesBehind && rotoJob ? { text: 'Cutting out the person', progress: rotoJob.progress } : null)}
          onWord={handleWord}
          onEmphasize={handleEmphasize}
          onUpdateStyle={(key, val, id = null) => changeStyle({ [key]: val }, id)}
          onUpdateStyleBatch={(updates, id = null) => changeStyle(updates, id)}
          clipLook={clipLook}
        />

        {/* Small screens: what is shown below the video */}
        <nav className="lg:hidden order-1 shrink-0 grid grid-cols-3 gap-1.5 p-1.5 bg-slate-900 border-y border-slate-700" aria-label="Tools">
          {[['cut', isClient ? 'Cut' : 'Cut and captions'], ['style', isClient ? 'Titles' : 'Style'], ['timeline', 'Timeline']].map(([id, label]) => (
            <button key={id} aria-pressed={sheet === id} onClick={() => setSheet(id)}
              className={`h-10 rounded-xl text-sm font-bold cursor-pointer ${sheet === id ? 'bg-emerald-400 text-slate-950' : 'bg-slate-800 text-slate-200'}`}>{label}</button>
          ))}
        </nav>

        {/* Right Column: Style & Template Inspector */}
        <div className={`studio-side lg:contents max-lg:order-2 max-lg:flex-1 max-lg:min-h-0 ${sheet === 'style' ? '' : 'hidden'}`}>
        {isClient ? (
          <ClientPanelStill
            project={project}
            plan={project.plan || []}
            options={project.options || {}}
            times={layers?.elements || []}
            moments={layers?.moments || []}
            hand={hand}
            onHand={(on) => { setHand(on); if (on) { setSelectedElement(null); pause(); } }}
            selected={selectedElement}
            onSelect={setSelectedElement}
            also={alsoElements}
            onChoose={chooseElements}
            onMoveWords={handleMoveTitleWords}
            onElement={updateElement}
            onFontSaved={() => setFontsVersion((v) => v + 1)}
            onAddMedia={() => { setIsPlaying(false); setAdding({ time: nowAt(), replace: null }); }}
            onPlan={(plan) => setProject((p) => ({ ...p, plan }))}
            onOptions={(options) => setProject((p) => ({ ...p, options }))}
            onSeek={(t) => { if (t !== undefined) { setIsPlaying(false); setCurrentTime(t); } return currentTime; }}
          />
        ) : (
        <StyleInspectorStill
          styleConfig={shownStyle}
          scope={styled ? { text: styled.translated_text, one: oneText, own: Boolean(styled.style) } : null}
          onScope={(one) => setScopeOf({ id: styled.id, one })}
          onSameStyle={() => { setProject((p) => ({ ...p, captions: p.captions.map((c) => { if (c.id !== styled.id) return c; const { style: _, ...rest } = c; return rest; }) })); setScopeOf({ id: styled.id, one: false }); }}
          onUpdateStyle={(key, val) => changeStyle({ [key]: val })}
          onUpdateStyleBatch={(updates) => changeStyle(updates)}
          onApplyTemplate={applyTemplate}
          onAutoHighlightAll={handleAutoHighlightAll}
          onAutoSplitLong={handleAutoSplitLong}
          onRegroup={handleRegroup}
          regrouping={regrouping}
          onUppercaseAll={handleUppercaseAll}
          roto={{
            count: project.captions.filter((c) => c.behind).length,
            ready: matteReady,
            busy: rotoJob,
            notice: matte?.notice,
            onPick: () => setBehind(pickHeroLines(project.captions)),
            onClear: () => setBehind(project.captions.map((c) => ({ ...c, behind: false }))),
            onBuild: handleBuildRoto,
          }}
        />
        )}
        </div>
      </div>

      {/* Bottom Panel: Multi-Track Timeline */}
      <div className={sheet === 'timeline' ? '' : 'max-lg:hidden'}>
      <Timeline
        key={project.job_id}
        project={project}
        items={timelineItems}
        titles={isClient}
        duration={duration}
        currentTime={currentTime}
        isPlaying={isPlaying}
        clockRef={clockRef}
        videoUrl={isClient ? plate?.url : project.video_url}
        selected={insertId ?? (isClient ? selectedElement?.split('/')[0] ?? null : selectedCaptionId)}
        onSelect={(id) => { setClip(null); if (id !== null && ['sound', 'media'].includes(kindOf(id))) { pickInsert(id); return; } setInsertId(null); if (isClient) setSelectedElement(id); else setSelectedCaptionId(id); }}
        insert={insert}
        busy={Boolean(busyWith)}
        onAddMedia={(target) => { setIsPlaying(false); setAdding({ time: nowAt(), replace: null, target }); }}
        onTreat={handleTreat}
        onClipPreview={setClipLook}
        onJoin={handleJoin}
        onLift={handleLift}
        onToMain={handleToMain}
        onAddToLine={(at) => { setIsPlaying(false); setAdding({ time: at ?? nowAt(), replace: null, line: true, end: at === null }); }}
        onMoveClip={handleMoveClip}
        onClipCaptions={handleClipCaptions}
        waits={!quick}
        onAddAudio={handleAddAudio}
        onVoice={handleVoice}
        onJoins={handleJoins}
        onMoves={handleMoves}
        onPlay={(t) => { setCurrentTime(t); setIsPlaying(true); }}
        onFiles={handleFiles}
        onInsert={(values) => changeInsert(chosenInsert, values)}
        onReplace={() => setAdding({ time: nowAt(), replace: chosenInsert })}
        onCaptions={handleCaptionsFrom}
        clip={clip}
        onClip={(c) => { setClip(c); if (c) { setInsertId(null); setSelectedElement(null); setSelectedCaptionId(null); } }}
        onSeek={setCurrentTime}
        onPause={pause}
        onMove={handleMoveBlocks}
        onText={handleBlockText}
        onAddText={handleAddText}
        onLines={(kind, n) => setVideo(kind === 'text' ? { lines: Math.max(1, n) } : { rows: { ...project.rows, [kind]: Math.max(0, n) } })}
        onSplit={handleSplitCaption}
        onTrimHere={handleTrimHere}
        onDuplicate={handleDuplicateBlock}
        onCopy={handleCopy}
        onPaste={handlePaste}
        onCut={cutAt}
        snip={snip}
        many={manyChosen}
        onShortcuts={() => setShowShortcutsModal(true)}
        onDelete={handleDeleteBlocks}
        onVideo={setVideo}
        onToggleClip={toggleClipOf}
        onApply={handleApplyCuts}
        onDiscard={() => setVideo({ clips: discarded(project) })}
      />
      </div>

      {voice && (
        <VoiceRecorder start={voice.time} name={voiceName} isPlaying={isPlaying}
          onRoll={() => { setIsMuted(true); setCurrentTime(voice.time); setIsPlaying(true); }}
          onHalt={() => { setIsPlaying(false); setIsMuted(voice.muted); setCurrentTime(voice.time); }}
          onUse={(file) => putAudio(file, voice.time, 0, 1)}
          onClose={() => setVoice(null)} />
      )}

      {adding && (
        <AddMedia project={project} time={adding.time} spoken={spokenAt(adding.time)} replacing={Boolean(adding.replace)} line={Boolean(adding.line)} target={adding.target ? `${adding.target.kind === 'video' ? 'Video' : 'Overlay'} ${adding.target.line + (adding.target.kind === 'video' ? 2 : 1)}` : ''} place={adding.line ? (adding.end ? 'end' : 'here') : adding.target?.kind === 'video' ? 'full' : insert && adding.replace ? placeOf(insert.e) : isClient ? 'band' : 'front'} onAdd={handleAdded} onClose={() => setAdding(null)} />
      )}

      {clientJob && !cutJob && (clientJob.stage === 'Repairing the preview' || plate?.key.split('|')[1] !== plateKey.split('|')[1]) && (
        <div className="fixed inset-0 bg-slate-950/70 z-50 flex items-center justify-center p-4">
          <div className="panel-3d rounded-[28px] p-4 w-full max-w-lg">
            <ProgressCard title={`Opening the ${project.clientName} edit`} stage={clientJob.stage} progress={clientJob.progress} compact />
          </div>
        </div>
      )}

      {cutJob?.light && (
        <div className="fixed inset-0 z-50 cursor-progress flex items-end justify-center pb-40" role="status">
          <p className="flex items-center gap-2.5 px-4 py-2.5 rounded-full bg-slate-950/95 border border-marigold/70 text-sm font-bold text-slate-50 shadow-2xl"><span className="w-4 h-4 rounded-full border-2 border-marigold border-t-transparent animate-spin" />Updating the video</p>
        </div>
      )}
      {cutJob && !cutJob.light && (
        <div className="fixed inset-0 bg-slate-950/70 z-50 flex items-center justify-center p-4">
          <div className="panel-3d rounded-[28px] p-4 w-full max-w-lg">
            <ProgressCard title={cutJob.title || 'Updating the video'} stage={cutJob.stage} progress={cutJob.progress} compact />
          </div>
        </div>
      )}

      {said && <p role="status" className="fixed left-1/2 -translate-x-1/2 bottom-48 z-[60] px-4 py-2 rounded-full bg-slate-950/90 border border-slate-600 text-sm font-bold text-slate-50 pointer-events-none">{said.text}</p>}

      {/* Keyboard Shortcuts Modal */}
      {showShortcutsModal && <Shortcuts onClose={() => setShowShortcutsModal(false)} />}

      {/* Futuristic Export Rendering Progress Overlay */}
      {isExportingVideo && (
        <RenderingProgressModal
          isDifferenceMode={styleConfig.mixBlendMode === 'difference' || styleConfig.renderer === 'negative'}
          resolution={exportedResolution}
          stage={exportJob.stage}
          progress={exportJob.progress}
          onCancel={() => exporting.current?.abort()}
        />
      )}

      {/* Export finished */}
      {exportedVideoUrl && (
        <div className="fixed inset-0 bg-slate-950/85 z-50 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Your export is ready">
          <div className="panel-3d rounded-[28px] p-4 sm:p-5 max-w-lg w-full text-center rise-in">
            <div className="relative h-56 rounded-3xl overflow-hidden bg-[radial-gradient(80%_110%_at_50%_10%,#123b38,#120a0f_72%)]">
              <FilmScene mood="done" progress={1} energy={0.25} playSize={1.25} onPop={() => {}} className="absolute inset-0" />
            </div>
            <h3 className="mt-4 font-display text-2xl font-black text-slate-50">Your reel is ready</h3>
            <p className="mt-1.5 text-sm text-slate-300">
              {projectName}, {exportedResolution === 'original' || exportedResolution === 'full' ? 'in full quality' : `in ${exportedResolution}`}. Save it now, then it is yours.
            </p>
            <div className="flex gap-3 mt-5">
              <a href={exportedVideoUrl} download className="btn-film flex-1 py-3 rounded-2xl text-base font-black">Download MP4 Video</a>
              <button onClick={() => setExportedVideoUrl(null)} className="px-5 py-3 bg-slate-800 hover:bg-slate-700 border border-slate-600 text-slate-100 font-bold rounded-2xl text-sm cursor-pointer">Close</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/** The client's titles and pictures as blocks for the timeline. Times given by hand count at once, before the server has answered. */
function clientTrack(plan = [], elements = [], duration = 0) {
  return (plan || []).flatMap((e) => {
    const t = elements.find((x) => x.id === e.id);
    if (e.enabled === false || (!t && (e.t0 == null || e.t1 == null))) return [];
    const start = e.t0 ?? t.start;
    const end = Math.min(Math.max(e.t1 ?? t.end, start + 0.3), duration || Infinity);
    if (end <= start) return [];
    const fields = ['media', 'follow'].includes(e.type) ? [] : linesOf(e).map((key) => ({ key, value: textOf(e, key) }));
    const names = { media: 'Picture', follow: 'Follow button', bye: 'Goodbye' };
    return [{ id: e.id, start, end, line: e.line || 0, fields, kind: e.type !== 'media' ? 'text' : e.track === 'video' ? 'video' : 'media', peaks: e.sound ? e.peaks : null, from: e.c0 || 0, seconds: e.seconds, tone: e.type === 'media' ? 'picture' : e.type === 'follow' || e.type === 'bye' ? 'extra' : 'text',
      text: e.query || fields.map((f) => f.value).filter(Boolean).join(' ') || names[e.type] || 'Title', rest: Math.min(start + 0.6, (start + end) / 2) }]; // `rest`: past its entrance, so it can be taken hold of
  });
}

const clampTo = (v, a, b) => Math.min(b, Math.max(a, v));
const roundThree = (v) => Math.round(v * 1000) / 1000;

function roundTwo(val) {
  return Math.round(val * 100) / 100;
}
