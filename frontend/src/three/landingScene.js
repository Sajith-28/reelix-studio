/**
 * REELIX — the story of the landing page as one strip of film. `at` (0…5) is how far the visitor has scrolled:
 * 0 the strip circles the headline, 1 it is a tangle full of bad takes, 2 it is pulled straight and the bad frames drop out,
 * 3 the good ones fly into a phone where they become a captioned reel, 4 they circle the caption styles, 5 they are a tunnel of light.
 * Frames can be knocked with a click, the phone changes its caption style. Plain three.js, no React in here.
 */
import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { filmTexture, glowTexture } from './filmHelix';

const TAU = Math.PI * 2;
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const smooth = (v) => { const x = clamp(v); return x * x * (3 - 2 * x); };
const mix = (a, b, f) => a + (b - a) * f;
const luck = (n) => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
const BAD = ['umm', 'silence', 'again', 'aah', 'retake', 'cough'];
const GOOD_COLOURS = ['#ffc53d', '#ff9a2e', '#ff7a1a', '#ff5a52', '#ff3d7f', '#d458c8', '#a57bff', '#4aa8ff', '#2ee6c9'];

const label = (text) => {
  const c = document.createElement('canvas');
  [c.width, c.height] = [256, 88];
  const x = c.getContext('2d');
  x.fillStyle = '#ff2d5e';
  x.beginPath();
  x.roundRect(4, 4, 248, 80, 40);
  x.fill();
  x.fillStyle = '#fff';
  x.font = '700 44px Satoshi, sans-serif';
  x.textAlign = 'center';
  x.textBaseline = 'middle';
  x.fillText(text, 128, 46);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
};

// ── what plays in the phone ──
const SAID = [['Vanakkam', 'friends'], ['indha', 'laptop', 'semma'], ['price', 'romba', 'kammi'], ['store ku', 'vaanga']];
const LOOKS = [
  { font: "'Anton', Impact, sans-serif", size: 78, up: true, fill: ['#fff3c4', '#ffb02e', '#ff5a1f'], hot: null },
  { font: "'Unbounded', sans-serif", weight: 800, size: 42, fill: ['#ffffff'], hot: '#101010', box: '#c8ff2e' },
  { font: "'Playfair Display', serif", weight: 700, italic: true, size: 64, fill: ['#ffffff'], hot: '#ffd36b' },
  { font: "'Archivo Black', sans-serif", size: 54, up: true, fill: ['#ffffff'], hot: '#ffffff', glow: '#a45bff' },
];
const [SW, SH] = [432, 912];

function drawReel(x, t, look) {
  const beat = 1.7;
  const n = Math.floor(t / beat) % SAID.length;
  const s = t % beat;
  const tones = [['#3b1030', '#ff7a3d'], ['#0b2b52', '#2ee6c9'], ['#2a0f57', '#ff4d93'], ['#3a1706', '#ffc53d']][n];
  const g = x.createLinearGradient(0, 0, SW * 0.4, SH);
  g.addColorStop(0, tones[0]);
  g.addColorStop(1, tones[1]);
  x.fillStyle = g;
  x.fillRect(0, 0, SW, SH);
  const push = 1.04 + 0.05 * (s / beat);
  x.save();
  x.translate(SW / 2, SH * 0.56);
  x.scale(push, push);
  const lamp = x.createRadialGradient(0, -170, 10, 0, -170, 330);
  lamp.addColorStop(0, 'rgba(255,244,214,.75)');
  lamp.addColorStop(1, 'rgba(255,244,214,0)');
  x.fillStyle = lamp;
  x.fillRect(-SW, -SH, SW * 2, SH * 2);
  const nod = Math.sin(t * 7) * 3;
  x.fillStyle = '#170a12';
  x.beginPath();
  x.ellipse(0, 330, 210, 250, 0, 0, TAU);
  x.fill();
  x.beginPath();
  x.roundRect(-34, 30 + nod, 68, 90, 26);
  x.fill();
  x.beginPath();
  x.ellipse(0, -28 + nod, 76, 96, 0, 0, TAU);
  x.fill();
  x.beginPath(); // the microphone
  x.roundRect(82, 70 + nod, 34, 74, 17);
  x.fillStyle = '#ffc53d';
  x.fill();
  x.fillStyle = '#170a12';
  x.fillRect(96, 140 + nod, 7, 90);
  x.restore();

  const l = LOOKS[look];
  const words = SAID[n];
  x.textAlign = 'center';
  x.textBaseline = 'alphabetic';
  words.forEach((raw, i) => {
    const p = clamp((s - i * 0.3) / 0.24);
    if (p <= 0) return;
    const word = l.up ? raw.toUpperCase() : raw;
    const now = i === Math.min(words.length - 1, Math.floor(s / 0.3));
    let size = l.size;
    x.font = `${l.italic ? 'italic ' : ''}${l.weight || 400} ${size}px ${l.font}`;
    const wide = x.measureText(word).width;
    if (wide > SW - 60) { size *= (SW - 60) / wide; x.font = `${l.italic ? 'italic ' : ''}${l.weight || 400} ${size}px ${l.font}`; }
    const w = Math.min(wide, SW - 60);
    x.save();
    x.translate(SW / 2, SH * 0.68 + (i - (words.length - 1) / 2) * l.size * 1.22);
    const pop = 1 + 2.2 * (p - 1) ** 3 + 1.2 * (p - 1) ** 2;
    x.scale(pop, pop);
    x.shadowColor = l.glow || 'rgba(0,0,0,.65)';
    x.shadowBlur = l.glow ? 34 : 14;
    if (l.box && now) { x.fillStyle = l.box; x.beginPath(); x.roundRect(-w / 2 - 18, -size * 0.92, w + 36, size * 1.24, 14); x.fill(); x.shadowBlur = 0; }
    if (l.fill.length > 1) {
      const f = x.createLinearGradient(0, -size, 0, size * 0.1);
      l.fill.forEach((c, k) => f.addColorStop(k / (l.fill.length - 1), c));
      x.fillStyle = f;
    } else x.fillStyle = now && l.hot ? l.hot : l.fill[0];
    x.fillText(word, 0, 0);
    x.restore();
  });
  x.fillStyle = 'rgba(255,255,255,.25)';
  x.fillRect(26, SH - 34, SW - 52, 5);
  x.fillStyle = '#ffc53d';
  x.fillRect(26, SH - 34, (SW - 52) * ((t % (beat * SAID.length)) / (beat * SAID.length)), 5);
}

/** Starts the scene on a canvas. Throws when the browser has no WebGL. */
export function createLanding(canvas, { onReady, calm = false } = {}) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'high-performance' });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 70);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  scene.environment = pmrem.fromScene(room, 0.04).texture;
  scene.environmentIntensity = 0.6;
  const lamps = [['#ff7a1a', 5, 3, 5, 95], ['#2ee6c9', -6, -2, 4, 60], ['#ff3d7f', 0, 4, -4, 80]].map(([c, x, y, z, power]) => {
    const l = new THREE.PointLight(c, power, 32, 1.8);
    l.position.set(x, y, z);
    scene.add(l);
    return l;
  });

  const small = window.innerWidth < 700;
  const COUNT = small ? 54 : 84;
  const film = filmTexture();
  const box = new RoundedBoxGeometry(0.62, 0.43, 0.03, 2, 0.015);
  const skin = new THREE.MeshPhysicalMaterial({ map: film, roughness: 0.26, metalness: 0.15, clearcoat: 0.9, clearcoatRoughness: 0.18 });
  const frames = new THREE.InstancedMesh(box, skin, COUNT);
  frames.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  frames.frustumCulled = false;
  scene.add(frames);
  const isBad = Array.from({ length: COUNT }, (_, i) => i % 5 === 2 || i % 7 === 4);
  const goods = isBad.filter((b) => !b).length;
  let rank = 0;
  const film_ = isBad.map((bad, i) => ({ bad, u: i / COUNT, g: bad ? rank / goods : (rank += 1, (rank - 1) / goods), r: luck(i), q: luck(i + 99), hit: new THREE.Vector3(), spin: 0, away: 0 }));
  const paint = new THREE.Color();
  const red = new THREE.Color('#ff2d4e');
  const palette = GOOD_COLOURS.map((c) => new THREE.Color(c));

  const tags = BAD.map((t) => new THREE.MeshBasicMaterial({ map: label(t), transparent: true, depthWrite: false, toneMapped: false }));
  const tagShape = new THREE.PlaneGeometry(0.56, 0.19);
  const tagOf = new Map();
  isBad.forEach((bad, i) => { if (!bad || i % 3 === 1) return; const m = new THREE.Mesh(tagShape, tags[tagOf.size % tags.length]); m.matrixAutoUpdate = false; m.frustumCulled = false; m.renderOrder = 3; scene.add(m); tagOf.set(i, m); });

  const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.5, color: '#ff6a3a' }));
  glow.position.z = -4;
  scene.add(glow);
  const motes = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(Float32Array.from({ length: 660 }, (_, i) => (luck(i + 5) - 0.5) * [20, 13, 14][i % 3]), 3)),
    new THREE.PointsMaterial({ map: glow.material.map, size: 0.1, transparent: true, opacity: 0.55, depthWrite: false, blending: THREE.AdditiveBlending, color: '#ffd9a8' }));
  scene.add(motes);

  // ── the phone ──
  const phone = new THREE.Group();
  const body = new THREE.Mesh(new RoundedBoxGeometry(1.86, 3.8, 0.2, 6, 0.1), new THREE.MeshPhysicalMaterial({ color: '#1b1016', roughness: 0.22, metalness: 0.85, clearcoat: 1 }));
  phone.add(body);
  const reel = document.createElement('canvas');
  [reel.width, reel.height] = [SW, SH];
  const ink = reel.getContext('2d');
  const picture = new THREE.CanvasTexture(reel);
  picture.colorSpace = THREE.SRGBColorSpace;
  const pane = new THREE.Shape();
  { const [w, h, r] = [1.7, 3.6, 0.17]; pane.moveTo(-w / 2 + r, -h / 2); pane.lineTo(w / 2 - r, -h / 2); pane.quadraticCurveTo(w / 2, -h / 2, w / 2, -h / 2 + r); pane.lineTo(w / 2, h / 2 - r); pane.quadraticCurveTo(w / 2, h / 2, w / 2 - r, h / 2); pane.lineTo(-w / 2 + r, h / 2); pane.quadraticCurveTo(-w / 2, h / 2, -w / 2, h / 2 - r); pane.lineTo(-w / 2, -h / 2 + r); pane.quadraticCurveTo(-w / 2, -h / 2, -w / 2 + r, -h / 2); }
  const glass = new THREE.ShapeGeometry(pane, 8);
  { const p = glass.attributes.position; const uv = glass.attributes.uv; for (let i = 0; i < p.count; i += 1) uv.setXY(i, p.getX(i) / 1.7 + 0.5, p.getY(i) / 3.6 + 0.5); }
  const screen = new THREE.Mesh(glass, new THREE.MeshBasicMaterial({ map: picture, toneMapped: false }));
  screen.position.z = 0.102;
  phone.add(screen);
  scene.add(phone);
  const halo = new THREE.Sprite(glow.material.clone());
  halo.scale.setScalar(8);
  halo.position.z = -0.8;
  phone.add(halo);

  let portrait = false;
  let side = 2.4;
  const resize = () => {
    const [w, h] = [canvas.clientWidth || 1, canvas.clientHeight || 1];
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, small ? 1.6 : 1.75));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    portrait = w / h < 0.95;
    side = portrait ? 0 : Math.min(2.7, 1.75 * camera.aspect);
    camera.updateProjectionMatrix();
  };
  const watch = new ResizeObserver(resize);
  watch.observe(canvas);
  resize();

  // ── the shapes of the strip: place(out, item, i, t) ──
  const low = () => (portrait ? -1.15 : 0);
  const around = new THREE.Vector3();
  const shapes = [
    (p, f, t) => { const a = f.u * TAU * 2 + t * 0.16; const lift = Math.sin(a * 0.5 + t * 0.1); const R = (portrait ? 1.95 : 5.5) * (1 + 0.07 * lift); p.set(Math.cos(a) * R, Math.sin(a) * (portrait ? 3.5 : 3.15) * (1 + 0.07 * lift), Math.sin(a + 0.9) * 2.2 - 2.4); },
    (p, f, t) => { const a = f.u * TAU; const k = portrait ? 0.62 : 0.86; const r = 2 + Math.cos(3 * a + t * 0.12); p.set((r * Math.cos(2 * a) + 0.4 * Math.sin(5 * a + t * 0.3)) * k, (r * Math.sin(2 * a) + 0.35 * Math.cos(4 * a - t * 0.24)) * k * 0.85, Math.sin(3 * a + t * 0.12) * 1.4); around.set(0, 1, 0); p.applyAxisAngle(around, t * 0.13); p.x += side * 0.95; p.y += low(); },
    (p, f, t, drop) => { const u = mix(f.u, f.g, drop); const long = portrait ? 11 : 17; const x = (((u + t * 0.012) % 1) - 0.5) * long; p.set(x * 0.94, (portrait ? -0.5 : -0.35) + 0.22 * Math.sin(x * 0.8 + t * 0.8) + x * 0.07, -1.2 + x * 0.24); },
    (p, f, t) => { const a = f.u * TAU * 3 + t; p.set(phone.position.x + Math.cos(a) * 0.2, phone.position.y + Math.sin(a) * 0.4, phone.position.z); },
    (p, f, t) => { const a = f.u * TAU + t * 0.2; const R = portrait ? 2.7 : 6.6; p.set(Math.cos(a) * R, Math.sin(a) * (portrait ? 4.3 : 3.7), Math.sin(a * 2) * 0.9 - 3.6); },
    (p, f, t) => { const a = f.u * TAU * 4 + t * 0.35; const z = -13 + (((f.u + t * 0.03) % 1) * 17); const R = (portrait ? 2.1 : 3.5); p.set(Math.cos(a) * R * 1.15, Math.sin(a) * R * 0.82, z); },
  ];
  const [a, b, c, ahead, tangent, face, up] = Array.from({ length: 7 }, () => new THREE.Vector3());
  const [qa, qb, turn] = Array.from({ length: 3 }, () => new THREE.Quaternion());
  const basis = new THREE.Matrix4();
  const matrix = new THREE.Matrix4();
  const size = new THREE.Vector3();
  const near = { u: 0, g: 0 };
  /** The film lies along its path: its long side follows it, its face looks out from the middle. */
  const lie = (q, shape, f, t, at, drop) => {
    near.u = f.u + 0.004;
    near.g = f.g + 0.004;
    shape(ahead, near, t, drop);
    tangent.copy(ahead).sub(at);
    if (tangent.lengthSq() > 4) tangent.set(1, 0, 0); // where the strip jumps back to its beginning
    tangent.normalize();
    face.set(0, 0, 1).addScaledVector(tangent, -tangent.z).normalize();
    up.crossVectors(face, tangent);
    q.setFromRotationMatrix(basis.makeBasis(tangent, up, face));
  };

  const pointer = { x: 0, y: 0, sx: 0, sy: 0 };
  let [target, at, look, turned, dead, raf, last, clock, drawn] = [0, 0, 0, 0, false, 0, performance.now(), 0, 0];
  const twist = new THREE.Vector3(0.3, 1, 0.2).normalize();

  const step = (stamp) => {
    if (dead) return;
    raf = requestAnimationFrame(step);
    if (document.hidden) { last = stamp; return; }
    const dt = Math.min(0.05, (stamp - last) / 1000);
    last = stamp;
    clock += calm ? dt * 0.15 : dt;
    const t = clock;
    at += (target - at) * (1 - Math.exp(-(calm ? 30 : 5.5) * dt));
    pointer.sx += (pointer.x - pointer.sx) * (1 - Math.exp(-4 * dt));
    pointer.sy += (pointer.y - pointer.sy) * (1 - Math.exp(-4 * dt));

    // The phone comes up for scene 3, turns to the pointer, and leaves again
    const here = smooth((at - 2.35) / 0.55) * (1 - smooth((at - 3.42) / 0.4));
    phone.visible = here > 0.002;
    phone.position.set(side * 0.98, mix(at > 3.2 ? 7.5 : -7.5, portrait ? -1.35 : 0, here), portrait ? -1.2 : 0.4);
    turned += ((Math.round(turned / TAU) * TAU) - turned) * 0.02;
    phone.rotation.set(-pointer.sy * 0.28 + Math.sin(t * 0.7) * 0.03, -0.32 * (portrait ? 0.4 : 1) + pointer.sx * 0.5 + (1 - here) * 2.6 + (phone.userData.spin || 0), 0.03 * Math.sin(t * 0.5));
    phone.userData.spin = (phone.userData.spin || 0) * Math.exp(-3.2 * dt);
    phone.scale.setScalar(portrait ? 0.84 : 1.16);
    halo.material.opacity = 0.5 * here;
    if (phone.visible && stamp - drawn > 32) { drawn = stamp; drawReel(ink, t, look); picture.needsUpdate = true; }

    const j = Math.min(4, Math.floor(at));
    const drop = smooth((at - 1.82) / 0.62); // the bad frames let go
    for (let i = 0; i < COUNT; i += 1) {
      const f = film_[i];
      const e = smooth((at - j - f.q * 0.28) / 0.7);
      shapes[j](a, f, t, drop);
      shapes[j + 1](b, f, t, drop);
      lie(qa, shapes[j], f, t, a, drop);
      lie(qb, shapes[j + 1], f, t, b, drop);
      c.lerpVectors(a, b, e);
      c.z += Math.sin(e * Math.PI) * (j === 2 ? 1.6 : 0.7) * (0.4 + f.r);
      qa.slerp(qb, e);
      let s = 1;
      if (j === 0) s = mix(1, 1, e);
      if (j === 2) s = mix(1, 0.02, smooth((e - 0.55) / 0.45));
      if (j === 3) s = mix(0.02, portrait ? 0.7 : 1, e);
      if (j >= 1 && f.bad) {
        const k = clamp((at - 1.85 - f.r * 0.32) / 0.4);
        c.y -= 9 * k * k;
        c.x += (f.q - 0.5) * 2.2 * k;
        c.z += 1.6 * k;
        qa.multiply(turn.setFromAxisAngle(twist, k * (3 + 5 * f.r)));
        if (at > 2.4) s = 0;
        if (at > 3.4) s = 0; // what was cut stays cut
      }
      f.away = Math.max(0, f.away - dt * 0.75);
      f.spin *= Math.exp(-1.1 * dt);
      f.hit.multiplyScalar(Math.exp(-1.9 * dt));
      if (f.away > 0) { c.addScaledVector(f.hit, 1 - (1 - f.away) ** 2 > 0 ? Math.sin(Math.min(1, 1 - f.away) * Math.PI) * 1.6 : 0); qa.multiply(turn.setFromAxisAngle(twist, f.spin)); }
      matrix.compose(c, qa, size.setScalar(s));
      frames.setMatrixAt(i, matrix);
      const base = palette[Math.floor(f.u * palette.length + t * 0.25) % palette.length];
      paint.copy(base);
      if (f.bad) paint.lerp(red, smooth((at - 0.35) / 0.5));
      else if (at > 0.4 && at < 2.6) paint.lerp(new THREE.Color('#ffe9cf'), 0.35 * smooth((at - 0.4) / 0.5) * (1 - drop));
      frames.setColorAt(i, paint);
      const tag = tagOf.get(i);
      if (tag) {
        tag.visible = s > 0 && at > 0.35 && at < 2.4;
        if (tag.visible) { a.copy(camera.position).sub(c).normalize().multiplyScalar(0.42).add(c); tag.matrix.compose(a, camera.quaternion, size.setScalar(smooth((at - 0.4) / 0.35) * 1.1)); }
      }
    }
    frames.instanceMatrix.needsUpdate = true;
    frames.instanceColor.needsUpdate = true;
    if (!frames.boundingSphere) frames.computeBoundingSphere();
    frames.boundingSphere.radius = 60;

    glow.scale.setScalar(13 + 1.2 * Math.sin(t * 0.7) + 6 * smooth(at - 4));
    glow.material.opacity = 0.42 + 0.25 * smooth(at - 4.2);
    motes.rotation.y = t * 0.02;
    motes.position.z = at * 0.7;
    lamps[0].position.x = 5 + pointer.sx * 4;
    lamps[1].position.y = -2 - pointer.sy * 4;
    camera.position.set(pointer.sx * 0.75, -pointer.sy * 0.45 + 0.1, 9.6 - 0.5 * smooth(at) - (at > 4 ? 1.2 * smooth(at - 4) : 0));
    camera.lookAt(0, 0, -0.6);
    renderer.render(scene, camera);
  };
  drawReel(ink, 0, 0);
  raf = requestAnimationFrame((s) => { last = s; step(s); onReady?.(); });

  const ray = new THREE.Raycaster();
  const spot = new THREE.Vector2();
  return {
    set: (v) => { target = clamp(v, 0, 5); },
    jump: (v) => { target = at = clamp(v, 0, 5); },
    point: (x, y) => { pointer.x = x * 2 - 1; pointer.y = y * 2 - 1; },
    /** A click at shares of the picture: "phone", "frame" or null. */
    tap: (x, y) => {
      ray.setFromCamera(spot.set(x * 2 - 1, 1 - y * 2), camera);
      if (phone.visible && ray.intersectObject(body).length) { look = (look + 1) % LOOKS.length; phone.userData.spin = TAU * 0.999; return 'phone'; }
      const hit = ray.intersectObject(frames)[0];
      if (!hit) return null;
      const from = hit.point;
      film_.forEach((f, i) => { frames.getMatrixAt(i, matrix); c.setFromMatrixPosition(matrix); const d = c.distanceTo(from); if (d > 1.5) return; const force = 1.9 * (1 - d / 1.5) + 0.25; f.hit.copy(c).sub(from).add(new THREE.Vector3(f.r - 0.5, f.q - 0.3, 1.1)).normalize().multiplyScalar(force); f.spin = 9 * force * (f.r > 0.5 ? 1 : -1); f.away = 1; });
      return 'frame';
    },
    dispose: () => {
      dead = true;
      cancelAnimationFrame(raf);
      watch.disconnect();
      scene.traverse((o) => { o.geometry?.dispose(); [].concat(o.material || []).forEach((m) => { m.map?.dispose(); m.dispose(); }); });
      room.dispose?.();
      pmrem.dispose();
      renderer.dispose();
    },
  };
}
