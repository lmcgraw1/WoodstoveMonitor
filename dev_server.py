"""Raspberry Pi wood stove monitor. Run beside the data directory."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from collections import deque
from urllib.parse import urlsplit, parse_qs
import json, time, sqlite3, threading, socket, subprocess, os, shutil
from urllib.request import Request, urlopen
from urllib.parse import quote

BASE = Path(__file__).resolve().parent
ROOT = BASE / 'data'
start = time.monotonic()
settings = dict(warning=300, critical=250, delay=300, brightness=100, enabled=True, buzzer=False)
NOTIFY_KEYS = ('notify_warning', 'notify_critical', 'notify_recovery', 'notify_fault')
settings.update({key: True for key in NOTIFY_KEYS})
RANGES = {'5m': (300, 0), '1h': (3600, 0), '24h': (86400, 120),
          '7d': (604800, 900), '30d': (2592000, 3600)}
lock = threading.RLock()
send_lock = threading.Lock()
last_test = -60
notification_health = {'state': 'not tested', 'last_success': None, 'last_failure': None}
stop = threading.Event()
ack = False
low_since = None
stove = None
fault = 'Waiting for sensor'
trend = deque()
last_sample = None
last_successful_reading = None

hardware_metrics = {}
hardware_sample_at = None

def decode(raw):
    if raw in (0, 0xffffffff) or raw & 0x20008:
        raise ValueError('Invalid SPI frame')
    if raw & 0x10000 or raw & 7:
        raise ValueError(', '.join(msg for bit,msg in [(1,'Thermocouple open'),(2,'Short to ground'),(4,'Short to VCC')] if raw & bit) or 'Sensor fault')
    t = (raw >> 18) & 0x3fff
    if t & 0x2000: t -= 0x4000
    return t * 0.25 * 9 / 5 + 32

def db():
    return sqlite3.connect(str(BASE / 'temperatures.sqlite3'), timeout=5)

def init_db():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS history (ts REAL PRIMARY KEY, stove REAL)')
        c.execute('CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY, value TEXT)')
        row = c.execute('SELECT value FROM settings WHERE id=1').fetchone()
        if row: settings.update(json.loads(row[0]))

def save_settings():
    with db() as c: c.execute('INSERT OR REPLACE INTO settings VALUES (1,?)',(json.dumps(settings),))

def sample_loop():
    global stove, fault, low_since, ack, last_sample, last_successful_reading
    spi = None
    next_log = 0
    try:
        while not stop.is_set():
            try:
                if spi is None:
                    import spidev
                    spi = spidev.SpiDev()
                    spi.open(0,0)
                    spi.max_speed_hz = 100000
                    spi.mode = 0
                    if stop.wait(.25): break
                value = decode(int.from_bytes(bytes(spi.readbytes(4)), 'big'))
                error = None
            except Exception as e:
                value, error = None, str(e)
                if spi is not None:
                    try: spi.close()
                    except Exception: pass
                    spi = None
            now = time.monotonic()
            with lock:
                stove, fault, last_sample = value, error, now
                if value is None:
                    trend.clear()
                else:
                    last_successful_reading = time.time()
                    trend.append((now,value))
                    while trend and now-trend[0][0]>60: trend.popleft()
                if value is None or not settings['enabled'] or value >= settings['critical']:
                    low_since, ack = None, False
                elif low_since is None: low_since = now
            if now >= next_log:
                try:
                    with db() as c:
                        c.execute('INSERT INTO history VALUES (?,?)',(time.time(),value))
                        c.execute('DELETE FROM history WHERE ts < ?',(time.time()-30*86400,))
                except sqlite3.Error as e: print('History error:',e,flush=True)
                next_log = now+30
            stop.wait(1)
    finally:
        if spi is not None: spi.close()

def cpu_times():
    """Aggregate CPU counters; guest time is already included in user time."""
    fields = Path('/proc/stat').read_text().splitlines()[0].split()
    if fields[0] != 'cpu' or len(fields) < 9:
        raise ValueError('CPU counters unavailable')
    ticks = [int(n) for n in fields[1:9]]
    return sum(ticks), ticks[3] + ticks[4]

def cpu_percent(previous, current):
    if previous is None or current is None:
        return None
    total = current[0] - previous[0]
    idle = current[1] - previous[1]
    if total <= 0 or not 0 <= idle <= total:
        return None
    return round(100 * (total-idle)/total, 1)

def collect_hardware(previous):
    metrics = dict(cpu_temp_c=None, cpu_temp_f=None, cpu_percent=None,
                   ram_used_bytes=None, ram_total_bytes=None, ram_percent=None,
                   disk_used_bytes=None, disk_total_bytes=None, disk_free_bytes=None,
                   disk_percent=None)
    try:
        c = int(Path('/sys/class/thermal/thermal_zone0/temp').read_text().strip()) / 1000
        if -40 <= c <= 150:
            metrics.update(cpu_temp_c=round(c,1), cpu_temp_f=round(c*9/5+32,1))
    except (OSError, ValueError):
        pass
    current = None
    try:
        current = cpu_times()
        metrics['cpu_percent'] = cpu_percent(previous,current)
    except (OSError, ValueError, IndexError):
        pass
    try:
        mem = {}
        for line in Path('/proc/meminfo').read_text().splitlines():
            fields = line.split()
            if fields[0] in ('MemTotal:', 'MemAvailable:'):
                mem[fields[0]] = int(fields[1])*1024
        total, available = mem['MemTotal:'],mem['MemAvailable:']
        if total > 0 and 0 <= available <= total:
            used = total-available
            metrics.update(ram_used_bytes=used,ram_total_bytes=total,
                           ram_percent=round(100*used/total,1))
    except (OSError, ValueError, KeyError, IndexError):
        pass
    try:
        total, used, free = shutil.disk_usage(BASE)
        if total > 0:
            metrics.update(disk_total_bytes=total,disk_used_bytes=used,
                           disk_free_bytes=free,disk_percent=round(100*used/total,1))
    except (OSError, ValueError):
        pass
    return metrics,current

def hardware_loop():
    """Sample independently of SPI, HTTP clients, and notifications."""
    global hardware_metrics, hardware_sample_at
    previous = None
    while not stop.is_set():
        try:
            metrics,previous = collect_hardware(previous)
            with lock:
                hardware_metrics = metrics
                hardware_sample_at = time.monotonic()
        except Exception as e:
            print('Hardware health error:',type(e).__name__,flush=True)
            previous = None
        stop.wait(2)

def network():
    try:
        ip = subprocess.check_output(['hostname','-I'],text=True,timeout=2).split()[0]
    except Exception: ip = 'unknown'
    try:
        with open('/proc/net/wireless') as f:
            line = next(l for l in f if 'wlan0:' in l)
        rssi = float(line.split()[3].rstrip('.'))
    except Exception: rssi = None
    return ip,rssi

def status():
    with lock:
        now = time.monotonic()
        stale = last_sample is None or now-last_sample>5
        value = None if stale else stove
        rate = None
        if value is not None and len(trend)>1 and trend[-1][0]-trend[0][0]>=15:
            rate = (trend[-1][1]-trend[0][1])*60/(trend[-1][0]-trend[0][0])
        eta = (value-settings['critical'])/-rate if value is not None and rate is not None and rate<0 and value>settings['critical'] else None
        if value is None: state='ERROR'
        elif not settings['enabled']: state='PAUSED'
        elif value>=settings['warning']: state='NORMAL'
        elif value>=settings['critical'] or low_since is None or now-low_since<settings['delay']: state='WARNING'
        else: state='ACKNOWLEDGED' if ack else 'CRITICAL'
        result = dict(settings, stove=value, room=None, humidity=None, rate=rate, eta=eta, status=state, simulation=False, fault=('Sensor data unavailable' if stale else fault), uptime=int(now-start), led_available=False, buzzer_available=False)
        result.update(sensor_connected=value is not None,
                      last_successful_reading=last_successful_reading,
                      ntfy_configured=bool(os.environ.get('NTFY_TOPIC', '').strip()),
                      ntfy_health=dict(notification_health),
                      hardware=dict(hardware_metrics) if hardware_sample_at is not None and now-hardware_sample_at <= 10 else {})
    result['ip'],result['rssi']=network()
    return result


def send_notification(message, priority='default'):
    topic = os.environ.get('NTFY_TOPIC', '').strip()
    if not topic:
        raise RuntimeError('ntfy topic not configured')
    req = Request('https://ntfy.sh/' + quote(topic, safe=''),
                  data=message.encode(),
                  headers={'Title': 'Wood Stove Monitor', 'Priority': priority},
                  method='POST')
    with send_lock:
        try:
            with urlopen(req, timeout=8) as response:
                response.read()
                if not 200 <= response.status < 300:
                    raise RuntimeError('ntfy rejected request')
            with lock:
                notification_health.update(state='accepted', last_success=time.time())
        except Exception:
            with lock:
                notification_health.update(state='failed', last_failure=time.time())
            raise

def notify_loop():
    if not os.environ.get('NTFY_TOPIC', '').strip():
        print('ntfy disabled: NTFY_TOPIC not configured', flush=True)
        return
    previous = None
    pending = None
    candidate = None
    since = time.monotonic()
    retry_at = 0
    while not stop.is_set():
        data = status()
        state = data['status'] if data['enabled'] else 'PAUSED'
        if state == 'ACKNOWLEDGED': state = 'CRITICAL'
        now = time.monotonic()
        if state != candidate:
            candidate, since = state, now
        # Debounce brief fluctuations and allow the sensor to initialize.
        if now-since >= 5 and state != previous:
            temp = data['stove']
            reading = f'{temp:.1f} F' if temp is not None else 'unavailable'
            messages = {'WARNING':(f'Low stove temperature: {reading}', 'default', 'notify_warning'),
                        'CRITICAL':(f'Critical low stove temperature: {reading}', 'high', 'notify_critical'),
                        'ERROR':('Sensor failure: '+str(data['fault']), 'high', 'notify_fault')}
            if state == 'NORMAL' and previous in ('WARNING','CRITICAL','ERROR'):
                pending = (f'Stove temperature recovered: {reading}', 'default', 'notify_recovery')
            else:
                pending = messages.get(state)
            previous = state
            retry_at = now
        if pending and not data[pending[2]]:
            pending = None
        if pending and now >= retry_at and state == previous:
            try:
                send_notification(*pending[:2])
                pending = None
            except Exception as e:
                print('ntfy delivery failed:', type(e).__name__, flush=True)
                retry_at = now + 60
        stop.wait(2)

def history_data(range_key):
    seconds, bucket = RANGES[range_key]
    now = time.time()
    begin = now-seconds
    with db() as c:
        summary = c.execute(
            'SELECT COUNT(stove), MIN(stove), MAX(stove), AVG(stove) FROM history WHERE ts BETWEEN ? AND ?',
            (begin, now)).fetchone()
        if not bucket:
            rows = c.execute('SELECT ts,stove FROM history WHERE ts BETWEEN ? AND ? ORDER BY ts',
                             (begin,now)).fetchall()
            points = [dict(ts=ts, age=now-ts, stove=t, minimum=t, maximum=t, count=int(t is not None)) for ts,t in rows]
        else:
            rows = c.execute("""SELECT CAST(ts/? AS INTEGER), AVG(ts), AVG(stove), MIN(stove), MAX(stove), COUNT(stove)
                              FROM history WHERE ts BETWEEN ? AND ? GROUP BY 1 ORDER BY 1""",
                             (bucket,begin,now)).fetchall()
            points = [dict(ts=ts, age=now-ts, stove=t, minimum=lo, maximum=hi, count=n, bucket_id=i)
                      for i,ts,t,lo,hi,n in rows]
    return dict(range=range_key, start=begin, end=now, bucket_seconds=bucket,
                count=summary[0], minimum=summary[1], maximum=summary[2], average=summary[3], points=points)

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs): super().__init__(*args,directory=str(ROOT),**kwargs)
    def reply(self,obj):
        data=json.dumps(obj,allow_nan=False).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path in ('/api/status','/api/temperature'): self.reply(status())
        elif path=='/api/settings':
            with lock: self.reply(dict(settings))
        elif path=='/api/history':
            ranges = parse_qs(urlsplit(self.path).query).get('range')
            key = ranges[0] if ranges else '5m'
            if key not in RANGES:
                self.send_error(400,'Invalid history range'); return
            result = history_data(key)
            self.reply(result if ranges else result['points'])
        elif path.startswith('/api/'): self.send_error(404)
        else: super().do_GET()
    def do_POST(self):
        global ack, low_since, last_test
        try:
            if self.headers.get_content_type() != 'application/json':
                self.send_error(415,'Expected application/json'); return
            n=int(self.headers.get('Content-Length','0'))
            if not 0<=n<=4096: raise ValueError()
            d=json.loads(self.rfile.read(n) or b'{}')
            if self.path == '/api/test-notification':
                if not os.environ.get('NTFY_TOPIC','').strip():
                    self.send_error(503,'NTFY_TOPIC not configured'); return
                with lock:
                    now = time.monotonic()
                    if now-last_test < 10:
                        self.send_error(429,'Wait 10 seconds between test notifications'); return
                    last_test = now
                try:
                    send_notification('Test notification from your Wood Stove Monitor.')
                except Exception as e:
                    print('ntfy test failed:', type(e).__name__, flush=True)
                    self.send_error(502,'ntfy request failed; check service logs'); return
                self.reply({'ok': True, 'message': 'Accepted by ntfy'}); return
            with lock:
                if self.path=='/api/notification-settings':
                    if not isinstance(d, dict) or set(d) != set(NOTIFY_KEYS) or any(type(d[k]) is not bool for k in NOTIFY_KEYS):
                        raise ValueError()
                    settings.update(d); save_settings()
                elif self.path=='/api/settings':
                    if not (type(d['critical']) in (int,float) and type(d['warning']) in (int,float) and 50<=d['critical']<d['warning']<=1000 and type(d['delay']) is int and 0<=d['delay']<=3600 and type(d['brightness']) is int and 5<=d['brightness']<=100 and type(d['enabled']) is bool and type(d['buzzer']) is bool): raise ValueError()
                    settings.update({k:d[k] for k in ('warning','critical','delay','brightness','enabled','buzzer')}); ack=False; low_since=None; save_settings()
                elif self.path in ('/api/pause','/api/resume'):
                    settings['enabled']=self.path=='/api/resume'; ack=False; low_since=None; save_settings()
                elif self.path=='/api/acknowledge': ack=status()['status']=='CRITICAL' or ack
                elif self.path=='/api/test-led': self.send_error(501,'LED hardware not configured'); return
                else: self.send_error(404); return
            self.reply(status())
        except (ValueError,TypeError,KeyError): self.send_error(400,'Invalid settings')

if __name__=='__main__':
    if not (ROOT/'index.html').is_file(): raise SystemExit('Place dev_server.py beside the data folder.')
    init_db()
    worker=threading.Thread(target=sample_loop,daemon=True); worker.start()
    notifier=threading.Thread(target=notify_loop,daemon=True); notifier.start()
    hardware_worker=threading.Thread(target=hardware_loop,daemon=True); hardware_worker.start()
    try:
        with ThreadingHTTPServer(('0.0.0.0',8000),Handler) as server:
            print('Live monitor on port 8000 — Ctrl+C to stop',flush=True)
            server.serve_forever()
    except KeyboardInterrupt: pass
    finally: stop.set(); worker.join(timeout=5)
