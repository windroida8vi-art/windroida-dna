import base64, json, os, queue, random, select, socket, struct, threading, time
from urllib.parse import urlsplit
import dns.message, dns.rdatatype, requests
from requests.adapters import HTTPAdapter
from fakedns import FAKE, is_fake

BASE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE, 'state.json')

LISTEN_PORT = 4525
CONNECT_TIMEOUT = 6
IDLE_TIMEOUT = 600
DOH_TIMEOUT = 6
BUF = 262144
HEDGE = 0.5               # start the next strategy if the previous is silent for this long
PROVIDERS = [
    'https://sky.rethinkdns.com/?dns=',
    'https://cloudflare-dns.com/dns-query?dns=',
    'https://1.1.1.1/dns-query?dns=',
    'https://8.8.8.8/dns-query?dns=',
    'https://9.9.9.9/dns-query?dns=',
]
OFFLINE_DNS = {'sky.rethinkdns.com': '172.67.162.27', 'cloudflare-dns.com': '104.16.248.249'}
WARM = ['www.google.com', 'www.youtube.com', 'i.instagram.com', 'www.instagram.com', 'graph.instagram.com',
        'scontent.cdninstagram.com', 'static.cdninstagram.com', 'www.facebook.com', 'web.whatsapp.com',
        'telegram.org', 'x.com', 'github.com', 'kick.com', 'www.kick.com', 'i.ytimg.com', 'yt3.ggpht.com',
        'm.youtube.com', 'youtubei.googleapis.com', 'accounts.google.com', 'fonts.gstatic.com', 'www.gstatic.com',
        'ssl.gstatic.com', 'lh3.googleusercontent.com', 'play.google.com', 'www.googleapis.com', 's.ytimg.com',
        'i9.ytimg.com', 'yt3.googleusercontent.com', 'suggestqueries-clients6.youtube.com', 'redirector.googlevideo.com',
        'static.doubleclick.net', 'api.kick.com', 'player.kick.com', 'files.kick.com', 'image.kick.com']

# strategies: 0 = 3 TCP pieces, 1 = many small TCP pieces, 2 = TLS-record split, 3 = ~100 random pieces
STRAT_WAIT = [3.0, 4.0, 4.0, 7.0, 4.0]
PLAIN = 4                 # 4 = no tricks at all: normal traffic goes through untouched
FRAG = (0, 1, 2, 3)

# domestic sites: never touched (system DNS, no fragmentation)
DIRECT_SUFFIXES = ('.ir', '.local', '.lan', '.home', '.internal')
# heavy streaming hosts: start straight with the learned fragmentation strategy (fast, no probing)
PRIORITY = ('youtube.com', 'googlevideo.com', 'ytimg.com', 'ggpht.com', 'youtu.be', 'googleapis.com',
            'kick.com', 'live-video.net', 'ivs.rocks')


def _suffix(h, sufs):
    h = (h or '').lower().rstrip('.')
    return any(h == s.lstrip('.') or h.endswith(s if s.startswith('.') else '.' + s) for s in sufs)


def sni_name(d):
    r = find_sni(d)
    if not r:
        return None
    try:
        return d[r[0]:r[1]].decode('ascii', 'ignore').lower()
    except Exception:
        return None
STRAT_PREF = {}           # host -> strategy that worked last time
STRAT_WINS = [0] * len(STRAT_WAIT)
GOOD_IP = set()
_dirty = [False]


def bind_interface(sock, ifindex):
    """Pin an outgoing socket to a network interface (Windows IP_UNICAST_IF)."""
    try:
        sock.setsockopt(socket.IPPROTO_IP, 31, struct.pack('I', socket.htonl(ifindex)))
    except Exception:
        pass


def _close(*socks):
    for s in socks:
        try:
            s.close()
        except Exception:
            pass


def _is_ip(h):
    try:
        socket.inet_aton(h)
        return True
    except OSError:
        return False


def _tune(s):
    try:
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1048576)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1048576)
    except Exception:
        pass


# ------------------------------------------------------------------ DoH
class DohResolver:
    def __init__(self, port):
        self.proxy = {'https': 'http://127.0.0.1:%d' % port}
        self.cache = {}                    # name -> (ips, expiry)
        self.lock = threading.Lock()
        self.inflight = {}
        self.pools = {u: queue.LifoQueue() for u in PROVIDERS}

    def _session(self, url):
        try:
            return self.pools[url].get_nowait()
        except queue.Empty:
            s = requests.Session()
            s.trust_env = False
            s.mount('https://', HTTPAdapter(pool_connections=2, pool_maxsize=4))
            return s

    def _query(self, url, name):
        q = dns.message.make_query(name, 'A').to_wire()
        q = base64.urlsafe_b64encode(q).decode().replace('=', '')
        s = self._session(url)
        r = s.get(url + q, headers={'accept': 'application/dns-message'},
                  proxies=self.proxy, timeout=DOH_TIMEOUT)
        if r.status_code != 200:
            raise RuntimeError('bad status')
        msg = dns.message.from_wire(r.content)
        ips, ttl = [], 300
        for rr in msg.answer:
            if rr.rdtype == dns.rdatatype.A:
                ips += [x.address for x in rr]
                ttl = min(ttl, rr.ttl)
        self.pools[url].put(s)
        return ips, max(300, min(ttl, 1800))

    def _fetch(self, name):
        """Hedged DoH: ask the first provider, add the next one every 0.5 s."""
        results = queue.Queue()

        def worker(url):
            try:
                results.put(self._query(url, name))
            except Exception:
                results.put(None)

        started = fails = 0
        while True:
            for _ in range(2 if started == 0 else 1):            # first round: two providers in parallel
                if started < len(PROVIDERS):
                    threading.Thread(target=worker, args=(PROVIDERS[started],), daemon=True).start()
                    started += 1
            try:
                r = results.get(timeout=0.3 if started < len(PROVIDERS) else DOH_TIMEOUT + 2)
            except queue.Empty:
                if started >= len(PROVIDERS):
                    return None
                continue
            if r and r[0]:
                return r
            fails += 1
            if fails >= len(PROVIDERS):
                return None

    def _refresh(self, name, ent):
        with self.lock:
            ev = self.inflight.get(name)
            leader = ev is None
            if leader:
                ev = self.inflight[name] = threading.Event()
        if not leader:
            ev.wait(DOH_TIMEOUT * 3)
            return
        try:
            r = self._fetch(name)
            if r:
                self.cache[name] = (r[0], time.time() + r[1])
                _dirty[0] = True
            elif ent and ent[0]:
                self.cache[name] = (ent[0], time.time() + 30)      # keep the old answer a bit
            else:
                self.cache[name] = ([], time.time() + 3)
        finally:
            with self.lock:
                self.inflight.pop(name, None)
            ev.set()

    def resolve(self, name):
        name = name.lower().rstrip('.')
        if _is_ip(name):
            return [name]
        if name in OFFLINE_DNS:
            return [OFFLINE_DNS[name]]
        ent = self.cache.get(name)
        now = time.time()
        if ent and ent[1] > now:
            return ent[0] or None
        if ent and ent[0]:
            # stale-while-revalidate: answer now, refresh in the background
            threading.Thread(target=self._refresh, args=(name, ent), daemon=True).start()
            return ent[0]
        self._refresh(name, ent)
        ent = self.cache.get(name)
        return (ent[0] or None) if ent else None

    def invalidate(self, name):
        self.cache.pop(name.lower().rstrip('.'), None)

    def prefetch(self, name):
        name = name.lower().rstrip('.')
        ent = self.cache.get(name)
        if (ent and ent[1] > time.time()) or name in self.inflight or _is_ip(name):
            return
        threading.Thread(target=self.resolve, args=(name,), daemon=True).start()


# ------------------------------------------------------- fragmentation
def find_sni(d):
    """Offsets (start, end) of the server name inside a TLS ClientHello."""
    try:
        if len(d) < 50 or d[0] != 0x16 or d[5] != 1:
            return None
        p = 43
        p += 1 + d[p]
        p += 2 + int.from_bytes(d[p:p + 2], 'big')
        p += 1 + d[p]
        end = p + 2 + int.from_bytes(d[p:p + 2], 'big')
        p += 2
        while p + 4 <= end and p + 4 <= len(d):
            t = int.from_bytes(d[p:p + 2], 'big')
            l = int.from_bytes(d[p + 2:p + 4], 'big')
            if t == 0 and l > 5:
                nl = int.from_bytes(d[p + 7:p + 9], 'big')
                return p + 9, p + 9 + nl
            p += 4 + l
    except Exception:
        pass
    return None


def tls_record_split(d):
    """Split one ClientHello record into two TLS records, cutting inside the server name."""
    try:
        if d[0] != 0x16 or len(d) < 10:
            return None
        n = int.from_bytes(d[3:5], 'big')
        if len(d) < 5 + n:
            return None
        body, extra = d[5:5 + n], d[5 + n:]
        sni = find_sni(d)
        c = ((sni[0] + sni[1]) // 2 - 5) if sni else n // 2
        c = max(1, min(c, n - 1))
        r1 = d[:3] + c.to_bytes(2, 'big') + body[:c]
        r2 = d[:3] + (n - c).to_bytes(2, 'big') + body[c:]
        return r1 + r2 + extra, len(r1)
    except Exception:
        return None


def plan(d, s):
    n = len(d)
    sni = find_sni(d)
    if s == 0:
        pts = [1, (sni[0] + sni[1]) // 2] if sni else [1, n // 2]
        sleep = 0
    elif s == 1:
        if sni:
            a, b = sni
            step = max(2, (b - a) // 4)
            pts = [1, 5, a - 1] + list(range(a + step, b, step)) + [b]
        else:
            pts = [1, 5] + list(range(10, min(n, 200), 20))
        sleep = 0.001
    else:
        k = min(100, n - 2)
        pts = random.sample(range(1, n - 1), k - 1) if k >= 2 else []
        sleep = 0.001
    return sorted(set(p for p in pts if 0 < p < n)), sleep


def send_fragmented(d, sock, s):
    if s == PLAIN:
        sock.sendall(d)
        return
    if s == 2:
        r = tls_record_split(d)
        if r:
            out, cut = r
            sock.sendall(out[:cut])
            time.sleep(0.001)
            sock.sendall(out[cut:])
            return
        s = 1
    elif s == 3:
        s = 2 + 1                         # random pieces (plan() treats >=2 as random)
    pts, sleep = plan(d, 2 if s >= 3 else s)
    pre = 0
    for p in pts:
        sock.sendall(d[pre:p])
        pre = p
        if sleep:
            time.sleep(sleep)
    sock.sendall(d[pre:])


def load_state():
    try:
        with open(STATE_FILE, encoding='utf-8') as f:
            st = json.load(f)
        return st
    except Exception:
        return {}


def save_state(doh):
    try:
        now = time.time()
        st = {'dns': {k: [v[0], v[1]] for k, v in list(doh.cache.items()) if v[0] and v[1] > now - 86400},
              'pref': STRAT_PREF, 'wins': STRAT_WINS}
        with open(STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(st, f)
    except Exception:
        pass


# --------------------------------------------------------------- server
class ProxyServer:
    def __init__(self, port=LISTEN_PORT, bind_if=None):
        self.bind_if = bind_if
        self.port = port
        self.doh = DohResolver(port)
        self.sock = None
        self.running = False
        self.thread = None
        self.pool = {}                    # (ip, port) -> [(socket, born)]  idle pre-connected sockets
        self.plock = threading.Lock()
        self.targets = set()

    def start(self):
        st = load_state()
        for k, v in st.get('dns', {}).items():
            self.doh.cache[k] = (v[0], v[1])
        STRAT_PREF.update({k: int(v) for k, v in st.get('pref', {}).items() if int(v) < len(STRAT_WAIT)})
        w = st.get('wins')
        if w and len(w) == len(STRAT_WINS):
            STRAT_WINS[:] = w
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(('127.0.0.1', self.port))
        self.sock.listen(256)
        self.sock.settimeout(0.5)
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        threading.Thread(target=self._housekeeping, daemon=True).start()

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        _close(self.sock)
        with self.plock:
            for lst in self.pool.values():
                for s, _ in lst:
                    _close(s)
            self.pool.clear()
        save_state(self.doh)

    def _housekeeping(self):
        time.sleep(1.5)
        for i, n in enumerate(WARM):        # warm the DNS cache for popular sites (parallel, in small bursts)
            if not self.running:
                return
            self.doh.prefetch(n)
            if i % 4 == 3:
                time.sleep(0.4)
        while self.running:
            for _ in range(10):
                if not self.running:
                    break
                time.sleep(1)
            self._pool_maintain()
            if _dirty[0]:
                _dirty[0] = False
                save_state(self.doh)

    def _loop(self):
        while self.running:
            try:
                c, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    # -- idle pre-connected sockets for streaming hosts (saves one round trip per new connection)
    def _pool_take(self, ips, port):
        for ip in ips[:6]:
            while True:
                with self.plock:
                    lst = self.pool.get((ip, port))
                    item = lst.pop() if lst else None
                if item is None:
                    break
                s, born = item
                try:
                    dead = bool(select.select([s], [], [], 0)[0])        # readable before we spoke = closed
                except Exception:
                    dead = True
                if dead or time.time() - born > 25:
                    _close(s)
                    continue
                s.settimeout(CONNECT_TIMEOUT)
                return s
        return None

    def _pool_fill(self, ip, port, want=2):
        with self.plock:
            have = len(self.pool.get((ip, port), []))
        for _ in range(max(0, want - have)):
            s = None
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                _tune(s)
                if self.bind_if:
                    bind_interface(s, self.bind_if)
                s.settimeout(4)
                s.connect((ip, port))
                with self.plock:
                    self.pool.setdefault((ip, port), []).append((s, time.time()))
            except Exception:
                _close(s)
                return

    def _pool_maintain(self):
        now = time.time()
        for key in list(self.targets):
            with self.plock:
                keep = []
                for s, born in self.pool.get(key, []):
                    if now - born > 20:
                        _close(s)
                    else:
                        keep.append((s, born))
                self.pool[key] = keep
            self._pool_fill(key[0], key[1])

    # -- helpers
    def _connect(self, ips, port):
        """Happy-eyeballs: try up to 4 addresses, a new one every 0.15 s; first to connect wins."""
        ips = sorted(ips[:6], key=lambda x: x not in GOOD_IP)[:4]
        q = queue.Queue()
        socks = []
        state = {'won': False}

        def w(ip):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            socks.append(s)
            try:
                s.settimeout(CONNECT_TIMEOUT)
                _tune(s)
                if self.bind_if:
                    bind_interface(s, self.bind_if)
                s.connect((ip, port))
                if state['won']:
                    _close(s)
                    return q.put(None)
                GOOD_IP.add(ip)
                q.put(s)
            except Exception:
                _close(s)
                q.put(None)

        launched = done = 0
        while done < len(ips):
            if launched < len(ips):
                threading.Thread(target=w, args=(ips[launched],), daemon=True).start()
                launched += 1
            try:
                r = q.get(timeout=0.15 if launched < len(ips) else CONNECT_TIMEOUT + 1)
            except queue.Empty:
                if launched >= len(ips):
                    break
                continue
            done += 1
            if r:
                state['won'] = True
                for s in socks:
                    if s is not r:
                        _close(s)
                return r
        state['won'] = True
        for s in socks:
            _close(s)
        return None

    def _resolve(self, host):
        if is_fake(host):
            host = FAKE.lookup(host)
            if not host:
                return None
        if _suffix(host, DIRECT_SUFFIXES):
            try:
                ips = [a[4][0] for a in socket.getaddrinfo(host, None, socket.AF_INET)]
                if ips:
                    return list(dict.fromkeys(ips)), host
            except Exception:
                pass
        return self.doh.resolve(host), host

    def _pipe(self, client, backend):
        client.settimeout(IDLE_TIMEOUT)
        backend.settimeout(IDLE_TIMEOUT)

        def down():
            try:
                while True:
                    d = backend.recv(BUF)
                    if not d:
                        break
                    client.sendall(d)
            except Exception:
                pass
            _close(client, backend)

        t = threading.Thread(target=down, daemon=True)
        t.start()
        try:
            while True:
                d = client.recv(BUF)
                if not d:
                    break
                backend.sendall(d)
        except Exception:
            _close(client, backend)
            return
        try:
            backend.shutdown(socket.SHUT_WR)
        except Exception:
            pass
        t.join(timeout=30)
        _close(client, backend)

    def _tls_first(self, client, host, port, ips, srv, first):
        """Try fragmentation strategies; start the next one if the previous is slow (hedging)."""
        best = max(FRAG, key=lambda i: STRAT_WINS[i])
        sni = sni_name(first) or host
        pref = STRAT_PREF.get(sni, STRAT_PREF.get(host))
        if pref is not None and pref != PLAIN:
            order = [pref] + [i for i in FRAG if i != pref] + [PLAIN]
        elif pref == PLAIN:
            order = [PLAIN] + list(FRAG)
        elif _suffix(sni, PRIORITY):
            order = [best] + [i for i in FRAG if i != best] + [PLAIN]
        else:                                   # unknown site: ordinary traffic first, tricks only if needed
            order = [PLAIN, best] + [i for i in FRAG if i != best]
        results = queue.Queue()
        state = {'won': False}
        socks = []

        def attempt(s, sock, ipl):
            try:
                if sock is None:
                    sock = self._connect(ipl, port)
                    if sock is None:
                        return results.put((s, None, None))
                socks.append(sock)
                sock.settimeout(STRAT_WAIT[s])
                send_fragmented(first, sock, s)
                resp = sock.recv(BUF)
                if resp and not state['won']:
                    return results.put((s, sock, resp))
            except Exception:
                pass
            if sock:
                _close(sock)
            results.put((s, None, None))

        launched = done = 0
        winner = None
        while done < len(order):
            if launched < len(order):
                k = launched % len(ips)
                threading.Thread(target=attempt, args=(order[launched], srv if launched == 0 else None,
                                                       ips[k:] + ips[:k]), daemon=True).start()
                launched += 1
            try:
                s, sock, resp = results.get(timeout=HEDGE if launched < len(order) else 10)
            except queue.Empty:
                if launched >= len(order):
                    break
                continue
            done += 1
            if sock:
                winner = (s, sock, resp)
                break
        state['won'] = True
        for k in socks:
            if not winner or k is not winner[1]:
                _close(k)
        if not winner:
            return None
        s, sock, resp = winner
        try:
            client.sendall(resp)
        except Exception:
            _close(sock)
            return None
        STRAT_PREF[sni] = s
        if s != PLAIN:
            STRAT_WINS[s] += 1
        _dirty[0] = True
        return sock

    # -- main per-connection logic
    def _serve(self, client):
        try:
            _tune(client)
            client.settimeout(15)
            data = client.recv(65536)
            if not data:
                return _close(client)
            if data[:7] == b'CONNECT':
                self._serve_connect(client, data)
            elif data.split(b' ', 1)[0] in (b'GET', b'POST', b'HEAD', b'PUT', b'DELETE', b'OPTIONS', b'PATCH'):
                self._serve_http(client, data)
            else:
                client.sendall(b'HTTP/1.1 400 Bad Request\r\n\r\n')
                _close(client)
        except Exception:
            _close(client)

    def _open(self, host, port):
        """resolve + connect; re-resolves once if cached addresses turned out dead."""
        r = self._resolve(host)
        if not r:
            return None
        ips, host = r
        fast = bool(ips) and port == 443 and _suffix(host, PRIORITY)
        srv = self._pool_take(ips, port) if fast else None
        if srv is None:
            srv = self._connect(ips, port) if ips else None
        if srv is not None and fast:
            try:
                key = (srv.getpeername()[0], port)
                if len(self.targets) < 16:
                    self.targets.add(key)
                threading.Thread(target=self._pool_fill, args=key, daemon=True).start()
            except Exception:
                pass
        if srv is None and not _is_ip(host):
            self.doh.invalidate(host)
            ips = self.doh.resolve(host)
            srv = self._connect(ips, port) if ips else None
        return (srv, ips, host) if srv else None

    def _serve_connect(self, client, data):
        head, _, early = data.partition(b'\r\n\r\n')
        hp = head.split()[1].decode(errors='ignore')
        host, port = hp.rsplit(':', 1)
        host, port = host.strip('[]'), int(port)
        o = self._open(host, port)
        if o is None:
            client.sendall(b'HTTP/1.1 502 Bad Gateway\r\n\r\n')
            return _close(client)
        srv, ips, host = o
        client.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
        try:
            # TLS-style ports never speak first: wait for the client; others only briefly
            client.settimeout(5 if port in (443, 8443, 993, 995, 465) else 0.5)
            first = early or client.recv(65536)
        except socket.timeout:
            first = None                       # server speaks first (SMTP, SSH ...)
        except Exception:
            return _close(client, srv)
        if first == b'':
            return _close(client, srv)
        if first and first[:1] == b'\x16' and not _suffix(sni_name(first) or host, DIRECT_SUFFIXES):
            srv = self._tls_first(client, host, port, ips, srv, first)
            if srv is None:
                return _close(client)
        elif first:
            srv.sendall(first)
        self._pipe(client, srv)

    def _serve_http(self, client, data):
        head, sep, body = data.partition(b'\r\n\r\n')
        lines = head.split(b'\r\n')
        method, url, ver = lines[0].split(b' ', 2)
        u = urlsplit(url.decode(errors='ignore'))
        if not u.hostname:
            client.sendall(b'HTTP/1.1 400 Bad Request\r\n\r\n')
            return _close(client)
        o = self._open(u.hostname, u.port or 80)
        if o is None:
            client.sendall(b'HTTP/1.1 502 Bad Gateway\r\n\r\n')
            return _close(client)
        srv = o[0]
        path = (u.path or '/') + ('?' + u.query if u.query else '')
        out = [method + b' ' + path.encode() + b' ' + ver]
        for ln in lines[1:]:
            if ln.lower().startswith((b'proxy-connection', b'proxy-authorization', b'connection')):
                continue
            out.append(ln)
        out.append(b'Connection: close')
        req = b'\r\n'.join(out) + b'\r\n\r\n' + body
        i = req.lower().find(b'\r\nhost:')
        if i > 0:
            pre = 0
            for c in (i + 8, i + 12):
                srv.sendall(req[pre:c])
                pre = c
                time.sleep(0.001)
            srv.sendall(req[pre:])
        else:
            srv.sendall(req)
        self._pipe(client, srv)
