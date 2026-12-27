/**
 * REELIX — wakes the private online studio and tells the website where it is.
 *
 * The studio is a Vercel Sandbox (4 cores, 8 GB) that keeps its files while it sleeps. It holds client files and recordings,
 * so it is only woken, and its address only given, in exchange for the password (REELIX_PASSWORD). The pass a device then
 * keeps is made from a long secret (REELIX_ACCESS_CODE), so the studio itself cannot be opened by guessing passwords.
 */

import { createHash, createHmac, timingSafeEqual } from 'node:crypto';
import { Sandbox } from '@vercel/sandbox';

export const config = { maxDuration: 120 };

const NAME = 'reelix', PORT = 8000, MINUTE = 60000;
const LONGEST = 45 * MINUTE; // the free plan's limit for one session
const START = '/vercel/reelix/backend/tools/studio_start.sh';

const passFor = (code) => createHmac('sha256', String(code || '').toLowerCase().replace(/[^a-z0-9]/g, '')).update('reelix studio').digest('hex');
const same = (a, b) => timingSafeEqual(createHash('sha256').update(String(a)).digest(), createHash('sha256').update(String(b)).digest());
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

async function wake(pass, fresh) {
  let box = await Sandbox.get({ name: NAME, resume: true });
  let url = box.domain(PORT);
  const age = () => Date.now() - new Date(box.currentSession().startedAt || box.currentSession().createdAt).getTime();
  // A session ends after 45 minutes. Before a long job starts, an old one with nothing to do is renewed; files stay.
  if (fresh && age() > 25 * MINUTE && (await ask(`${url}/api/jobs?k=${pass}`))?.running === 0) {
    await box.stop();
    box = await Sandbox.get({ name: NAME, resume: true });
    url = box.domain(PORT);
  }
  if (!(await ask(`${url}/api/door?k=${pass}`))?.open) {
    await box.runCommand({ cmd: 'bash', args: [START], detached: true });
    const until = Date.now() + 100000;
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
  res.setHeader('Cache-Control', 'no-store');
  if (req.method !== 'POST') return res.status(405).json({ detail: 'POST only.' });
  if (!process.env.REELIX_ACCESS_CODE || !process.env.REELIX_PASSWORD) return res.status(503).json({ detail: 'The studio is not set up.' });
  const { code, pass, fresh } = req.body || {};
  const real = passFor(process.env.REELIX_ACCESS_CODE);
  if (code) {
    while (wrong.length && wrong[0] < Date.now() - 5 * MINUTE) wrong.shift();
    if (wrong.length >= 10) return res.status(429).json({ detail: 'Too many wrong passwords. Wait five minutes and try again.' });
  }
  if (!(code ? same(String(code).trim(), process.env.REELIX_PASSWORD) : same(pass, real))) {
    if (code) wrong.push(Date.now());
    await wait(800);
    return res.status(401).json({ detail: 'That password is not right.' });
  }
  try {
    return res.status(200).json({ ...(await wake(real, Boolean(fresh))), pass: real });
  } catch (e) {
    console.error('studio', e);
    const used = /quota|limit|paused|exceed|402|429/i.test(`${e?.message} ${JSON.stringify(e?.json || '')}`);
    return res.status(503).json({ detail: used ? 'The free hours of the studio are used up for this month.' : 'The studio could not be started. Try again in a minute.', used });
  }
}
