"""windroida dns - glass UI (Tk canvas + Pillow-rendered glass)."""
import os, sys, json, math, ctypes, threading, queue, webbrowser, tkinter as tk
from PIL import Image, ImageTk
import glass
from glass import W, H
from proxy_core import ProxyServer, LISTEN_PORT
from sysproxy import set_system_proxy, beep
from tunnel import Tunnel, is_admin, relaunch_as_admin

BASE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(BASE, 'assets')
CFG = os.path.join(BASE, 'settings.json')

APP_NAME = 'windroida dns'
VERSION = '۳.۰'

LINKS = {
    'instagram': 'https://www.instagram.com/windroida?jplx=bmh2ZW5nbjA0OGxj',
    'telegram': 'https://t.me/windroida',
    'youtube': 'https://youtube.com/@windroida?si=FT5U4vSW0u8MSApy',
    'donate': 'https://reymit.ir/windroida',
    'original': 'https://github.com/mahdisml/webimmortalguards',
}

WHITE, SOFT, DIM = '#f8fafc', '#cbd5e1', '#94a3b8'
CYAN, GREEN, PINK, RED = '#7dd3fc', '#6ee7b7', '#fecdd3', '#fda4af'
FONT = 'Tahoma'

GREETING = ('windroida dns یک ابزار ایرانی برای محافظت در برابر دستکاری DNS است.\n'
            'فیلترشکن (VPN) نیست و IP شما را مخفی نمی‌کند.\n'
            'ترافیک عادی و سایت‌های ایرانی مستقیم و بدون دستکاری رد می‌شوند.')


def load_cfg():
    try:
        with open(CFG, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(c):
    try:
        with open(CFG, 'w', encoding='utf-8') as f:
            json.dump(c, f)
    except Exception:
        pass


def load_font():
    try:
        ctypes.windll.gdi32.AddFontResourceExW(os.path.join(ASSETS, 'ubuntu_medium.ttf'), 0x10, 0)
        return 'Ubuntu Medium'
    except Exception:
        return FONT


def open_url(u):
    try:
        webbrowser.open(u)
    except Exception:
        pass


def asset(name, size=None):
    im = Image.open(os.path.join(ASSETS, name)).convert('RGBA')
    return im.resize(size, Image.LANCZOS) if size else im


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_cfg()
        self.server = None
        self.tunnel = None
        self.mode = 'tunnel' if '--tunnel' in sys.argv else self.cfg.get('mode', 'tunnel')
        self.title_font = load_font()
        self.keep = []                      # PhotoImage references
        self.sw_t = 0.0
        self.sw_job = None
        self.busy = False
        self.busy_msg = ''
        self.spin_photos = {}
        self.gen = 0                        # page generation: stops old animation loops
        self.page = ''
        root.title(APP_NAME)
        root.geometry('%dx%d' % (W, H))
        root.resizable(False, False)
        root.configure(bg='#050a1e')
        try:
            root.iconphoto(True, ImageTk.PhotoImage(asset('icon.png', (64, 64))))
            root.iconbitmap(os.path.join(ASSETS, 'icon.ico'))
        except Exception:
            pass
        self.c = tk.Canvas(root, width=W, height=H, bd=0, highlightthickness=0, bg='#050a1e')
        self.c.pack(fill='both', expand=True)
        self.glyph = {n: asset(n + '.png') for n in ('ig', 'tg', 'yt', 'heart')}
        self._dark_titlebar()
        root.bind('<space>', self.on_space)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.show_greeting() if not self.cfg.get('greeting_passed') else self.show_home()
        if '--autostart' in sys.argv and self.cfg.get('greeting_passed'):
            root.after(600, self.toggle)
        root.after(2500, self.watch)

    @property
    def running(self):
        return self.server is not None or self.tunnel is not None

    # ---------------------------------------------------------- tiny drawing toolkit
    def photo(self, im):
        p = ImageTk.PhotoImage(im)
        self.keep.append(p)
        return p

    def clear(self, bg_img):
        self.gen += 1
        self.c.delete('all')
        self.keep = []
        self.bg = self.c.create_image(0, 0, image=self.photo(bg_img), anchor='nw')

    def text(self, x, y, s, size=12, color=WHITE, bold=False, anchor='center', width=0, font=None):
        f = (font or FONT, size, 'bold') if bold else (font or FONT, size)
        return self.c.create_text(x, y, text=s, fill=color, font=f, anchor=anchor, width=width,
                                  justify='center' if anchor == 'center' else 'left')

    def image(self, x, y, im, anchor='center'):
        p = self.photo(im)
        return self.c.create_image(x, y, image=p, anchor=anchor), p

    def _hover(self, items, target, n, h):
        for it in items:
            self.c.tag_bind(it, '<Enter>', lambda e: (self.c.itemconfig(target, image=h), self.c.config(cursor='hand2')))
            self.c.tag_bind(it, '<Leave>', lambda e: (self.c.itemconfig(target, image=n), self.c.config(cursor='')))

    def hotspot(self, box, cb, r=22):
        """Transparent clickable area that lights up like glass on hover."""
        x0, y0, x1, y1 = box
        size = (x1 - x0, y1 - y0)
        none = self.photo(Image.new('RGBA', size, (0, 0, 0, 0)))
        lit = self.photo(glass.hover_overlay(size, r))
        item = self.c.create_image(x0, y0, image=none, anchor='nw', tags=('hot',))
        self._hover([item], item, none, lit)
        self.c.tag_bind(item, '<Button-1>', lambda e: cb())
        return item

    def button(self, cx, cy, label, cb, kind='accent', size=(320, 52), fsize=16):
        n = self.photo(glass.pill(size, kind, False))
        h = self.photo(glass.pill(size, kind, True))
        item = self.c.create_image(cx, cy, image=n, anchor='center')
        txt = self.text(cx, cy, label, fsize, WHITE, True)
        if cb:
            self._hover([item, txt], item, n, h)
            for it in (item, txt):
                self.c.tag_bind(it, '<Button-1>', lambda e: cb())
        return item, txt

    def chip_btn(self, cx, cy, glyph_key, cb, d=48, tint=None):
        n = self.photo(glass.chip(d, tint, self.glyph[glyph_key], False))
        h = self.photo(glass.chip(d, tint, self.glyph[glyph_key], True))
        item = self.c.create_image(cx, cy, image=n, anchor='center')
        self._hover([item], item, n, h)
        self.c.tag_bind(item, '<Button-1>', lambda e: cb())
        return item

    def icon_btn(self, cx, cy, label, cb, d=44):
        n = self.photo(glass.chip(d))
        h = self.photo(glass.chip(d, None, None, True))
        item = self.c.create_image(cx, cy, image=n, anchor='center')
        txt = self.text(cx, cy - 1, label, 17, CYAN, font='Segoe UI Symbol')
        self._hover([item, txt], item, n, h)
        for it in (item, txt):
            self.c.tag_bind(it, '<Button-1>', lambda e: cb())

    def _dark_titlebar(self):
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
            dwm(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)                  # dark title bar
            dwm(hwnd, 35, ctypes.byref(ctypes.c_int(0x001E0A05)), 4)         # caption colour (Win11)
        except Exception:
            pass

    def on_space(self, e):
        if self.page == 'home':
            self.toggle()

    # ---------------------------------------------------------- greeting
    def show_greeting(self):
        self.page = 'greeting'
        self.clear(glass.greeting_bg())
        self.image(W // 2, 196, asset('greeting.png', (300, 338)))
        self.text(W // 2, 480, GREETING, 12, WHITE, width=340)
        self.button(W // 2, 640, 'باشه، متوجه شدم', self.greeting_done, fsize=15)

    def greeting_done(self):
        self.cfg['greeting_passed'] = True
        save_cfg(self.cfg)
        self.show_home()

    # ---------------------------------------------------------- home
    def show_home(self):
        self.page = 'home'
        self.bgs = {}
        self.clear(self._home_bg())
        c = self.c
        gen = self.gen
        self.icon_btn(52, 32, '⚙', self.show_settings)
        self.image(W // 2, 88, asset('logo.png', (104, 104)))
        self.text(W // 2, 160, APP_NAME, 25, WHITE, font=self.title_font)
        self.text(W // 2, 187, 'DNS امن  ·  تونل سریع', 11, DIM)

        # mode selector
        self.mode_txt = {}
        for val, label, cx in (('tunnel', 'حالت تونل', 126), ('proxy', 'پراکسی سیستم', 314)):
            self.hotspot((36 if val == 'tunnel' else 223, 214, 217 if val == 'tunnel' else 404, 254),
                         lambda v=val: self.set_mode(v), 20)
            self.mode_txt[val] = self.text(cx, 234, label, 13, WHITE, True)

        # switch + spinner (same place)
        self.sw_item, self.sw_photo = self.image(W // 2, 326, glass.switch_frame(self.sw_t))
        c.tag_bind(self.sw_item, '<Button-1>', lambda e: self.toggle())
        c.tag_bind(self.sw_item, '<Enter>', lambda e: c.config(cursor='hand2'))
        c.tag_bind(self.sw_item, '<Leave>', lambda e: c.config(cursor=''))
        self.spin_item = c.create_image(W // 2, 326, image=self.photo(glass.spinner_frame(0)), state='hidden')
        self.status = self.text(W // 2, 388, '', 18, WHITE, True)
        self.mode_lbl = self.text(W // 2, 417, '', 10, DIM, width=340)

        self.btn_items = None
        self.msg = self.text(W // 2, 528, '', 11, RED, width=380)

        # donate: big, warm, breathing glow + beating heart
        self.don_frames = [self.photo(glass.donate_frame(i / 11.0)) for i in range(12)]
        self.hearts = [self.photo(self.glyph['heart'].resize((s, s), Image.LANCZOS)) for s in (22, 24, 26, 28, 26, 24)]
        di = c.create_image(W // 2, 590, image=self.don_frames[0])
        hi = c.create_image(W // 2 + 134, 590, image=self.hearts[0])
        dt = self.text(W // 2 - 8, 582, 'حمایت از ما', 14, WHITE, True)
        dt2 = self.text(W // 2 - 8, 602, 'reymit.ir/windroida', 10, '#fff7ed')
        for it in (di, hi, dt, dt2):
            c.tag_bind(it, '<Enter>', lambda e: c.config(cursor='hand2'))
            c.tag_bind(it, '<Leave>', lambda e: c.config(cursor=''))
            c.tag_bind(it, '<Button-1>', lambda e: open_url(LINKS['donate']))
        self._pulse(gen, di, hi, 0)

        # social links (brand tinted glass, labelled)
        for key, glyph, label, cx, tint in (('instagram', 'ig', 'Instagram', 110, (225, 48, 108)),
                                            ('telegram', 'tg', 'Telegram', 220, (34, 158, 217)),
                                            ('youtube', 'yt', 'YouTube', 330, (255, 40, 60))):
            self.chip_btn(cx, 662, glyph, lambda k=key: open_url(LINKS[k]), 44, tint)
            self.text(cx, 698, label, 10, SOFT)
        self.text(W // 2, H - 12, '%s  ·  نسخه %s' % (APP_NAME, VERSION), 9, DIM)
        c.tag_raise('hot')
        self.refresh()
        if self.busy:
            self._spin(self.gen)

    def _pulse(self, gen, di, hi, i):
        if gen != self.gen:
            return
        t = (math.sin(i / 12.0 * 2 * math.pi) + 1) / 2
        self.c.itemconfig(di, image=self.don_frames[min(11, int(t * 11.99))])
        self.c.itemconfig(hi, image=self.hearts[(i // 3) % len(self.hearts)])
        self.root.after(70, lambda: self._pulse(gen, di, hi, i + 1))

    def _spin(self, gen, i=0):
        if gen != self.gen or not self.busy:
            return
        k = i % 36
        if k not in self.spin_photos:
            self.spin_photos[k] = ImageTk.PhotoImage(glass.spinner_frame(k))
        self.c.itemconfig(self.spin_item, image=self.spin_photos[k])
        self.root.after(28, lambda: self._spin(gen, i + 1))

    def _home_bg(self):
        key = (self.running or self.busy, self.mode)
        cache = getattr(self, 'bgs', None)
        if cache is None:
            cache = self.bgs = {}
        if key not in cache:
            cache[key] = glass.home_bg(*key)
        return cache[key]

    def refresh(self):
        on = self.running
        busy = self.busy
        self.c.itemconfig(self.bg, image=self.photo(self._home_bg()))
        if busy:
            self.c.itemconfig(self.status, text=self.busy_msg, fill=CYAN)
        else:
            self.c.itemconfig(self.status, text='سرویس روشن است' if on else 'سرویس خاموش است',
                              fill=GREEN if on else DIM)
        self.c.itemconfig(self.mode_lbl, text='کل سیستم (نیاز به Administrator)' if self.mode == 'tunnel'
                          else 'فقط مرورگر و برنامه‌هایی که پراکسی ویندوز را قبول دارند')
        for val, t in self.mode_txt.items():
            self.c.itemconfig(t, fill=WHITE if val == self.mode else SOFT)
        if self.btn_items:
            for it in self.btn_items:
                self.c.delete(it)
        if busy:
            self.btn_items = self.button(W // 2, 478, 'لطفاً صبر کنید...', None, 'glass', fsize=15)
            self.c.itemconfig(self.sw_item, state='hidden')
            self.c.itemconfig(self.spin_item, state='normal')
        else:
            if on:
                self.btn_items = self.button(W // 2, 478, 'خاموش کن', self.toggle, 'glass', fsize=17)
            else:
                self.btn_items = self.button(W // 2, 478, 'روشن کن', self.toggle, 'accent', fsize=17)
            self.c.itemconfig(self.spin_item, state='hidden')
            self.c.itemconfig(self.sw_item, state='normal')
            self.animate(1.0 if on else 0.0)
        self.c.tag_raise('hot')

    def animate(self, target):
        if self.sw_job:
            try:
                self.root.after_cancel(self.sw_job)
            except Exception:
                pass
            self.sw_job = None
        step = 0.2 if target > self.sw_t else -0.2

        def tick():
            if self.page != 'home':
                return
            self.sw_t = min(1.0, max(0.0, self.sw_t + step))
            self.sw_photo = ImageTk.PhotoImage(glass.switch_frame(self.sw_t))
            self.c.itemconfig(self.sw_item, image=self.sw_photo)
            if abs(self.sw_t - target) > 0.01:
                self.sw_job = self.root.after(16, tick)
            else:
                self.sw_job = None
        tick()

    def say(self, s, color=RED):
        if self.page == 'home':
            self.c.itemconfig(self.msg, text=s, fill=color)

    # ---------------------------------------------------------- connect / disconnect (background thread)
    def toggle(self):
        if self.busy:
            return
        self.say('')
        if not self.running and self.mode == 'tunnel' and not is_admin():
            self.say('برای حالت تونل دسترسی Administrator لازم است...', CYAN)
            self.root.update()
            if relaunch_as_admin():
                self.root.destroy()
            else:
                self.say('دسترسی Administrator داده نشد.')
            return
        turning_on = not self.running
        self.busy = True
        self.busy_msg = 'در حال اتصال...' if turning_on else 'در حال خاموش شدن...'
        self.refresh()
        self._spin(self.gen)
        out = queue.Queue()
        mode = self.mode

        def work():
            try:
                if turning_on:
                    if mode == 'tunnel':
                        t = Tunnel()
                        t.start()
                        out.put(('tunnel', t))
                    else:
                        s = ProxyServer(LISTEN_PORT)
                        s.start()
                        try:
                            set_system_proxy(True, LISTEN_PORT)
                        except Exception:
                            s.stop()
                            raise
                        out.put(('proxy', s))
                else:
                    self.shutdown()
                    out.put(('off', None))
            except OSError as e:
                if getattr(e, 'errno', None) in (10048, 98, 48):
                    out.put(('err', 'پورت %d در حال استفاده است. برنامه‌ی دیگری را ببندید.' % LISTEN_PORT))
                else:
                    out.put(('err', str(e)))
            except Exception as e:
                out.put(('err', str(e)))

        threading.Thread(target=work, daemon=True).start()
        self._poll(out, turning_on)

    def _poll(self, out, turning_on):
        try:
            kind, val = out.get_nowait()
        except queue.Empty:
            self.root.after(80, lambda: self._poll(out, turning_on))
            return
        self.busy = False
        if kind == 'tunnel':
            self.tunnel = val
        elif kind == 'proxy':
            self.server = val
        if kind == 'err':
            self.say('خطا: %s' % val)
            beep(False)
        else:
            self.say('')
            beep(turning_on)
        if self.page == 'home':
            self.refresh()

    def watch(self):
        """If tun2socks dies by itself, undo everything so the internet keeps working."""
        try:
            if not self.busy and self.tunnel is not None and not self.tunnel.alive():
                self.shutdown()
                if self.page == 'home':
                    self.refresh()
                    self.say('تونل به‌طور غیرمنتظره بسته شد و همه‌چیز به حالت اول برگشت.')
        finally:
            self.root.after(2500, self.watch)

    def set_mode(self, v):
        if self.busy:
            return
        if self.running:
            self.say('برای تغییر روش، اول خاموش کنید.')
            return
        self.mode = v
        self.cfg['mode'] = v
        save_cfg(self.cfg)
        self.say('')
        self.refresh()

    # ---------------------------------------------------------- settings
    def show_settings(self):
        self.page = 'settings'
        self.clear(glass.settings_bg())
        c = self.c
        n = self.photo(glass.chip(44))
        h = self.photo(glass.chip(44, None, None, True))
        b = c.create_image(52, 38, image=n)
        c.create_text(52, 37, text='‹', fill=CYAN, font=('Segoe UI', 24, 'bold'))
        c.tag_bind(b, '<Enter>', lambda e: (c.itemconfig(b, image=h), c.config(cursor='hand2')))
        c.tag_bind(b, '<Leave>', lambda e: (c.itemconfig(b, image=n), c.config(cursor='')))
        c.tag_bind(b, '<Button-1>', lambda e: self.show_home())
        self.hotspot((30, 16, 74, 60), self.show_home, 22)
        self.text(W // 2, 38, 'تنظیمات', 20, WHITE, True)

        # DNS card
        self.text(W // 2, 136, 'سرور DNS (DoH)', 12, CYAN, True)
        self.text(W // 2, 165, 'خودکار  ·  sky.rethinkdns.com', 14, WHITE)
        self.text(W // 2, 194, 'پشتیبان: Cloudflare · Google · Quad9', 10, DIM)

        # follow card
        self.text(W // 2, 262, 'ما را دنبال کنید', 12, CYAN, True)
        for i, (key, label, glyph) in enumerate((('instagram', 'Instagram', 'ig'), ('telegram', 'Telegram', 'tg'),
                                                  ('youtube', 'YouTube', 'yt'))):
            y0 = 284 + i * 58
            cy = y0 + 26
            self.hotspot((40, y0, 400, y0 + 52), lambda k=key: open_url(LINKS[k]), 20)
            self.image(68, cy, glass.chip(40, None, self.glyph[glyph]))
            self.text(104, cy - 9, label, 13, WHITE, True, 'w')
            self.text(104, cy + 10, '@windroida', 10, DIM, False, 'w')
            self.text(378, cy, '›', 20, DIM)

        # donate card
        self.hotspot((40, 494, 400, 580), lambda: open_url(LINKS['donate']), 26)
        self.image(76, 537, glass.chip(52, glass.PINK, self.glyph['heart']))
        self.text(114, 522, 'حمایت مالی از windroida', 13, WHITE, True, 'w')
        self.text(114, 548, 'reymit.ir/windroida', 11, PINK, False, 'w')
        self.text(378, 537, '›', 20, DIM)

        # credits card
        self.hotspot((30, 608, 410, 724), lambda: open_url(LINKS['original']), 28)
        self.text(W // 2, 634, 'بر پایه‌ی Web Immortal Guards', 13, WHITE, True)
        self.text(W // 2, 664, 'پروژه‌ی اصلی از mahdisml · مجوز MIT', 11, SOFT)
        self.text(W // 2, 690, 'نسخه‌ی بهبودیافته: تونل سریع، رابط شیشه‌ای', 10, DIM)
        self.text(W // 2, H - 8, '%s  ·  نسخه %s' % (APP_NAME, VERSION), 9, DIM)
        c.tag_raise('hot')

    # ---------------------------------------------------------- lifecycle
    def shutdown(self):
        if self.tunnel:
            try:
                self.tunnel.stop()
            finally:
                self.tunnel = None
        if self.server:
            try:
                set_system_proxy(False)
            finally:
                try:
                    self.server.stop()
                finally:
                    self.server = None

    def close(self):
        try:
            self.shutdown()
        finally:
            self.root.destroy()


def main():
    import atexit
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)   # accurate 1 ms sleeps on Windows
    except Exception:
        pass
    root = tk.Tk()
    a = App(root)
    atexit.register(a.shutdown)
    root.mainloop()
