'use strict';
(() => {
  const indicator = document.getElementById('radio-activity');
  if (!indicator) return;
  let started = false;
  let slowTimer = null;
  function reset() {
    started = false;
    indicator.hidden = true;
    document.documentElement.classList.remove('radio-operation-pending');
    document.getElementById('radio-activity-wait').hidden = true;
    if (slowTimer !== null) clearTimeout(slowTimer);
    slowTimer = null;
  }
  // Listen after existing confirm handlers: a declined confirmation must not
  // make the app appear busy. A full form POST cannot report server progress,
  // so this is a truthful "waiting for response" indicator, not a % progress bar.
  document.addEventListener('submit', event => {
    const form = event.target;
    if (event.defaultPrevented || !form.matches('form[data-radio-task]')) return;
    if (started) {
      event.preventDefault();
      return;
    }
    // Defer the real submit until the indicator has actually had a chance to
    // paint. Preserve clicked buttons with name/value (e.g. "Remove selected").
    event.preventDefault();
    const submitter = event.submitter;
    if (submitter && submitter.name) {
      const hidden = document.createElement('input');
      hidden.type = 'hidden';
      hidden.name = submitter.name;
      hidden.value = submitter.value;
      form.appendChild(hidden);
    }
    started = true;
    indicator.hidden = false;
    document.documentElement.classList.add('radio-operation-pending');
    document.getElementById('radio-activity-title').textContent = form.dataset.radioTask;
    document.getElementById('radio-activity-detail').textContent = form.dataset.radioDetail ||
      'Keep the cable connected until the operation finishes.';
    slowTimer = setTimeout(() => {
      document.getElementById('radio-activity-wait').hidden = false;
    }, 15000);
    let sent = false;
    const send = () => {
      if (sent || !started) return;
      sent = true;
      HTMLFormElement.prototype.submit.call(form);
    };
    // Two animation frames permit a visible UI paint; timer is a fallback in
    // inactive tabs where animation frames are throttled indefinitely.
    requestAnimationFrame(() => requestAnimationFrame(send));
    setTimeout(send, 180);
  });
  // Browser Back/Forward may restore the old page from the back-forward cache.
  window.addEventListener('pageshow', reset);
})();
