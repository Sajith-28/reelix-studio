/**
 * REELIX — who may come in. (The underscore keeps Vercel from serving this file as an address of its own.)
 *
 * With GOOGLE_CLIENT_ID and REELIX_EMAILS set, the whole app is behind Google sign-in: only the addresses on that list get a session.
 * A session belongs to one address and is checked against the list on every visit, so taking an address off the list ends it. For the
 * servers a session is exchanged for a pass that is good for a few days. Everything is signed with the long secret REELIX_ACCESS_CODE;
 * nothing has to be stored, so there is no database. backend/services/access.py checks the same passes: change them together.
 */

import { createHash, createHmac, createPublicKey, timingSafeEqual, verify as rsaVerify } from 'node:crypto';

const DAY = 86400000;
const LASTS = 30; // days a device stays signed in; every visit in the second half starts them again
const hash = (v) => createHash('sha256').update(String(v ?? '')).digest();
export const same = (a, b) => timingSafeEqual(hash(a), hash(b));
const secret = (env) => String(env.REELIX_ACCESS_CODE || '').toLowerCase().replace(/[^a-z0-9]/g, '');
const sign = (env, text) => createHmac('sha256', secret(env)).update(text).digest('hex');

/** One spelling for every address: Gmail ignores dots and what follows a plus. */
export function plainEmail(email) {
  const [name, host] = String(email || '').trim().toLowerCase().split('@');
  if (!name || !host) return '';
  return /^(gmail|googlemail)\.com$/.test(host) ? `${name.split('+')[0].replace(/\./g, '')}@gmail.com` : `${name}@${host}`;
}
const allowed = (env) => String(env.REELIX_EMAILS || '').split(/[\s,;]+/).map(plainEmail).filter(Boolean);
export const gated = (env) => Boolean(secret(env) && env.GOOGLE_CLIENT_ID && allowed(env).length);

// ── passes for the servers ──
const today = () => Math.floor(Date.now() / DAY);
export const passFor = (env, day = today()) => `${day}.${sign(env, `reelix studio ${day}`)}`;
export function goodPass(env, pass) {
  const day = Number(/^(\d{5})\.[0-9a-f]{64}$/.exec(String(pass || ''))?.[1] || 0);
  return Boolean(secret(env)) && day >= today() - 2 && day <= today() + 1 && same(pass, passFor(env, day));
}
/** The pass a device kept while there was only a password. */
export const oldPass = (env) => sign(env, 'reelix studio');

// ── sessions of devices ──
const mark = (env) => sign(env, `password ${env.REELIX_PASSWORD || ''}`).slice(0, 16); // another password ends the sessions made with the old one
export function sessionFor(env, email) {
  const body = Buffer.from(JSON.stringify({ email, till: Date.now() + LASTS * DAY, ...(email === 'password' ? { mark: mark(env) } : {}) })).toString('base64url');
  return `${body}.${sign(env, `session ${body}`)}`;
}
/** { email, session } of a device that is still welcome, or null. */
export function openSession(env, session) {
  const [body, signature] = String(session || '').split('.');
  if (!body || !signature || !secret(env) || !same(signature, sign(env, `session ${body}`))) return null;
  let said;
  try { said = JSON.parse(Buffer.from(body, 'base64url').toString('utf8')); } catch { return null; }
  if (!(said.till > Date.now())) return null;
  if (said.email === 'password' ? !env.REELIX_PASSWORD || said.mark !== mark(env) : !allowed(env).includes(plainEmail(said.email))) return null;
  return { email: said.email, session: said.till - Date.now() < (LASTS / 2) * DAY ? sessionFor(env, said.email) : session };
}

// ── Google ──
let keys = { at: 0, list: [] };
async function googleKeys(kid) {
  if (!keys.list.some((k) => k.kid === kid) || Date.now() - keys.at > 6 * 3600000) {
    if (Date.now() - keys.at < 30000) return keys.list; // an unknown key is not asked for again and again
    const res = await fetch('https://www.googleapis.com/oauth2/v3/certs', { signal: AbortSignal.timeout(8000) });
    if (!res.ok) throw new Error('Google did not answer.');
    keys = { at: Date.now(), list: (await res.json()).keys || [] };
  }
  return keys.list;
}

/** The address in Google's signed answer: { email } when it may come in, else { refused, email }. */
export async function fromGoogle(env, token, find = googleKeys) {
  const no = { refused: 'Google sign-in did not work. Please try again.' };
  const parts = String(token || '').split('.');
  if (parts.length !== 3) return no;
  let head;
  let said;
  try { [head, said] = parts.slice(0, 2).map((p) => JSON.parse(Buffer.from(p, 'base64url').toString('utf8'))); } catch { return no; }
  if (head.alg !== 'RS256') return no;
  const jwk = (await find(head.kid)).find((k) => k.kid === head.kid);
  if (!jwk || !rsaVerify('RSA-SHA256', Buffer.from(parts.slice(0, 2).join('.')), createPublicKey({ key: jwk, format: 'jwk' }), Buffer.from(parts[2], 'base64url'))) return no;
  const now = Date.now() / 1000;
  if (said.aud !== env.GOOGLE_CLIENT_ID || !['accounts.google.com', 'https://accounts.google.com'].includes(said.iss) || !(said.exp > now - 60) || !(said.iat < now + 300)) return no;
  if (said.email_verified !== true || !said.email) return no;
  if (!allowed(env).includes(plainEmail(said.email))) return { refused: `${said.email} is not allowed to use this app. Choose another Google account.`, email: said.email };
  return { email: said.email };
}
