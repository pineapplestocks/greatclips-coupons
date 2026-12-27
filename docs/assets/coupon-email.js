// Shared by the homepage and the generated city/salon widget.
function trackCouponEmail(stage) {
  if (navigator.doNotTrack === '1' || navigator.globalPrivacyControl) return;
  window.gtag?.('event', 'coupon_email_' + stage, {
    coupon_source: window.__GC_PAGE__ ? (window.gcPendingSalon ? 'salon' : 'city') : 'home'
  });
}

async function sendCouponEmail(payload) {
  trackCouponEmail('submit');
  try {
    const response = await fetch('https://greatclips-email.mehulchaudhari.workers.dev', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(20000)
    });
    if (!response.ok || (await response.json()).ok !== true) throw new Error();
  } catch {
    trackCouponEmail('error');
    throw new Error("We couldn't confirm your coupon email. Check your address and try again.");
  }
  trackCouponEmail('sent');
}
