(() => {
  console.info('[Smart Lab Remote] Admin dashboard JS token-fix-v5 loaded.');
  window.SMARTLAB_ADMIN_BUILD = 'token-fix-v5';
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const grid = document.getElementById('device-grid');
  const search = document.getElementById('device-search');
  const statusFilter = document.getElementById('status-filter');
  let devices = [];
  let resourceChart = null;

  const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[char]);
  const timeLabel = (value) => {
    if (!value) return 'No heartbeat yet';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
  };
  const percent = (value) => Number.isFinite(Number(value)) ? `${Number(value).toFixed(0)}%` : '—';

  function toast(message) {
    const body = document.getElementById('toast-message');
    const node = document.getElementById('app-toast');
    if (!body || !node || !window.bootstrap) { window.alert(message); return; }
    body.textContent = message;
    bootstrap.Toast.getOrCreateInstance(node, { delay: 3500 }).show();
  }

  // Read JSON safely. If Flask returns an HTML login/error page, show a useful message
  // instead of allowing the browser's raw `Unexpected token '<'` parse error.
  async function readApiResponse(response, context = 'Admin API') {
    const contentType = (response.headers.get('content-type') || '').toLowerCase();
    if (contentType.includes('application/json') || contentType.includes('+json')) {
      try { return await response.json(); }
      catch (_) { throw new Error(`${context}: server sent invalid JSON (HTTP ${response.status}). Check the Admin CMD window.`); }
    }
    const body = await response.text();
    if (response.redirected && /\/login(?:[?#]|$)/i.test(response.url)) {
      throw new Error('Admin session expired. Sign in again, then retry.');
    }
    const snippet = body.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 120);
    if (response.status === 404) {
      throw new Error(`${context}: API route not found (HTTP 404). Confirm the token-fix-v5 server is running from the updated project folder.`);
    }
    if (response.status >= 500) {
      throw new Error(`${context}: server error (HTTP ${response.status}). Check the Admin CMD window for the Python/SQLite traceback.`);
    }
    throw new Error(`${context}: expected JSON but received HTML/text (HTTP ${response.status}). ${snippet || 'Sign in again and retry.'}`);
  }

  async function apiFetch(url, options = {}, context = 'Admin API') {
    const response = await fetch(url, { cache: 'no-store', credentials: 'same-origin', ...options });
    const data = await readApiResponse(response, context);
    if (!response.ok) throw new Error(data.error || `${context} failed (HTTP ${response.status}).`);
    return data;
  }

  function metric(label, value, kind) {
    const n = Number.isFinite(Number(value)) ? Math.max(0, Math.min(100, Number(value))) : 0;
    return `<div class="metric-line ${kind}"><span>${label}</span><div class="metric-track"><i style="width:${n}%"></i></div><b>${percent(value)}</b></div>`;
  }

  function renderDevices() {
    const query = (search?.value || '').trim().toLowerCase();
    const status = statusFilter?.value || 'all';
    const filtered = devices.filter((d) => {
      const matchesText = `${d.device_name} ${d.label} ${d.ip_address || ''}`.toLowerCase().includes(query);
      return matchesText && (status === 'all' || d.status === status);
    });
    if (!filtered.length) {
      grid.innerHTML = `<div class="empty-state">${devices.length ? 'No computers match your search or filter.' : 'No computers registered yet. Create a one-time enrollment token to add your first PC.'}</div>`;
      return;
    }
    grid.innerHTML = filtered.map((d) => {
      const label = d.label || d.device_name;
      const online = d.status === 'online';
      return `<article class="device-card">
        <div class="device-top"><div class="device-heading"><div class="pc-icon">▣</div><div class="device-name"><b title="${escapeHtml(d.device_name)}">${escapeHtml(label)}</b><small>${escapeHtml(d.device_name)}</small></div></div><span class="status-chip ${online ? 'online' : 'offline'}">${online ? '● ONLINE' : '○ OFFLINE'}</span></div>
        <div class="device-ip">⌖ ${escapeHtml(d.ip_address || 'IP not reported')} <span>·</span> ${escapeHtml(d.operating_system || 'OS unknown')}</div>
        <div class="metrics-list">${metric('CPU', d.cpu_percent, 'cpu')}${metric('RAM', d.ram_percent, 'ram')}${metric('DISK', d.disk_percent, 'disk')}</div>
        <div class="device-card-footer"><small>${escapeHtml(timeLabel(d.last_seen_at))}</small><div class="card-actions"><a class="action-mini" href="/devices/${encodeURIComponent(d.id)}">Details</a><button class="action-mini" data-device-task="notification" data-device-id="${escapeHtml(d.id)}">Message</button><button class="action-mini warn" title="Request restart" data-device-task="restart" data-device-id="${escapeHtml(d.id)}">↻</button></div></div>
      </article>`;
    }).join('');
  }

  function updateStats(stats) {
    document.getElementById('stat-total').textContent = stats.total ?? 0;
    document.getElementById('stat-online').textContent = stats.online ?? 0;
    document.getElementById('stat-offline').textContent = stats.offline ?? 0;
    document.getElementById('stat-active').textContent = stats.active ?? 0;
  }

  function updateChart() {
    const online = devices.filter((d) => d.status === 'online');
    const average = (key) => online.length ? online.reduce((sum, d) => sum + (Number(d[key]) || 0), 0) / online.length : 0;
    const values = [average('cpu_percent'), average('ram_percent'), average('disk_percent')];
    const canvas = document.getElementById('resource-chart');
    if (!canvas || !window.Chart) return;
    if (!resourceChart) {
      resourceChart = new Chart(canvas, {
        type: 'bar',
        data: { labels: ['CPU', 'RAM', 'Disk'], datasets: [{ data: values, backgroundColor: ['#5790ff', '#a28aff', '#35c995'], borderRadius: 6, maxBarThickness: 30 }] },
        options: { maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (ctx) => `${ctx.raw.toFixed(1)}%` } } }, scales: { x: { grid: { display: false }, ticks: { color: '#91a3bb', font: { size: 10 } } }, y: { min: 0, max: 100, grid: { color: 'rgba(145,163,187,.11)' }, ticks: { color: '#7186a1', stepSize: 25, callback: (v) => `${v}%`, font: { size: 9 } } } } }
      });
    } else {
      resourceChart.data.datasets[0].data = values;
      resourceChart.update('none');
    }
  }

  async function loadDevices() {
    try {
      const data = await apiFetch('/api/admin/devices', {}, 'Load computers');
      devices = data.devices || [];
      updateStats(data.stats || {});
      renderDevices();
      updateChart();
      document.getElementById('last-updated').textContent = `Updated ${new Date().toLocaleTimeString()}`;
    } catch (error) {
      grid.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}</div>`;
    }
  }

  async function loadNotifications() {
    try {
      const data = await apiFetch('/api/admin/notifications', {}, 'Load alerts');
      const items = data.notifications || [];
      document.getElementById('alert-count').textContent = items.length;
      const list = document.getElementById('notification-list');
      if (!items.length) { list.innerHTML = '<div class="empty-small">No connection alerts yet.</div>'; return; }
      list.innerHTML = items.map((item) => {
        const online = item.action === 'device_online';
        return `<div class="notification-item"><div class="notification-icon ${online ? 'online' : 'offline'}">${online ? '↑' : '!'}</div><div><b>${escapeHtml(item.label || item.device_name || 'Lab PC')} ${online ? 'came online' : 'went offline'}</b><small>${escapeHtml(timeLabel(item.created_at))}</small></div></div>`;
      }).join('');
    } catch (_) { /* Dashboard remains usable if alerts are temporarily unavailable. */ }
  }


  async function loadActivity() {
    try {
      const data = await apiFetch('/api/admin/activity', {}, 'Load activity');
      const items = data.activity || [];
      const list = document.getElementById('activity-list');
      if (!items.length) { list.innerHTML = '<div class="empty-small">No activity recorded yet.</div>'; return; }
      list.innerHTML = items.slice(0, 8).map((item) => {
        const action = String(item.action || 'event').replaceAll('_', ' ');
        const target = item.label || item.device_name || item.username || 'Admin system';
        return `<div class="notification-item"><div class="notification-icon online">·</div><div><b>${escapeHtml(action)} · ${escapeHtml(target)}</b><small>${escapeHtml(timeLabel(item.created_at))}</small></div></div>`;
      }).join('');
    } catch (_) { /* Non-critical panel. */ }
  }

  async function postTask(deviceId, type, extra = {}) {
    return apiFetch(`/api/admin/devices/${encodeURIComponent(deviceId)}/tasks`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ type, ...extra })
    }, 'Queue remote task');
  }

  async function handleTask(button) {
    const deviceId = button.dataset.deviceId;
    const type = button.dataset.deviceTask;
    try {
      let extra = {};
      if (type === 'notification') {
        const message = window.prompt('Enter the message to display on the selected lab computer:');
        if (!message) return;
        extra.message = message.trim();
      } else {
        const action = type === 'restart' ? 'restart' : 'shutdown';
        if (!window.confirm(`Queue a ${action} request? The person at the client computer must confirm it locally before anything happens.`)) return;
        extra.admin_confirmed = true;
        extra.reason = `Requested by administrator: ${action}`;
      }
      const data = await postTask(deviceId, type, extra);
      toast(`Task queued successfully (${data.task_id.slice(0, 8)}…).`);
    } catch (error) { toast(error.message); }
  }

  document.addEventListener('click', (event) => {
    const taskButton = event.target.closest('[data-device-task]');
    if (taskButton) handleTask(taskButton);
  });
  search?.addEventListener('input', renderDevices);
  statusFilter?.addEventListener('change', renderDevices);

  const enrollmentModalEl = document.getElementById('enrollment-modal');
  const enrollmentModal = enrollmentModalEl && window.bootstrap ? new bootstrap.Modal(enrollmentModalEl) : null;
  document.getElementById('new-enrollment-btn')?.addEventListener('click', () => {
    document.getElementById('enrollment-result').classList.add('d-none');
    document.getElementById('enrollment-label').value = '';
    document.getElementById('create-enrollment-btn').disabled = false;
    enrollmentModal?.show();
  });

  document.getElementById('create-enrollment-btn')?.addEventListener('click', async () => {
    const label = document.getElementById('enrollment-label').value.trim();
    if (!label) { toast('Enter a computer label, for example PC-01.'); return; }
    const button = document.getElementById('create-enrollment-btn');
    button.disabled = true;
    try {
      const data = await apiFetch('/api/admin/enrollments', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify({ label, expires_hours: 24 }) }, 'Generate enrollment token');
      if (!data.enrollment_token) throw new Error('The server response did not contain an enrollment token. Check the Admin CMD window.');
      document.getElementById('enrollment-token').textContent = data.enrollment_token;
      document.getElementById('enrollment-result').classList.remove('d-none');
      button.disabled = true;
      toast('Enrollment token created. Copy it now; it is shown only once.');
    } catch (error) { toast(error.message || 'Could not create enrollment token.'); button.disabled = false; }
  });
  document.getElementById('copy-token-btn')?.addEventListener('click', async () => {
    const token = document.getElementById('enrollment-token').textContent;
    try { await navigator.clipboard.writeText(token); toast('Token copied.'); }
    catch (_) { toast('Clipboard unavailable. Select and copy the token manually.'); }
  });

  loadDevices();
  loadNotifications();
  loadActivity();
  window.setInterval(loadDevices, 5000);
  window.setInterval(loadNotifications, 12000);
  window.setInterval(loadActivity, 20000);
})();
