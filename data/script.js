const $ = id => document.getElementById(id);
const fmt = (v,u) => v == null ? '—' : v.toFixed(1)+u;
const date = t => t == null ? '—' : new Date(t*1000).toLocaleString();
const numeric = ['warning','critical','delay','brightness'];
const flags = ['enabled','buzzer'];
const notifications = ['notify_warning','notify_critical','notify_recovery','notify_fault'];
let initialized = false, refreshing = false;
async function api(path, body) {
    const r = await fetch('/api/'+path, body === undefined ? {cache:'no-store'} : {
        method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
    });
    if (!r.ok) {
        const text = await r.text();
        const parsed = new DOMParser().parseFromString(text,'text/html');
        throw Error(parsed.querySelector('p')?.textContent || text || r.statusText);
    }
    return r.json();
}
function fields(d) {
    for (const k of numeric) $(k).value = d[k];
    for (const k of flags) $(k).checked = d[k];
}
function notificationFields(d) {
    for (const k of notifications) $(k).checked = d[k];
}
function uptime(s) {
    if (s == null) return '—';
    return [Math.floor(s/86400)+'d',Math.floor(s%86400/3600)+'h',Math.floor(s%3600/60)+'m',s%60+'s'].join(' ');
}
function gib(n) {
    return (n / 1073741824).toFixed(2);
}
function meter(id, percent) {
    const bar = $(id);
    bar.hidden = !Number.isFinite(percent);
    if (!bar.hidden) bar.value = percent;
}
function resourceUsage(h = {}) {
    const valid = Number.isFinite;
    $('cpu-temp').textContent = valid(h.cpu_temp_f) ? fmt(h.cpu_temp_f,'°F') : '—';
    $('cpu-temp-c').textContent = valid(h.cpu_temp_c) ? fmt(h.cpu_temp_c,'°C') : 'Unavailable';
    $('cpu-load').textContent = valid(h.cpu_percent) ? fmt(h.cpu_percent,'%') : '—';
    $('ram-load').textContent = valid(h.ram_percent) ? fmt(h.ram_percent,'%') : '—';
    $('disk-load').textContent = valid(h.disk_percent) ? fmt(h.disk_percent,'%') : '—';
    meter('cpu-meter',h.cpu_percent);
    meter('ram-meter',h.ram_percent);
    meter('disk-meter',h.disk_percent);
    $('cpu-note').textContent = valid(h.cpu_percent) ? 'All CPU cores' : 'Waiting for CPU samples';
    $('ram-detail').textContent = valid(h.ram_used_bytes) && valid(h.ram_total_bytes) ?
        gib(h.ram_used_bytes)+' / '+gib(h.ram_total_bytes)+' GiB used' : 'Unavailable';
    $('disk-detail').textContent = valid(h.disk_free_bytes) && valid(h.disk_total_bytes) ?
        gib(h.disk_free_bytes)+' GiB available / '+gib(h.disk_total_bytes)+' GiB total' : 'Unavailable';
}
async function refresh() {
    if (refreshing) return;
    refreshing = true;
    try {
        const d = await api('status');
        $('connection').textContent = 'Connected';
        $('banner').textContent = (d.simulation?'SIMULATION · ':'')+d.status.replaceAll('_',' ');
        $('banner').dataset.state = d.status;
        for (const k of ['stove','room']) $(k).textContent = fmt(d[k],'°F');
        $('humidity').textContent = fmt(d.humidity,'%');
        $('rate').textContent = fmt(d.rate,'°F/min');
        $('eta').textContent = 'Estimated time to threshold: '+fmt(d.eta,' min');
        $('sensor-health').textContent = d.sensor_connected ? 'Connected · valid data' : 'Unavailable — '+(d.fault||'No reading');
        $('sensor-health').dataset.health = d.sensor_connected?'good':'bad';
        $('last-reading').textContent = date(d.last_successful_reading);
        $('uptime').textContent = uptime(d.uptime);
        resourceUsage(d.hardware || {});
        const h = d.ntfy_health || {};
        $('ntfy-health').textContent = !d.ntfy_configured?'Not configured':h.state==='accepted'?'Last request accepted':h.state==='failed'?'Last request failed':'Configured · not tested since startup';
        $('last-notification').textContent = date(h.last_success);
        $('diag').textContent = 'IP '+d.ip+' · Wi-Fi '+(d.rssi==null?'unavailable':d.rssi+' dBm');
        $('test-notification').disabled = !d.ntfy_configured || $('test-notification').dataset.busy==='true';
        document.querySelector('[data-action="test-led"]').disabled = !d.led_available;
        for (const k of ['brightness','buzzer']) $(k).disabled = !(k==='brightness'?d.led_available:d.buzzer_available);
        if (!initialized) { fields(d); notificationFields(d); initialized=true; }
    } catch(e) {
        $('connection').textContent = 'Offline';
        $('banner').textContent = 'Connection lost — readings unavailable';
        $('banner').dataset.state = 'ERROR';
        for (const k of ['stove','room','humidity','rate']) $(k).textContent='—';
        $('sensor-health').textContent='Unknown — server offline';
        $('sensor-health').dataset.health='bad';
        $('ntfy-health').textContent='Unknown — server offline';
        $('eta').textContent='Estimated time to threshold: —';
        $('uptime').textContent='—';
        resourceUsage();
        $('test-notification').disabled=true;
    } finally { refreshing=false; }
}
$('settings').addEventListener('submit',async e=>{
    e.preventDefault();
    const d={};
    for(const k of numeric)d[k]=Number($(k).value);
    for(const k of flags)d[k]=$(k).checked;
    try { fields(await api('settings',d)); $('message').textContent='Settings saved'; refresh(); }
    catch(e){$('message').textContent=e.message;}
});
$('notifications').addEventListener('submit',async e=>{
    e.preventDefault();
    const d=Object.fromEntries(notifications.map(k=>[k,$(k).checked]));
    try {notificationFields(await api('notification-settings',d)); $('notification-message').textContent='Notification settings saved.';}
    catch(e){$('notification-message').textContent=e.message;}
});
$('test-notification').onclick=async()=>{
    const b=$('test-notification'); b.disabled=true; b.dataset.busy='true';
    $('notification-message').textContent='Sending test…';
    try {await api('test-notification',{}); $('notification-message').textContent='Accepted by ntfy. Check your phone for delivery.';}
    catch(e){$('notification-message').textContent=e.message;}
    finally {delete b.dataset.busy; b.disabled=false; refresh();}
};
document.querySelectorAll('[data-action]').forEach(b=>b.onclick=async()=>{
    try {fields(await api(b.dataset.action,{})); $('message').textContent='Command accepted'; refresh();}
    catch(e){$('message').textContent=e.message;}
});
refresh(); setInterval(refresh,2000);
