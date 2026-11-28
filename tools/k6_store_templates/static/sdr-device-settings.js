'use strict';
(() => {
  const discover = document.getElementById('sdr-discover');
  const form = document.getElementById('sdr-settings-form');
  if (!discover || !form) return;
  const token = document.querySelector('main').dataset.token;
  const discoveryStatus = document.getElementById('sdr-discovery-status');
  const formStatus = document.getElementById('sdr-settings-status');
  const list = document.getElementById('sdr-index-list');
  async function result(response) {
    let data;
    try { data = await response.json(); }
    catch (_) { throw new Error(`Request failed (${response.status})`); }
    if (!response.ok) throw new Error(data.error || `Request rejected (${response.status})`);
    return data;
  }
  discover.addEventListener('click', async () => {
    discover.disabled = true;
    discoveryStatus.textContent = 'Enumerating USB receiver descriptions…';
    try {
      const data = await result(await fetch('/settings/sdr/discover', {
        method:'POST',credentials:'same-origin',cache:'no-store',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({token})
      }));
      list.replaceChildren();
      for (const device of data.devices) {
        const option = document.createElement('option');
        option.value = String(device.index);
        option.textContent = `${device.name}${device.serial ? ' · ' + device.serial : ''}`;
        list.appendChild(option);
      }
      discoveryStatus.textContent = data.devices.length ?
        `${data.devices.length} receiver(s) found; another program may own them.` :
        'No RTL-SDR receivers found.';
    } catch (error) { discoveryStatus.textContent = error.message; }
    finally { discover.disabled = false; }
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const button = document.getElementById('sdr-settings-save');
    button.disabled = true; formStatus.textContent = 'Saving…';
    try {
      const fields = new FormData(form);
      fields.set('token',token);
      const data = await result(await fetch('/settings/sdr', {
        method:'POST',credentials:'same-origin',cache:'no-store',body:fields
      }));
      formStatus.textContent = data.enabled ?
        `Receiver ${data.index} selected. No capture started.` : 'RTL-SDR disabled for this session.';
    } catch (error) { formStatus.textContent = error.message; }
    finally { button.disabled = false; }
  });
})();
