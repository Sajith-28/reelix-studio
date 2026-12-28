/**
 * REELIX — wakes the private online studio and tells the website where it is.
 *
 * The studio is a Vercel Sandbox (4 cores, 8 GB) that keeps its files while it sleeps. It holds client files and recordings,
 * so it is only woken, and its address only given, to a device that signed in with Google or knows the password (see _door.js).
 */

import { Sandbox } from '@vercel/sandbox';
import { fromGoogle, gated, goodPass, oldPass, openSession, passFor, same, sessionFor } from './_door.js';

export const config = { maxDuration: 120 };

const NAME = 'reelix', PORT = 8000, MINUTE = 60000;
const LONGEST = 45 * MINUTE; // the free plan's limit for one session
const START = '/vercel/reelix/backend/tools/studio_start.sh';

const wrong = []; // times of wrong passwords
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

async function ask(url) {
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(6000) });
    return res.ok ? await res.json() : null;
  } catch {
    return null;
  }
}

const usedUp = (e) => /quota|limit|paused|exceed|402|429/i.test(`${e?.message} ${JSON.stringify(e?.json || '')}`);

/** The machine, running. While it is still falling asleep (it saves its files then) it cannot be woken: that takes a moment and is waited for. */
async function getUp(until) {
  for (let odd = 0; ;) {
    try {
      return await Sandbox.get({ name: NAME, resume: true });
    } catch (e) {
      if (!/stopping|snapshotting/.test(`${e?.message} ${JSON.stringify(e?.json || '')}`)) odd += 1; // anything else is not cured by waiting long
      if (usedUp(e) || odd > 2 || Date.now() > until) throw e;
      console.warn('studio is not ready to wake yet:', e?.message);
      await wait(2000);
    }
  }
}

async function wake(pass, fresh) {
  const latest = Date.now() + 108000; // the website waits two minutes at most
  let box = await getUp(latest - 30000);
  let url = box.domain(PORT);
  const age = () => Date.now() - new Date(box.currentSession().startedAt || box.currentSession().createdAt).getTime();
  // A session ends after 45 minutes. Before a long job starts, an old one with nothing to do is renewed; files stay.
  if (fresh && age() > 25 * MINUTE && (await ask(`${url}/api/jobs?k=${pass}`))?.running === 0) {
    await box.stop();
    box = await getUp(latest - 30000);
    url = box.domain(PORT);
  }
  if (!(await ask(`${url}/api/door?k=${pass}`))?.open) {
    await box.runCommand({ cmd: 'bash', args: [START], detached: true });
    const until = latest;
    while (!(await ask(`${url}/api/door?k=${pass}`))?.open) {
      if (Date.now() > until) throw new Error('The studio did not start.');
      await wait(700);
    }
  }
  // It falls asleep by itself soon after the last call, so the free hours are only used while somebody works.
  const end = new Date(box.expiresAt || box.currentSession().requestedStopAt || 0).getTime();
  const more = Math.min(Date.now() + 15 * MINUTE, Date.now() - age() + LONGEST - 5000) - end;
  if (more > MINUTE) await box.extendTimeout(more).catch(() => {});
  return { url, left: Math.round((LONGEST - age()) / 1000) };
}

export default async function handler(req, res) {
  const { env } = process;
  res.setHeader('Cache-Control', 'no-store');
  if (req.method === 'GET') { // what the sign-in page has to show, and the question of the open server whether a pass is good
    const { check } = req.query || {};
    return res.status(200).json(check !== undefined ? { open: !gated(env) || goodPass(env, check) } : { gate: gated(env), google: gated(env) ? env.GOOGLE_CLIENT_ID : null, password: Boolean(env.REELIX_PASSWORD) });
  }
  if (req.method !== 'POST') return res.status(405).json({ detail: 'GET or POST only.' });
  if (!env.REELIX_ACCESS_CODE || !(env.REELIX_PASSWORD || gated(env))) return res.status(503).json({ detail: 'The studio is not set up.' });
  const { code, pass, session, google, fresh } = req.body || {};
  if (code) {
    while (wrong.length && wrong[0] < Date.now() - 5 * MINUTE) wrong.shift();
    if (wrong.length >= 10) return res.status(429).json({ detail: 'Too many wrong passwords. Wait five minutes and try again.' });
  }
  const refuse = async (detail) => { await wait(800); return res.status(401).json({ detail }); };
  const known = Boolean(env.REELIX_PASSWORD) && Boolean(code) && same(String(code).trim(), env.REELIX_PASSWORD);
  if (code && !known) { wrong.push(Date.now()); return refuse('That password is not right.'); }
  let who = {};
  if (gated(env)) {
    if (google) {
      const said = await fromGoogle(env, google).catch((e) => { console.error('google', e); return { refused: 'Google does not answer right now. Please try again.' }; });
      if (said.refused) return refuse(said.refused);
      who = { email: said.email, session: sessionFor(env, said.email) };
    } else if (known) who = { email: 'password', session: sessionFor(env, 'password') };
    else who = openSession(env, session);
    if (!who) return refuse('Please sign in again.');
    if (google || known) return res.status(200).json({ ...who, pass: passFor(env) }); // the page opens at once and wakes the studio itself
  } else {
    if (!known && !same(pass, oldPass(env)) && !goodPass(env, pass)) return refuse('That password is not right.');
    who = { keep: oldPass(env) };
  }
  const now = passFor(env);
  try {
    return res.status(200).json({ ...(await wake(now, Boolean(fresh))), pass: now, ...who });
  } catch (e) {
    console.error('studio', e);
    const used = usedUp(e);
    return res.status(503).json({ detail: used ? 'The free hours of the studio are used up for this month.' : 'The studio could not be started. Try again in a minute.', used, pass: now, ...who });
  }
}
