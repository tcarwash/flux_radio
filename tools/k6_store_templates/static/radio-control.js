'use strict';
(() => {
  const app = document.getElementById('control-app');
  if (!app || !app.dataset.port || app.dataset.allowed !== 'yes') return;
  const token = app.dataset.token;
  const $ = id => document.getElementById(id);
  const message = $('control-message');
  const rigStart = $('rigctld-start'), rigStop = $('rigctld-stop');
  let imageURL = null, inFlight = false, runningBridge = false;
  function tell(text, error = false) {
    message.textContent = text;
    message.classList.toggle('error', error);
  }
  async function request(route, payload = {}, image = false) {
    const response = await fetch(route, {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({...payload, token})
    });
    if (!response.ok) {
      let text = `Request failed (${response.status})`;
      try { text = (await response.json()).error || text; } catch (_) {}
      throw new Error(text);
    }
    return image ? response.blob() : response.json();
  }
  async function radio(action, payload = {}, image = false) {
    if (inFlight) return;
    inFlight = true;
    try {
      const data = await request('/control/api/' + action, payload, image);
      if (action === 'screenshot') {
        if (imageURL) URL.revokeObjectURL(imageURL);
        imageURL = URL.createObjectURL(data);
        const lcd = $('radio-lcd');
        lcd.src = imageURL;
        lcd.hidden = false;
        $('lcd-placeholder').hidden = true;
        tell('Screen refreshed');
      } else if (data && Array.isArray(data.vfos)) {
        renderStatus(data);
        tell(action === 'status' ? 'Radio status updated' : 'Radio accepted ' + action);
      } else {
        tell(data.queued ? `${data.key}: ${data.gesture} press queued` : action + ' complete');
      }
    } catch (e) { tell(e.message, true); }
    finally { inFlight = false; }
  }
  function renderStatus(data) {
    $('connection-state').textContent = data.transmitting ? 'TX · connected' : 'RX · connected';
    $('connection-state').classList.add('online');
    $('radio-state').textContent = data.transmitting ? 'TX' : data.sleeping ? 'Sleep' : 'RX';
    $('signal-state').textContent = `RSSI ${data.rssi_dbm ?? '—'} dBm`;
    $('battery-state').textContent = `Battery ${Number(data.battery_volts).toFixed(2)} V`;
    data.vfos.forEach((v, i) => {
      $('vfo-' + (i ? 'b' : 'a')).textContent = (v.hz / 1e6).toFixed(5);
      $('vfo-' + (i ? 'b' : 'a') + '-mode').textContent = `${v.mode} · ${v.wide ? 'Wide' : 'Narrow'}${v.memory ? ' · Memory' : ''}`;
    });
    document.querySelectorAll('[data-vfo]').forEach(b => b.classList.toggle('active', Number(b.dataset.vfo) === data.master));
    const v = data.vfos[data.master];
    $('vfo-feedback').textContent = `Active VFO ${data.master ? 'B' : 'A'}`;
    $('radio-mode').value = v.mode;
    $('radio-wide').value = String(!!v.wide);
    if (document.activeElement !== $('tune-hz')) $('tune-hz').value = (v.hz / 1e6).toFixed(5);
  }
  $('refresh-status').onclick = () => radio('status');
  $('capture-screen').onclick = () => radio('screenshot', {}, true);
  document.querySelectorAll('[data-key]').forEach(b => b.onclick = () => radio('key', {key:b.dataset.key, long:$('long-press').checked}));
  document.querySelectorAll('[data-vfo]').forEach(b => b.onclick = () => radio('vfo', {index:Number(b.dataset.vfo)}));
  $('tune-form').onsubmit = e => {
    e.preventDefault();
    const n = Number($('tune-hz').value);
    if (!Number.isFinite(n) || !$('tune-hz').value) return tell('Enter a frequency', true);
    radio('tune', {hz:Math.round(n*1e6)});
  };
  $('mode-form').onsubmit = e => {
    e.preventDefault();
    radio('mode', {mode:$('radio-mode').value, wide:$('radio-wide').value === 'true'});
  };
  function showBridge(data) {
    runningBridge = data.state === 'running';
    $('rigctld-state').textContent = data.state;
    rigStart.disabled = runningBridge || data.state === 'starting' || data.state === 'stopping';
    rigStop.disabled = !runningBridge;
    $('rigctld-port').disabled = runningBridge;
    if (runningBridge && data.listen_port) $('rigctld-port').value = data.listen_port;
    const command = $('rigctld-command');
    command.hidden = !runningBridge;
    if (runningBridge) command.textContent = `rigctl -m 2 -r ${data.listen_host}:${data.listen_port} f`;
    if (data.error) tell(data.error, true);
  }
  async function bridge(action, payload = {}) {
    try { showBridge(await request('/control/rigctld/' + action, payload)); }
    catch (e) { tell(e.message, true); }
  }
  $('rigctld-form').onsubmit = e => {
    e.preventDefault();
    bridge('start', {confirm:'start', listen_port:Number($('rigctld-port').value)});
  };
  rigStop.onclick = () => bridge('stop', {confirm:'stop'});
  bridge('status'); // local process state, does not open serial
})();
