import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';

const read = file => readFileSync(new URL('../docs/' + file, import.meta.url), 'utf8');
const url = 'https://offers.greatclips.com/test';
const tick = () => new Promise(resolve => setImmediate(resolve));

for (const source of ['home', 'city', 'salon']) {
  test(source + ' offers email-only delivery and retry', async t => {
    const home = source === 'home';
    const html = home ? read('index.html') : '<div id="liveCoupons"></div>';
    assert.doesNotMatch(html, /zernio-coupon-option|coupon-day-pass|chat\.whatsapp/i);
    const dom = new JSDOM(html, {runScripts:'outside-only', url:'https://greatclipsdeal.com/?subscribed=1'});
    t.after(() => dom.window.close());
    const w = dom.window;
    const events = [], requests = [], opened = [], errors = [];
    w.localStorage.setItem('gcd_subscribed','1');
    w.AbortSignal = AbortSignal;
    w.alert = msg => errors.push(msg);
    w.open = link => opened.push(link);
    w.gtag = (...args) => events.push(args);
    w.fetch = async (endpoint, options) => {
      if (endpoint === '/data/coupons.json') return Response.json({coupons:[]});
      assert.equal(endpoint,'https://greatclips-email.mehulchaudhari.workers.dev');
      requests.push(JSON.parse(options.body));
      return Response.json({ok:requests.length > 1});
    };
    if (home) {
      const script = [...w.document.scripts].find(el => el.textContent.includes('EMAIL CAPTURE SYSTEM')).textContent;
      w.eval(script.slice(script.indexOf('let emailSession')));
      w.eval(read('assets/coupon-email.js'));
    } else {
      w.__GC_PAGE__ = {state:'AK', cityLabel:'Wasilla, AK'};
      const script = read('assets/city-coupons.js');
      assert.ok(script.startsWith(read('assets/coupon-email.js')));
      assert.doesNotMatch(script, /zernio-coupon-option|coupon-day-pass|chat\.whatsapp/i);
      w.eval(script);
    }
    const salon = source === 'salon' ? {street:'Main St',zip:'99654'} : null;
    const show = () => home ? w.getCoupon(url,'$9','US-wide','','') : w.gcOpenModal({url,price:'$9'},salon);
    show();
    const modal = w.document.querySelector(home ? '#emailModal' : '#gcEmailModal');
    const input = modal.querySelector('input');
    input.value = 'reader@example.org';
    const submit = () => (home ? w.submitEmail : w.gcSubmitEmail)({
      preventDefault(){}, target:modal.querySelector('form')
    });
    submit();
    submit();
    await tick();
    assert.equal(errors.length,1);
    assert.equal(requests.length,1);
    assert.equal(modal.querySelector('[type=submit]').disabled,false);
    submit();
    await tick();
    assert.equal(requests.length,2);
    assert.equal(requests[1].coupon_url,url);
    assert.equal(requests[1].email,input.value);
    if (salon) assert.equal(requests[1].zip_code,salon.zip);
    assert.equal(modal.querySelector(home?'#emailSuccessView':'#gcSuccessView').classList.contains('hidden'),false);
    assert.equal(requests.length,2);
    assert.doesNotMatch(modal.innerHTML, /skipEmail|openReadyCoupon|gcOpenCoupon|No thanks|offers\.greatclips\.com/i);
    assert.equal(modal.querySelectorAll('a,button:not([type=submit]):not([onclick*="Close"]):not([onclick*="close"])').length,0);
    assert.equal(opened.length,0);
    assert.deepEqual(events.map(e=>e[1]),['view','submit','error','submit','sent'].map(s=>'coupon_email_'+s));
    assert.ok(events.every(e=>e[2].coupon_source===source));
    assert.ok(!JSON.stringify(events).includes(input.value || 'reader@example.org'));
  });
}
