# AleievPlay Лампа 2.0.2 — управление Tuya-лампой для стрима.
# Ключи и настройки хранятся только на этом компьютере:
#   %APPDATA%\AleievPlayLamp\config.json  (совместимо с версиями 1.x)
import colorsys
import hashlib
import hmac
import json
import math
import ntpath
import os
import queue
import shutil
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

try:
    import customtkinter as ctk
    import tkinter as tk
    from tkinter import filedialog, messagebox
except ImportError:  # понятная подсказка вместо трейсбека
    import tkinter as tk
    from tkinter import messagebox
    _r = tk.Tk(); _r.withdraw()
    messagebox.showerror(
        "AleievPlay Лампа",
        "Не хватает библиотеки интерфейса CustomTkinter.\n\n"
        "Запусти готовый AleievPlayLamp.exe из релиза или установи зависимость:\n"
        "pip install customtkinter")
    raise SystemExit(1)

try:  # трей необязателен: без pystray/Pillow программа работает как раньше
    import pystray
    from PIL import Image, ImageDraw
    TRAY_AVAILABLE = True
except Exception:
    pystray = None
    Image = ImageDraw = None
    TRAY_AVAILABLE = False

VERSION = "2.0.2"
BASE = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "AleievPlayLamp")
CFG = os.path.join(BASE, "config.json")
BACK = os.path.join(BASE, "backups")
os.makedirs(BACK, exist_ok=True)

# --- тема: почти чёрный с зелёным подтоном, болотный акцент (не салатовый) ---
# Принцип качественных тёмно-зелёных интерфейсов: одна насыщенная зелень —
# только акцент и главные действия, остальное матовые тёмные поверхности.
BG = "#070E0A"; PANEL = "#0E1A13"; PANEL2 = "#122118"; PANEL3 = "#182A1E"
BORDER = "#1F3628"; TEXT = "#E7EEE8"; MUTED = "#9DB3A4"; FAINT = "#6E8577"
ACCENT = "#3A6B4E"; ACCENT_HOVER = "#47805E"; ACCENT_SOFT = "#17301F"; ON_ACCENT = "#EDF5EE"
GREEN = "#5FA37C"; GREEN_HOVER = "#4E8F6A"; RED = "#C65D4E"; RED_HOVER = "#AD4E40"
FONT = "Segoe UI"

DEF = {
    # ключи и устройство (как в 1.x)
    "access_id": "", "access_secret": "", "device_id": "bfa353338ed2181de9sazq",
    "region": "eu",
    # состояние лампы (как в 1.x: bright/temp/sat в шкале 0..1000)
    "bright": 1000, "temp": 350, "hue": 280, "sat": 1000,
    "action": "Красная на 1 сек", "preset": "Стрим",
    # новое в 2.0
    "mode": "white", "power": True,
    "event_duration_ms": 1000, "event_repeats": 1, "event_cooldown_s": 3,
    "event_return": "previous",          # previous | white
    "effect_speed": 5,
    "custom_presets": {}, "recent_colors": [],
    # новое в 2.0.2: трей и автозапуск, по умолчанию выключены
    "close_to_tray": False, "autostart": False,
}
PRESETS = {  # имя: (яркость, температура) — те же, что в 1.x
    "Стрим": (1000, 350), "Тёплый вечер": (650, 80), "Нейтральный": (850, 500),
    "Холодный день": (1000, 900), "Ночник": (120, 40),
}
PRESET_ICONS = {"Стрим": "🎙", "Тёплый вечер": "🌇", "Нейтральный": "💡",
                "Холодный день": "☀", "Ночник": "🌙"}
ACTIONS = [
    ("Красная на 1 сек", "Красная вспышка — классика за подарок"),
    ("Цвет с круга на 1 сек", "Цвет, который сейчас выбран на круге"),
    ("Фиолетовая на 1 сек", "Фирменная фиолетовая вспышка"),
    ("Выкл-вкл", "Лампа гаснет и снова загорается"),
    ("Белый всполох", "Яркий белый свет на максимум"),
]
SWATCHES = ["#FF3B30", "#FF9500", "#FFCC00", "#34C759", "#00C7BE",
            "#0A84FF", "#BF5AF2", "#FF375F", "#FFFFFF", "#FFD9A0"]
REGIONS = {"Central Europe (eu)": "eu", "Western America (us)": "us",
           "China (cn)": "cn", "India (in)": "in"}
KELVIN_MIN, KELVIN_MAX = 2700, 6500


# ================= чистые функции (их проверяют tests.py) =================
def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def merge_config(data):
    """Конфиг 1.x и 2.0: берём известные ключи, остальное — значения по умолчанию."""
    c = dict(DEF)
    if isinstance(data, dict):
        c.update({k: v for k, v in data.items() if k in DEF})
    c["bright"] = int(clamp(int(c["bright"]), 10, 1000))
    c["temp"] = int(clamp(int(c["temp"]), 0, 1000))
    c["hue"] = int(c["hue"]) % 360
    c["sat"] = int(clamp(int(c["sat"]), 0, 1000))
    c["event_duration_ms"] = int(clamp(int(c["event_duration_ms"]), 200, 5000))
    c["event_repeats"] = int(clamp(int(c["event_repeats"]), 1, 10))
    c["event_cooldown_s"] = int(clamp(int(c["event_cooldown_s"]), 0, 30))
    c["effect_speed"] = int(clamp(int(c["effect_speed"]), 1, 10))
    if c["mode"] not in ("white", "colour"):
        c["mode"] = "white"
    if c["event_return"] not in ("previous", "white"):
        c["event_return"] = "previous"
    if not isinstance(c["custom_presets"], dict):
        c["custom_presets"] = {}
    if not isinstance(c["recent_colors"], list):
        c["recent_colors"] = []
    c["close_to_tray"] = bool(c["close_to_tray"])
    c["autostart"] = bool(c["autostart"])
    return c


AUTOSTART_VALUE = "AleievPlayLamp"
AUTOSTART_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def is_windows():
    return sys.platform.startswith("win")


def autostart_command(executable=None, frozen=None, script=None):
    """Команда автозапуска: exe как есть, из кода — pythonw.exe + app.pyw."""
    exe = executable or sys.executable
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        return f'"{exe}"'
    folder, name = ntpath.split(exe)
    if name.lower() == "python.exe":
        exe = ntpath.join(folder, "pythonw.exe")
    script = script or os.path.abspath(__file__)
    return f'"{exe}" "{script}"'


def _winreg(reg=None):
    if reg is not None:
        return reg
    if not is_windows():
        raise OSError("Автозапуск доступен только на Windows")
    import winreg
    return winreg


def autostart_enabled(reg=None):
    """Реальное состояние автозапуска из реестра Windows."""
    reg = _winreg(reg)
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, AUTOSTART_RUN_KEY, 0,
                         reg.KEY_READ) as key:
            value, _ = reg.QueryValueEx(key, AUTOSTART_VALUE)
            return bool(str(value).strip())
    except FileNotFoundError:
        return False


def set_autostart(enabled, reg=None, command=None):
    """Включить/выключить автозапуск в реестре Run, применяется сразу."""
    reg = _winreg(reg)
    with reg.OpenKey(reg.HKEY_CURRENT_USER, AUTOSTART_RUN_KEY, 0,
                     reg.KEY_SET_VALUE) as key:
        if enabled:
            reg.SetValueEx(key, AUTOSTART_VALUE, 0, reg.REG_SZ,
                           command or autostart_command())
        else:
            try:
                reg.DeleteValue(key, AUTOSTART_VALUE)
            except FileNotFoundError:
                pass


def close_action(close_to_tray, tray_available):
    """План закрытия окна крестиком: спрятать в трей или выйти совсем."""
    return "tray" if (close_to_tray and tray_available) else "exit"


def make_tray_icon_image(size=64):
    """Иконка трея кодом: светящаяся лампа на тёмно-зелёном фоне."""
    if Image is None:
        return None
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([1, 1, size - 2, size - 2], radius=size // 5,
                        fill="#0E1A13", outline="#1F3628", width=2)
    cx, cy = size // 2, int(size * 0.42)
    for r, col in [(int(size * 0.34), "#17301F"), (int(size * 0.27), "#2F5D50"),
                   (int(size * 0.20), "#3A6B4E"), (int(size * 0.14), "#7FA98C")]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
    d.ellipse([cx - size // 16, cy - size // 8, cx + size // 32, cy - size // 32],
              fill="#E7EEE8")
    d.rectangle([cx - size // 12, int(size * 0.66), cx + size // 12, int(size * 0.74)],
                fill="#3A6B4E")
    d.line([cx - size // 5, int(size * 0.84), cx + size // 5, int(size * 0.84)],
           fill="#3A6B4E", width=max(2, size // 24))
    return img


def load():
    try:
        with open(CFG, encoding="utf-8") as f:
            return merge_config(json.load(f))
    except Exception:
        return dict(DEF)


def backup():
    if os.path.exists(CFG):
        shutil.copy2(CFG, os.path.join(BACK, "config-" + time.strftime("%Y%m%d-%H%M%S") + ".json"))
        for f in sorted(os.listdir(BACK))[:-20]:
            os.remove(os.path.join(BACK, f))


def save(c, make_backup=True):
    if make_backup:
        backup()
    tmp = CFG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CFG)


def sanitize_export(c):
    """Экспорт без ключей: Access ID и Access Secret никогда не уезжают в файл."""
    out = dict(c)
    out["access_id"] = ""
    out["access_secret"] = ""
    return out


def hint(e):
    s = str(e)
    for code, text in [
        ("1106", "нет доступа к устройству: проверь привязку Smart Life и права Read/Write"),
        ("1199", "слишком частые запросы Tuya, подожди минуту"),
        ("40000801", "лампа офлайн: проверь питание и Wi-Fi 2.4 ГГц"),
        ("1004", "неверная подпись: проверь Access ID/Secret и регион Central Europe"),
        ("401", "ключи Tuya не приняты: проверь Access ID и Access Secret"),
        ("timed out", "нет ответа Tuya: проверь интернет"),
        ("urlopen error", "нет связи с Tuya: проверь интернет"),
    ]:
        if code in s:
            return text
    return s[:160]


def hsv_to_hex(h, s, v):
    """h: 0..360, s и v: 0..1000 (шкала Tuya) -> '#RRGGBB'."""
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360.0, clamp(s, 0, 1000) / 1000.0,
                                  clamp(v, 0, 1000) / 1000.0)
    return "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))


def hex_to_hsv(text):
    """'#RRGGBB' / 'RRGGBB' / '#RGB' -> (h 0..360, s 0..1000, v 0..1000) или None."""
    t = str(text).strip().lstrip("#")
    if len(t) == 3:
        t = "".join(ch * 2 for ch in t)
    if len(t) != 6:
        return None
    try:
        r, g, b = (int(t[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return None
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return (round(h * 360) % 360, round(s * 1000), round(v * 1000))


def temp_to_kelvin(temp):
    """temp 0..1000 (0 — тёплый, 1000 — холодный) -> примерно 2700..6500 K."""
    return round(KELVIN_MIN + clamp(temp, 0, 1000) / 1000.0 * (KELVIN_MAX - KELVIN_MIN))


def kelvin_to_temp(kelvin):
    return int(clamp(round((clamp(kelvin, KELVIN_MIN, KELVIN_MAX) - KELVIN_MIN)
                           / (KELVIN_MAX - KELVIN_MIN) * 1000), 0, 1000))


def white_commands(bright, temp):
    return [{"code": "switch_led", "value": True},
            {"code": "work_mode", "value": "white"},
            {"code": "bright_value_v2", "value": int(clamp(bright, 10, 1000))},
            {"code": "temp_value_v2", "value": int(clamp(temp, 0, 1000))}]


def colour_commands(h, s, v):
    return [{"code": "switch_led", "value": True},
            {"code": "work_mode", "value": "colour"},
            {"code": "colour_data_v2",
             "value": {"h": int(h) % 360, "s": int(clamp(s, 0, 1000)),
                       "v": int(clamp(v, 10, 1000))}}]


def state_commands(state):
    """Команды возврата к состоянию: выкл / белый / цвет."""
    if not state.get("power", True):
        return [{"code": "switch_led", "value": False}]
    if state.get("mode") == "colour":
        return colour_commands(state["hue"], state["sat"], state["bright"])
    return white_commands(state["bright"], state["temp"])


def should_run_event(last_ts, now_ts, cooldown_s):
    """Кулдаун событий: True, если с прошлого события прошло достаточно."""
    return (now_ts - last_ts) >= max(0, cooldown_s)


def event_plan(action, state, duration_ms, repeats, return_mode):
    """План события: список (команды, пауза_мс_после). Чистая функция для тестов."""
    dur = int(clamp(duration_ms, 200, 5000))
    reps = int(clamp(repeats, 1, 10))
    if action == "Выкл-вкл":
        flash = [{"code": "switch_led", "value": False}]
    elif action == "Белый всполох":
        flash = white_commands(1000, state["temp"])
    elif action == "Цвет с круга на 1 сек":
        flash = colour_commands(state["hue"], state["sat"], 1000)
    elif action == "Фиолетовая на 1 сек":
        flash = colour_commands(280, 1000, 1000)
    else:  # Красная на 1 сек
        flash = colour_commands(0, 1000, 1000)
    plan = []
    for i in range(reps):
        plan.append((flash, dur))
        if i < reps - 1:
            plan.append((state_commands(state), 250))
    back = white_commands(state["bright"], state["temp"]) if return_mode == "white" \
        else state_commands(state)
    plan.append((back, 0))
    return plan


def add_recent(recent, hex_color, limit=8):
    out = [c for c in recent if c.upper() != hex_color.upper()]
    return [hex_color.upper()] + out[:limit - 1]


def blend(hex_color, bg_hex, alpha):
    """Смешать цвет с фоном (для свечения предпросмотра)."""
    def rgb(x):
        x = x.lstrip("#")
        return tuple(int(x[i:i + 2], 16) for i in (0, 2, 4))
    c, b = rgb(hex_color), rgb(bg_hex)
    return "#%02X%02X%02X" % tuple(round(b[i] + (c[i] - b[i]) * clamp(alpha, 0, 1))
                                   for i in range(3))


def preview_hex(state):
    """Цвет свечения предпросмотра по текущему состоянию."""
    if not state.get("power", True):
        return "#3A3E46"
    if state.get("mode") == "colour":
        return hsv_to_hex(state["hue"], state["sat"], 820)
    # белый: от тёплого #FFB46B к холодному #DCE9FF
    t = clamp(state["temp"], 0, 1000) / 1000.0
    warm, cold = (255, 180, 107), (220, 233, 255)
    return "#%02X%02X%02X" % tuple(round(warm[i] + (cold[i] - warm[i]) * t) for i in range(3))


# ================= Tuya (логика та же, что в 1.x) =================
class Tuya:
    def __init__(self, c):
        self.c = c
        self.token = None
        self.exp = 0
        self.last_request = None      # (время, ok, текст)
        self._lock = threading.Lock()

    def sign(self, m, path, body="", tok=""):
        t = str(int(time.time() * 1000))
        bh = hashlib.sha256(body.encode()).hexdigest()
        msg = self.c["access_id"] + tok + t + f"{m}\n{bh}\n\n{path}"
        return t, hmac.new(self.c["access_secret"].encode(), msg.encode(),
                           hashlib.sha256).hexdigest().upper()

    def req(self, m, path, body=""):
        with self._lock:
            try:
                if m != "TOKEN" and (not self.token or time.time() > self.exp):
                    self._auth()
                tok = "" if m == "TOKEN" else self.token
                mm = "GET" if m == "TOKEN" else m
                t, sig = self.sign(mm, path, body, tok)
                h = {"client_id": self.c["access_id"], "sign": sig, "t": t,
                     "sign_method": "HMAC-SHA256", "Content-Type": "application/json"}
                if tok:
                    h["access_token"] = tok
                url = f"https://openapi.tuya{self.c['region']}.com" + path
                r = json.load(urllib.request.urlopen(
                    urllib.request.Request(url, data=body.encode() if body else None,
                                           method=mm, headers=h), timeout=10))
                if not r.get("success", True):
                    raise RuntimeError(str(r.get("code")) + " " + str(r.get("msg")))
                self.last_request = (time.time(), True, "успешно")
                return r
            except Exception as ex:
                self.last_request = (time.time(), False, hint(ex))
                raise

    def _auth(self):
        # внутри уже взятого lock: отдельный запрос токена без рекурсии в req()
        path = "/v1.0/token?grant_type=1"
        t, sig = self.sign("GET", path)
        h = {"client_id": self.c["access_id"], "sign": sig, "t": t,
             "sign_method": "HMAC-SHA256", "Content-Type": "application/json"}
        url = f"https://openapi.tuya{self.c['region']}.com" + path
        r = json.load(urllib.request.urlopen(
            urllib.request.Request(url, method="GET", headers=h), timeout=10))
        if not r.get("success", True):
            raise RuntimeError(str(r.get("code")) + " " + str(r.get("msg")))
        self.token = r["result"]["access_token"]
        self.exp = time.time() + r["result"]["expire_time"] - 60

    def cmd(self, cmds):
        return self.req("POST", f"/v1.0/iot-03/devices/{self.c['device_id']}/commands",
                        json.dumps({"commands": cmds}))

    def status(self):
        return self.req("GET", f"/v1.0/iot-03/devices/{self.c['device_id']}/status")


# ================= интерфейс =================
def font(size=13, weight="normal"):
    return ctk.CTkFont(family=FONT, size=size, weight=weight)


def card(parent, **kw):
    return ctk.CTkFrame(parent, fg_color=PANEL, corner_radius=14,
                        border_width=1, border_color=BORDER, **kw)


def label(parent, text, size=13, color=TEXT, weight="normal", **kw):
    return ctk.CTkLabel(parent, text=text, font=font(size, weight),
                        text_color=color, **kw)


def button(parent, text, command, primary=False, danger=False, width=None, size=13):
    if primary:
        fg, hover, tc = ACCENT, ACCENT_HOVER, ON_ACCENT
    elif danger:
        fg, hover, tc = "#3A1F1A", RED_HOVER, "#F0C9C2"
    else:
        fg, hover, tc = PANEL3, "#20382A", TEXT
    return ctk.CTkButton(parent, text=text, command=command, font=font(size, "bold" if primary else "normal"),
                         fg_color=fg, hover_color=hover, text_color=tc,
                         corner_radius=10, height=38, width=width or 0,
                         border_width=0 if primary else 1, border_color=BORDER)


def entry(parent, width=120, show=""):
    return ctk.CTkEntry(parent, width=width, height=38, show=show, font=font(13),
                        fg_color=BG, border_color=BORDER, text_color=TEXT,
                        corner_radius=10)


def slider(parent, frm, to, command, width=320, steps=None):
    return ctk.CTkSlider(parent, from_=frm, to=to, command=command, width=width,
                         number_of_steps=steps, height=22, corner_radius=8,
                         fg_color=PANEL3, progress_color=ACCENT,
                         button_color="#7FA98C", button_hover_color="#93BC9F")


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        self.cfg = load()
        self.api = Tuya(self.cfg)
        self.ui_q = queue.Queue()
        self._debounce_id = None
        self._syncing = False
        self._toast_id = None
        self.effect_name = None
        self.effect_stop = threading.Event()
        self.event_lock = threading.Lock()
        self.last_event_ts = 0.0
        self.pages = {}
        self.nav_btns = {}
        self.action_btns = {}
        self.effect_btns = {}
        self.preset_btns = {}
        self.tray_icon = None
        self._quitting = False

        self.title(f"AleievPlay Лампа {VERSION}")
        self.geometry("1120x740")
        self.minsize(1000, 660)
        self.configure(fg_color=BG)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind_all("<Control-s>", lambda e: self.save_all("Сохранено ✓"))
        for i, page in enumerate(["lamp", "events", "conn", "settings"], 1):
            self.bind_all(f"<Control-Key-{i}>", lambda e, p=page: self.show_page(p))
        self.bind_all("<space>", self._space_toggle)

        self._build_header()
        body = ctk.CTkFrame(self, fg_color=BG)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self._build_sidebar(body)
        self.content = ctk.CTkFrame(body, fg_color=BG)
        self.content.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self._build_lamp_page()
        self._build_events_page()
        self._build_conn_page()
        self._build_settings_page()
        self.show_page("lamp")
        self.sync_ui()
        self.log("Программа запущена, версия " + VERSION)
        self._start_server()
        self.after(100, self._poll_ui)

    # ---------- шапка и навигация ----------
    def _build_header(self):
        head = ctk.CTkFrame(self, fg_color=BG, height=62)
        head.pack(fill="x", padx=18, pady=(12, 4))
        left = ctk.CTkFrame(head, fg_color=BG)
        left.pack(side="left")
        label(left, "A L E I E V", 20, TEXT, "bold").pack(side="left")
        label(left, "  •  ЛАМПА", 20, GREEN, "bold").pack(side="left")
        label(left, f"  v{VERSION}", 12, FAINT).pack(side="left", pady=(6, 0))
        right = ctk.CTkFrame(head, fg_color=BG)
        right.pack(side="right")
        self.status_dot = tk.Canvas(right, width=14, height=14, bg=BG, highlightthickness=0)
        self.status_dot.pack(side="left", padx=(0, 6))
        self._dot = self.status_dot.create_oval(2, 2, 12, 12, fill=FAINT, outline="")
        self.status_label = label(right, "Связь не проверялась", 13, MUTED)
        self.status_label.pack(side="left", padx=(0, 18))
        self.tray_btn = button(right, "В трей", self.hide_to_tray, width=84, size=12)
        self.tray_btn.pack(side="left", padx=(0, 16))
        if not TRAY_AVAILABLE:
            self.tray_btn.configure(state="disabled")
        label(right, "Лампа", 13, MUTED).pack(side="left", padx=(0, 8))
        self.power_switch = ctk.CTkSwitch(
            right, text="", width=52, height=28, command=self.on_power,
            fg_color=PANEL3, progress_color=ACCENT, button_color=TEXT,
            button_hover_color=TEXT)
        self.power_switch.pack(side="left")
        if self.cfg["power"]:
            self.power_switch.select()

    def _build_sidebar(self, body):
        side = card(body, width=176)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        label(side, "РАЗДЕЛЫ", 11, FAINT, "bold").pack(anchor="w", padx=16, pady=(16, 8))
        for key, text in [("lamp", "Лампа"), ("events", "События"),
                          ("conn", "Подключение"), ("settings", "Настройки")]:
            b = ctk.CTkButton(side, text=text, anchor="w", height=44, corner_radius=10,
                              font=font(14), fg_color="transparent", text_color=MUTED,
                              hover_color=PANEL2, command=lambda k=key: self.show_page(k))
            b.pack(fill="x", padx=10, pady=2)
            self.nav_btns[key] = b
        label(side, "ЖУРНАЛ", 11, FAINT, "bold").pack(anchor="w", padx=16, pady=(18, 6))
        self.journal = ctk.CTkTextbox(side, width=148, height=210, font=font(10),
                                      fg_color=BG, text_color=MUTED, corner_radius=10,
                                      border_width=1, border_color=BORDER, wrap="word")
        self.journal.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.journal.configure(state="disabled")
        label(side, "● Webhook 127.0.0.1:8765", 10, GREEN).pack(anchor="w", padx=16, pady=(0, 6))
        label(side, "Ctrl+S — сохранить\nПробел — вкл/выкл", 10, FAINT,
              justify="left").pack(anchor="w", padx=16, pady=(0, 14))

    def show_page(self, key):
        if key == "settings":
            self.refresh_autostart_switch()
        for k, page in self.pages.items():
            page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        for k, b in self.nav_btns.items():
            if k == key:
                b.configure(fg_color=ACCENT_SOFT, text_color=TEXT)
            else:
                b.configure(fg_color="transparent", text_color=MUTED)

    # ---------- страница «Лампа» ----------
    def _build_lamp_page(self):
        page = ctk.CTkFrame(self.content, fg_color=BG)
        self.pages["lamp"] = page
        left = card(page, width=352)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.preview = tk.Canvas(left, width=320, height=226, bg=PANEL, highlightthickness=0)
        self.preview.pack(padx=16, pady=(14, 4))
        self.mode_seg = ctk.CTkSegmentedButton(
            left, values=["Белый свет", "Цвет"], command=self.on_mode,
            font=font(13, "bold"), height=38, corner_radius=10,
            fg_color=PANEL2, selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
            unselected_color=PANEL2, unselected_hover_color=PANEL3, text_color=TEXT)
        self.mode_seg.pack(fill="x", padx=16, pady=(4, 6))
        self.summary = label(left, "", 13, MUTED, justify="center")
        self.summary.pack(pady=(0, 6))
        self._build_wheel(left)
        label(left, "Круг цвета — тяни мышкой", 11, FAINT).pack(pady=(4, 10))
        quick = ctk.CTkFrame(left, fg_color=PANEL)
        quick.pack(fill="x", padx=16, pady=(0, 14))
        button(quick, "Белый свет", lambda: self.on_mode("Белый свет"),
               primary=True, width=150).pack(side="left", expand=True, fill="x", padx=(0, 6))
        button(quick, "Тест события", lambda: self.event_action("тест"),
               width=150).pack(side="left", expand=True, fill="x", padx=(6, 0))

        right = ctk.CTkFrame(page, fg_color=BG)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self._build_bright_card(right)
        self._build_temp_card(right)
        self._build_color_card(right)
        self._build_presets_card(right)
        self._build_effects_card(right)

    def _build_wheel(self, parent):
        S = 264
        self.wheel_size = S
        self.wheel = tk.Canvas(parent, width=S, height=S, bg=PANEL, highlightthickness=0,
                               cursor="hand2")
        self.wheel.pack(padx=16)
        img = tk.PhotoImage(width=S, height=S)
        for y in range(S):
            row = []
            for x in range(S):
                dx, dy = x - S / 2, y - S / 2
                d = math.hypot(dx, dy) / (S / 2)
                if d > 1:
                    row.append(PANEL)
                else:
                    h = (math.degrees(math.atan2(dy, dx)) + 360) % 360
                    row.append(hsv_to_hex(h, d * 1000, 1000))
            img.put("{" + " ".join(row) + "}", (0, y))
        self._wheel_img = img
        self.wheel.create_image(0, 0, anchor="nw", image=img)
        self.wheel_marker = self.wheel.create_oval(0, 0, 18, 18, outline="white", width=3)
        self.wheel_dot = self.wheel.create_oval(0, 0, 6, 6, outline="white", width=1)
        self.wheel.bind("<Button-1>", self.on_wheel)
        self.wheel.bind("<B1-Motion>", self.on_wheel)

    def _slider_row(self, parent, title, hint_text):
        """Заголовок + значение; возвращает (значение_label, ряд_для_слайдера)."""
        top = ctk.CTkFrame(parent, fg_color=PANEL)
        top.pack(fill="x", padx=16, pady=(12, 2))
        label(top, title, 14, TEXT, "bold").pack(side="left")
        label(top, "  " + hint_text, 11, FAINT).pack(side="left", pady=(3, 0))
        val = label(top, "", 15, GREEN, "bold")
        val.pack(side="right")
        row = ctk.CTkFrame(parent, fg_color=PANEL)
        row.pack(fill="x", padx=16, pady=(2, 12))
        return val, row

    def _build_bright_card(self, parent):
        c = card(parent)
        c.pack(fill="x", pady=(0, 10))
        self.bright_val, row = self._slider_row(c, "Яркость", "1–100%")
        button(row, "−", lambda: self.nudge_bright(-10), width=40).pack(side="left")
        self.bright_slider = slider(row, 10, 1000, self.on_bright, width=300)
        self.bright_slider.pack(side="left", padx=8, fill="x", expand=True)
        button(row, "+", lambda: self.nudge_bright(10), width=40).pack(side="left", padx=(0, 8))
        self.bright_entry = entry(row, width=64)
        self.bright_entry.pack(side="left")
        label(row, "%", 13, MUTED).pack(side="left", padx=(4, 0))
        self.bright_entry.bind("<Return>", lambda e: self.commit_bright())
        self.bright_entry.bind("<FocusOut>", lambda e: self.commit_bright())

    def _build_temp_card(self, parent):
        c = card(parent)
        c.pack(fill="x", pady=(0, 10))
        self.temp_val, row = self._slider_row(c, "Температура белого", "тёплый ↔ холодный")
        button(row, "−", lambda: self.nudge_temp(-25), width=40).pack(side="left")
        self.temp_slider = slider(row, 0, 1000, self.on_temp, width=300)
        self.temp_slider.pack(side="left", padx=8, fill="x", expand=True)
        button(row, "+", lambda: self.nudge_temp(25), width=40).pack(side="left", padx=(0, 8))
        self.temp_entry = entry(row, width=76)
        self.temp_entry.pack(side="left")
        label(row, "K", 13, MUTED).pack(side="left", padx=(4, 0))
        self.temp_entry.bind("<Return>", lambda e: self.commit_temp())
        self.temp_entry.bind("<FocusOut>", lambda e: self.commit_temp())

    def _build_color_card(self, parent):
        c = card(parent)
        c.pack(fill="x", pady=(0, 10))
        top = ctk.CTkFrame(c, fg_color=PANEL)
        top.pack(fill="x", padx=16, pady=(12, 6))
        label(top, "Цвет точно", 14, TEXT, "bold").pack(side="left")
        label(top, "  оттенок / насыщенность / яркость цвета", 11, FAINT).pack(side="left", pady=(3, 0))
        row = ctk.CTkFrame(c, fg_color=PANEL)
        row.pack(fill="x", padx=16)
        self.hsv_entries = {}
        for key, name, w in [("h", "H°", 62), ("s", "S%", 62), ("v", "V%", 62)]:
            label(row, name, 12, MUTED).pack(side="left", padx=(0, 4))
            e = entry(row, width=w)
            e.pack(side="left", padx=(0, 10))
            e.bind("<Return>", lambda ev: self.commit_hsv())
            e.bind("<FocusOut>", lambda ev: self.commit_hsv())
            self.hsv_entries[key] = e
        label(row, "HEX", 12, MUTED).pack(side="left", padx=(2, 4))
        self.hex_entry = entry(row, width=96)
        self.hex_entry.pack(side="left", padx=(0, 8))
        self.hex_entry.bind("<Return>", lambda e: self.commit_hex())
        button(row, "Применить", self.commit_hex, primary=True, width=104).pack(side="left")
        row2 = ctk.CTkFrame(c, fg_color=PANEL)
        row2.pack(fill="x", padx=16, pady=(10, 12))
        label(row2, "Быстрые:", 12, MUTED).pack(side="left", padx=(0, 6))
        for hex_color in SWATCHES:
            b = ctk.CTkButton(row2, text="", width=23, height=26, corner_radius=7,
                              fg_color=hex_color, hover_color=hex_color,
                              border_width=1, border_color=BORDER,
                              command=lambda h=hex_color: self.apply_hex(h))
            b.pack(side="left", padx=2)
        label(row2, "  Недавние:", 12, MUTED).pack(side="left", padx=(8, 6))
        self.recent_frame = ctk.CTkFrame(row2, fg_color=PANEL)
        self.recent_frame.pack(side="left")

    def _build_presets_card(self, parent):
        c = card(parent)
        c.pack(fill="x", pady=(0, 10))
        label(c, "Пресеты", 14, TEXT, "bold").pack(anchor="w", padx=16, pady=(12, 6))
        row = ctk.CTkFrame(c, fg_color=PANEL)
        row.pack(fill="x", padx=12)
        short = {"Тёплый вечер": "Тёплый\nвечер", "Нейтральный": "Нейтральный",
                 "Холодный день": "Холодный\nдень"}
        for i, (name, (b, t)) in enumerate(PRESETS.items()):
            row.grid_columnconfigure(i, weight=1, uniform="preset")
            btn = ctk.CTkButton(
                row, text=f"{short.get(name, name)}\n{round(b / 10)}% · {temp_to_kelvin(t)}K",
                font=font(11, "bold"), height=58, corner_radius=10,
                fg_color=PANEL2, hover_color=PANEL3, text_color=TEXT,
                border_width=1, border_color=BORDER,
                command=lambda n=name: self.apply_preset(n))
            btn.grid(row=0, column=i, sticky="ew", padx=3)
            self.preset_btns[name] = btn
        row2 = ctk.CTkFrame(c, fg_color=PANEL)
        row2.pack(fill="x", padx=16, pady=(10, 12))
        self.custom_name = entry(row2, width=190)
        self.custom_name.configure(placeholder_text="Название своего пресета")
        self.custom_name.pack(side="left", padx=(0, 8))
        button(row2, "＋ Сохранить текущий", self.save_custom_preset, width=168).pack(side="left")
        self.custom_frame = ctk.CTkFrame(row2, fg_color=PANEL)
        self.custom_frame.pack(side="left", padx=(10, 0))

    def _build_effects_card(self, parent):
        c = card(parent)
        c.pack(fill="x")
        top = ctk.CTkFrame(c, fg_color=PANEL)
        top.pack(fill="x", padx=16, pady=(12, 6))
        label(top, "Эффекты", 14, TEXT, "bold").pack(side="left")
        label(top, "  ручное управление само останавливает эффект", 11, FAINT).pack(side="left", pady=(3, 0))
        self.effect_status = label(top, "", 12, GREEN, "bold")
        self.effect_status.pack(side="right")
        row = ctk.CTkFrame(c, fg_color=PANEL)
        row.pack(fill="x", padx=16, pady=(0, 12))
        for name in ["Пульс", "Радуга", "Мигание"]:
            b = button(row, name, lambda n=name: self.start_effect(n), width=80)
            b.pack(side="left", padx=(0, 8))
            self.effect_btns[name] = b
        button(row, "■ Стоп", lambda: self.stop_effect("Эффект остановлен"),
               danger=True, width=72).pack(side="left", padx=(0, 10))
        label(row, "Скорость", 12, MUTED).pack(side="left", padx=(0, 6))
        self.speed_slider = slider(row, 1, 10, self.on_speed, width=82, steps=9)
        self.speed_slider.pack(side="left")
        self.speed_val = label(row, "", 13, GREEN, "bold")
        self.speed_val.pack(side="left", padx=(6, 0))

    # ---------- страница «События» ----------
    def _build_events_page(self):
        page = ctk.CTkFrame(self.content, fg_color=BG)
        self.pages["events"] = page
        c = card(page)
        c.pack(fill="x", pady=(0, 10))
        label(c, "Что делает лампа за событие", 15, TEXT, "bold").pack(anchor="w", padx=18, pady=(12, 2))
        label(c, "Подарок, фоллов или другое событие из SSN / TikFinity — лампа реагирует так:",
              12, MUTED).pack(anchor="w", padx=18, pady=(0, 8))
        for name, desc in ACTIONS:
            b = ctk.CTkButton(c, text=f"{name}   ·   {desc}", anchor="w", height=36,
                              font=font(13), corner_radius=10, fg_color=PANEL2,
                              hover_color=PANEL3, text_color=TEXT,
                              border_width=1, border_color=BORDER,
                              command=lambda n=name: self.set_action(n))
            b.pack(fill="x", padx=18, pady=2)
            self.action_btns[name] = b
        ctk.CTkFrame(c, fg_color=PANEL, height=6).pack()

        c2 = card(page)
        c2.pack(fill="x", pady=(0, 10))
        label(c2, "Микроконтроль события", 15, TEXT, "bold").pack(anchor="w", padx=18, pady=(12, 4))
        self.ev_rows = {}
        specs = [("duration", "Длительность вспышки", 200, 5000, "мс", 48),
                 ("repeats", "Повторов подряд", 1, 10, "раз", 9),
                 ("cooldown", "Кулдаун между событиями", 0, 30, "сек", 30)]
        for key, title, frm, to, unit, steps in specs:
            row = ctk.CTkFrame(c2, fg_color=PANEL)
            row.pack(fill="x", padx=18, pady=2)
            label(row, title, 13, TEXT, width=230, anchor="w").pack(side="left")
            s = slider(row, frm, to, lambda v, k=key: self.on_event_slider(k, v),
                       width=300, steps=steps)
            s.pack(side="left", padx=8, fill="x", expand=True)
            e = entry(row, width=72)
            e.configure(height=34)
            e.pack(side="left")
            label(row, unit, 12, MUTED, width=34, anchor="w").pack(side="left", padx=(5, 0))
            e.bind("<Return>", lambda ev, k=key: self.commit_event_entry(k))
            e.bind("<FocusOut>", lambda ev, k=key: self.commit_event_entry(k))
            self.ev_rows[key] = (s, e)
        row = ctk.CTkFrame(c2, fg_color=PANEL)
        row.pack(fill="x", padx=18, pady=(6, 12))
        label(row, "После события вернуться:", 13, TEXT).pack(side="left", padx=(0, 10))
        self.return_seg = ctk.CTkSegmentedButton(
            row, values=["Как было до события", "К белому свету"],
            command=self.on_event_return, font=font(13, "bold"), height=38,
            corner_radius=10, fg_color=PANEL2, selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER, unselected_color=PANEL2,
            unselected_hover_color=PANEL3, text_color=TEXT)
        self.return_seg.pack(side="left")
        button(row, "Тест события", lambda: self.event_action("тест"),
               primary=True, width=150).pack(side="right")

        c3 = card(page)
        c3.pack(fill="x")
        label(c3, "Адреса для программ стрима", 15, TEXT, "bold").pack(anchor="w", padx=18, pady=(12, 2))
        label(c3, "Программа должна быть запущена. Вставь адрес в SSN Event Flow или TikFinity webhook.",
              12, MUTED).pack(anchor="w", padx=18, pady=(0, 8))
        for name, url in [("SSN webhook", "http://127.0.0.1:8765/blink"),
                          ("TikFinity webhook", "http://127.0.0.1:8765/tikfinity")]:
            row = ctk.CTkFrame(c3, fg_color=PANEL)
            row.pack(fill="x", padx=18, pady=3)
            label(row, name, 13, TEXT, "bold", width=170, anchor="w").pack(side="left")
            e = entry(row, width=380)
            e.configure(height=34)
            e.insert(0, url)
            e.configure(state="readonly")
            e.pack(side="left", padx=(0, 10))
            cb = button(row, "Копировать", lambda u=url: self.copy_text(u), width=120)
            cb.configure(height=34)
            cb.pack(side="left")
        ctk.CTkFrame(c3, fg_color=PANEL, height=8).pack()

    # ---------- страница «Подключение» ----------
    def _build_conn_page(self):
        page = ctk.CTkFrame(self.content, fg_color=BG)
        self.pages["conn"] = page
        c = card(page)
        c.pack(fill="x", pady=(0, 12))
        label(c, "Ключи Tuya", 15, TEXT, "bold").pack(anchor="w", padx=18, pady=(14, 2))
        label(c, "Один раз: Tuya Developer Platform → твой проект → Overview. "
                 "Ключи хранятся только на этом компьютере и не попадают в экспорт.",
              12, MUTED, wraplength=820, justify="left").pack(anchor="w", padx=18, pady=(0, 12))
        self.conn_entries = {}
        fields = [("access_id", "Access ID", ""), ("access_secret", "Access Secret", "•"),
                  ("device_id", "Device ID лампы", "")]
        for key, name, show in fields:
            row = ctk.CTkFrame(c, fg_color=PANEL)
            row.pack(fill="x", padx=18, pady=5)
            label(row, name, 13, TEXT, "bold", width=150, anchor="w").pack(side="left")
            e = entry(row, width=520, show=show)
            e.insert(0, self.cfg.get(key, ""))
            e.pack(side="left", padx=(0, 10))
            self.conn_entries[key] = e
            if key == "access_secret":
                self.secret_btn = button(row, "Показать", self.toggle_secret, width=110)
                self.secret_btn.pack(side="left")
        row = ctk.CTkFrame(c, fg_color=PANEL)
        row.pack(fill="x", padx=18, pady=(8, 16))
        label(row, "Регион", 13, TEXT, "bold", width=150, anchor="w").pack(side="left")
        self.region_menu = ctk.CTkOptionMenu(
            row, values=list(REGIONS.keys()), width=260, height=38, font=font(13),
            fg_color=PANEL2, button_color=ACCENT, button_hover_color=ACCENT_HOVER,
            text_color=TEXT, dropdown_fg_color=PANEL2, dropdown_text_color=TEXT,
            dropdown_hover_color=PANEL3, corner_radius=10)
        current = [k for k, v in REGIONS.items() if v == self.cfg["region"]]
        self.region_menu.set(current[0] if current else "Central Europe (eu)")
        self.region_menu.pack(side="left", padx=(0, 14))
        button(row, "Сохранить ключи", lambda: self.save_all("Ключи сохранены ✓"),
               width=160).pack(side="left", padx=(0, 10))
        button(row, "Проверить связь", self.check_connection, primary=True,
               width=170).pack(side="left")

        c2 = card(page)
        c2.pack(fill="x")
        label(c2, "Состояние лампы", 15, TEXT, "bold").pack(anchor="w", padx=18, pady=(14, 6))
        self.conn_result = label(c2, "Нажми «Проверить связь» — покажу, онлайн ли лампа, "
                                     "включена ли она и в каком режиме.",
                                 13, MUTED, wraplength=820, justify="left")
        self.conn_result.pack(anchor="w", padx=18)
        self.last_req_label = label(c2, "Последний запрос к Tuya: ещё не было", 12, FAINT)
        self.last_req_label.pack(anchor="w", padx=18, pady=(8, 16))

        c3 = card(page)
        c3.pack(fill="x", pady=(12, 0))
        label(c3, "Если связь не проходит", 15, TEXT, "bold").pack(anchor="w", padx=18, pady=(14, 6))
        label(c3, "1106 — нет доступа: аккаунт Smart Life не привязан к проекту Tuya "
                  "или нет прав Read/Write.\n"
                  "1199 — слишком частые запросы, подожди минуту.\n"
                  "40000801 — лампа офлайн: проверь питание софтбокса и Wi-Fi 2.4 ГГц.\n"
                  "Неверная подпись — Access ID/Secret скопированы с пробелом или регион не Central Europe.",
              13, MUTED, justify="left").pack(anchor="w", padx=18, pady=(0, 16))

    # ---------- страница «Настройки» ----------
    def _build_settings_page(self):
        page = ctk.CTkScrollableFrame(self.content, fg_color=BG,
                                      scrollbar_fg_color=BG,
                                      scrollbar_button_color=PANEL3,
                                      scrollbar_button_hover_color=ACCENT)
        self.pages["settings"] = page
        c = card(page)
        c.pack(fill="x", pady=(0, 12))
        label(c, "Настройки и резервные копии", 15, TEXT, "bold").pack(anchor="w", padx=18, pady=(14, 2))
        label(c, f"Файл настроек: {CFG}\nАвто-бэкап последних 20 копий делается при каждом сохранении.",
              12, MUTED, justify="left").pack(anchor="w", padx=18, pady=(0, 12))
        row = ctk.CTkFrame(c, fg_color=PANEL)
        row.pack(fill="x", padx=18, pady=(0, 16))
        button(row, "Сохранить", lambda: self.save_all("Сохранено ✓"),
               primary=True, width=140).pack(side="left", padx=(0, 10))
        button(row, "Экспорт без ключей", self.export_cfg, width=180).pack(side="left", padx=(0, 10))
        button(row, "Импорт из файла", self.import_cfg, width=170).pack(side="left", padx=(0, 10))
        button(row, "Папка бэкапов", self.open_backups, width=160).pack(side="left")

        ct = card(page)
        ct.pack(fill="x", pady=(0, 12))
        label(ct, "Трей и автозапуск", 15, TEXT, "bold").pack(
            anchor="w", padx=18, pady=(14, 4))
        self.close_to_tray_switch = self._setting_switch_row(
            ct, "Убирать в трей при закрытии окна",
            "Крестик прячет окно в трей у часов: программа и webhook продолжают "
            "работать, лампа слышит события. Выход — правый клик по иконке в трее.",
            self.on_close_to_tray_toggle,
            enabled=TRAY_AVAILABLE,
            disabled_hint="Недоступно: не хватает библиотеки трея pystray/Pillow.")
        self.autostart_switch = self._setting_switch_row(
            ct, "Автозапуск с Windows",
            "Программа сама запускается при входе в Windows и сразу слушает "
            "события. Применяется сразу, без перезапуска.",
            self.on_autostart_toggle,
            enabled=is_windows(),
            disabled_hint="Недоступно: автозапуск работает только на Windows.")
        label(ct, "", 4).pack(pady=(0, 6))

        c2 = card(page)
        c2.pack(fill="x", pady=(0, 12))
        label(c2, "Горячие клавиши", 15, TEXT, "bold").pack(anchor="w", padx=18, pady=(14, 6))
        label(c2, "Ctrl+S — сохранить настройки\n"
                  "Пробел — включить / выключить лампу (когда не печатаешь в поле)\n"
                  "Ctrl+1…4 — разделы Лампа / События / Подключение / Настройки",
              13, MUTED, justify="left").pack(anchor="w", padx=18, pady=(0, 16))

        c3 = card(page)
        c3.pack(fill="x")
        label(c3, "Сброс", 15, TEXT, "bold").pack(anchor="w", padx=18, pady=(14, 2))
        label(c3, "Вернёт яркость, цвет, пресеты и события к значениям по умолчанию. "
                  "Ключи Tuya и Device ID останутся на месте.",
              12, MUTED, wraplength=820, justify="left").pack(anchor="w", padx=18, pady=(0, 12))
        button(c3, "Сбросить настройки", self.reset_settings, danger=True,
               width=200).pack(anchor="w", padx=18, pady=(0, 16))
        label(page, f"AleievPlay Лампа {VERSION} · webhook http://127.0.0.1:8765/blink",
              11, FAINT).pack(anchor="w", padx=4, pady=(12, 0))

    # ---------- трей и автозапуск ----------
    def _setting_switch_row(self, parent, title, desc, command,
                            enabled=True, disabled_hint=""):
        row = ctk.CTkFrame(parent, fg_color=PANEL)
        row.pack(fill="x", padx=18, pady=(4, 8))
        texts = ctk.CTkFrame(row, fg_color=PANEL)
        texts.pack(side="left", fill="x", expand=True, padx=(0, 16))
        label(texts, title, 14, TEXT, "bold").pack(anchor="w")
        label(texts, desc if enabled else desc + " " + disabled_hint,
              12, MUTED if enabled else FAINT, wraplength=640,
              justify="left").pack(anchor="w", pady=(2, 0))
        sw = ctk.CTkSwitch(row, text="", width=52, height=28, command=command,
                           fg_color=PANEL3, progress_color=ACCENT,
                           button_color=TEXT, button_hover_color=TEXT)
        sw.pack(side="right")
        if not enabled:
            sw.configure(state="disabled", button_color=FAINT,
                         button_hover_color=FAINT, fg_color=PANEL2)
        return sw

    def refresh_autostart_switch(self):
        """Переключатель автозапуска показывает реальное состояние реестра."""
        if not hasattr(self, "autostart_switch"):
            return
        if is_windows():
            try:
                self.cfg["autostart"] = autostart_enabled()
            except Exception:
                pass
        if self.cfg.get("autostart"):
            self.autostart_switch.select()
        else:
            self.autostart_switch.deselect()
        if hasattr(self, "close_to_tray_switch"):
            if self.cfg.get("close_to_tray"):
                self.close_to_tray_switch.select()
            else:
                self.close_to_tray_switch.deselect()

    def on_close_to_tray_toggle(self):
        want = bool(self.close_to_tray_switch.get())
        if want and not self.ensure_tray():
            self.close_to_tray_switch.deselect()
            self.cfg["close_to_tray"] = False
            self.toast("Трей недоступен на этом компьютере", ok=False)
            return
        self.cfg["close_to_tray"] = want
        if not want:
            self.stop_tray()
        self.save_all("Убирать в трей: " + ("включено ✓" if want else "выключено"))

    def on_autostart_toggle(self):
        want = bool(self.autostart_switch.get())
        try:
            set_autostart(want)
        except Exception as ex:
            self.refresh_autostart_switch()
            self.toast("Автозапуск не изменился: " + hint(ex), ok=False)
            self.log("Автозапуск не изменился: " + hint(ex))
            return
        self.cfg["autostart"] = want
        self.save_all("Автозапуск с Windows: " + ("включён ✓" if want else "выключен"))

    def ensure_tray(self):
        if self.tray_icon is not None:
            return True
        if not TRAY_AVAILABLE:
            return False
        try:
            menu = pystray.Menu(
                pystray.MenuItem("Открыть",
                                 lambda icon, item: self.ui_q.put(("tray_show", None)),
                                 default=True),
                pystray.MenuItem("Вкл/Выкл лампу",
                                 lambda icon, item: self.ui_q.put(("tray_power", None))),
                pystray.MenuItem("Тест события",
                                 lambda icon, item: self.ui_q.put(("tray_test", None))),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Выход",
                                 lambda icon, item: self.ui_q.put(("tray_quit", None))),
            )
            self.tray_icon = pystray.Icon(
                "AleievPlayLamp", make_tray_icon_image(),
                "AleievPlay Лампа", menu)
            self.tray_icon.run_detached()
            return True
        except Exception as ex:
            self.tray_icon = None
            self.log("Трей не запустился: " + hint(ex))
            return False

    def stop_tray(self):
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None

    def hide_to_tray(self):
        if not self.ensure_tray():
            self.toast("Трей недоступен на этом компьютере", ok=False)
            return
        try:
            self.persist()
        except Exception:
            pass
        self.withdraw()
        self.log("Окно убрано в трей, программа и webhook работают")

    def show_from_tray(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def quit_app(self):
        if self._quitting:
            return
        self._quitting = True
        self.effect_stop.set()
        try:
            self.persist()
        except Exception:
            pass
        self.stop_tray()
        self.destroy()

    # ---------- состояние и синхронизация интерфейса ----------
    def lamp_state(self):
        return {k: self.cfg[k] for k in
                ("power", "mode", "bright", "temp", "hue", "sat")}

    def sync_ui(self):
        self._syncing = True
        c = self.cfg
        self.bright_slider.set(c["bright"])
        self.temp_slider.set(c["temp"])
        self.speed_slider.set(c["effect_speed"])
        self.mode_seg.set("Цвет" if c["mode"] == "colour" else "Белый свет")
        self.return_seg.set("К белому свету" if c["event_return"] == "white"
                            else "Как было до события")
        self.ev_rows["duration"][0].set(c["event_duration_ms"])
        self.ev_rows["repeats"][0].set(c["event_repeats"])
        self.ev_rows["cooldown"][0].set(c["event_cooldown_s"])
        if c["power"]:
            self.power_switch.select()
        else:
            self.power_switch.deselect()
        self.refresh_autostart_switch()
        self._syncing = False
        self.refresh_labels()
        self.refresh_action_btns()
        self.refresh_recent()
        self.refresh_custom_presets()
        self.draw_preview()
        self.move_wheel_marker()

    def refresh_labels(self):
        c = self.cfg
        self.bright_val.configure(text=f"{round(c['bright'] / 10)}%")
        self.temp_val.configure(text=f"{temp_to_kelvin(c['temp'])} K")
        self.speed_val.configure(text=str(c["effect_speed"]))
        self._set_entry(self.bright_entry, str(round(c["bright"] / 10)))
        self._set_entry(self.temp_entry, str(temp_to_kelvin(c["temp"])))
        self._set_entry(self.hsv_entries["h"], str(c["hue"]))
        self._set_entry(self.hsv_entries["s"], str(round(c["sat"] / 10)))
        self._set_entry(self.hsv_entries["v"], str(round(c["bright"] / 10)))
        self._set_entry(self.hex_entry, hsv_to_hex(c["hue"], c["sat"], c["bright"]))
        self._set_entry(self.ev_rows["duration"][1], str(c["event_duration_ms"]))
        self._set_entry(self.ev_rows["repeats"][1], str(c["event_repeats"]))
        self._set_entry(self.ev_rows["cooldown"][1], str(c["event_cooldown_s"]))
        if not c["power"]:
            text = "Лампа выключена"
        elif c["mode"] == "colour":
            text = (f"Цвет {hsv_to_hex(c['hue'], c['sat'], c['bright'])} · "
                    f"яркость {round(c['bright'] / 10)}%")
        else:
            text = (f"Белый свет · {temp_to_kelvin(c['temp'])} K · "
                    f"яркость {round(c['bright'] / 10)}%")
        self.summary.configure(text=text)

    @staticmethod
    def _set_entry(e, text):
        if e.get() != text:
            e.delete(0, "end")
            e.insert(0, text)

    def refresh_action_btns(self):
        for name, b in self.action_btns.items():
            if name == self.cfg["action"]:
                b.configure(fg_color=ACCENT_SOFT, border_color=ACCENT, text_color=TEXT)
            else:
                b.configure(fg_color=PANEL2, border_color=BORDER, text_color=MUTED)

    def refresh_recent(self):
        for w in self.recent_frame.winfo_children():
            w.destroy()
        recent = self.cfg.get("recent_colors", [])[:4]
        if not recent:
            label(self.recent_frame, "пока пусто", 11, FAINT).pack(side="left")
            return
        for hex_color in recent:
            ctk.CTkButton(self.recent_frame, text="", width=23, height=26, corner_radius=7,
                          fg_color=hex_color, hover_color=hex_color,
                          border_width=1, border_color=BORDER,
                          command=lambda h=hex_color: self.apply_hex(h)).pack(side="left", padx=2)

    def refresh_custom_presets(self):
        for w in self.custom_frame.winfo_children():
            w.destroy()
        for name in list(self.cfg.get("custom_presets", {}).keys())[:4]:
            cell = ctk.CTkFrame(self.custom_frame, fg_color=PANEL2, corner_radius=10,
                                border_width=1, border_color=BORDER)
            cell.pack(side="left", padx=(0, 6))
            ctk.CTkButton(cell, text=name, font=font(12, "bold"), height=36, width=0,
                          fg_color="transparent", hover_color=PANEL3, text_color=TEXT,
                          corner_radius=10,
                          command=lambda n=name: self.apply_custom_preset(n)).pack(side="left")
            ctk.CTkButton(cell, text="✕", font=font(12), height=36, width=30,
                          fg_color="transparent", hover_color="#3A1F1A", text_color=MUTED,
                          corner_radius=10,
                          command=lambda n=name: self.delete_custom_preset(n)).pack(side="left")

    def draw_preview(self):
        cv = self.preview
        cv.delete("all")
        color = preview_hex(self.cfg)
        bright = self.cfg["bright"] / 1000.0 if self.cfg["power"] else 0
        cx, cy = 160, 104
        # мягкое свечение цветом лампы, сила зависит от яркости
        for i in range(14, 0, -1):
            r = 34 + i * 7
            alpha = (0.03 + 0.30 * bright) * (1 - i / 15)
            cv.create_oval(cx - r, cy - r, cx + r, cy + r,
                           fill=blend(color, PANEL, alpha), outline="")
        cv.create_oval(cx - 86, cy + 84, cx + 86, cy + 100,
                       fill=blend(color, PANEL, 0.10 + 0.18 * bright), outline="")
        bulb = blend(color, PANEL, 0.25 + 0.75 * bright) if self.cfg["power"] else "#232B26"
        cv.create_oval(cx - 46, cy - 52, cx + 46, cy + 40, fill=bulb, outline="")
        if self.cfg["power"]:
            for i in range(5, 0, -1):
                r = 8 + i * 7
                cv.create_oval(cx - r, cy - 6 - r, cx + r, cy - 6 + r,
                               fill=blend("#FFFFFF", bulb, 0.05 + 0.05 * (5 - i)),
                               outline="")
        cv.create_oval(cx - 30, cy - 42, cx - 6, cy - 16,
                       fill=blend("#FFFFFF", bulb, 0.35 if self.cfg["power"] else 0.05),
                       outline="")
        for i, w in enumerate((26, 24, 22)):
            y = cy + 42 + i * 9
            cv.create_rectangle(cx - w, y, cx + w, y + 6, fill="#2A3A30", outline="")
        cv.create_rectangle(cx - 3, cy + 70, cx + 3, cy + 88, fill="#223128", outline="")
        cv.create_oval(cx - 34, cy + 86, cx + 34, cy + 96, fill="#1B2A20", outline="")

    def move_wheel_marker(self):
        S = self.wheel_size
        ang = math.radians(self.cfg["hue"])
        d = self.cfg["sat"] / 1000.0 * (S / 2 - 10)
        x, y = S / 2 + math.cos(ang) * d, S / 2 + math.sin(ang) * d
        self.wheel.coords(self.wheel_marker, x - 10, y - 10, x + 10, y + 10)
        self.wheel.coords(self.wheel_dot, x - 3, y - 3, x + 3, y + 3)

    # ---------- журнал, тост, статус ----------
    def log(self, text):
        line = time.strftime("%H:%M:%S") + "  " + text
        self.ui_q.put(("log", line))

    def _log_now(self, line):
        self.journal.configure(state="normal")
        self.journal.insert("end", line + "\n")
        lines = self.journal.get("1.0", "end").splitlines()
        if len(lines) > 80:
            self.journal.delete("1.0", f"{len(lines) - 80 + 1}.0")
        self.journal.see("end")
        self.journal.configure(state="disabled")

    def toast(self, text, ok=True):
        self.ui_q.put(("toast", (text, ok)))

    def _toast_now(self, text, ok):
        if not hasattr(self, "_toast"):
            self._toast = ctk.CTkLabel(self, text="", font=font(13, "bold"),
                                       corner_radius=12, height=42)
        self._toast.configure(text="  " + text + "  ",
                              fg_color=ACCENT_SOFT if ok else "#3A1F1A",
                              text_color=TEXT if ok else "#F0C9C2")
        self._toast.place(relx=0.5, rely=1.0, y=-24, anchor="s")
        self._toast.lift()
        if self._toast_id:
            self.after_cancel(self._toast_id)
        self._toast_id = self.after(3400, self._toast.place_forget)

    def set_link_status(self, ok, text):
        self.ui_q.put(("link", (ok, text)))

    def _poll_ui(self):
        try:
            while True:
                kind, payload = self.ui_q.get_nowait()
                if kind == "log":
                    self._log_now(payload)
                elif kind == "toast":
                    self._toast_now(*payload)
                elif kind == "link":
                    ok, text = payload
                    self.status_dot.itemconfig(
                        self._dot, fill=GREEN if ok else (RED if ok is False else FAINT))
                    self.status_label.configure(text=text)
                    if self.api.last_request:
                        ts, rok, rtext = self.api.last_request
                        self.last_req_label.configure(
                            text=f"Последний запрос к Tuya: {time.strftime('%H:%M:%S', time.localtime(ts))} — {rtext}")
                elif kind == "sync":
                    self.sync_ui()
                elif kind == "tray_show":
                    self.show_from_tray()
                elif kind == "tray_power":
                    if self.power_switch.get():
                        self.power_switch.deselect()
                    else:
                        self.power_switch.select()
                    self.on_power()
                elif kind == "tray_test":
                    self.event_action("тест")
                elif kind == "tray_quit":
                    self.quit_app()
                elif kind == "conn_result":
                    text, ok = payload
                    self.conn_result.configure(
                        text=text, text_color=TEXT if ok else "#F0C9C2")
        except queue.Empty:
            pass
        self.after(100, self._poll_ui)

    # ---------- отправка команд (сеть только в потоках) ----------
    def collect_conn(self):
        if threading.current_thread() is not threading.main_thread():
            return  # поля ввода читаем только из главного потока
        self.cfg["access_id"] = self.conn_entries["access_id"].get().strip()
        self.cfg["access_secret"] = self.conn_entries["access_secret"].get().strip()
        self.cfg["device_id"] = self.conn_entries["device_id"].get().strip()
        self.cfg["region"] = REGIONS.get(self.region_menu.get(), "eu")
        self.api.c = self.cfg

    def send(self, cmds, msg, manual=True):
        """Команда лампе в фоне; ручное управление останавливает эффект."""
        if manual and self.effect_name:
            self.stop_effect("Эффект остановлен ручным управлением", quiet=True)
        self.collect_conn()

        def run():
            try:
                self.api.cmd(cmds)
                self.set_link_status(True, "Лампа на связи")
                self.log(msg + " ✓")
                self.toast(msg + " ✓")
            except Exception as ex:
                self.set_link_status(False, "Нет связи с лампой")
                self.log("Ошибка: " + hint(ex))
                self.toast("Ошибка: " + hint(ex), ok=False)
        threading.Thread(target=run, daemon=True).start()

    def send_current(self, msg):
        self.cfg["power"] = True
        self.send(state_commands(self.lamp_state()), msg)

    def debounce_send(self, msg):
        if self._debounce_id:
            self.after_cancel(self._debounce_id)
        self._debounce_id = self.after(400, lambda: self.send_current(msg))

    def persist(self):
        self.collect_conn()
        save(self.cfg)

    def save_all(self, msg):
        try:
            self.persist()
            self.log(msg)
            self.toast(msg)
        except Exception as ex:
            self.toast("Не сохранилось: " + hint(ex), ok=False)

    # ---------- управление лампой ----------
    def _space_toggle(self, event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        if self.power_switch.get():
            self.power_switch.deselect()
        else:
            self.power_switch.select()
        self.on_power()

    def on_power(self):
        self.cfg["power"] = bool(self.power_switch.get())
        if self.cfg["power"]:
            self.send(state_commands(self.lamp_state()), "Лампа включена")
        else:
            self.send([{"code": "switch_led", "value": False}], "Лампа выключена")
        self.refresh_labels()
        self.draw_preview()

    def on_mode(self, value):
        self.cfg["mode"] = "colour" if value == "Цвет" else "white"
        self.send_current("Режим: " + ("цвет" if self.cfg["mode"] == "colour" else "белый свет"))
        self.refresh_labels()
        self.draw_preview()

    def on_bright(self, value):
        if self._syncing:
            return
        self.cfg["bright"] = int(clamp(value, 10, 1000))
        self.refresh_labels()
        self.draw_preview()
        self.debounce_send(f"Яркость {round(self.cfg['bright'] / 10)}%")

    def nudge_bright(self, delta):
        self.cfg["bright"] = int(clamp(self.cfg["bright"] + delta, 10, 1000))
        self.bright_slider.set(self.cfg["bright"])
        self.refresh_labels()
        self.draw_preview()
        self.debounce_send(f"Яркость {round(self.cfg['bright'] / 10)}%")

    def commit_bright(self):
        try:
            pct = float(self.bright_entry.get().replace(",", "."))
        except ValueError:
            self.refresh_labels()
            return
        self.cfg["bright"] = int(clamp(round(pct * 10), 10, 1000))
        self.bright_slider.set(self.cfg["bright"])
        self.refresh_labels()
        self.draw_preview()
        self.send_current(f"Яркость {round(self.cfg['bright'] / 10)}%")

    def on_temp(self, value):
        if self._syncing:
            return
        self.cfg["temp"] = int(clamp(value, 0, 1000))
        self.cfg["mode"] = "white"
        self.mode_seg.set("Белый свет")
        self.refresh_labels()
        self.draw_preview()
        self.debounce_send(f"Белый свет {temp_to_kelvin(self.cfg['temp'])} K")

    def nudge_temp(self, delta):
        self.on_temp(clamp(self.cfg["temp"] + delta, 0, 1000))
        self.temp_slider.set(self.cfg["temp"])

    def commit_temp(self):
        try:
            kelvin = float(self.temp_entry.get().replace(",", ".").replace(" ", ""))
        except ValueError:
            self.refresh_labels()
            return
        self.cfg["temp"] = kelvin_to_temp(kelvin)
        self.cfg["mode"] = "white"
        self.mode_seg.set("Белый свет")
        self.temp_slider.set(self.cfg["temp"])
        self.refresh_labels()
        self.draw_preview()
        self.send_current(f"Белый свет {temp_to_kelvin(self.cfg['temp'])} K")

    def on_wheel(self, event):
        S = self.wheel_size
        dx, dy = event.x - S / 2, event.y - S / 2
        d = min(1.0, math.hypot(dx, dy) / (S / 2))
        self.cfg["hue"] = int((math.degrees(math.atan2(dy, dx)) + 360) % 360)
        self.cfg["sat"] = int(d * 1000)
        self.cfg["mode"] = "colour"
        self.mode_seg.set("Цвет")
        self.move_wheel_marker()
        self.refresh_labels()
        self.draw_preview()
        self.debounce_send(f"Цвет {hsv_to_hex(self.cfg['hue'], self.cfg['sat'], self.cfg['bright'])}")

    def commit_hsv(self):
        try:
            h = int(float(self.hsv_entries["h"].get()))
            s = int(clamp(float(self.hsv_entries["s"].get()) * 10, 0, 1000))
            v = int(clamp(float(self.hsv_entries["v"].get()) * 10, 10, 1000))
        except ValueError:
            self.toast("H, S и V — числа: H 0–360, S и V 0–100", ok=False)
            self.refresh_labels()
            return
        self.cfg.update(hue=h % 360, sat=s, bright=v, mode="colour")
        self.mode_seg.set("Цвет")
        self.bright_slider.set(v)
        self.move_wheel_marker()
        self.refresh_labels()
        self.draw_preview()
        self.send_current(f"Цвет {hsv_to_hex(h, s, v)}")

    def commit_hex(self):
        self.apply_hex(self.hex_entry.get())

    def apply_hex(self, text):
        parsed = hex_to_hsv(text)
        if parsed is None:
            self.toast("HEX выглядит как #FF8800 — проверь код цвета", ok=False)
            self.refresh_labels()
            return
        h, s, v = parsed
        self.cfg.update(hue=h, sat=s, bright=max(10, v), mode="colour")
        self.cfg["recent_colors"] = add_recent(
            self.cfg.get("recent_colors", []), hsv_to_hex(h, s, max(10, v)))
        self.mode_seg.set("Цвет")
        self.bright_slider.set(self.cfg["bright"])
        self.move_wheel_marker()
        self.refresh_labels()
        self.refresh_recent()
        self.draw_preview()
        self.send_current(f"Цвет {hsv_to_hex(h, s, self.cfg['bright'])}")

    # ---------- пресеты ----------
    def apply_preset(self, name):
        b, t = PRESETS[name]
        self.cfg.update(bright=b, temp=t, mode="white", preset=name)
        self.sync_ui()
        self.send_current(f"Пресет «{name}»")

    def save_custom_preset(self):
        name = self.custom_name.get().strip()
        if not name:
            self.toast("Сначала напиши название пресета", ok=False)
            return
        if name in PRESETS:
            self.toast("Такое имя уже есть у встроенного пресета", ok=False)
            return
        self.cfg.setdefault("custom_presets", {})[name] = self.lamp_state()
        self.custom_name.delete(0, "end")
        self.refresh_custom_presets()
        self.save_all(f"Пресет «{name}» сохранён ✓")

    def apply_custom_preset(self, name):
        saved = self.cfg.get("custom_presets", {}).get(name)
        if not saved:
            return
        for k in ("power", "mode", "bright", "temp", "hue", "sat"):
            if k in saved:
                self.cfg[k] = saved[k]
        self.cfg["preset"] = name
        self.sync_ui()
        if self.cfg["power"]:
            self.send_current(f"Пресет «{name}»")
        else:
            self.send([{"code": "switch_led", "value": False}], f"Пресет «{name}»: выключено")

    def delete_custom_preset(self, name):
        self.cfg.get("custom_presets", {}).pop(name, None)
        self.refresh_custom_presets()
        self.save_all(f"Пресет «{name}» удалён")

    # ---------- эффекты ----------
    def on_speed(self, value):
        if self._syncing:
            return
        self.cfg["effect_speed"] = int(clamp(round(value), 1, 10))
        self.speed_val.configure(text=str(self.cfg["effect_speed"]))

    def start_effect(self, name):
        self.stop_effect(quiet=True)
        self.effect_name = name
        self.effect_stop = threading.Event()
        self.cfg["power"] = True
        self.power_switch.select()
        for n, b in self.effect_btns.items():
            b.configure(fg_color=ACCENT if n == name else PANEL3,
                        text_color=ON_ACCENT if n == name else TEXT)
        self.effect_status.configure(text="идёт: " + name.lower())
        self.log("Эффект «" + name + "» запущен")
        threading.Thread(target=self._effect_loop, args=(name, self.effect_stop),
                         daemon=True).start()

    def stop_effect(self, msg=None, quiet=False):
        was = self.effect_name
        self.effect_stop.set()
        self.effect_name = None
        for b in self.effect_btns.values():
            b.configure(fg_color=PANEL3, text_color=TEXT)
        self.effect_status.configure(text="")
        if was and not quiet:
            self.log(msg or "Эффект остановлен")
            self.toast(msg or "Эффект остановлен")

    def _effect_loop(self, name, stop):
        # шаг не чаще ~0.45 c: лимит запросов Tuya важнее плавности
        step = 0
        base_hue = self.cfg["hue"]
        while not stop.is_set():
            speed = self.cfg["effect_speed"]
            interval = max(0.45, 2.3 - speed * 0.19)
            try:
                self.collect_conn()
                if name == "Радуга":
                    hue = (base_hue + step * 24) % 360
                    self.api.cmd(colour_commands(hue, 1000, self.cfg["bright"]))
                elif name == "Пульс":
                    v = int(300 + 700 * (0.5 + 0.5 * math.sin(step * 0.9)))
                    if self.cfg["mode"] == "colour":
                        self.api.cmd(colour_commands(self.cfg["hue"], self.cfg["sat"], v))
                    else:
                        self.api.cmd(white_commands(v, self.cfg["temp"]))
                else:  # Мигание: ярко / тускло тем же цветом, без полного выключения
                    v = self.cfg["bright"] if step % 2 == 0 else 80
                    if self.cfg["mode"] == "colour":
                        self.api.cmd(colour_commands(self.cfg["hue"], self.cfg["sat"], v))
                    else:
                        self.api.cmd(white_commands(v, self.cfg["temp"]))
                self.set_link_status(True, "Лампа на связи")
            except Exception as ex:
                self.set_link_status(False, "Нет связи с лампой")
                self.log("Эффект остановлен: " + hint(ex))
                self.toast("Эффект остановлен: " + hint(ex), ok=False)
                self.ui_q.put(("sync", None))
                break
            step += 1
            stop.wait(interval)
        if self.effect_name == name:
            self.effect_name = None

    # ---------- события ----------
    def set_action(self, name):
        self.cfg["action"] = name
        self.refresh_action_btns()
        self.save_all("Действие за событие сохранено ✓")

    def on_event_slider(self, key, value):
        if self._syncing:
            return
        if key == "duration":
            self.cfg["event_duration_ms"] = int(clamp(round(value / 100) * 100, 200, 5000))
        elif key == "repeats":
            self.cfg["event_repeats"] = int(clamp(round(value), 1, 10))
        else:
            self.cfg["event_cooldown_s"] = int(clamp(round(value), 0, 30))
        self.refresh_labels()

    def commit_event_entry(self, key):
        limits = {"duration": ("event_duration_ms", 200, 5000),
                  "repeats": ("event_repeats", 1, 10),
                  "cooldown": ("event_cooldown_s", 0, 30)}
        cfg_key, lo, hi = limits[key]
        try:
            value = int(float(self.ev_rows[key][1].get()))
        except ValueError:
            self.refresh_labels()
            return
        self.cfg[cfg_key] = int(clamp(value, lo, hi))
        self.ev_rows[key][0].set(self.cfg[cfg_key])
        self.refresh_labels()

    def on_event_return(self, value):
        self.cfg["event_return"] = "white" if value == "К белому свету" else "previous"
        self.save_all("Возврат после события сохранён ✓")

    def event_action(self, source="webhook"):
        """Событие SSN/TikFinity/тест: кулдаун, повторы, возврат к прежнему состоянию."""
        def run():
            if not self.event_lock.acquire(blocking=False):
                self.log("Событие пропущено: предыдущее ещё идёт")
                return
            try:
                now = time.time()
                if source != "тест" and not should_run_event(
                        self.last_event_ts, now, self.cfg["event_cooldown_s"]):
                    self.log("Событие пропущено: кулдаун")
                    return
                self.last_event_ts = now
                if self.effect_name:
                    self.ui_q.put(("log", time.strftime("%H:%M:%S") +
                                   "  Эффект остановлен событием"))
                    self.effect_stop.set()
                    self.effect_name = None
                self.collect_conn()
                plan = event_plan(self.cfg["action"], self.lamp_state(),
                                  self.cfg["event_duration_ms"],
                                  self.cfg["event_repeats"],
                                  self.cfg["event_return"])
                for cmds, pause_ms in plan:
                    self.api.cmd(cmds)
                    if pause_ms:
                        time.sleep(pause_ms / 1000.0)
                self.set_link_status(True, "Лампа на связи")
                self.log(f"Событие ({source}): лампа сработала ✓")
                self.toast("Событие: лампа сработала ✓")
            except Exception as ex:
                self.set_link_status(False, "Нет связи с лампой")
                self.log("Событие не сработало: " + hint(ex))
                self.toast("Событие не сработало: " + hint(ex), ok=False)
            finally:
                self.event_lock.release()
        threading.Thread(target=run, daemon=True).start()

    def copy_text(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.log("Скопировано: " + text)
        self.toast("Скопировано ✓")

    # ---------- подключение ----------
    def toggle_secret(self):
        e = self.conn_entries["access_secret"]
        if e.cget("show"):
            e.configure(show="")
            self.secret_btn.configure(text="Скрыть")
        else:
            e.configure(show="•")
            self.secret_btn.configure(text="Показать")

    def check_connection(self):
        self.collect_conn()
        self.conn_result.configure(text="Проверяю связь с лампой…", text_color=MUTED)

        def run():
            try:
                r = self.api.status()
                vals = {x["code"]: x["value"] for x in r.get("result", [])}
                on = vals.get("switch_led")
                mode = {"white": "белый свет", "colour": "цвет"}.get(
                    vals.get("work_mode"), vals.get("work_mode"))
                parts = ["Лампа на связи ✓",
                         "включена" if on else "выключена",
                         f"режим: {mode}"]
                if vals.get("bright_value_v2") is not None:
                    parts.append(f"яркость {round(vals['bright_value_v2'] / 10)}%")
                if vals.get("temp_value_v2") is not None:
                    parts.append(f"температура ≈{temp_to_kelvin(vals['temp_value_v2'])} K")
                cd = vals.get("colour_data_v2")
                if isinstance(cd, dict) and cd.get("h") is not None:
                    parts.append("цвет " + hsv_to_hex(cd["h"], cd.get("s", 1000),
                                                      cd.get("v", 1000)))
                text = " · ".join(parts)
                # подтягиваем реальное состояние в интерфейс
                if on is not None:
                    self.cfg["power"] = bool(on)
                if vals.get("work_mode") in ("white", "colour"):
                    self.cfg["mode"] = vals["work_mode"]
                if vals.get("bright_value_v2"):
                    self.cfg["bright"] = int(clamp(vals["bright_value_v2"], 10, 1000))
                if vals.get("temp_value_v2") is not None:
                    self.cfg["temp"] = int(clamp(vals["temp_value_v2"], 0, 1000))
                if isinstance(cd, dict) and cd.get("h") is not None:
                    self.cfg["hue"] = int(cd["h"]) % 360
                    self.cfg["sat"] = int(clamp(cd.get("s", 1000), 0, 1000))
                self.set_link_status(True, "Лампа на связи")
                self.log(text)
                self.toast("Лампа на связи ✓")
                self.ui_q.put(("conn_result", (text, True)))
                self.ui_q.put(("sync", None))
            except Exception as ex:
                text = "Связи нет: " + hint(ex)
                self.set_link_status(False, "Нет связи с лампой")
                self.log(text)
                self.toast(text, ok=False)
                self.ui_q.put(("conn_result", (text, False)))
        threading.Thread(target=run, daemon=True).start()

    # ---------- настройки ----------
    def export_cfg(self):
        self.collect_conn()
        f = filedialog.asksaveasfilename(defaultextension=".json",
                                         filetypes=[("JSON", "*.json")],
                                         initialfile="aleievplay-lamp-settings.json")
        if not f:
            return
        with open(f, "w", encoding="utf-8") as fh:
            json.dump(sanitize_export(self.cfg), fh, ensure_ascii=False, indent=2)
        self.log("Настройки экспортированы без ключей")
        self.toast("Экспортировано без ключей ✓")

    def import_cfg(self):
        f = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not f:
            return
        try:
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
            keep = (self.cfg["access_id"], self.cfg["access_secret"])
            self.cfg = merge_config({**self.cfg, **{k: v for k, v in data.items()
                                                     if k in DEF}})
            self.cfg["access_id"], self.cfg["access_secret"] = keep
            self.api.c = self.cfg
            self.conn_entries["device_id"].delete(0, "end")
            self.conn_entries["device_id"].insert(0, self.cfg["device_id"])
            current = [k for k, v in REGIONS.items() if v == self.cfg["region"]]
            if current:
                self.region_menu.set(current[0])
            save(self.cfg)
            self.sync_ui()
            self.log("Настройки импортированы, ключи сохранены прежние")
            self.toast("Импортировано ✓ ключи остались твои")
        except Exception as ex:
            messagebox.showerror("Лампа", "Не импортировалось: " + hint(ex))

    def open_backups(self):
        if os.name == "nt":
            os.startfile(BACK)
        else:
            self.toast(BACK)
        self.log("Папка бэкапов: " + BACK)

    def reset_settings(self):
        if not messagebox.askyesno(
                "Сбросить настройки?",
                "Яркость, цвет, пресеты и события вернутся к значениям по умолчанию.\n"
                "Ключи Tuya и Device ID останутся. Продолжить?"):
            return
        keep = {k: self.cfg[k] for k in
                ("access_id", "access_secret", "device_id", "region",
                 "close_to_tray", "autostart")}
        self.cfg = merge_config(keep)
        self.api.c = self.cfg
        save(self.cfg)
        self.sync_ui()
        self.log("Настройки сброшены, ключи сохранены")
        self.toast("Настройки сброшены, ключи на месте ✓")

    # ---------- webhook-сервер (адреса те же, что в 1.x) ----------
    def _start_server(self):
        app = self

        class H(BaseHTTPRequestHandler):
            def reply(self, body=b"ok", ctype="text/plain"):
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.end_headers()
                self.wfile.write(body)

            def handle_req(self):
                u = urllib.parse.urlparse(self.path)
                q = urllib.parse.parse_qs(u.query)
                n = int(self.headers.get("Content-Length", 0) or 0)
                if n:
                    self.rfile.read(n)
                try:
                    if u.path in ("/blink", "/tikfinity", "/event"):
                        app.event_action(u.path.strip("/"))
                    elif u.path == "/color":
                        h = int(q.get("h", [app.cfg["hue"]])[0])
                        s = int(q.get("s", [app.cfg["sat"]])[0])
                        v = int(q.get("v", [app.cfg["bright"]])[0])
                        app.cfg.update(hue=h % 360, sat=int(clamp(s, 0, 1000)),
                                       bright=int(clamp(v, 10, 1000)), mode="colour")
                        app.ui_q.put(("sync", None))
                        app.send_current(f"Цвет {hsv_to_hex(h, s, v)} (webhook)")
                    elif u.path == "/white":
                        app.cfg["mode"] = "white"
                        app.ui_q.put(("sync", None))
                        app.send_current("Белый свет (webhook)")
                    elif u.path == "/health":
                        self.reply(json.dumps(
                            {"ok": True, "app": "AleievPlayLamp",
                             "version": VERSION}).encode(), "application/json")
                        return
                except Exception as ex:
                    app.log("Webhook ошибка: " + hint(ex))
                self.reply()

            do_GET = handle_req
            do_POST = handle_req

            def log_message(self, *a):
                pass

        def serve():
            try:
                HTTPServer(("127.0.0.1", 8765), H).serve_forever()
            except Exception as ex:
                app.log("Порт 8765 занят — webhook не работает: " + hint(ex))
                app.toast("Порт 8765 занят: программа уже запущена?", ok=False)
        threading.Thread(target=serve, daemon=True).start()

    def on_close(self):
        if close_action(self.cfg.get("close_to_tray"), TRAY_AVAILABLE) == "tray":
            self.hide_to_tray()
            if self.winfo_viewable() == 0:
                return
        self.quit_app()


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
