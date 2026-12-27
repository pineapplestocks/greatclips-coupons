import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import worker from '../cloudflare-worker/worker.js';

test('free coupon request sends the chosen link and records its salon only on acceptance', async t => {
  const db = new DatabaseSync(':memory:');
  t.after(() => db.close());
  db.exec('CREATE TABLE subscribers(email TEXT, location_name TEXT, city TEXT, state TEXT, coupon_url TEXT, subscribed_at TEXT)');
  const DB = {
    prepare(sql) {
      const stmt = db.prepare(sql);
      return {
        bind(...args) {
          return { all: () => ({results: stmt.all(...args)}), run: () => stmt.run(...args) };
        },
        run: () => stmt.run()
      };
    }
  };
  const env = { DB, BREVO_API_KEY: 'test', SENDER_EMAIL: 'sender@example.org' };
  const payload = {email: 'reader@example.org', price: '$5 off', coupon_url: 'https://offers.greatclips.com/test', city: 'Wasilla', state: 'AK', location_name: 'Main St', zip_code: '99654'};
  const request = data => worker.fetch(new Request('https://worker.test/', {
    method: 'POST', body: JSON.stringify(data)
  }), env, {});
  let accepted = false;
  const messages = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'https://api.brevo.com/v3/smtp/email');
    messages.push(JSON.parse(options.body));
    return Response.json({}, {status: accepted ? 201 : 503});
  });
  assert.equal((await request({...payload, email: 'invalid'})).status, 400);
  assert.equal((await request({...payload, coupon_url: 'https://example.org/'})).status, 400);
  assert.equal(messages.length, 0);
  assert.equal((await request(payload)).status, 500);
  assert.equal(db.prepare('SELECT count(*) FROM subscribers').get()['count(*)'], 0);
  accepted = true;
  assert.deepEqual(await (await request(payload)).json(), {ok:true});
  assert.equal(messages.length, 2);
  const message = messages[1];
  assert.equal(message.to[0].email, payload.email);
  assert.ok(message.htmlContent.includes(payload.coupon_url));
  assert.match(message.htmlContent, /unsubscribe/i);
  assert.doesNotMatch(message.htmlContent, /whatsapp|checkout/i);
  const {price, ...expected} = payload;
  const {subscribed_at, ...saved} = db.prepare('SELECT email,location_name,city,state,coupon_url,zip_code,subscribed_at FROM subscribers').get();
  assert.ok(Date.parse(subscribed_at));
  assert.deepEqual(saved, expected);
});
