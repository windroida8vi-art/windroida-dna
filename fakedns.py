"""Fake-IP DNS server used by tunnel mode.

Every A query gets a fake address from 198.18.0.0/16. When the tunnel hands that
address to the proxy, we map it back to the real host name and resolve it with DoH.
"""
import socket, threading
import dns.message, dns.rrset, dns.rcode, dns.rdatatype

LOCAL_SUFFIXES = ('.ir', '.local', '.lan', '.home', '.localdomain', '.home.arpa', '.internal')


class FakeMap:
    def __init__(self):
        self.lock = threading.Lock()
        self.by_name = {}
        self.by_ip = {}
        self.n = 0

    def alloc(self, name):
        name = name.lower().rstrip('.')
        with self.lock:
            ip = self.by_name.get(name)
            if ip:
                return ip
            self.n = self.n % 65000 + 1
            ip = '198.18.%d.%d' % (self.n >> 8, self.n & 255)
            old = self.by_ip.get(ip)
            if old:
                self.by_name.pop(old, None)
            self.by_name[name] = ip
            self.by_ip[ip] = name
            return ip

    def lookup(self, ip):
        return self.by_ip.get(ip)


FAKE = FakeMap()


def is_fake(ip):
    return ip.startswith('198.18.')


class FakeDnsServer:
    def __init__(self, upstream=None, port=53, bind_if=None, on_name=None):
        self.on_name = on_name
        self.port = port
        self.upstream = upstream
        self.bind_if = bind_if
        self.sock = None
        self.running = False
        self.thread = None

    def start(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', self.port))
        self.sock.settimeout(0.5)
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        try:
            self.sock.close()
        except Exception:
            pass

    def _loop(self):
        while self.running:
            try:
                data, addr = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(data, addr), daemon=True).start()

    def _forward(self, data):
        if not self.upstream:
            return None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(3)
            if self.bind_if:
                from proxy_core import bind_interface
                bind_interface(s, self.bind_if)
            s.sendto(data, (self.upstream, 53))
            r, _ = s.recvfrom(4096)
            s.close()
            return r
        except Exception:
            return None

    def _handle(self, data, addr):
        try:
            q = dns.message.from_wire(data)
            if not q.question:
                return
            qn = q.question[0].name.to_text().rstrip('.').lower()
            qt = q.question[0].rdtype
            if '.' not in qn or qn.endswith(LOCAL_SUFFIXES) or qn.endswith('.arpa'):
                r = self._forward(data)
                if r:
                    self.sock.sendto(r, addr)
                    return
            resp = dns.message.make_response(q)
            resp.set_rcode(dns.rcode.NOERROR)
            if qt == dns.rdatatype.A:
                ip = FAKE.alloc(qn)
                if self.on_name:
                    self.on_name(qn)
                resp.answer.append(dns.rrset.from_text(q.question[0].name, 1, 'IN', 'A', ip))
            self.sock.sendto(resp.to_wire(), addr)
        except Exception:
            pass
