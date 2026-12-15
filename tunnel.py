"""Tunnel mode (Windows, needs Administrator).

wintun adapter + tun2socks send all TCP traffic to our local proxy; a local
fake-IP DNS server makes sure real host names reach the DoH resolver.

windroida dns - fast start, crash recovery and QUIC blocking.
"""
import os, sys, json, time, threading, subprocess, ctypes
from proxy_core import ProxyServer, LISTEN_PORT
from fakedns import FakeDnsServer

BASE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(BASE, 'bin')
BACKUP = os.path.join(BASE, 'dns_backup.json')
TLOG = os.path.join(BASE, 'tun2socks.log')
ADAPTER = 'WindroidaDNS'
FW_RULE = 'WindroidaDNS-QUIC'
TUN_IP, TUN_GW = '10.77.0.2', '10.77.0.1'
NOWIN = 0x08000000

# extra tun2socks tuning; if this build does not understand a flag we retry without them
TUN_TUNING = []          # no risky extra flags: reliability first


def log(msg):
    try:
        with open(os.path.join(BASE, 'tunnel.log'), 'a', encoding='utf-8') as f:
            f.write('%s  %s\n' % (time.strftime('%H:%M:%S'), msg))
    except Exception:
        pass


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(extra='--autostart'):
    exe = sys.executable
    args = '"%s" --tunnel %s' % (os.path.join(BASE, 'app.py'), extra)
    r = ctypes.windll.shell32.ShellExecuteW(None, 'runas', exe, args, BASE, 1)
    return r > 32


def run(cmd, check=False):
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN,
                       encoding='utf-8', errors='replace')
    if check and p.returncode != 0:
        raise RuntimeError((p.stdout + p.stderr).strip() or 'command failed: %s' % cmd[0])
    return p.stdout.strip()


def ps(script, check=False):
    return run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', script], check)


def _list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _ps_dns_restore_script(rows):
    parts = []
    for r in rows:
        if r.get('dhcp'):
            parts.append("Set-DnsClientServerAddress -InterfaceIndex %d -ResetServerAddresses" % r['index'])
        else:
            parts.append("Set-DnsClientServerAddress -InterfaceIndex %d -ServerAddresses %s" %
                         (r['index'], ','.join("'%s'" % s for s in r['servers'])))
    return '; '.join(parts)


def recover_stale():
    """A previous run was killed before it could undo its changes: undo them now.

    Important: must happen BEFORE we read the current DNS settings, otherwise the
    backup would contain our own 127.0.0.1 and the real DNS would be lost.
    """
    try:
        run(['taskkill', '/f', '/im', 'tun2socks.exe'])
    except Exception:
        pass
    try:
        run(['netsh', 'advfirewall', 'firewall', 'delete', 'rule', 'name=' + FW_RULE])
    except Exception:
        pass
    if os.path.exists(BACKUP):
        try:
            with open(BACKUP) as f:
                rows = json.load(f)
            if rows:
                ps(_ps_dns_restore_script(rows))
            log('recovered DNS from a previous crash')
        except Exception as e:
            log('recover failed: %s' % e)
        try:
            os.remove(BACKUP)
        except OSError:
            pass


class Tunnel:
    def __init__(self):
        self.proxy = None
        self.dns = None
        self.proc = None
        self.tlog = None
        self.saved = []

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        if not is_admin():
            raise RuntimeError('نیاز به دسترسی Administrator')
        for f in ('tun2socks.exe', 'wintun.dll'):
            if not os.path.exists(os.path.join(BIN, f)):
                raise RuntimeError('فایل bin\\%s پیدا نشد' % f)
        log('--- start')
        try:
            recover_stale()
            self._start()
            log('tunnel up')
        except Exception as e:
            log('FAILED: %s' % e)
            self.stop()
            raise

    # ------------------------------------------------------------ helpers
    def _spawn_tun2socks(self, tuned):
        args = [os.path.join(BIN, 'tun2socks.exe'), '-device', 'tun://' + ADAPTER,
                '-proxy', 'http://127.0.0.1:%d' % LISTEN_PORT, '-loglevel', 'info']
        if tuned:
            args += TUN_TUNING
        try:
            self.tlog = open(TLOG, 'w', encoding='utf-8', errors='replace')
        except Exception:
            self.tlog = subprocess.DEVNULL
        return subprocess.Popen(args, cwd=BIN, creationflags=NOWIN,
                                stdout=self.tlog, stderr=subprocess.STDOUT)

    def _tlog_tail(self):
        try:
            with open(TLOG, encoding='utf-8', errors='replace') as f:
                lines = [l.strip() for l in f.read().splitlines() if l.strip()]
            return lines[-1][-160:] if lines else ''
        except Exception:
            return ''

    def _adapter_exists(self, deep=False):
        """True when the wintun adapter is visible to Windows (two independent checks)."""
        try:
            if ADAPTER.lower() in run(['netsh', 'interface', 'ipv4', 'show', 'interfaces']).lower():
                return True
        except Exception:
            pass
        if deep:
            try:
                return ps("(Get-NetAdapter -Name '%s' -ErrorAction SilentlyContinue).Name" % ADAPTER) == ADAPTER
            except Exception:
                pass
        return False

    def _wait_adapter(self, seconds=25):
        end = time.time() + seconds
        n = 0
        while time.time() < end:
            if self.proc.poll() is not None:
                return None            # process died
            n += 1
            if self._adapter_exists(deep=(n % 6 == 0)):
                return True
            time.sleep(0.2)
        return False

    # ------------------------------------------------------------ start
    def _start(self):
        # 1) physical interface + DNS backup in ONE PowerShell call (before any tunnel route exists)
        out = ps(
            "$r=Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Where-Object {$_.InterfaceAlias -ne '%(a)s'} | "
            "Sort-Object RouteMetric | Select-Object -First 1;"
            "$d=@(Get-DnsClientServerAddress -AddressFamily IPv4 | Where-Object "
            "{$_.ServerAddresses.Count -gt 0 -and $_.InterfaceAlias -ne '%(a)s'} | ForEach-Object {"
            "$h=(Get-NetIPInterface -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue).Dhcp;"
            "[pscustomobject]@{index=[int]$_.InterfaceIndex;servers=@($_.ServerAddresses);dhcp=($h -eq 'Enabled')}});"
            "[pscustomobject]@{phys=$r.InterfaceIndex;dns=$d} | ConvertTo-Json -Compress -Depth 5" % {'a': ADAPTER})
        try:
            info = json.loads(out)
        except Exception:
            raise RuntimeError('اینترنت فعالی پیدا نشد')
        if not info.get('phys'):
            raise RuntimeError('اینترنت فعالی پیدا نشد')
        phys = int(info['phys'])
        log('physical interface %d' % phys)

        self.saved = []
        for r in _list(info.get('dns')):
            servers = [s for s in _list(r.get('servers')) if s != '127.0.0.1']
            if servers:
                self.saved.append({'index': int(r['index']), 'servers': servers, 'dhcp': bool(r.get('dhcp'))})
        with open(BACKUP, 'w') as f:
            json.dump(self.saved, f)

        upstream = None
        for r in self.saved:
            if r['index'] == phys:
                upstream = r['servers'][0]
        if not upstream and self.saved:
            upstream = self.saved[0]['servers'][0]

        # 2) proxy (outgoing sockets pinned to the real interface) + fake DNS on 127.0.0.1:53
        self.proxy = ProxyServer(LISTEN_PORT, bind_if=phys)
        self.proxy.start()
        self.dns = FakeDnsServer(upstream=upstream, port=53, bind_if=phys, on_name=self.proxy.doh.prefetch)
        try:
            self.dns.start()
        except OSError:
            raise RuntimeError('پورت 53 در دسترس نیست (برنامه‌ی دیگری از آن استفاده می‌کند)')

        # 3) tun2socks + wintun adapter
        self.proc = self._spawn_tun2socks(False)
        ok = self._wait_adapter(25)
        if not ok:
            tail = self._tlog_tail()
            log('tun2socks: %s' % tail)
            try:
                self.proc.kill()
            except Exception:
                pass
            if ok is None:
                raise RuntimeError('tun2socks بسته شد: %s' % (tail or 'آنتی‌ویروس یا نبودن wintun.dll؟'))
            raise RuntimeError('کارت شبکه‌ی مجازی ساخته نشد. %s' % tail)
        log('adapter created')

        # 4) address + routes (active store only: nothing survives a reboot)
        run(['netsh', 'interface', 'ip', 'set', 'address', 'name=' + ADAPTER, 'static', TUN_IP, '255.255.255.0'], check=True)
        run(['netsh', 'interface', 'ipv4', 'set', 'interface', ADAPTER, 'metric=1'])
        for pfx in ('0.0.0.0/1', '128.0.0.0/1'):
            run(['netsh', 'interface', 'ipv4', 'add', 'route', pfx, ADAPTER, TUN_GW, 'metric=1', 'store=active'], check=True)

        # 5) block QUIC (UDP 443): browsers then switch to fast TCP at once instead of waiting for a timeout
        threading.Thread(target=run, daemon=True, args=([
            'netsh', 'advfirewall', 'firewall', 'add', 'rule', 'name=' + FW_RULE, 'dir=out',
            'action=block', 'protocol=UDP', 'remoteport=443'],)).start()

        # 6) DNS -> 127.0.0.1 on all real adapters (one call)
        ps('; '.join("Set-DnsClientServerAddress -InterfaceIndex %d -ServerAddresses '127.0.0.1'" % r['index']
                     for r in self.saved))
        run(['ipconfig', '/flushdns'])

    # ------------------------------------------------------------ stop
    def stop(self):
        jobs = [threading.Thread(target=self._safe, args=(self.restore_dns,)),
                threading.Thread(target=self._safe, args=(run, ['netsh', 'advfirewall', 'firewall',
                                                                'delete', 'rule', 'name=' + FW_RULE]))]
        for j in jobs:
            j.start()
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=3)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None
        if self.dns:
            self.dns.stop()
            self.dns = None
        if self.proxy:
            self.proxy.stop()
            self.proxy = None
        for j in jobs:
            j.join(timeout=15)
        self._safe(run, ['ipconfig', '/flushdns'])

    @staticmethod
    def _safe(fn, *a):
        try:
            fn(*a)
        except Exception:
            pass

    def restore_dns(self):
        rows = self.saved
        if not rows and os.path.exists(BACKUP):
            with open(BACKUP) as f:
                rows = json.load(f)
        if rows:
            ps(_ps_dns_restore_script(rows))
        self.saved = []
        try:
            os.remove(BACKUP)
        except OSError:
            pass
