// Runs the timeline's arithmetic outside the browser: node timeline_node.mjs. Started by test_timeline_page.py.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const lib = new URL('../../frontend/src/lib/', import.meta.url);
const load = (code) => import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
const text = readFileSync(new URL('captionText.js', lib), 'utf8');
const inlined = `data:text/javascript;base64,${Buffer.from(text).toString('base64')}`;
const t = await load(readFileSync(new URL('timeline.js', lib), 'utf8').replace("'./captionText'", `'${inlined}'`));

if (process.argv[2] === 'lift') { // for the comparison with the exporter
  console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(([style, line]) => t.lifted(style, line).yPercent)));
  process.exit(0);
}
if (process.argv[2] === 'entrance') {
  const own = (await readFileSync(new URL('inserts.js', lib), 'utf8')).replace(/^import .*$/m, '');
  const { entrance } = await load(own);
  console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map((e) => entrance(e.t, 3, e.full, e))));
  process.exit(0);
}
if (process.argv[2] === 'seams') {
  console.log(JSON.stringify(t.seamsOf(JSON.parse(readFileSync(0, 'utf8')))));
  process.exit(0);
}
const c = (id, start, end, more = {}) => ({ id, start, end, translated_text: `text ${id}`, words: [], ...more });
const lines = (list) => list.map((x) => x.line || 0);

// text lines
assert.deepEqual([...t.pack([c('a', 0, 2), c('b', 1, 3), c('c', 1.5, 4), c('d', 3, 5)]).values()], [0, 1, 2, 0]);
assert.equal(t.pack([c('a', 0, 2), c('b', 1, 3)], ['a']).get('a'), 1, 'what was moved gives way');
const calm = [c(1, 0, 2), c(2, 2, 3), c(3, 3.01, 4)];
assert.equal(t.settle(calm), calm, 'nothing to do: the same list, so nothing is drawn or saved again');
assert.deepEqual(t.settle([c(1, 0, 2.1), c(2, 2, 3)]).map((x) => x.end), [2, 3], 'a blink too long is shortened');
assert.deepEqual(lines(t.settle([c(1, 0, 2.8), c(2, 2, 3)])), [0, 1], 'a real overlap goes down one line');
assert.deepEqual(lines(t.settle(t.settle([c(1, 0, 2.8), c(2, 2, 3)]))), [0, 1]);
const again = t.renumber([c(1, 5, 6), c(2, 1, 2)]);
assert.deepEqual([again.captions.map((x) => x.start), again.ids.get(1)], [[1, 5], 2]);
assert.deepEqual(t.shifted(c(1, 1, 2, { words: [{ word: 'hi', start: 1, end: 1.5 }] }), 0.25).words, [{ word: 'hi', start: 1.25, end: 1.75 }]);

// dragging
assert.deepEqual(t.moveBy([c(1, 2, 3)], 0.95, { points: [3], reach: 0.1 }), { by: 1, snap: 3 });
assert.deepEqual(t.moveBy([c(1, 2, 3)], -9, { duration: 10 }), { by: -2, snap: null });
assert.equal(t.moveBy([c(1, 2, 3)], 99, { duration: 10 }).by, 7);
assert.equal(t.trimTo(c(1, 2, 3), 'start', 5).time, 2.9);
assert.deepEqual(t.trimTo(c(1, 2, 3), 'end', 3.96, { points: [4], reach: 0.1 }), { time: 4, snap: 4 });

// clips: 300 frames, of which the automatic cut took out 100 to 150
const p = { fps: 30, total_frames: 300, segments: [[0, 100], [150, 300]], auto: [[0, 100], [150, 300]], clips: [], splits: [], sound: [] };
let pieces = t.piecesOf(p);
assert.deepEqual(pieces.map((x) => [x.a, x.b, x.gone]), [[0, 100, false], [150, 300, false]]);
const splits = t.splitAt(p, 5); // frame 150 of the edit is frame 200 of the recording
assert.deepEqual(splits, [200]);
assert.equal(t.splitAt({ ...p, splits }, 5), null, 'never twice at one place');
const cut = { ...p, splits };
pieces = t.piecesOf(cut);
assert.equal(pieces.length, 3);
let clips = t.toggleClip(cut, pieces[1]);
assert.deepEqual(clips, [[150, 200, 0]]);
const gone = t.piecesOf({ ...cut, clips });
assert.deepEqual(gone.map((x) => x.gone), [false, true, false]);
assert.deepEqual(t.pendingOf({ ...cut, clips }).skips, [[100 / 30, 5]]);
assert.deepEqual(t.toggleClip({ ...cut, clips }, gone[1]), [], 'brought back leaves no trace');
assert.equal(t.toggleClip({ ...p, segments: [[0, 100]], auto: [[0, 100]] }, { a: 0, b: 100, gone: false }), null, 'something is always left');
clips = t.trimClip(cut, pieces, 0, 'end', 80).clips;
assert.deepEqual(clips, [[80, 100, 0]]);
assert.deepEqual(t.trimClip({ ...cut, clips }, t.piecesOf({ ...cut, clips }), 0, 'end', 100).clips, []);
clips = t.trimClip(cut, pieces, 0, 'end', 130).clips; // longer than the automatic cut: 30 frames come back
assert.deepEqual(clips, [[100, 130, 1]]);
const longer = { ...cut, clips };
assert.deepEqual([t.piecesOf(longer)[0].after, t.pendingOf(longer).added, t.pendingOf(longer).removed], [30, 1, 0]);
assert.deepEqual(t.trimClip(longer, t.piecesOf(longer), 0, 'end', 90).clips, [[90, 100, 0]], 'and can be taken away again');
assert.deepEqual(t.trimClip(cut, pieces, 0, 'end', 999).clips, [[100, 150, 1]], 'never into the next clip');
assert.deepEqual(t.trimClip(cut, pieces, 1, 'start', 140).clips, [[140, 150, 1]]);
assert.deepEqual(t.trimClip(cut, pieces, 2, 'start', 0).clips, [], 'a clip split by hand cannot grow into its other half');
assert.deepEqual(t.trimClip(cut, pieces, 0, 'start', 97).clips, [[0, 97, 0]]);
assert.deepEqual(t.wanted(cut.auto, [[100, 150, 1], [160, 170, 0]]), [[0, 160], [170, 300]]);
const past = { ...p, segments: [[0, 80], [150, 300]], clips: [] }; // an applied cut that was undone
assert.deepEqual([t.pendingOf(past).dirty, t.pendingOf(past).added], [true, 20 / 30]);

assert.deepEqual(t.discarded(longer), []);
assert.equal(t.pendingOf({ ...past, clips: t.discarded(past) }).dirty, false);

// clips in another order: the reel has a second recording from frame 300 on, played after the first clip
const two = { fps: 30, total_frames: 400, auto: [[0, 100], [150, 400]], clips: [], order: [[0, 120], [300, 400], [120, 300]], segments: [[0, 100], [300, 400], [150, 300]],
  recordings: [{ id: 'main', first: 0, frames: 300 }, { id: 'b', first: 300, frames: 100 }] };
let line = t.piecesOf(two);
assert.deepEqual(line.map((x) => [x.a, x.b, Math.round(x.start * 30), Math.round(x.end * 30)]), [[0, 100, 0, 100], [300, 400, 100, 200], [150, 300, 200, 350]]);
assert.equal(t.pendingOf(two).dirty, false);
assert.deepEqual(t.piecesOf({ ...two, order: null, segments: [[0, 100], [150, 400]] }).map((x) => [x.a, x.b]), [[0, 100], [150, 300], [300, 400]], 'every recording is a clip of its own');
assert.deepEqual(t.arranged({ ...two, order: t.moveClip(two, line, 2, 1) }), [[0, 100], [150, 400]]);
assert.deepEqual(t.arranged({ ...two, order: t.moveClip(two, line, 2, 0) }), [[150, 300], [0, 100], [300, 400]]);
assert.deepEqual(t.arranged({ ...two, order: t.moveClip(two, line, 0, 3) }), [[300, 400], [150, 300], [0, 100]]);
assert.equal(t.moveClip(two, line, 1, 2), null, 'it is there already');
assert.equal(t.pendingOf({ ...two, order: t.moveClip(two, line, 0, 3) }).dirty, true);
let pulled = t.trimClip(two, line, 0, 'end', 130); // 30 frames come back; they stay with their clip and not where they were left
assert.deepEqual([pulled.clips, t.arranged({ ...two, ...pulled })], [[[100, 130, 1]], [[0, 130], [300, 400], [150, 300]]]);
pulled = t.trimClip(two, line, 2, 'start', 110);
assert.deepEqual(t.arranged({ ...two, ...pulled }), [[0, 100], [300, 400], [110, 300]]);
assert.deepEqual(t.trimClip(two, line, 1, 'start', 0).clips, [], 'never into another recording');
assert.deepEqual(t.trimClip(two, line, 2, 'end', 999).clips, []);
assert.deepEqual(t.blocksOf([[50, 70], [60, 80], [90, 500]], 100), [[50, 80], [90, 100], [0, 50], [80, 90]]);
assert.deepEqual(t.place(null, 100, 60, 80, { before: 20 }), [[0, 20], [60, 80], [20, 60], [80, 100]]);
assert.deepEqual(t.place(null, 100, 0, 20), [[20, 100], [0, 20]]);

// an added recording that was undone is known, but not on the main line: nothing brings it back by accident
const undone = { ...two, order: [[0, 300]], segments: [[0, 100], [150, 300]], auto: [[0, 100], [150, 300]] };
assert.deepEqual([t.absentOf(undone), t.pendingOf(undone).dirty, t.arranged({ ...undone, order: t.moveClip(undone, t.piecesOf(undone), 1, 0) })], [[[300, 400]], false, [[150, 300], [0, 100]]]);

// sound
const one = { a: 0, b: 100 };
let sound = t.setLevel([], one, 0.4);
assert.deepEqual(sound, [[0, 100, 0.4]]);
sound = t.trimSound(sound, one, 'start', 20);
assert.deepEqual(sound, [[0, 20, 0], [20, 100, 0.4]]);
assert.deepEqual(t.soundOf(sound, one), { from: 20, to: 100, level: 0.4, silent: false });
assert.deepEqual(t.setLevel(sound, one, 1), [[0, 20, 0]]);
assert.deepEqual(t.trimSound(sound, one, 'start', 0), [[0, 100, 0.4]]);
assert.equal(t.soundOf(t.setLevel([], one, 0), one).silent, true);
assert.deepEqual(t.setLevel([[0, 100, 0]], one, 1), []);
assert.deepEqual(t.toEdit(p.segments, [[90, 160, 0.5]], 30), [[3, 100 / 30, 0.5], [100 / 30, 110 / 30, 0.5]]);
assert.equal(t.frameAt(p.segments, 5, 30), 200);

assert.deepEqual(t.quieter([[0, 2, 0.5]], [{ start: 1, end: 3, main: 0.25 }, { start: 5, end: 6 }]), [[0, 1, 0.5], [1, 2, 0.125], [2, 3, 0.25]]);
assert.deepEqual(t.quieter([], [{ start: 1, end: 3, main: 0, vol: 0 }]), []);
assert.deepEqual([t.trimTo({ ...c(1, 2, 3), lo: 1.5 }, 'start', 0).time, t.trimTo({ ...c(1, 2, 3), hi: 3.5 }, 'end', 9, { duration: 20 }).time], [1.5, 3.5]);

// the ruler
assert.deepEqual([t.ruler(20).big, t.ruler(200).big, t.clock(65.25), t.clock(5, false), t.clock(0.5, false)], [5, 0.5, '1:05.2', '0:05', '0:00.5']);
console.log('ok');
