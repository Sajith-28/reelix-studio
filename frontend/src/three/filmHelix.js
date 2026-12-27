/**
 * REELIX — the film helix (reel + helix): two strands of film frames twisted around a play button.
 *
 * It is the loading bar as well: frames light up with the real progress, and the helix behaves like the work being done
 * (frames fly in while uploading, swing like sound while listening, split apart while cutting, turn over while titles are written).
 * Drag spins it, a click on a frame knocks it out of the strand. Plain three.js, no React in here.
 */

import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';

export const MOODS = {
  idle: ['#ff7a1a', '#ff3d7f', '#ffc53d'],
  upload: ['#2ee6c9', '#4aa8ff', '#ffc53d'],
  listen: ['#ffc53d', '#ff7a1a', '#2ee6c9'],
  cut: ['#ff3d7f', '#ff7a1a', '#ffc53d'],
  titles: ['#a57bff', '#ff3d7f', '#2ee6c9'],
  preview: ['#4aa8ff', '#2ee6c9', '#ff3d7f'],
  done: ['#2ee6c9', '#ffc53d', '#ff7a1a'],
};

const FRAMES = 44; // per strand
const TURNS = 1.65;
const LENGTH = 9.4;
const ease = (from, to, rate, dt) => from + (to - from) * (1 - Math.exp(-rate * dt));

/** One film frame: perforated edges and a picture window. White where the instance colour should shine. */
export function filmTexture() {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 176;
  const x = c.getContext('2d');
  x.fillStyle = '#1c1418';
  x.fillRect(0, 0, 256, 176);
  const g = x.createLinearGradient(0, 34, 256, 142);
  g.addColorStop(0, '#ffffff');
  g.addColorStop(0.55, '#d9d2d6');
  g.addColorStop(1, '#8d8389');
  x.fillStyle = g;
  x.beginPath();
  x.roundRect(12, 36, 232, 104, 12);
  x.fill();
  x.fillStyle = '#fff4e4';
  for (let i = 0; i < 7; i += 1) {
    for (const y of [9, 149]) {
      x.beginPath();
      x.roundRect(12 + i * 35, y, 20, 17, 5);
      x.fill();
    }
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

export function playGeometry() {
  const s = new THREE.Shape();
  const r = 0.16;
  const p = [[-0.5, 0.66], [0.72, 0], [-0.5, -0.66]].map(([a, b]) => new THREE.Vector2(a, b));
  p.forEach((at, i) => {
    const before = p[(i + 2) % 3];
    const after = p[(i + 1) % 3];
    const a = at.clone().add(before.clone().sub(at).setLength(r * 1.5));
    const b = at.clone().add(after.clone().sub(at).setLength(r * 1.5));
    if (i) s.lineTo(a.x, a.y); else s.moveTo(a.x, a.y);
    s.quadraticCurveTo(at.x, at.y, b.x, b.y);
  });
  s.closePath();
  const g = new THREE.ExtrudeGeometry(s, { depth: 0.3, bevelEnabled: true, bevelSize: 0.08, bevelThickness: 0.08, bevelSegments: 5, curveSegments: 10 });
  g.center();
  return g;
}

export function glowTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const x = c.getContext('2d');
  const g = x.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, 'rgba(255,255,255,1)');
  g.addColorStop(0.35, 'rgba(255,255,255,0.32)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = g;
  x.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}

/** Starts the scene on a canvas. Throws when the browser has no WebGL. */
export function createFilmHelix(canvas, { onPop, onReady, calm = false } = {}) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'low-power' });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 60);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  const env = pmrem.fromScene(room, 0.04).texture;
  scene.environment = env;
  scene.environmentIntensity = 0.55;

  const world = new THREE.Group();
  scene.add(world);
  const lights = [[4, 3, 5], [-5, -2, 4], [0, 4, -5]].map(([x, y, z], i) => {
    const l = new THREE.PointLight('#ffffff', i === 2 ? 60 : 90, 30, 1.8);
    l.position.set(x, y, z);
    scene.add(l);
    return l;
  });

  const film = filmTexture();
  const box = new RoundedBoxGeometry(0.62, 0.43, 0.035, 2, 0.017);
  const frames = new THREE.InstancedMesh(box, new THREE.MeshPhysicalMaterial({ map: film, roughness: 0.28, metalness: 0.15, clearcoat: 0.9, clearcoatRoughness: 0.2 }), FRAMES * 2);
  frames.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  const colour = new THREE.Color();
  for (let i = 0; i < FRAMES * 2; i += 1) frames.setColorAt(i, colour.set('#ffffff'));
  world.add(frames);
  const rungs = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.022, 0.022, 1, 6), new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.55, toneMapped: false }), Math.floor(FRAMES / 2));
  for (let i = 0; i < rungs.count; i += 1) rungs.setColorAt(i, colour.set('#ffffff'));
  world.add(rungs);

  const playMaterial = new THREE.MeshPhysicalMaterial({ color: '#ffffff', roughness: 0.12, metalness: 0.05, clearcoat: 1, emissive: '#ff7a1a', emissiveIntensity: 0.55 });
  const play = new THREE.Mesh(playGeometry(), playMaterial);
  scene.add(play);
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.55 }));
  glow.scale.setScalar(5);
  glow.position.z = -1.4;
  scene.add(glow);

  const dust = new Float32Array(160 * 3);
  for (let i = 0; i < 160; i += 1) {
    dust[i * 3] = (Math.random() - 0.5) * 15;
    dust[i * 3 + 1] = (Math.random() - 0.5) * 11;
    dust[i * 3 + 2] = (Math.random() - 0.5) * 7 - 1;
  }
  const dustGeometry = new THREE.BufferGeometry();
  dustGeometry.setAttribute('position', new THREE.BufferAttribute(dust, 3));
  const motes = new THREE.Points(dustGeometry, new THREE.PointsMaterial({ map: glow.material.map, size: 0.13, transparent: true, opacity: 0.6, depthWrite: false, blending: THREE.AdditiveBlending }));
  scene.add(motes);

  const state = { mood: 'idle', progress: 0, energy: 0, playSize: 1 };
  const seen = { progress: 0, energy: 0, upright: 0, fly: 0, wave: 0, gap: 0, flip: 0, play: 1 };
  const now = MOODS.idle.map((h) => new THREE.Color(h));
  const goal = MOODS.idle.map((h) => new THREE.Color(h));
  const popped = new Float32Array(FRAMES * 2); // how far a frame is knocked out of its strand
  const speed = new Float32Array(FRAMES * 2);
  const pointer = { x: 0, y: 0, tx: 0, ty: 0, down: false, moved: 0, lastX: 0, lastY: 0 };
  let spin = calm ? 0.05 : 0.45;
  let angle = 0;
  let wide = true;
  let running = false;
  let drawn = false;
  let raf = 0;
  let last = 0;
  let clock = 0;
  const dark = new THREE.Color('#3a2a33');
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const e = new THREE.Euler();
  const v = new THREE.Vector3();
  const one = new THREE.Vector3(1, 1, 1);
  const up = new THREE.Vector3(0, 1, 0);

  function place(dt) {
    const total = FRAMES * 2;
    for (let i = 0; i < total; i += 1) {
      const strand = i % 2;
      const k = Math.floor(i / 2) / (FRAMES - 1); // 0…1 along the helix
      speed[i] += (-popped[i] * 46 - speed[i] * 5.2) * dt;
      popped[i] += speed[i] * dt;
      const a = k * TURNS * Math.PI * 2 + strand * Math.PI + angle;
      let radius = 1.72 + popped[i];
      radius += seen.wave * Math.sin(k * 26 + clock * 7) * Math.sin(k * 9 - clock * 3.1) * 0.42;
      const cut = Math.floor(k * 5);
      let y = (k - 0.5) * LENGTH + seen.gap * (cut - 2) * 0.34 * (0.6 + 0.4 * Math.sin(clock * 2.2 + cut));
      const come = seen.fly * Math.max(0, k - seen.progress) * 1.0; // frames that have not arrived yet
      const drift = come * (2.2 + 1.2 * Math.sin(i * 12.9));
      radius += drift;
      y -= come * 1.6;
      v.set(Math.cos(a) * radius, y, Math.sin(a) * radius);
      e.set(seen.flip * Math.sin(clock * 1.7 + k * 9) * 1.5 + drift, -a + Math.PI / 2 + popped[i] * 1.6, -0.28 + drift * 0.7);
      q.setFromEuler(e);
      const size = 1 + Math.min(0.35, Math.abs(popped[i]) * 0.2);
      m.compose(v, q, one.clone().multiplyScalar(size * (1 - Math.min(0.55, come * 0.6))));
      frames.setMatrixAt(i, m);
      const lit = THREE.MathUtils.clamp((seen.progress * 1.04 - k) * 22, 0, 1);
      colour.copy(now[0]).lerp(now[1], THREE.MathUtils.clamp(k * 1.3 - 0.15 + (strand ? 0.25 : 0), 0, 1)).lerp(now[2], strand ? 0.12 : k * k * 0.6);
      colour.lerp(dark, (1 - lit) * 0.82 * (state.mood === 'idle' ? 0 : 1)).multiplyScalar(1.12 + Math.abs(popped[i]) * 0.5);
      frames.setColorAt(i, colour);
    }
    frames.instanceMatrix.needsUpdate = true;
    frames.instanceColor.needsUpdate = true;
    for (let i = 0; i < rungs.count; i += 1) {
      const k = (i * 2 + 1) / (FRAMES - 1);
      const a = k * TURNS * Math.PI * 2 + angle;
      const cut = Math.floor(k * 5);
      v.set(0, (k - 0.5) * LENGTH + seen.gap * (cut - 2) * 0.34 * (0.6 + 0.4 * Math.sin(clock * 2.2 + cut)), 0);
      q.setFromUnitVectors(up, new THREE.Vector3(Math.cos(a), 0, Math.sin(a)));
      const near = Math.abs(k - 0.5) < 0.1 ? 0.001 : 1; // room for the play button
      m.compose(v, q, new THREE.Vector3(near, 2.9 * near * (1 - 0.9 * seen.fly * (k > seen.progress ? 1 : 0)), near));
      rungs.setMatrixAt(i, m);
      rungs.setColorAt(i, colour.copy(now[2]).lerp(now[0], k));
    }
    rungs.instanceMatrix.needsUpdate = true;
    rungs.instanceColor.needsUpdate = true;
  }

  function frame(time) {
    if (!running) return;
    raf = requestAnimationFrame(frame);
    const dt = Math.min(0.05, Math.max(0, (time - last) / 1000)); // the first frame may be stamped before it was asked for
    last = time;
    if (!drawn) { drawn = true; onReady?.(); }
    clock += dt * (calm ? 0.25 : 1);
    const mood = state.mood;
    seen.progress = ease(seen.progress, mood === 'idle' ? 1 : state.progress, 3.2, dt);
    seen.energy = ease(seen.energy, state.energy, 4, dt);
    seen.fly = ease(seen.fly, mood === 'upload' ? 1 : 0, 2.4, dt);
    seen.wave = ease(seen.wave, mood === 'listen' ? 1 : 0, 2.4, dt);
    seen.gap = ease(seen.gap, mood === 'cut' ? 1 : 0, 2.4, dt);
    seen.flip = ease(seen.flip, mood === 'titles' ? 1 : 0, 1.8, dt);
    now.forEach((c, i) => { c.lerp(goal[i], 1 - Math.exp(-2.6 * dt)); });
    if (!pointer.down) spin = ease(spin, (calm ? 0.05 : 0.45) + seen.energy * 2.4, 1.3, dt);
    angle += spin * dt;
    pointer.x = ease(pointer.x, pointer.tx, 5, dt);
    pointer.y = ease(pointer.y, pointer.ty, 5, dt);
    world.rotation.z = (wide ? Math.PI / 2 - 0.16 : 0.2) + pointer.x * 0.1;
    world.rotation.x = 0.16 + pointer.y * 0.22;
    world.rotation.y = pointer.x * 0.28;
    play.rotation.set(pointer.y * 0.5, Math.sin(clock * 0.9) * 0.45 + pointer.x * 0.7, 0);
    seen.play = ease(seen.play, state.playSize * (1 + 0.05 * Math.sin(clock * 2.6) + seen.energy * 0.25), 7, dt);
    play.scale.setScalar(seen.play);
    playMaterial.emissive.copy(now[1]);
    glow.material.color.copy(now[0]).lerp(now[1], 0.5 + 0.5 * Math.sin(clock));
    glow.material.opacity = 0.42 + seen.energy * 0.3;
    lights.forEach((l, i) => l.color.copy(now[i]));
    motes.rotation.y += dt * 0.03;
    motes.position.y = Math.sin(clock * 0.3) * 0.4;
    motes.material.color.copy(now[2]);
    place(dt);
    renderer.render(scene, camera);
  }

  function resize() {
    const w = canvas.clientWidth || 1;
    const h = canvas.clientHeight || 1;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    wide = camera.aspect > 1.15;
    // The whole helix fits, whichever way it lies.
    const half = Math.tan(THREE.MathUtils.degToRad(17));
    const need = wide ? Math.max(4.4 / (half * camera.aspect), 2.75 / half) : Math.max(5.1 / half, 2.6 / (half * camera.aspect));
    camera.position.set(0, 0, Math.min(need, 30));
    camera.updateProjectionMatrix();
  }

  const ray = new THREE.Raycaster();
  const at = (ev) => {
    const r = canvas.getBoundingClientRect();
    return { x: ((ev.clientX - r.left) / r.width) * 2 - 1, y: -((ev.clientY - r.top) / r.height) * 2 + 1 };
  };
  /** The frame closest to a tap, within `reach` pixels: a moving frame is hard to hit exactly. */
  function nearest(p, reach) {
    let best = -1;
    let least = reach * reach;
    for (let i = 0; i < FRAMES * 2; i += 1) {
      frames.getMatrixAt(i, m);
      v.setFromMatrixPosition(m).applyMatrix4(world.matrixWorld).project(camera);
      const d = (((v.x - p.x) * canvas.clientWidth) / 2) ** 2 + (((v.y - p.y) * canvas.clientHeight) / 2) ** 2;
      if (d < least) { least = d; best = i; }
    }
    return best;
  }
  const knock = (i, force) => { speed[i] += force; };
  const move = (ev) => {
    const p = at(ev);
    pointer.tx = THREE.MathUtils.clamp(p.x, -1.2, 1.2);
    pointer.ty = THREE.MathUtils.clamp(-p.y, -1.2, 1.2);
    if (pointer.down) {
      const d = wide ? ev.clientY - pointer.lastY : ev.clientX - pointer.lastX;
      pointer.moved += Math.abs(ev.clientX - pointer.lastX) + Math.abs(ev.clientY - pointer.lastY);
      spin = THREE.MathUtils.clamp(d * (wide ? 0.55 : -0.55), -14, 14);
      angle += d * 0.012 * (wide ? 1 : -1);
      pointer.lastX = ev.clientX;
      pointer.lastY = ev.clientY;
    }
  };
  const down = (ev) => { Object.assign(pointer, { down: true, moved: 0, lastX: ev.clientX, lastY: ev.clientY }); };
  const release = (ev) => {
    if (!pointer.down) return;
    pointer.down = false;
    if (pointer.moved > 8 || ev.type !== 'pointerup') return;
    const p = at(ev);
    ray.setFromCamera(p, camera);
    const i = nearest(p, 46);
    if (ray.intersectObject(play)[0] && nearest(p, 14) < 0) burst(9);
    else if (i >= 0) {
      knock(i, 13);
      [2, -2, 4, -4].forEach((d) => { if (popped[i + d] !== undefined) knock(i + d, 13 / (Math.abs(d) + 1)); });
    } else return;
    onPop?.();
  };
  function burst(force = 11) { for (let i = 0; i < speed.length; i += 1) knock(i, force * (0.4 + Math.random())); }
  if (onPop) {
    canvas.addEventListener('pointerdown', down);
    window.addEventListener('pointerup', release);
    window.addEventListener('pointercancel', release);
  }
  window.addEventListener('pointermove', move, { passive: true });

  const start = () => { if (!running && !document.hidden) { running = true; last = Infinity; raf = requestAnimationFrame(frame); } };
  const stop = () => { running = false; cancelAnimationFrame(raf); };
  const shown = () => (document.hidden ? stop() : start()); // no work for a tab nobody looks at
  document.addEventListener('visibilitychange', shown);
  const watch = new ResizeObserver(resize);
  watch.observe(canvas);
  resize();
  start();

  return {
    /** mood: a key of MOODS, progress 0…1, energy 0…1 (excitement, e.g. a file held over it) */
    set(next) {
      if (next.mood && next.mood !== state.mood) {
        (MOODS[next.mood] || MOODS.idle).forEach((h, i) => goal[i].set(h));
        if (next.mood === 'done') burst(14);
      }
      Object.assign(state, next);
    },
    burst,
    dispose() {
      stop();
      watch.disconnect();
      document.removeEventListener('visibilitychange', shown);
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', release);
      window.removeEventListener('pointercancel', release);
      canvas.removeEventListener('pointerdown', down);
      room.dispose?.();
      [box, rungs.geometry, play.geometry, dustGeometry].forEach((g) => g.dispose());
      [frames.material, rungs.material, playMaterial, glow.material, motes.material].forEach((x) => x.dispose());
      [film, glow.material.map, env].forEach((t) => t?.dispose());
      frames.dispose();
      rungs.dispose();
      pmrem.dispose();
      renderer.dispose();
    },
  };
}
