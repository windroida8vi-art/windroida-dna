import ctypes

try:
    import winreg
    WIN = True
except ImportError:
    WIN = False

KEY = r'Software\Microsoft\Windows\CurrentVersion\Internet Settings'
_saved = {}


def _refresh():
    try:
        w = ctypes.windll.wininet
        w.InternetSetOptionW(0, 39, 0, 0)
        w.InternetSetOptionW(0, 37, 0, 0)
    except Exception:
        pass


def set_system_proxy(on, port=4525):
    if not WIN:
        return
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_ALL_ACCESS) as k:
        if on:
            for n in ('ProxyEnable', 'ProxyServer', 'ProxyOverride'):
                try:
                    _saved[n] = winreg.QueryValueEx(k, n)
                except OSError:
                    _saved[n] = None
            winreg.SetValueEx(k, 'ProxyServer', 0, winreg.REG_SZ, '127.0.0.1:%d' % port)
            winreg.SetValueEx(k, 'ProxyOverride', 0, winreg.REG_SZ, '<local>;localhost;127.*;192.168.*;10.*')
            winreg.SetValueEx(k, 'ProxyEnable', 0, winreg.REG_DWORD, 1)
        else:
            winreg.SetValueEx(k, 'ProxyEnable', 0, winreg.REG_DWORD, 0)
            for n in ('ProxyServer', 'ProxyOverride'):
                v = _saved.get(n)
                if v:
                    winreg.SetValueEx(k, n, 0, v[1], v[0])
    _refresh()


def beep(hi):
    try:
        import winsound
        winsound.Beep(1200 if hi else 500, 200)
    except Exception:
        pass
