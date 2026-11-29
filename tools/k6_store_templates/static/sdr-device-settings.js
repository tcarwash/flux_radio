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
  const preview = document.getElementById('sdr-capture-preview');
  const download = document.getElementById('sdr-capture-download');
  const captureStatus = document.getElementById('sdr-capture-status');
  async function capture(mode) {
    if (!preview || !download || !captureStatus) return;
    const center = Number(document.getElementById('sdr-capture-frequency').value);
    const duration = Number(document.getElementById('sdr-capture-duration').value);
    if (!Number.isSafeInteger(center) || center < 25000000 || center > 1700000000 ||
        ![128,256,512].includes(duration)) {
      captureStatus.textContent = 'Choose a valid center frequency and sample duration.';
      return;
    }
    preview.disabled = download.disabled = true;
    captureStatus.textContent = 'Opening the selected receiver for one short, receive-only capture…';
    try {
      const response = await fetch('/settings/sdr/capture', {
        method:'POST',credentials:'same-origin',cache:'no-store',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({token,mode,center_hz:center,duration_ms:duration})
      });
      if (!response.ok) {
        let error = {};
        try { error = await response.json(); } catch (_) { /* non-JSON server error */ }
        throw new Error(error.error || `Capture rejected (${response.status})`);
      }
      if (mode === 'preview') {
        const data = await response.json();
        const m = data.report;
        captureStatus.textContent = `Received ${m.samples_complex.toLocaleString()} I/Q pairs · RMS ${m.rms_adc_counts} ADC counts · clipped ${(m.clipping_fraction*100).toFixed(3)}%. Uncalibrated; no data saved.`;
      } else {
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = 'flux-rtl-iq-u8.bin';
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        URL.revokeObjectURL(url);
        captureStatus.textContent = `Received ${blob.size.toLocaleString()} I/Q bytes at 1.024 MSPS. Download requested; no server copy saved.`;
      }
    } catch (error) {
      captureStatus.textContent = error.message;
    } finally {
      preview.disabled = download.disabled = false;
    }
  }
  if (preview && download) {
    preview.addEventListener('click',() => capture('preview'));
    download.addEventListener('click',() => capture('download'));
  }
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
