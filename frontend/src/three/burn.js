/** REELIX — the film burn over the whole page: the same light as backend/services/effects.py, as one small shader. `set(amount, t)`, both 0…1. */
const VERTEX = 'attribute vec2 p; varying vec2 v; void main(){ v = p * .5 + .5; gl_Position = vec4(p, 0., 1.); }';
const FRAGMENT = `precision mediump float; varying vec2 v; uniform float amount, t, ratio;
float h(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float n(vec2 p){ vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f); return mix(mix(h(i), h(i + vec2(1, 0)), f.x), mix(h(i + vec2(0, 1)), h(i + vec2(1, 1)), f.x), f.y); }
float clouds(vec2 p){ return n(p) * .56 + n(p * 2.1 + 7.) * .28 + n(p * 4.3 + 3.) * .16; }
vec3 ramp(float x){ vec3 c = mix(vec3(0), vec3(.18, .01, 0), smoothstep(0., .16, x)); c = mix(c, vec3(.69, .08, 0), smoothstep(.16, .36, x)); c = mix(c, vec3(1., .26, .01), smoothstep(.36, .56, x));
 c = mix(c, vec3(1., .53, .07), smoothstep(.56, .76, x)); c = mix(c, vec3(1., .82, .36), smoothstep(.76, .91, x)); return mix(c, vec3(1., .98, .9), smoothstep(.91, 1., x)); }
void main(){ vec2 q = vec2(v.x * ratio, v.y); float depth = min(1. - v.x, length(vec2((1. - v.x) * .9, (v.y - .15) * .75)));
 float heat = clamp((amount * 2.25 - depth - .1) * .95 + (clouds(q * 3.1 + vec2(t * 1.4, t)) - .5) * .95 * (.35 + amount) + (n(q * 9. - t * 3.) - .5) * .16 * amount, 0., 1.);
 heat *= step(.004, amount); vec3 c = ramp(heat); float a = max(smoothstep(.06, .5, heat), max(c.r, c.g)); gl_FragColor = vec4(c * a, a); }`;

export function createBurn(canvas) {
  const gl = canvas.getContext('webgl', { premultipliedAlpha: true, alpha: true, antialias: false });
  if (!gl) return null;
  const program = gl.createProgram();
  for (const [kind, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const s = gl.createShader(kind);
    gl.shaderSource(s, text);
    gl.compileShader(s);
    gl.attachShader(program, s);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.bindAttribLocation(program, 0, 'p');
  gl.vertexAttribPointer(gl.getAttribLocation(program, 'p'), 2, gl.FLOAT, false, 0, 0);
  const at = Object.fromEntries(['amount', 't', 'ratio'].map((k) => [k, gl.getUniformLocation(program, k)]));
  return {
    set: (amount, t) => {
      canvas.style.visibility = amount > 0.004 ? 'visible' : 'hidden';
      if (amount <= 0.004) return;
      const [w, h] = [Math.round(canvas.clientWidth / 4), Math.round(canvas.clientHeight / 4)]; // soft light needs few pixels
      if (canvas.width !== w || canvas.height !== h) { [canvas.width, canvas.height] = [w, h]; gl.viewport(0, 0, w, h); }
      gl.uniform1f(at.amount, amount);
      gl.uniform1f(at.t, t);
      gl.uniform1f(at.ratio, w / h);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    dispose: () => gl.getExtension('WEBGL_lose_context')?.loseContext(),
  };
}
