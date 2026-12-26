/**
 * SUBLYX — Studio Editor Main Application
 * AI Video Captioning, Translation & Studio Editor
 */

import { useState, useEffect, useMemo, useRef } from 'react';
import UploadScreen from './components/UploadScreen';
import EditorHeader from './components/EditorHeader';
import CaptionsPanel from './components/CaptionsPanel';
import RoughCutPanel, { DEFAULT_CUT_OPTIONS } from './components/RoughCutPanel';
import VideoPreview from './components/VideoPreview';
import Timeline from './components/Timeline';
import StyleInspector from './components/StyleInspector';
import RenderingProgressModal from './components/RenderingProgressModal';
import { TEMPLATE_PRESETS, cleanWord, templateToStyle } from './lib/captionStyle';
import { apiFetch, postJson, resolveMediaUrl, runJob, saveBlob } from './lib/api';
import { editedDuration, keepRanges, mergeCuts, retimeWords, visibleCaptions } from './lib/roughCut';
import './App.css';

const DEFAULT_STYLE = { ...templateToStyle(TEMPLATE_PRESETS[0]), templateId: TEMPLATE_PRESETS[0].id };

export default function App() {
  // ── Session Persistence: restore from sessionStorage on mount ──
  const [project, setProject] = useState(() => {
    try {
      const saved = sessionStorage.getItem('reelix_project') || sessionStorage.getItem('sublyx_project');
      if (!saved) return null;
      const parsed = JSON.parse(saved);
      if (parsed && Array.isArray(parsed.captions) && parsed.captions.length > 0) {
        // Blob URLs die with the page; after a reload play the server's copy.
        if (parsed.video_url?.startsWith('blob:')) parsed.video_url = resolveMediaUrl(parsed.server_video_url || '');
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
    return sessionStorage.getItem('reelix_projectName') || sessionStorage.getItem('sublyx_projectName') || 'NEUBIES EDIT 2';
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
      return saved ? parseFloat(saved) : 0;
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
  const [selectedWord, setSelectedWord] = useState(null); // { captionId, wordIndex, wordText }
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
      }
    } catch (e) {
      console.warn('Session persistence notice:', e);
    }
  }, [project]);

  // Upload Processing & Export States
  const [isProcessingUpload, setIsProcessingUpload] = useState(false);
  const [uploadStage, setUploadStage] = useState('');
  const [uploadPercent, setUploadPercent] = useState(0);
  const [uploadError, setUploadError] = useState(null);
  const [isExportingVideo, setIsExportingVideo] = useState(false);
  const [exportedVideoUrl, setExportedVideoUrl] = useState(null);
  const [exportJob, setExportJob] = useState({ percent: 0, stage: '' });

  // Rough cut
  const [leftTab, setLeftTab] = useState('captions');
  const [cutOptions, setCutOptions] = useState(DEFAULT_CUT_OPTIONS);
  const [cutStatus, setCutStatus] = useState({ busy: false, error: '' });
  const [isTranslating, setIsTranslating] = useState(false);
  const recutTimer = useRef(null);
  const recutSeq = useRef(0);
  const cuts = useMemo(() => project?.cuts || [], [project?.cuts]);
  const fps = project?.fps || 30;
  const keeps = useMemo(() => keepRanges(cuts, duration, fps), [cuts, duration, fps]);
  // What the viewer sees: captions without the words that were cut.
  const shownCaptions = useMemo(() => visibleCaptions(project?.captions || [], cuts), [project?.captions, cuts]);

  // Playback Rate / Speed
  const [playbackRate, setPlaybackRate] = useState(1);
  const [showShortcutsModal, setShowShortcutsModal] = useState(false);

  // Undo / Redo History Stack
  const [history, setHistory] = useState([]);
  const [historyIdx, setHistoryIdx] = useState(-1);

  // Save & Auto-Save Project States
  const [autoSaveEnabled, setAutoSaveEnabled] = useState(true);
  const [saveStatus, setSaveStatus] = useState('idle');
  const [lastSavedTime, setLastSavedTime] = useState(null);

  // Save Project to Supabase Cloud & Local Storage
  const handleSaveProject = async (isAuto = false) => {
    if (!project) return;
    setSaveStatus('saving');
    try {
      const payload = {
        name: projectName,
        video_filename: project.video_filename || '',
        duration: duration || project.duration || 0,
        captions: project.captions || [],
        style_config: styleConfig,
      };

      // Persist to local backup
      localStorage.setItem('sublyx_saved_project', JSON.stringify({ ...project, ...payload }));

      const res = await apiFetch('/api/supabase/save-project', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          project_id: project.id || 'project_1',
          project_data: payload,
        }),
      });
      const data = await res.json();
      setSaveStatus('saved');
      setLastSavedTime(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));

      if (!isAuto) {
        if (data.saved) {
          alert('☁️ Project saved successfully to Supabase Cloud!');
        } else {
          alert('💾 Project saved locally as backup!');
        }
      }
    } catch (err) {
      console.error('Save project error:', err);
      setSaveStatus('error');
    }
  };

  // Debounced Auto-Save Effect (triggers 2.5s after editing captions or styles)
  useEffect(() => {
    if (!project || !autoSaveEnabled) return;
    const timer = setTimeout(() => {
      handleSaveProject(true);
    }, 2500);
    return () => clearTimeout(timer);
  }, [project?.captions, styleConfig, projectName, autoSaveEnabled]);


  // Save State Snapshot to History
  const pushHistory = (newCaptions, newCuts = project?.cuts || []) => {
    const updatedHistory = history.slice(0, historyIdx + 1);
    updatedHistory.push(JSON.stringify({ captions: newCaptions, cuts: newCuts }));
    setHistory(updatedHistory);
    setHistoryIdx(updatedHistory.length - 1);
  };

  // Keyboard Shortcuts (Tab for play/pause, Space, C/S for split, [ ] for trim, J/L seek, Ctrl+Z/Y)
  useEffect(() => {
    const handleKeyDown = (e) => {
      const isInput = e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA';

      // Tab or Space for Play/Pause
      if (e.code === 'Tab' || (e.code === 'Space' && !isInput)) {
        e.preventDefault();
        setIsPlaying((prev) => !prev);
        return;
      }

      if (isInput) return;

      if (e.code === 'KeyK') {
        e.preventDefault();
        setIsPlaying((prev) => !prev);
      } else if (e.code === 'KeyJ' || e.code === 'ArrowLeft') {
        e.preventDefault();
        const step = e.shiftKey ? 3 : 1;
        setCurrentTime((prev) => Math.max(0, prev - step));
      } else if (e.code === 'KeyL' || e.code === 'ArrowRight') {
        e.preventDefault();
        const step = e.shiftKey ? 3 : 1;
        setCurrentTime((prev) => Math.min(duration, prev + step));
      } else if (e.code === 'KeyC' || e.code === 'KeyS') {
        e.preventDefault();
        handleSplitCaption();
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
      } else if (e.ctrlKey && e.key === 'z') {
        e.preventDefault();
        handleUndo();
      } else if (e.ctrlKey && e.key === 'y') {
        e.preventDefault();
        handleRedo();
      } else if (e.code === 'Delete' || e.code === 'Backspace') {
        if (selectedCaptionId) {
          e.preventDefault();
          handleDeleteCaptionLine(selectedCaptionId);
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [historyIdx, history, currentTime, duration, selectedCaptionId, project]);

  // Handle Video File Upload to Backend API
  const handleUploadStart = async (file, spokenLang, targetLang, vocabulary) => {
    setIsProcessingUpload(true);
    setUploadError(null);
    setUploadPercent(0);
    setUploadStage('Uploading video');

    try {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('spoken_language', spokenLang);
      formData.append('target_language', targetLang);
      formData.append('vocabulary', vocabulary || '');
      formData.append('cut_options', JSON.stringify(DEFAULT_CUT_OPTIONS));

      let data;
      try {
        data = await runJob('/api/process-video', { body: formData }, (job) => {
          setUploadPercent(job.percent);
          setUploadStage(job.stage);
        });
      } catch (err) {
        if (err.status === 405 || err instanceof TypeError) {
          throw new Error(
            'Could not reach the Python backend. Start it with run-backend.bat, or set its address in Backend Settings.',
            { cause: err }
          );
        }
        throw err;
      }
      setCutOptions(DEFAULT_CUT_OPTIONS);

      const rawCaptions = Array.isArray(data?.captions) ? data.captions : [];
      const sanitizedCaptions = rawCaptions.map((c, idx) => ({
        id: c?.id ?? idx + 1,
        start: typeof c?.start === 'number' ? c.start : 0,
        end: typeof c?.end === 'number' ? c.end : 0,
        source_text: typeof c?.source_text === 'string' ? c.source_text : '',
        translated_text: typeof c?.translated_text === 'string' ? c.translated_text : (c?.text || ''),
        keywords: Array.isArray(c?.keywords) ? c.keywords.filter((k) => typeof k === 'string') : [],
        words: Array.isArray(c?.words) ? c.words : [],
        estimated: !!c?.estimated,
      }));

      let localBlobUrl = '';
      try {
        if (file instanceof Blob || file instanceof File) {
          localBlobUrl = URL.createObjectURL(file);
        }
      } catch (e) {
        console.warn('Could not create local blob URL:', e);
      }

      const sanitizedProject = {
        ...data,
        video_url: localBlobUrl || resolveMediaUrl(data?.video_url || ''),
        server_video_url: data?.video_url || '',
        video_filename: data?.video_filename || file.name,
        duration: typeof data?.duration === 'number' ? data.duration : 0,
        captions: sanitizedCaptions,
        cuts: Array.isArray(data?.cuts) ? data.cuts : [],
      };

      setLeftTab('captions');
      setProject(sanitizedProject);
      setDuration(sanitizedProject.duration || 0);
      setProjectName(file.name.replace(/\.[^/.]+$/, '') + ' - EDIT');
      setHistory([JSON.stringify({ captions: sanitizedCaptions, cuts: sanitizedProject.cuts })]);
      setHistoryIdx(0);

      if (sanitizedCaptions.length > 0) {
        setSelectedCaptionId(sanitizedCaptions[0].id);
      }
    } catch (err) {
      console.error('Upload & caption processing error:', err);
      setUploadError(err.message || 'Video processing failed.');
    } finally {
      setIsProcessingUpload(false);
    }
  };

  // Edited words keep their spoken timings, so karaoke and cuts stay in sync.
  const handleUpdateCaptionText = (id, newText) => {
    if (!project) return;
    const updatedCaptions = project.captions.map((c) =>
      c.id === id ? { ...c, translated_text: newText, ...retimeWords(c, newText) } : c);
    setProject({ ...project, captions: updatedCaptions });
    pushHistory(updatedCaptions);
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
    pushHistory(updated);
  };

  // Split / Cut Caption at current playhead time
  const handleSplitCaption = () => {
    if (!project || !project.captions.length) return;
    const targetCap =
      project.captions.find((c) => currentTime > c.start && currentTime < c.end) ||
      project.captions.find((c) => c.id === selectedCaptionId);

    if (!targetCap || currentTime <= targetCap.start || currentTime >= targetCap.end) return;

    const splitTime = roundTwo(currentTime);
    const words = (targetCap.translated_text || '').split(/\s+/).filter(Boolean);
    const totalDuration = targetCap.end - targetCap.start;
    const ratio = totalDuration > 0 ? (splitTime - targetCap.start) / totalDuration : 0.5;
    const spoken = targetCap.words?.length === words.length
      ? targetCap.words.filter((w) => (w.start + w.end) / 2 < splitTime).length
      : Math.round(words.length * ratio);
    const splitIndex = Math.max(1, Math.min(words.length - 1, spoken));

    const text1 = words.slice(0, splitIndex).join(' ') || targetCap.translated_text;
    const text2 = words.slice(splitIndex).join(' ') || '...';

    const timed = targetCap.words?.length === words.length ? targetCap.words : [];
    const cap1 = {
      ...targetCap,
      end: splitTime,
      translated_text: text1,
      words: timed.slice(0, splitIndex),
    };

    const cap2 = {
      id: Math.max(...project.captions.map((c) => c.id), 0) + 1,
      start: splitTime,
      end: targetCap.end,
      source_text: '',
      translated_text: text2,
      keywords: targetCap.keywords || [],
      words: timed.slice(splitIndex),
      estimated: targetCap.estimated,
      roto: targetCap.roto,
    };

    const newCaps = [];
    for (const c of project.captions) {
      if (c.id === targetCap.id) {
        newCaps.push(cap1, cap2);
      } else {
        newCaps.push(c);
      }
    }

    const sorted = newCaps
      .sort((a, b) => a.start - b.start)
      .map((c, i) => ({ ...c, id: i + 1 }));

    setProject({ ...project, captions: sorted });
    setSelectedCaptionId(cap2.id);
    pushHistory(sorted);
  };

  // Trim Start to current playhead
  const handleTrimStart = () => {
    if (!project) return;
    const targetId = selectedCaptionId || currentCaption?.id;
    if (!targetId) return;
    const updated = project.captions.map((c) => {
      if (c.id === targetId && currentTime < c.end) {
        return { ...c, start: roundTwo(currentTime) };
      }
      return c;
    });
    setProject({ ...project, captions: updated });
    pushHistory(updated);
  };

  // Trim End to current playhead
  const handleTrimEnd = () => {
    if (!project) return;
    const targetId = selectedCaptionId || currentCaption?.id;
    if (!targetId) return;
    const updated = project.captions.map((c) => {
      if (c.id === targetId && currentTime > c.start) {
        return { ...c, end: roundTwo(currentTime) };
      }
      return c;
    });
    setProject({ ...project, captions: updated });
    pushHistory(updated);
  };

  // Toggle Keyword Highlight on Word Click
  const handleToggleKeyword = (id, word) => {
    if (!project) return;
    const clean = cleanWord(word);
    const updatedCaptions = project.captions.map((c) => {
      if (c.id !== id) return c;
      const currentKeywords = c.keywords || [];
      const newKws = currentKeywords.some((k) => cleanWord(k) === clean)
        ? currentKeywords.filter((k) => cleanWord(k) !== clean)
        : [...currentKeywords, clean];
      return { ...c, keywords: newKws };
    });
    setProject({ ...project, captions: updatedCaptions });
    pushHistory(updatedCaptions);
  };

  // Move selected word and its group (before/after) to previous or next caption line
  const handleMoveWord = (captionId, wordIndex, direction) => {
    if (!project || !project.captions.length) return;

    const currIdx = project.captions.findIndex((c) => c.id === captionId);
    if (currIdx === -1) return;

    const targetIdx = direction === 'previous' ? currIdx - 1 : currIdx + 1;
    if (targetIdx < 0 || targetIdx >= project.captions.length) return;

    const currentCap = project.captions[currIdx];
    const targetCap = project.captions[targetIdx];

    const currentWords = (currentCap.translated_text || '').trim().split(/\s+/).filter(Boolean);
    if (wordIndex < 0 || wordIndex >= currentWords.length) return;

    const wordToMove = currentWords[wordIndex];
    let movedWords = [];
    let newCurrentWords = [];
    let newTargetWords = [];
    let newWordIndex = 0;

    const targetWords = (targetCap.translated_text || '').trim().split(/\s+/).filter(Boolean);

    if (direction === 'previous') {
      // Move selected word AND every word before it in current caption
      movedWords = currentWords.slice(0, wordIndex + 1);
      newCurrentWords = currentWords.slice(wordIndex + 1);
      newTargetWords = [...targetWords, ...movedWords];
      newWordIndex = targetWords.length + wordIndex;
    } else {
      // Move selected word AND every word after it in current caption
      movedWords = currentWords.slice(wordIndex);
      newCurrentWords = currentWords.slice(0, wordIndex);
      newTargetWords = [...movedWords, ...targetWords];
      newWordIndex = 0;
    }

    const newCurrentText = newCurrentWords.join(' ');
    const newTargetText = newTargetWords.join(' ');

    // Move word timing objects if available
    let newCurrentWordObjs = Array.isArray(currentCap.words) ? [...currentCap.words] : [];
    let newTargetWordObjs = Array.isArray(targetCap.words) ? [...targetCap.words] : [];

    if (newCurrentWordObjs.length > 0) {
      if (direction === 'previous') {
        const movedWordObjs = newCurrentWordObjs.slice(0, wordIndex + 1);
        newCurrentWordObjs = newCurrentWordObjs.slice(wordIndex + 1);
        newTargetWordObjs = [...newTargetWordObjs, ...movedWordObjs];
      } else {
        const movedWordObjs = newCurrentWordObjs.slice(wordIndex);
        newCurrentWordObjs = newCurrentWordObjs.slice(0, wordIndex);
        newTargetWordObjs = [...movedWordObjs, ...newTargetWordObjs];
      }
    }

    // Update captions array
    let updatedCaptions = project.captions.map((c, i) => {
      if (i === currIdx) {
        return {
          ...c,
          ...spanOf(newCurrentWordObjs, newCurrentWords.length, c),
          translated_text: newCurrentText,
          words: newCurrentWordObjs,
        };
      }
      if (i === targetIdx) {
        return {
          ...c,
          ...spanOf(newTargetWordObjs, newTargetWords.length, c),
          translated_text: newTargetText,
          words: newTargetWordObjs,
        };
      }
      return c;
    });

    // Remove current caption if it became empty
    if (newCurrentWords.length === 0) {
      updatedCaptions = updatedCaptions.filter((_, i) => i !== currIdx);
    }

    // Re-index caption IDs cleanly
    const reindexed = updatedCaptions.map((c, i) => ({ ...c, id: i + 1 }));

    // Find destination caption object & ID
    const destinationCap = reindexed.find((c) => c.translated_text === newTargetText) || reindexed[Math.min(targetIdx, reindexed.length - 1)];
    const destinationId = destinationCap ? destinationCap.id : targetCap.id;

    setProject({ ...project, captions: reindexed });
    setSelectedCaptionId(destinationId);
    setSelectedWord({ captionId: destinationId, wordIndex: newWordIndex, wordText: wordToMove });
    pushHistory(reindexed);
  };


  // Add Caption Line at current time or end
  const handleAddCaptionLine = () => {
    if (!project) return;
    const newId = project.captions.length + 1;
    const newStart = roundTwo(currentTime || 0);
    const newEnd = roundTwo(newStart + 1.8);

    const newCap = {
      id: newId,
      start: newStart,
      end: newEnd,
      source_text: 'New line',
      translated_text: 'New subtitle',
      keywords: ['subtitle'],
      words: [],
    };

    const updatedCaptions = [...project.captions, newCap].sort((a, b) => a.start - b.start);
    const indexed = updatedCaptions.map((c, i) => ({ ...c, id: i + 1 }));
    setProject({ ...project, captions: indexed });
    setSelectedCaptionId(newId);
    pushHistory(indexed);
  };

  // Delete Caption Line
  const handleDeleteCaptionLine = (id) => {
    if (!project) return;
    const updatedCaptions = project.captions
      .filter((c) => c.id !== id)
      .map((c, i) => ({ ...c, id: i + 1 }));
    setProject({ ...project, captions: updatedCaptions });
    pushHistory(updatedCaptions);
  };

  // AI Magic: Auto-Highlight Viral Keywords on All Captions
  const handleAutoHighlightAll = () => {
    if (!project) return;
    const updated = project.captions.map((c) => {
      const words = (c.translated_text || '').split(/\s+/).map(cleanWord).filter(Boolean);
      if (!words.length) return c;
      const longest = words.reduce((a, b) => (a.length >= b.length ? a : b), words[0]);
      return { ...c, keywords: [longest] };
    });
    setProject({ ...project, captions: updated });
    pushHistory(updated);
  };

  // AI Magic: Auto-Split Long Lines (> 3 words) into snappy Reels
  const handleAutoSplitLong = () => {
    if (!project) return;
    const newCaptions = [];
    for (const c of project.captions) {
      const words = (c.translated_text || '').split(/\s+/).filter(Boolean);
      if (words.length > 3) {
        const mid = Math.ceil(words.length / 2);
        const timed = c.words?.length === words.length ? c.words : [];
        const midTime = timed.length ? timed[mid].start : roundTwo((c.start + c.end) / 2);
        newCaptions.push({
          ...c,
          end: midTime,
          words: timed.slice(0, mid),
          translated_text: words.slice(0, mid).join(' '),
        });
        newCaptions.push({
          id: c.id + 1000,
          start: midTime,
          end: c.end,
          source_text: '',
          translated_text: words.slice(mid).join(' '),
          keywords: c.keywords || [],
          words: timed.slice(mid),
          estimated: c.estimated,
          roto: c.roto,
        });
      } else {
        newCaptions.push(c);
      }
    }
    const indexed = newCaptions
      .sort((a, b) => a.start - b.start)
      .map((c, i) => ({ ...c, id: i + 1 }));
    setProject({ ...project, captions: indexed });
    pushHistory(indexed);
  };

  // AI Magic: Make All Text UPPERCASE
  const handleUppercaseAll = () => {
    if (!project) return;
    const updated = project.captions.map((c) => ({
      ...c,
      translated_text: (c.translated_text || '').toUpperCase(),
      words: (c.words || []).map((w) => ({ ...w, word: (w.word || '').toUpperCase() })),
    }));
    setProject({ ...project, captions: updated });
    pushHistory(updated);
  };

  // Undo / Redo Actions
  const handleUndo = () => {
    if (historyIdx > 0) {
      setProject({ ...project, ...JSON.parse(history[historyIdx - 1]) });
      setHistoryIdx(historyIdx - 1);
    }
  };

  const handleRedo = () => {
    if (historyIdx < history.length - 1) {
      setProject({ ...project, ...JSON.parse(history[historyIdx + 1]) });
      setHistoryIdx(historyIdx + 1);
    }
  };

  // Export SRT Subtitle File
  const handleExportSrt = async () => {
    if (!project) return;
    try {
      const res = await postJson('/api/export-srt', { captions: project.captions, cuts, duration, fps });
      saveBlob(await res.blob(), `${projectName}.srt`);
    } catch (err) {
      alert(`Could not export the SRT file. ${err.message}`);
    }
  };

  // Export Captioned Video MP4 with Resolution
  const [exportedResolution, setExportedResolution] = useState('original');
  const handleExportVideo = async (resolution = 'original') => {
    if (!project) return;
    const overlay = resolution === 'overlay';
    setIsExportingVideo(true);
    setExportedVideoUrl(null);
    setExportedResolution(resolution);
    setExportJob({ percent: 0, stage: 'Starting' });

    try {
      const data = await runJob(overlay ? '/api/export-overlay' : '/api/export-video', {
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          video_url: project.server_video_url || project.video_url,
          captions: project.captions,
          style: styleConfig,
          cuts,
          resolution: overlay ? 'original' : resolution,
        }),
      }, setExportJob);
      setExportedVideoUrl(resolveMediaUrl(data.export_url));
    } catch (err) {
      alert(err.message || 'Video export failed.');
    } finally {
      setIsExportingVideo(false);
    }
  };

  const handleExportPremiere = async () => {
    try {
      const res = await postJson('/api/export-premiere', {
        video_url: project.server_video_url || project.video_url,
        filename: project.video_filename || project.filename || 'video.mp4',
        name: projectName,
        captions: project.captions,
        cuts,
      });
      saveBlob(await res.blob(), `${projectName} - Premiere.zip`);
    } catch (err) {
      alert(`Could not build the Premiere package. ${err.message}`);
    }
  };

  // ── Rough cut ──
  const updateCuts = (next) => {
    setProject((prev) => ({ ...prev, cuts: next }));
    pushHistory(project.captions, next);
  };

  const handleCutOptions = (options) => {
    setCutOptions(options);
    clearTimeout(recutTimer.current);
    const seq = ++recutSeq.current;
    recutTimer.current = setTimeout(async () => {
      setCutStatus({ busy: true, error: '' });
      try {
        const res = await postJson(`/api/projects/${project.id}/recut`, { options });
        const { cuts: fresh } = await res.json();
        if (seq !== recutSeq.current) return; // a newer setting is on its way
        setProject((prev) => ({ ...prev, cuts: mergeCuts(prev.cuts, fresh) }));
        setCutStatus({ busy: false, error: '' });
      } catch (err) {
        if (seq === recutSeq.current) setCutStatus({ busy: false, error: err.message });
      }
    }, 350);
  };

  // ── Caption language: each language keeps its own edits ──
  const handleChangeLanguage = async (language) => {
    if (!project || isTranslating || language === project.target_language) return;
    const saved = { ...project.captionsByLanguage, [project.target_language]: project.captions };
    const apply = (captions) => {
      setProject((prev) => ({ ...prev, captions, target_language: language, captionsByLanguage: saved }));
      setSelectedWord(null);
      setHistory([JSON.stringify({ captions, cuts })]); // undo never mixes two languages
      setHistoryIdx(0);
    };
    if (saved[language]) { apply(saved[language]); return; }
    setIsTranslating(true);
    try {
      const res = await postJson(`/api/projects/${project.id}/captions`, { target_language: language, cuts });
      const data = await res.json();
      apply(data.captions);
      setProject((prev) => ({ ...prev, notices: data.notices }));
    } catch (err) {
      alert(`Could not switch to ${language}. ${err.message}`);
    } finally {
      setIsTranslating(false);
    }
  };

  const handleToggleRoto = (id) => {
    const updated = project.captions.map((c) => (c.id === id ? { ...c, roto: !c.roto } : c));
    setProject({ ...project, captions: updated });
    pushHistory(updated);
    if (styleConfig.rotoMode !== 'picked') setStyleConfig((prev) => ({ ...prev, rotoMode: 'picked' }));
  };

  // Find active caption matching current video playback time
  const currentCaption = Array.isArray(project?.captions)
    ? project.captions.find(
        (c) => c && typeof c.start === 'number' && typeof c.end === 'number' && currentTime >= c.start && currentTime <= c.end
      )
    : null;

  // Render Upload Screen if no valid project is loaded
  if (!project || !Array.isArray(project.captions)) {
    return (
      <UploadScreen
        onUploadStart={handleUploadStart}
        isProcessing={isProcessingUpload}
        currentStage={uploadStage}
        percent={uploadPercent}
        error={uploadError}
      />
    );
  }

  return (
    <div className="h-screen w-screen flex flex-col bg-slate-950 text-slate-100 overflow-hidden font-['Satoshi']">
      {/* Top Header */}
      <EditorHeader
        projectName={projectName}
        onProjectNameChange={setProjectName}
        canUndo={historyIdx > 0}
        canRedo={historyIdx < history.length - 1}
        onUndo={handleUndo}
        onRedo={handleRedo}
        onExportSrt={handleExportSrt}
        onExportVideo={handleExportVideo}
        onExportPremiere={handleExportPremiere}
        isExportingVideo={isExportingVideo}
        onSaveProject={handleSaveProject}
        saveStatus={saveStatus}
        autoSaveEnabled={autoSaveEnabled}
        onToggleAutoSave={() => setAutoSaveEnabled((prev) => !prev)}
        lastSavedTime={lastSavedTime}
        onNewProject={() => {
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
          setHistory([]);
          setHistoryIdx(-1);
          setProjectName('NEUBIES EDIT 2');
        }}
      />

      {/* Main Studio 3-Column Workspace */}
      <div className="flex-1 flex overflow-hidden relative">
        {/* Left Column: Captions / Rough Cut */}
        <div className="w-80 sm:w-96 shrink-0 flex flex-col bg-slate-900 border-r border-slate-800 min-h-0">
          <div className="flex border-b border-slate-800" role="tablist">
            {[['captions', 'Captions'], ['cuts', `Rough Cut (${cuts.filter((c) => c.enabled !== false).length})`]].map(([id, label]) => (
              <button key={id} role="tab" aria-selected={leftTab === id} onClick={() => setLeftTab(id)}
                className={`flex-1 py-2.5 text-xs font-bold cursor-pointer border-b-2 ${leftTab === id ? 'border-emerald-400 text-emerald-400' : 'border-transparent text-slate-400 hover:text-slate-200'}`}>
                {label}
              </button>
            ))}
          </div>
          {project.notices?.length > 0 && (
            <div className="px-3 py-2 text-[11px] text-amber-200 bg-amber-500/10 border-b border-amber-500/20 flex gap-2">
              <span className="flex-1 break-words">{project.notices.join(' ')}</span>
              <button className="cursor-pointer text-amber-300" aria-label="Dismiss" onClick={() => setProject({ ...project, notices: [] })}>✕</button>
            </div>
          )}
          {leftTab === 'cuts' ? (
            <RoughCutPanel
              cuts={cuts}
              options={cutOptions}
              onOptionsChange={handleCutOptions}
              isUpdating={cutStatus.busy}
              error={cutStatus.error}
              duration={duration}
              newDuration={editedDuration(keeps, fps)}
              currentTime={currentTime}
              onToggleCut={(id) => updateCuts(cuts.map((c) => (c.id === id ? { ...c, enabled: c.enabled === false, touched: true } : c)))}
              onToggleKind={(kind, on) => updateCuts(cuts.map((c) => (c.kind === kind ? { ...c, enabled: on, touched: true } : c)))}
              onAddManualCut={(start, end) => updateCuts([...cuts, { start: roundTwo(start), end: roundTwo(end), kind: 'manual', enabled: true, reason: 'Cut by you', text: '' }]
                .sort((a, b) => a.start - b.start).map((c, i) => ({ ...c, id: i + 1 })))}
              onDeleteCut={(id) => updateCuts(cuts.filter((c) => c.id !== id))}
              onPreviewCut={(c) => { setCurrentTime(Math.max(0, c.start - 1)); setIsPlaying(true); }}
            />
          ) : (
        <CaptionsPanel
          captions={project.captions}
          cuts={cuts}
          language={project.target_language}
          onChangeLanguage={handleChangeLanguage}
          isTranslating={isTranslating}
          rotoMode={styleConfig.rotoMode || 'off'}
          onToggleRoto={handleToggleRoto}
          selectedCaptionId={selectedCaptionId}
          selectedWord={selectedWord}
          onSelectWord={setSelectedWord}
          onMoveWord={handleMoveWord}
          currentTime={currentTime}
          onSelectCaption={(id, start) => {
            setSelectedCaptionId(id);
            setCurrentTime(start);
          }}
          onUpdateCaptionText={handleUpdateCaptionText}
          onUpdateCaptionTiming={handleUpdateCaptionTiming}
          onAddCaptionLine={handleAddCaptionLine}
          onDeleteCaptionLine={handleDeleteCaptionLine}
          onToggleKeyword={handleToggleKeyword}
          onSplitCaption={handleSplitCaption}
          onTrimStart={handleTrimStart}
          onTrimEnd={handleTrimEnd}
        />
          )}
        </div>

        {/* Center Column: Video Player & Controls */}
        <VideoPreview
          videoUrl={project.video_url}
          currentTime={currentTime}
          duration={duration}
          isPlaying={isPlaying}
          playbackRate={playbackRate}
          volume={volume}
          isMuted={isMuted}
          styleConfig={styleConfig}
          captions={shownCaptions}
          keeps={keeps}
          fps={fps}
          onTimeUpdate={setCurrentTime}
          onLoadedMetadata={(dur) => setDuration(dur || project.duration || 0)}
          onTogglePlay={() => setIsPlaying(!isPlaying)}
          onSeek={setCurrentTime}
          onVolumeChange={setVolume}
          onToggleMute={() => setIsMuted(!isMuted)}
          onPlaybackRateChange={setPlaybackRate}
          onSplitCaption={handleSplitCaption}
          onTrimStart={handleTrimStart}
          onTrimEnd={handleTrimEnd}
          onOpenShortcuts={() => setShowShortcutsModal(true)}
          onUpdateStyle={(key, val) => setStyleConfig((prev) => ({ ...prev, [key]: val }))}
          onUpdateStyleBatch={(updates) => setStyleConfig((prev) => ({ ...prev, ...updates }))}
        />

        {/* Right Column: Style & Template Inspector */}
        <StyleInspector
          styleConfig={styleConfig}
          onUpdateStyle={(key, val) => setStyleConfig((prev) => ({ ...prev, [key]: val }))}
          onUpdateStyleBatch={(updates) => setStyleConfig((prev) => ({ ...prev, ...updates }))}
          onApplyTemplate={(tpl) => setStyleConfig((prev) => ({ ...prev, ...tpl }))}
          onAutoHighlightAll={handleAutoHighlightAll}
          onAutoSplitLong={handleAutoSplitLong}
          onUppercaseAll={handleUppercaseAll}
        />
      </div>

      {/* Bottom Panel: Multi-Track Timeline */}
      <Timeline
        captions={shownCaptions}
        cuts={cuts}
        waveform={project.waveform}
        currentTime={currentTime}
        duration={duration}
        selectedCaptionId={selectedCaptionId}
        onSelectCaption={(id, start) => {
          setSelectedCaptionId(id);
          setCurrentTime(start);
        }}
        onSeek={setCurrentTime}
        onSplitCaption={handleSplitCaption}
        onTrimStart={handleTrimStart}
        onTrimEnd={handleTrimEnd}
      />

      {/* Keyboard Shortcuts Modal */}
      {showShortcutsModal && (
        <div className="fixed inset-0 bg-slate-950/80 backdrop-blur-md z-50 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 max-w-lg w-full space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-base font-bold text-slate-100 flex items-center gap-2">
                <span>⌨️</span> Studio Keyboard Shortcuts
              </h3>
              <button
                onClick={() => setShowShortcutsModal(false)}
                className="text-slate-400 hover:text-slate-200 text-sm font-bold cursor-pointer"
              >
                ✕
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Play / Pause</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">Tab / Space</span>
              </div>
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Cut / Split at Playhead</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">C / S</span>
              </div>
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Trim Start to Playhead</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">[</span>
              </div>
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Trim End to Playhead</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">]</span>
              </div>
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Seek -1s / +1s</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">J / L or ← / →</span>
              </div>
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Seek -3s / +3s</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">Shift + ← / →</span>
              </div>
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Start from beginning / End</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">Home / End</span>
              </div>
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Resize caption text</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">Ctrl + Scroll</span>
              </div>
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Mute Audio</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">M</span>
              </div>
              <div className="flex items-center justify-between p-2 rounded bg-slate-800/60 border border-slate-700/50">
                <span className="text-slate-300">Undo / Redo</span>
                <span className="font-mono font-bold bg-slate-700 text-emerald-400 px-1.5 py-0.5 rounded">Ctrl + Z / Y</span>
              </div>
            </div>
            <button
              onClick={() => setShowShortcutsModal(false)}
              className="w-full py-2 bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold rounded-lg text-xs transition-all cursor-pointer"
            >
              Got it!
            </button>
          </div>
        </div>
      )}

      {/* Futuristic Export Rendering Progress Overlay */}
      {isExportingVideo && (
        <RenderingProgressModal
          isDifferenceMode={styleConfig.mixBlendMode === 'difference' || styleConfig.renderer === 'negative'}
          resolution={exportedResolution}
          percent={exportJob.percent}
          stage={exportJob.stage}
        />
      )}

      {/* Export Completed Download Modal */}
      {exportedVideoUrl && (
        <div className="fixed inset-0 bg-slate-950/80 backdrop-blur-md z-50 flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 max-w-md w-full text-center space-y-4 shadow-2xl">
            <div className="w-12 h-12 bg-emerald-500/20 text-emerald-400 rounded-full mx-auto flex items-center justify-center text-xl">
              ✓
            </div>
            <h3 className="text-xl font-bold text-slate-100">Export Complete!</h3>
            <p className="text-xs text-slate-400">
              {exportedResolution === 'overlay'
                ? 'Transparent captions are ready. Put the .mov on the track above your edit in Premiere Pro or Resolve.'
                : `Your video is ready (${exportedResolution === 'original' ? 'original resolution' : exportedResolution}).`}
            </p>
            <div className="flex gap-2 pt-2">
              <a
                href={exportedVideoUrl}
                download
                className="flex-1 py-2.5 bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold rounded-lg text-xs tracking-wider uppercase transition-all"
              >
                Download {exportedResolution === 'overlay' ? 'MOV' : 'MP4'}
              </a>
              <button
                onClick={() => setExportedVideoUrl(null)}
                className="px-4 py-2.5 bg-slate-800 hover:bg-slate-700 text-slate-300 font-bold rounded-lg text-xs cursor-pointer"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/** Card start/end that follow its words after words moved between cards. */
function spanOf(words, count, card) {
  if (!count || words.length !== count) return { start: card.start, end: card.end };
  return { start: words[0].start, end: words[words.length - 1].end };
}

function roundTwo(val) {
  return Math.round(val * 100) / 100;
}
