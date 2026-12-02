(() => {
  const root = document.getElementById('device-detail-root');
  if (!root) return;
  const deviceId = root.dataset.deviceId;
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  let historyChart = null;

  function toast(message) {
    const node = document.getElementById('app-toast');
    const body = document.getElementById('toast-message');
    if (!node || !body || !window.bootstrap) { window.alert(message); return; }
    body.textContent = message;
    bootstrap.Toast.getOrCreateInstance(node, { delay: 3500 }).show();
  }
  function duration(seconds) {
    if (seconds == null) return '—';
    const days = Math.floor(seconds / 86400); const hours = Math.floor((seconds % 86400) / 3600); const mins = Math.floor((seconds % 3600) / 60);
    return `${days}d ${hours}h ${mins}m`;
  }
  function setMetric(name, value) {
    const number = Number(value);
    document.getElementById(`detail-${name}`).textContent = Number.isFinite(number) ? `${number.toFixed(1)}%` : '—';
    document.getElementById(`bar-${name}`).style.width = `${Number.isFinite(number) ? Math.max(0, Math.min(100, number)) : 0}%`;
  }
  async function refresh() {
    try {
      const response = await fetch(`/api/admin/devices/${encodeURIComponent(deviceId)}`, { credentials: 'same-origin' });
      if (!response.ok) throw new Error('Could not refresh device details.');
      const data = await response.json(); const d = data.device; const h = data.history || [];
      document.getElementById('detail-status').textContent = d.status.toUpperCase();
      document.getElementById('detail-last-seen').textContent = `Last seen: ${d.last_seen_at ? new Date(d.last_seen_at).toLocaleString() : 'Never'}`;
      setMetric('cpu', d.cpu_percent); setMetric('ram', d.ram_percent); setMetric('disk', d.disk_percent);
      document.getElementById('detail-ip').textContent = d.ip_address || '—';
      document.getElementById('detail-os').textContent = d.operating_system || '—';
      document.getElementById('detail-agent').textContent = d.agent_version || '—';
      document.getElementById('detail-uptime').textContent = duration(d.uptime_seconds);
      drawChart(h);
    } catch (error) { toast(error.message); }
  }
  function drawChart(history) {
    const canvas = document.getElementById('history-chart');
    if (!canvas || !window.Chart) return;
    const labels = history.map((item) => new Date(item.created_at).toLocaleTimeString());
    const datasets = [
      { label: 'CPU', data: history.map((x) => x.cpu_percent), borderColor: '#5790ff', backgroundColor: 'rgba(87,144,255,.08)' },
      { label: 'RAM', data: history.map((x) => x.ram_percent), borderColor: '#a28aff', backgroundColor: 'rgba(162,138,255,.06)' },
      { label: 'Disk', data: history.map((x) => x.disk_percent), borderColor: '#35c995', backgroundColor: 'rgba(53,201,149,.06)' }
    ];
    if (!historyChart) {
      historyChart = new Chart(canvas, { type: 'line', data: { labels, datasets: datasets.map((d) => ({ ...d, tension: .3, pointRadius: 0, borderWidth: 2, fill: false })) }, options: { maintainAspectRatio: false, interaction: { intersect: false, mode: 'index' }, plugins: { legend: { labels: { color: '#a8b8ce', boxWidth: 8, font: { size: 10 } } } }, scales: { x: { ticks: { color: '#788da8', maxTicksLimit: 8, font: { size: 9 } }, grid: { display: false } }, y: { min: 0, max: 100, ticks: { color: '#788da8', callback: (v) => `${v}%`, font: { size: 9 } }, grid: { color: 'rgba(145,163,187,.11)' } } } } });
    } else { historyChart.data.labels = labels; historyChart.data.datasets.forEach((d, i) => { d.data = datasets[i].data; }); historyChart.update('none'); }
  }
  async function sendTask(button) {
    const type = button.dataset.deviceTask;
    try {
      let extra = {};
      if (type === 'notification') {
        const message = prompt('Message to display on this computer:');
        if (!message) return;
        extra.message = message.trim();
      } else {
        if (!confirm(`Queue a ${type} request? The person at the client computer must confirm locally before the action is carried out.`)) return;
        extra.admin_confirmed = true; extra.reason = `Requested by administrator: ${type}`;
      }
      const response = await fetch(`/api/admin/devices/${encodeURIComponent(deviceId)}/tasks`, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify({ type, ...extra }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not queue task.');
      toast(`Task queued: ${data.task_id.slice(0, 8)}…`);
    } catch (error) { toast(error.message); }
  }
  document.addEventListener('click', (event) => { const button = event.target.closest('[data-device-task]'); if (button) sendTask(button); });
  refresh(); window.setInterval(refresh, 5000);
})();
