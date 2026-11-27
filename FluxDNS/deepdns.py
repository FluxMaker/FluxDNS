"""DeepDNS — находит самый быстрый DNS-сервер с помощью команды ping."""
import json
import math
import platform
import queue
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    import customtkinter as ctk
except ImportError:  # первый запуск: недостающая библиотека скачивается сама
    subprocess.check_call([sys.executable, "-m", "pip", "install", "customtkinter"])
    import customtkinter as ctk

CONFIG = Path.home() / ".deepdns.json"
DEFAULTS = {"theme": "dark", "accent": "#4F8CFF", "count": 4, "timeout": 1500, "parallel": True}
ACCENTS = ["#4F8CFF", "#8B5CF6", "#10B981", "#F59E0B", "#EF4444", "#EC4899"]
THEMES = {"Тёмная": "dark", "Светлая": "light", "Системная": "system"}
SYSTEM = platform.system()

# Название и IP для проверки. Хотите другой список — правьте здесь.
DNS_SERVERS = [
    ("Cloudflare", "1.1.1.1"),
    ("Google Public DNS", "8.8.8.8"),
    ("Quad9", "9.9.9.9"),
    ("Яндекс.DNS", "77.88.8.8"),
    ("AdGuard DNS", "94.140.14.14"),
    ("NextDNS", "45.90.28.0"),
    ("Control D", "76.76.2.0"),
    ("OpenDNS", "208.67.222.222"),
    ("CleanBrowsing", "185.228.168.9"),
    ("Mullvad DNS", "194.242.2.2"),
    ("DNS.SB", "185.222.222.222"),
    ("Comodo Secure DNS", "8.26.56.26"),
    ("Verisign Public DNS", "64.6.64.6"),
    ("Gcore DNS", "95.85.95.85"),
    ("DNS4EU", "86.54.11.100"),
]
NAMES = {ip: name for name, ip in DNS_SERVERS}


def load():
    try:
        return {**DEFAULTS, **json.loads(CONFIG.read_text("utf-8"))}
    except Exception:
        return dict(DEFAULTS)


def save(cfg):
    try:
        CONFIG.write_text(json.dumps(cfg), "utf-8")
    except OSError:
        pass


def shade(color, k=0.85):
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (int(r * k), int(g * k), int(b * k))


def fmt_ms(ms):
    return f"{ms:.0f} мс" if ms >= 10 else f"{ms:.1f} мс"


def parse_ping(out):
    """Среднее время ответа в мс по выводу ping (Windows/macOS/Linux, любая локаль)."""
    times = []
    for line in out.splitlines():
        if "ttl" not in line.lower():
            continue
        m = re.search(r"time\s*[=<]\s*(\d+(?:[.,]\d+)?)", line, re.I)
        if m:
            value = m.group(1)
        else:  # Windows не на английском: «число байт=32 время=12мс TTL=57»
            nums = re.findall(r"[=<]\s*(\d+(?:[.,]\d+)?)", line)
            if len(nums) < 2:
                continue
            value = nums[1]
        times.append(float(value.replace(",", ".")))
    return max(sum(times) / len(times), 0.1) if times else None


def ping(ip, count, timeout_ms):
    if SYSTEM == "Windows":
        cmd = ["ping", "-n", str(count), "-w", str(timeout_ms), ip]
    elif SYSTEM == "Darwin":
        cmd = ["ping", "-c", str(count), "-W", str(timeout_ms), ip]
    else:
        cmd = ["ping", "-c", str(count), "-W", str(max(1, math.ceil(timeout_ms / 1000))), ip]
    try:
        run = subprocess.run(
            cmd, capture_output=True, stdin=subprocess.DEVNULL,
            timeout=count * (timeout_ms / 1000 + 1) + 5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return parse_ping(run.stdout.decode(errors="ignore"))
    except Exception:
        return None


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.cfg = load()
        ctk.set_appearance_mode(self.cfg["theme"])
        self.title("DeepDNS")
        self.geometry("560x720")
        self.minsize(480, 560)
        self.q, self.rows, self.results = queue.Queue(), {}, {}
        self.running, self.best_ip, self.win = False, None, None
        bold = ctk.CTkFont(weight="bold")

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=(18, 0))
        ctk.CTkLabel(top, text="DeepDNS", font=ctk.CTkFont(size=28, weight="bold")).pack(side="left")
        ctk.CTkButton(
            top, text="⚙", width=38, height=38, corner_radius=19, fg_color="transparent",
            border_width=2, text_color=("gray10", "gray90"), hover_color=("gray85", "gray25"),
            command=self.open_settings,
        ).pack(side="right")
        ctk.CTkLabel(self, text="Находит самый быстрый DNS-сервер через ping",
                     text_color="gray").pack(anchor="w", padx=22)

        self.banner = ctk.CTkFrame(self, corner_radius=14)
        self.banner.pack(fill="x", padx=20, pady=14)
        self.verdict = ctk.CTkLabel(
            self.banner, text="Нажмите «Проверить», чтобы начать", justify="left",
            font=ctk.CTkFont(size=15, weight="bold"), wraplength=320)
        self.verdict.pack(side="left", padx=16, pady=14)
        self.copy_btn = ctk.CTkButton(self.banner, text="Копировать IP", width=120, command=self.copy)

        self.btn = ctk.CTkButton(self, text="Проверить", height=46, corner_radius=12,
                                 font=ctk.CTkFont(size=16, weight="bold"), command=self.start)
        self.btn.pack(fill="x", padx=20)
        self.progress = ctk.CTkProgressBar(self, height=6)
        self.progress.set(0)
        self.progress.pack(fill="x", padx=20, pady=(12, 6))

        box = ctk.CTkScrollableFrame(self, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        box.grid_columnconfigure(0, weight=1)
        for i, (name, ip) in enumerate(DNS_SERVERS):
            fr = ctk.CTkFrame(box, corner_radius=12)
            fr.grid(row=i, column=0, sticky="ew", padx=6, pady=3)
            fr.grid_columnconfigure(1, minsize=170)
            fr.grid_columnconfigure(2, weight=1)
            rank = ctk.CTkLabel(fr, text="", width=28, font=bold)
            rank.grid(row=0, column=0, rowspan=2, padx=(10, 0))
            ctk.CTkLabel(fr, text=name, font=bold, anchor="w").grid(
                row=0, column=1, sticky="w", padx=8, pady=(8, 0))
            ctk.CTkLabel(fr, text=ip, text_color="gray", anchor="w",
                         font=ctk.CTkFont(size=11)).grid(row=1, column=1, sticky="w", padx=8, pady=(0, 8))
            bar = ctk.CTkProgressBar(fr, height=8)
            bar.set(0)
            bar.grid(row=0, column=2, rowspan=2, sticky="ew", padx=10)
            ms = ctk.CTkLabel(fr, text="", width=84, anchor="e")
            ms.grid(row=0, column=3, rowspan=2, padx=(0, 12))
            self.rows[ip] = {"frame": fr, "rank": rank, "bar": bar, "ms": ms}
        self.apply_accent()

    # ---------- проверка ----------
    def start(self):
        if self.running:
            return
        self.running, self.results, self.best_ip = True, {}, None
        self.btn.configure(state="disabled", text="Проверяю…")
        self.verdict.configure(text="Идёт проверка…")
        self.copy_btn.pack_forget()
        self.progress.set(0)
        for r in self.rows.values():
            r["ms"].configure(text="…")
            r["rank"].configure(text="")
            r["bar"].set(0)
            r["frame"].configure(border_width=0)

        count, timeout = self.cfg["count"], self.cfg["timeout"]
        ips = [ip for _, ip in DNS_SERVERS]

        def job(ip):
            self.q.put((ip, ping(ip, count, timeout)))

        def run():
            if self.cfg["parallel"]:
                with ThreadPoolExecutor(max_workers=len(ips)) as pool:
                    list(pool.map(job, ips))
            else:
                for ip in ips:
                    job(ip)

        threading.Thread(target=run, daemon=True).start()
        self.after(50, self.poll)

    def poll(self):
        try:
            while True:
                ip, ms = self.q.get_nowait()
                self.results[ip] = ms
                self.rows[ip]["ms"].configure(text=fmt_ms(ms) if ms is not None else "нет ответа")
                self.progress.set(len(self.results) / len(DNS_SERVERS))
        except queue.Empty:
            pass
        if len(self.results) < len(DNS_SERVERS):
            self.after(50, self.poll)
        else:
            self.finish()

    def finish(self):
        ok = sorted((ms, ip) for ip, ms in self.results.items() if ms is not None)
        dead = [ip for _, ip in DNS_SERVERS if self.results[ip] is None]
        for i, ip in enumerate([ip for _, ip in ok] + dead):
            r, ms = self.rows[ip], self.results[ip]
            r["frame"].grid(row=i)
            r["rank"].configure(text=str(i + 1) if ms else "–")
            r["bar"].set(ok[0][0] / ms if ms else 0)
        if ok:
            self.best_ip = ok[0][1]
            self.rows[self.best_ip]["frame"].configure(border_width=2)
            self.verdict.configure(
                text=f"Самый быстрый: {NAMES[self.best_ip]}\n{self.best_ip} — {fmt_ms(ok[0][0])}")
            self.copy_btn.configure(text="Копировать IP")
            self.copy_btn.pack(side="right", padx=14)
        else:
            self.verdict.configure(text="Ни один сервер не ответил.\nПроверьте подключение к интернету.")
        self.btn.configure(state="normal", text="Проверить снова")
        self.running = False

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.best_ip)
        self.copy_btn.configure(text="Скопировано ✓")

    # ---------- настройки ----------
    def set_opt(self, key, value):
        self.cfg[key] = value
        save(self.cfg)

    def set_theme(self, label):
        self.set_opt("theme", THEMES[label])
        ctk.set_appearance_mode(THEMES[label])

    def set_accent(self, color):
        self.set_opt("accent", color)
        self.apply_accent()

    def apply_accent(self):
        a = self.cfg["accent"]
        for b in (self.btn, self.copy_btn):
            b.configure(fg_color=a, hover_color=shade(a))
        self.progress.configure(progress_color=a)
        for r in self.rows.values():
            r["bar"].configure(progress_color=a)
            r["frame"].configure(border_color=a)
        if self.win and self.win.winfo_exists():
            self.tint(self.win)

    def tint(self, widget):
        a = self.cfg["accent"]
        for ch in widget.winfo_children():
            if isinstance(ch, (ctk.CTkSlider, ctk.CTkSwitch)):
                ch.configure(progress_color=a, button_color=a, button_hover_color=shade(a))
            elif isinstance(ch, ctk.CTkSegmentedButton):
                ch.configure(selected_color=a, selected_hover_color=shade(a))
            self.tint(ch)

    def add_slider(self, w, text, key, lo, hi, step, unit=""):
        def caption(v):
            return f"{text}: {v} {unit}".strip()

        lab = ctk.CTkLabel(w, text=caption(self.cfg[key]), anchor="w")
        lab.pack(fill="x", padx=22, pady=(18, 4))

        def on_change(v):
            v = int(round(v / step) * step)
            self.set_opt(key, v)
            lab.configure(text=caption(v))

        s = ctk.CTkSlider(w, from_=lo, to=hi, number_of_steps=(hi - lo) // step, command=on_change)
        s.set(self.cfg[key])
        s.pack(fill="x", padx=22)

    def open_settings(self):
        if self.win and self.win.winfo_exists():
            self.win.focus()
            return
        w = self.win = ctk.CTkToplevel(self)
        w.title("Настройки")
        w.geometry("380x480")
        w.resizable(False, False)
        w.transient(self)

        ctk.CTkLabel(w, text="Тема", anchor="w").pack(fill="x", padx=22, pady=(20, 4))
        seg = ctk.CTkSegmentedButton(w, values=list(THEMES), command=self.set_theme)
        seg.set(next(k for k, v in THEMES.items() if v == self.cfg["theme"]))
        seg.pack(fill="x", padx=22)

        ctk.CTkLabel(w, text="Акцентный цвет", anchor="w").pack(fill="x", padx=22, pady=(18, 4))
        row = ctk.CTkFrame(w, fg_color="transparent")
        row.pack(fill="x", padx=18)
        for c in ACCENTS:
            ctk.CTkButton(row, text="", width=34, height=34, corner_radius=17, fg_color=c,
                          hover_color=shade(c), command=lambda c=c: self.set_accent(c)).pack(side="left", padx=4)

        self.add_slider(w, "Пингов на каждый сервер", "count", 1, 10, 1)
        self.add_slider(w, "Таймаут ответа", "timeout", 500, 5000, 500, "мс")

        sw = ctk.CTkSwitch(w, text="Проверять все серверы одновременно",
                           command=lambda: self.set_opt("parallel", bool(sw.get())))
        sw.pack(anchor="w", padx=22, pady=(24, 0))
        sw.select() if self.cfg["parallel"] else sw.deselect()
        ctk.CTkLabel(w, text="Одновременно — быстрее, по очереди — точнее.",
                     text_color="gray", font=ctk.CTkFont(size=11)).pack(anchor="w", padx=22, pady=(6, 0))
        self.tint(w)


if __name__ == "__main__":
    App().mainloop()
