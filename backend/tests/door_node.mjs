// The front door of the website without the website: node door_node.mjs. Started by test_access.py.
import assert from 'node:assert/strict';
import { createSign, generateKeyPairSync } from 'node:crypto';
import { fromGoogle, gated, goodPass, oldPass, openSession, passFor, plainEmail, sessionFor } from '../../api/_door.js';

const env = { REELIX_ACCESS_CODE: 'Abcd-efgh-2345', GOOGLE_CLIENT_ID: 'me.apps.googleusercontent.com', REELIX_EMAILS: 'Some.One@gmail.com, team@example.com', REELIX_PASSWORD: 'long one' };
assert.equal(plainEmail(' Some.One+x@GoogleMail.com '), 'someone@gmail.com');
assert.equal(plainEmail('a.b@example.com'), 'a.b@example.com');
assert.ok(gated(env) && !gated({ ...env, REELIX_EMAILS: ' ' }) && !gated({ ...env, GOOGLE_CLIENT_ID: '' }) && !gated({ ...env, REELIX_ACCESS_CODE: '' }));

const day = Math.floor(Date.now() / 86400000);
assert.deepEqual([-3, -2, 0, 1, 2].map((d) => goodPass(env, passFor(env, day + d))), [false, true, true, true, false]);
assert.ok(!goodPass(env, oldPass(env)) && !goodPass(env, '') && !goodPass({}, passFor({}, day)));

const s = sessionFor(env, 'someone@gmail.com');
assert.equal(openSession(env, s).email, 'someone@gmail.com');
assert.equal(openSession(env, s).session, s, 'a fresh session is kept');
assert.equal(openSession({ ...env, REELIX_EMAILS: 'team@example.com' }, s), null, 'off the list, out of the door');
assert.equal(openSession({ ...env, REELIX_ACCESS_CODE: 'other' }, s), null);
const forged = `${Buffer.from(JSON.stringify({ email: 'team@example.com', till: Date.now() + 1e9 })).toString('base64url')}.${s.split('.')[1]}`;
assert.equal(openSession(env, forged), null);
for (const bad of [null, '', 'x', 'x.y', {}]) assert.equal(openSession(env, bad), null);
const p = sessionFor(env, 'password');
assert.ok(openSession(env, p) && !openSession({ ...env, REELIX_PASSWORD: 'new one' }, p) && !openSession({ ...env, REELIX_PASSWORD: '' }, p));
const real = Date.now;
Date.now = () => real() + 20 * 86400000;
assert.notEqual(openSession(env, s).session, s, 'a visit in the second half starts the days again');
Date.now = () => real() + 31 * 86400000;
assert.equal(openSession(env, s), null);
Date.now = real;

const pair = generateKeyPairSync('rsa', { modulusLength: 2048 });
const stranger = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...pair.publicKey.export({ format: 'jwk' }), kid: 'k1' };
const find = async () => [jwk];
const now = Math.floor(Date.now() / 1000);
const token = (more = {}, head = {}, key = pair.privateKey) => {
  const body = [{ alg: 'RS256', kid: 'k1', ...head }, { iss: 'https://accounts.google.com', aud: env.GOOGLE_CLIENT_ID, iat: now, exp: now + 3600, email: 'someone@gmail.com', email_verified: true, ...more }].map((x) => Buffer.from(JSON.stringify(x)).toString('base64url')).join('.');
  return `${body}.${createSign('RSA-SHA256').update(body).sign(key).toString('base64url')}`;
};
assert.equal((await fromGoogle(env, token(), find)).email, 'someone@gmail.com');
assert.match((await fromGoogle(env, token({ email: 'thief@gmail.com' }), find)).refused, /thief@gmail\.com is not allowed/);
for (const [name, t] of Object.entries({ 'another app': token({ aud: 'x' }), 'another issuer': token({ iss: 'https://evil.example' }), 'too old': token({ exp: now - 120 }), 'not verified': token({ email_verified: false }),
  'signed by a stranger': token({}, {}, stranger.privateKey), 'unknown key': token({}, { kid: 'k9' }), 'no signature': token({}, { alg: 'none' }), nonsense: 'a.b.c', empty: '' })) {
  const got = await fromGoogle(env, t, find);
  assert.ok(got.refused && !got.email, name);
}
console.log(JSON.stringify({ pass: passFor(env) }));
