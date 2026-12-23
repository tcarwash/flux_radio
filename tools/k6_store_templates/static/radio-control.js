'use strict';
(() => {
  const app = document.getElementById('control-app');
  if (!app || !app.dataset.port || app.dataset.allowed !== 'yes') return;
  const token = app.dataset.token;
  const $ = id => document.getElementById(id);
  const message = $('control-message');
  const rigStart = $('rigctld-start'), rigStop = $('rigctld-stop');
  const interval = $('lcd-auto-interval');
  const controls = [...document.querySelectorAll('[data-key], [data-vfo], #capture-screen, #refresh-status, #tune-form button, #mode-form button')];
  const lcd = $('radio-lcd');
  let imageURL = null;
  let busy = false, bridgeBusy = false, runningBridge = false, bridgeState = 'stopped', iqBusy = false;
  let autoTimer = null, failures = 0, disposed = false;

  function tell(text, error = false) {
    message.textContent = text;
    message.classList.toggle('error', error);
  }
  function setBusy(active, label = '') {
    busy = active;
    // A persistent-height status strip prevents the LCD/keypad moving as
    // polling and button operations start and finish.
    $('control-activity').classList.toggle('is-busy', active);
    $('control-spinner').hidden = !active;
    $('control-activity-text').textContent = active ? label : 'No radio request in progress';
    controls.forEach(button => { button.disabled = active || iqBusy; });
    bridgeButtons();
  }
  function bridgeButtons() {
    rigStart.disabled = busy || iqBusy || bridgeBusy || ['running', 'starting', 'stopping'].includes(bridgeState);
    rigStop.disabled = busy || iqBusy || bridgeBusy || bridgeState !== 'running';
  }
  async function request(route, payload = {}, image = false) {
    const response = await fetch(route, {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({...payload, token})
    });
    if (!response.ok) {
      let text = `Request failed (${response.status})`;
      try { text = (await response.json()).error || text; } catch (_) { /* non-JSON failure */ }
      throw new Error(text);
    }
    return image ? response.blob() : response.json();
  }
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  function clearAuto() {
    if (autoTimer !== null) clearTimeout(autoTimer);
    autoTimer = null;
  }
  function scheduleAuto() {
    clearAuto();
    if (disposed || document.hidden || iqBusy || !Number(interval.value)) return;
    // No fixed setInterval: schedule AFTER completion, so slow serial calls
    // cannot overlap. Back off slightly if another process holds the cable.
    const delay = failures >= 3 ? Math.max(20000, Number(interval.value)) : Number(interval.value);
    autoTimer = setTimeout(() => {
      autoTimer = null;
      if (!busy && !bridgeBusy && !iqBusy && !document.hidden) perform('screenshot', {}, {automatic:true});
      else scheduleAuto();
    }, delay);
  }
  async function fetchScreen() {
    const blob = await request('/control/api/screenshot', {}, true);
    const nextURL = URL.createObjectURL(blob);
    const previous = imageURL;
    imageURL = nextURL;
    lcd.src = nextURL;
    lcd.hidden = false;
    $('lcd-placeholder').hidden = true;
    if (previous) URL.revokeObjectURL(previous);
    $('lcd-last-updated').textContent = `Updated ${new Date().toLocaleTimeString([], {hour:'numeric', minute:'2-digit', second:'2-digit'})}`;
    failures = 0;
  }
  function renderStatus(data) {
    if (!data || !Array.isArray(data.vfos) || data.vfos.length < 2) throw new Error('Incomplete radio status');
    $('connection-state').textContent = data.transmitting ? 'TX · connected' : 'RX · connected';
    $('connection-state').classList.add('online');
    $('radio-state').textContent = data.transmitting ? 'TX' : data.module_running ? 'Module' : data.sleeping ? 'Sleep' : 'RX';
    $('signal-state').textContent = `RSSI ${data.rssi_dbm ?? '—'} dBm`;
    $('battery-state').textContent = `Battery ${Number(data.battery_volts).toFixed(2)} V`;
    data.vfos.forEach((v, i) => {
      if (i > 1) return;
      $('vfo-' + (i ? 'b' : 'a')).textContent = (v.hz / 1e6).toFixed(5);
      $('vfo-' + (i ? 'b' : 'a') + '-mode').textContent = `${v.mode} · ${v.wide ? 'Wide' : 'Narrow'}${v.memory ? ' · Memory' : ''}`;
    });
    document.querySelectorAll('[data-vfo]').forEach(b => b.classList.toggle('active', Number(b.dataset.vfo) === data.master));
    const v = data.vfos[data.master];
    if (!v) throw new Error('Unsupported active VFO');
    $('vfo-feedback').textContent = `Active VFO ${data.master ? 'B' : 'A'}`;
    $('radio-mode').value = v.mode;
    $('radio-wide').value = String(!!v.wide);
    if (document.activeElement !== $('tune-hz')) $('tune-hz').value = (v.hz / 1e6).toFixed(5);
  }
  async function perform(action, payload = {}, opts = {}) {
    if (busy || bridgeBusy || iqBusy || disposed) {
      if (!opts.automatic) tell('The radio is busy. Try again when the current command finishes.');
      return false;
    }
    clearAuto();
    const labels = {status:'Reading radio status…', screenshot:'Refreshing LCD…',
      key:`Sending ${payload.key} key…`, tune:'Tuning VFO…', vfo:'Selecting VFO…', mode:'Changing mode…'};
    setBusy(true, labels[action] || 'Reading radio…');
    try {
      if (action === 'screenshot') {
        await fetchScreen();
        if (!opts.automatic && !opts.quiet) tell('Screen refreshed');
      } else {
        const data = await request('/control/api/' + action, payload);
        if (data && Array.isArray(data.vfos)) renderStatus(data);
        if (action === 'status') {
          if (!opts.quiet) tell('Radio status updated');
        } else {
          tell(action === 'key' ? `${payload.key} press sent` : `${action} complete`);
          // Virtual keys are queued by firmware: allow an LCD scan before
          // reading the pixels. These actions run IN SEQUENCE on one browser tab.
          await sleep(450);
          $('control-activity-text').textContent = 'Reading updated LCD…';
          await fetchScreen();
          // A virtual key can change VFO or mode without the original response
          // containing updated status. Refresh telemetry after the LCD.
          if (action === 'key') renderStatus(await request('/control/api/status'));
        }
      }
      return true;
    } catch (e) {
      if (action === 'screenshot') {
        failures++;
        $('lcd-last-updated').textContent = failures >= 3 ? 'Refresh failed · retrying slowly' : 'Refresh failed · retrying';
      }
      if (opts.automatic) {
        $('lcd-last-updated').textContent = 'Auto-refresh failed · retrying';
        // Do not replace the last good LCD with a blank screen.
      } else {
        tell(e.message, true);
        if (!lcd.src) $('connection-state').textContent = 'Unavailable';
      }
      return false;
    } finally {
      setBusy(false);
      scheduleAuto();
    }
  }
  $('refresh-status').onclick = () => perform('status');
  $('capture-screen').onclick = () => perform('screenshot');
  document.querySelectorAll('[data-key]').forEach(b => b.onclick = () => perform('key', {key:b.dataset.key, long:$('long-press').checked}));
  document.querySelectorAll('[data-vfo]').forEach(b => b.onclick = () => perform('vfo', {index:Number(b.dataset.vfo)}));
  $('tune-form').onsubmit = e => {
    e.preventDefault();
    const n = Number($('tune-hz').value);
    if (!Number.isFinite(n) || !$('tune-hz').value) return tell('Enter a frequency', true);
    perform('tune', {hz:Math.round(n*1e6)});
  };
  $('mode-form').onsubmit = e => {
    e.preventDefault();
    perform('mode', {mode:$('radio-mode').value, wide:$('radio-wide').value === 'true'});
  };
  interval.onchange = () => {
    failures = 0;
    $('lcd-last-updated').textContent = interval.value ? 'Auto-refresh enabled' : 'Auto-refresh off';
    scheduleAuto();
  };
  function showBridge(data) {
    bridgeState = data.state;
    runningBridge = data.state === 'running';
    $('rigctld-state').textContent = data.state;
    $('rigctld-port').disabled = runningBridge;
    if (runningBridge && data.listen_port) $('rigctld-port').value = data.listen_port;
    const command = $('rigctld-command');
    command.hidden = !runningBridge;
    if (runningBridge) command.textContent = `rigctl -m 2 -r ${data.listen_host}:${data.listen_port} f`;
    if (data.error) tell(data.error, true);
    bridgeButtons();
  }
  async function bridge(action, payload = {}) {
    if (bridgeBusy || busy || iqBusy || disposed) return;
    bridgeBusy = true;
    clearAuto();
    setBusy(true, action === 'status' ? 'Checking Hamlib bridge…' : `${action === 'start' ? 'Starting' : 'Stopping'} Hamlib bridge…`);
    try { showBridge(await request('/control/rigctld/' + action, payload)); }
    catch (e) { tell(e.message, true); }
    finally { bridgeBusy = false; setBusy(false); scheduleAuto(); }
  }
  $('rigctld-form').onsubmit = e => {
    e.preventDefault();
    bridge('start', {confirm:'start', listen_port:Number($('rigctld-port').value)});
  };
  rigStop.onclick = () => bridge('stop', {confirm:'stop'});
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) clearAuto();
    else if (!busy && !iqBusy && Number(interval.value)) perform('screenshot', {}, {automatic:true});
  });
  window.addEventListener('pagehide', () => {
    disposed = true;
    clearAuto();
    if (imageURL) URL.revokeObjectURL(imageURL);
  });
  window.addEventListener('pageshow', event => {
    // Pages restored from back/forward cache do not rerun this script.
    if (event.persisted && disposed) {
      disposed = false;
      imageURL = null;
      if (!document.hidden && !busy && !iqBusy && Number(interval.value)) perform('screenshot', {}, {automatic:true});
    }
  });
  // A live IQ capture temporarily owns the UART. Pause all automatic LCD
  // polls and local key/bridge actions until it releases or is rechecked.
  window.addEventListener('flux-iq-session', event => {
    iqBusy = !!(event.detail && event.detail.active);
    if (iqBusy) clearAuto(); else if (!busy) scheduleAuto();
    controls.forEach(button => { button.disabled = busy || iqBusy; });
    bridgeButtons();
  });
  // Initial LCD and telemetry appear without requiring a manual first click.
  (async () => {
    await bridge('status');
    if (disposed) return;
    await perform('status', {}, {quiet:true});
    if (disposed) return;
    await perform('screenshot', {}, {quiet:true});
  })();
})();
