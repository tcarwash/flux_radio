'use strict';
(() => {
  const app = document.getElementById('control-app');
  const form = document.getElementById('iq-analyze-form');
  if (!app || !form) return;
  const $ = id => document.getElementById(id);
  const state = $('iq-analyze-state');
  const start = $('iq-analyze-start');
  const results = $('iq-analysis-results');
  const audio = $('iq-fm-audio');
  let objectURL = null;
  let inFlight = false;

  function releaseAudio() {
    if (objectURL) URL.revokeObjectURL(objectURL);
    objectURL = null;
    audio.removeAttribute('src');
    $('iq-audio-section').hidden = true;
  }
  function plotSpectrum(values, minHz, maxHz) {
    const canvas = $('iq-spectrum'), ctx = canvas.getContext('2d');
    const w = canvas.width, h = canvas.height, left = 40, right = w - 12, top = 12, bottom = h - 30;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = '#111c14'; ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = '#526148'; ctx.lineWidth = 1;
    ctx.font = '12px monospace'; ctx.fillStyle = '#adb99c';
    for (let db = -120; db <= 0; db += 30) {
      const y = bottom - (db + 120) / 120 * (bottom - top);
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(right, y); ctx.stroke();
      ctx.fillText(`${db}`, 2, y + 4);
    }
    const labels = [minHz, minHz / 2, 0, maxHz / 2, maxHz];
    labels.forEach((freq, i) => {
      const x = left + i * (right - left) / 4;
      ctx.fillText(`${Math.round(freq / 1000 * 100) / 100}k`, x - 19, h - 9);
    });
    ctx.beginPath();
    values.forEach((db, i) => {
      const x = left + i * (right - left) / (values.length - 1);
      const y = bottom - (Math.max(-120, Math.min(0, db)) + 120) / 120 * (bottom - top);
      if (!i) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = '#c8f16d'; ctx.lineWidth = 2; ctx.stroke();
  }
  function plotWaterfall(rows) {
    const canvas = $('iq-waterfall'), ctx = canvas.getContext('2d');
    const w = canvas.width, h = canvas.height, left = 40, right = w - 12, top = 12, bottom = h - 20;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = '#101710'; ctx.fillRect(0, 0, w, h);
    const cw = (right - left) / rows[0].length, ch = (bottom - top) / rows.length;
    rows.forEach((values, y) => values.forEach((db, x) => {
      const v = Math.max(0, Math.min(1, (db + 105) / 85));
      const r = Math.round(17 + 194 * v), g = Math.round(33 + 203 * v), b = Math.round(29 + 94 * v);
      ctx.fillStyle = `rgb(${r},${g},${b})`;
      ctx.fillRect(left + x * cw, top + y * ch, cw + 0.3, ch + 0.3);
    }));
    ctx.font = '12px monospace'; ctx.fillStyle = '#adb99c';
    ctx.fillText('Earlier', 1, top + 9); ctx.fillText('Later', 1, bottom);
  }
  function render(data) {
    if (!Array.isArray(data.spectrum) || data.spectrum.length !== 128 ||
        !Array.isArray(data.waterfall) || !data.waterfall.length ||
        !data.waterfall.every(row => Array.isArray(row) && row.length === 128)) {
      throw new Error('Incomplete IQ analysis data');
    }
    plotSpectrum(data.spectrum, data.frequency_min_hz, data.frequency_max_hz);
    plotWaterfall(data.waterfall);
    const c = data.capture_checks;
    const peak = data.peak_offset_hz_approx === null ? 'no measurable spectral peak' :
      `peak near ${data.peak_offset_hz_approx} Hz from IQ center`;
    const overload = c.clips ? ` · WARNING: ${c.clips} clipping indications` : ' · 0 clipping indications';
    $('iq-capture-summary').textContent = `${c.samples} IQ samples · ${c.frames} frames · ${Math.round(data.sample_rate_hz)} samples/s (mean) · ${data.duration_s_approx}s approx · no reported gaps/overruns${overload} · ${peak}`;
    $('iq-analysis-caution').textContent = data.axis_note;
    if (data.audio_wav_base64) {
      const decoded = atob(data.audio_wav_base64);
      const bytes = new Uint8Array(decoded.length);
      for (let i = 0; i < decoded.length; i++) bytes[i] = decoded.charCodeAt(i);
      objectURL = URL.createObjectURL(new Blob([bytes], {type:'audio/wav'}));
      audio.src = objectURL;
      $('iq-audio-section').hidden = false;
    }
    results.hidden = false;
  }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (inFlight) return;
    inFlight = true; start.disabled = true;
    releaseAudio(); results.hidden = true;
    state.textContent = 'Validating IQ archive and producing offline analysis…';
    try {
      const formData = new FormData(form);
      formData.set('token', app.dataset.token);
      formData.set('fm', $('iq-fm-preview').checked ? 'yes' : 'no');
      const response = await fetch('/control/iq/analyze', {
        method:'POST', credentials:'same-origin', cache:'no-store', body:formData
      });
      let data;
      try { data = await response.json(); }
      catch (_) { throw new Error(`Analysis failed (${response.status})`); }
      if (!response.ok) throw new Error(data.error || 'Analysis rejected the capture');
      render(data);
      state.textContent = 'Verified capture analyzed. No radio access or RF qualification was performed.';
    } catch (error) {
      state.textContent = error.message;
      results.hidden = true;
    } finally { inFlight = false; start.disabled = false; }
  });
  const liveForm = $('iq-live-form');
  if (liveForm) {
    const liveState = $('iq-live-state'), recheck = $('iq-live-recheck');
    const liveStart = $('iq-live-start');
    let pendingId = null, polling = false, timer = null;
    const radioSession = active => window.dispatchEvent(new CustomEvent('flux-iq-session', {detail:{active}}));
    async function job(action, payload = {}) {
      const response = await fetch(`/control/iq/job/${action}`, {
        method:'POST', credentials:'same-origin', cache:'no-store',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...payload,token:app.dataset.token})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `IQ capture failed (${response.status})`);
      return data;
    }
    function present(data) {
      liveState.textContent = data.message || data.error || data.phase;
      recheck.hidden = data.phase !== 'uncertain';
      if (data.phase === 'complete') {
        releaseAudio();
        render(data.result);
        state.textContent = 'Verified live IQ capture analyzed. FM audio remains experimental.';
      }
      const blocked = ['preflight','capturing','uncertain'].includes(data.phase);
      radioSession(blocked);
      liveStart.disabled = blocked;
      return blocked;
    }
    async function poll() {
      if (polling || !pendingId) return;
      polling = true;
      try {
        const current = await job('status',{id:pendingId});
        if (present(current) && current.phase !== 'uncertain') {
          timer = setTimeout(poll, 850);
        } else if (current.phase !== 'uncertain') pendingId = null;
      } catch (error) {
        liveState.textContent = `Status unknown: ${error.message}. Do not start another capture; inspect the radio.`;
        radioSession(true);
      } finally { polling = false; }
    }
    liveForm.addEventListener('submit', async event => {
      event.preventDefault();
      if (pendingId || !liveForm.reportValidity()) return;
      const hz = Math.round(Number($('iq-live-frequency').value) * 1e6);
      const ms = Number($('iq-live-duration').value);
      if (!Number.isSafeInteger(hz)) return;
      liveStart.disabled = true;
      liveState.textContent = 'Requesting exclusive IQ serial session…';
      radioSession(true);
      try {
        const data = await job('start', {confirm:'capture',rx_only_ack:true,
                                        hz,ms,fm:$('iq-live-fm').checked});
        pendingId = data.id;
        present(data);
        poll();
      } catch (error) {
        liveState.textContent = error.message;
        radioSession(false);
        liveStart.disabled = false;
      }
    });
    recheck.addEventListener('click',async () => {
      recheck.disabled = true;
      try {
        const data = await job('recheck',{confirm:'recheck'});
        present(data);
        pendingId = null;
      } catch (error) { liveState.textContent = error.message; radioSession(true); }
      finally { recheck.disabled = false; }
    });
    // Reloading the page must not start another capture. Rejoin only the
    // authenticated current job; no hardware access is sent by this request.
    job('current').then(data => {
      if (data.phase === 'idle') return;
      pendingId = data.id;
      if (present(data) && data.phase !== 'uncertain') poll();
      else if (data.phase !== 'uncertain') pendingId = null;
    }).catch(() => {});
    window.addEventListener('pagehide', () => { if (timer) clearTimeout(timer); });
  }
  window.addEventListener('pagehide', releaseAudio);
})();
