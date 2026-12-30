# Тесты AleievPlay Лампа 2.0.2: чистые функции без живой лампы и без окна.
import ast
import importlib.machinery
import os
import tempfile

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="lamp-test-")
src = open("app.pyw", encoding="utf-8").read()
ast.parse(src)
app = importlib.machinery.SourceFileLoader("lamp_app", "app.pyw").load_module()

# версия и совместимость адресов/команд с 1.x
assert app.VERSION == "2.0.2"
for x in ["APPDATA", "8765", "/blink", "/tikfinity", "/event", "/color", "/white",
          "/health", "colour_data_v2", "bright_value_v2", "temp_value_v2",
          "switch_led", "work_mode", "backups", "Проверить связь", "Тест события",
          "1106", "1199", "40000801", "Экспорт без ключей", "AleievPlayLamp"]:
    assert x in src, x

# HEX <-> HSV (шкала Tuya s/v 0..1000)
assert app.hsv_to_hex(0, 1000, 1000) == "#FF0000"
assert app.hsv_to_hex(120, 1000, 1000) == "#00FF00"
assert app.hsv_to_hex(280, 1000, 1000) == "#AA00FF"
assert app.hex_to_hsv("#FF0000") == (0, 1000, 1000)
assert app.hex_to_hsv("00ff00") == (120, 1000, 1000)
assert app.hex_to_hsv("#F80") == (32, 1000, 1000)
assert app.hex_to_hsv("#FFFFFF") == (0, 0, 1000)
assert app.hex_to_hsv("не цвет") is None
assert app.hex_to_hsv("#12345") is None
for h in (0, 45, 90, 180, 270, 359):
    h2, s2, v2 = app.hex_to_hsv(app.hsv_to_hex(h, 800, 900))
    assert abs(h2 - h) <= 1 and abs(s2 - 800) <= 12 and abs(v2 - 900) <= 12, h

# температура <-> кельвины
assert app.temp_to_kelvin(0) == 2700
assert app.temp_to_kelvin(1000) == 6500
assert app.kelvin_to_temp(2700) == 0
assert app.kelvin_to_temp(6500) == 1000
assert app.kelvin_to_temp(99999) == 1000 and app.kelvin_to_temp(10) == 0
for t in (0, 80, 350, 500, 900, 1000):
    assert abs(app.kelvin_to_temp(app.temp_to_kelvin(t)) - t) <= 2, t

# конфиг: старый 1.x подхватывается, мусор чистится
old = {"access_id": "id", "access_secret": "sec", "device_id": "dev",
       "region": "eu", "bright": 650, "temp": 80, "hue": 280, "sat": 1000,
       "action": "Фиолетовая на 1 сек", "preset": "Тёплый вечер"}
c = app.merge_config(old)
assert c["bright"] == 650 and c["action"] == "Фиолетовая на 1 сек"
assert c["mode"] == "white" and c["event_repeats"] == 1  # новые ключи по умолчанию
c = app.merge_config({"bright": 99999, "hue": 725, "mode": "xxx",
                      "event_repeats": 99, "unknown_key": 1})
assert c["bright"] == 1000 and c["hue"] == 5 and c["mode"] == "white"
assert c["event_repeats"] == 10 and "unknown_key" not in c

# экспорт без ключей
exp = app.sanitize_export(dict(old))
assert exp["access_id"] == "" and exp["access_secret"] == ""
assert exp["device_id"] == "dev" and old["access_secret"] == "sec"

# пресеты те же, что в 1.x
assert app.PRESETS == {"Стрим": (1000, 350), "Тёплый вечер": (650, 80),
                       "Нейтральный": (850, 500), "Холодный день": (1000, 900),
                       "Ночник": (120, 40)}

# команды и возврат к состоянию
st = {"power": True, "mode": "colour", "bright": 800, "temp": 350,
      "hue": 280, "sat": 900}
cmds = app.state_commands(st)
assert cmds[1] == {"code": "work_mode", "value": "colour"}
assert cmds[2]["value"] == {"h": 280, "s": 900, "v": 800}
assert app.state_commands({**st, "power": False}) == [{"code": "switch_led", "value": False}]
assert app.white_commands(5, 2000)[2]["value"] == 10      # clamp яркости
assert app.white_commands(500, 2000)[3]["value"] == 1000  # clamp температуры

# кулдаун событий
assert app.should_run_event(100.0, 104.0, 3) is True
assert app.should_run_event(100.0, 101.0, 3) is False
assert app.should_run_event(100.0, 100.0, 0) is True

# план события: повторы, длительность, возврат
plan = app.event_plan("Красная на 1 сек", st, 1000, 3, "previous")
assert len(plan) == 6                      # 3 вспышки + 2 паузы-возврата + финал
assert plan[0][0][2]["value"]["h"] == 0 and plan[0][1] == 1000
assert plan[-1][0] == app.state_commands(st) and plan[-1][1] == 0
plan = app.event_plan("Белый всполох", st, 500, 1, "white")
assert plan[0][0][1]["value"] == "white" and plan[0][0][2]["value"] == 1000
assert plan[-1][0] == app.white_commands(800, 350)
plan = app.event_plan("Выкл-вкл", st, 700, 2, "previous")
assert plan[0][0] == [{"code": "switch_led", "value": False}] and plan[0][1] == 700
plan = app.event_plan("Цвет с круга на 1 сек", st, 100, 99, "previous")
assert plan[0][1] == 200                   # длительность не ниже 200 мс
assert len(plan) == 20                     # повторы не больше 10

# недавние цвета: без дублей, новые первыми, лимит
recent = app.add_recent(["#FF0000", "#00FF00"], "#ff0000")
assert recent == ["#FF0000", "#00FF00"]
assert len(app.add_recent(["#%06X" % i for i in range(20)], "#ABCDEF")) == 8

# подсказки ошибок человеческим языком
assert "офлайн" in app.hint("40000801 device offline")
assert "частые запросы" in app.hint("1199")
assert "привязку" in app.hint("1106")
assert "подпись" in app.hint("1004 sign invalid")

# подпись Tuya: детерминированная при фиксированном времени не проверяем,
# но формат — верхний регистр hex длиной 64
tuya = app.Tuya(app.merge_config(old))
_, sig = tuya.sign("GET", "/v1.0/token?grant_type=1")
assert len(sig) == 64 and sig == sig.upper()

print("lamp tests ok")

# регрессия 2.0.0: метод App.state перекрывал Tk.state() и exe падал при старте на Windows
assert "def state(self)" not in src
assert hasattr(app.App, "lamp_state")
assert app.App.state.__qualname__.split(".")[0] in ("CTk", "Tk", "Misc", "Wm"), app.App.state.__qualname__
print("regression state ok")

# трей и автозапуск 2.0.2
assert app.DEF["close_to_tray"] is False and app.DEF["autostart"] is False
c = app.merge_config(old)  # старый конфиг без новых ключей
assert c["close_to_tray"] is False and c["autostart"] is False
c = app.merge_config({**old, "close_to_tray": 1, "autostart": "yes"})
assert c["close_to_tray"] is True and c["autostart"] is True

# план закрытия окна
assert app.close_action(True, True) == "tray"
assert app.close_action(True, False) == "exit"
assert app.close_action(False, True) == "exit"
assert app.close_action(False, False) == "exit"

# команда автозапуска: exe и запуск из кода
assert app.autostart_command(r"C:\Apps\AleievPlayLamp.exe", frozen=True) == \
    r'"C:\Apps\AleievPlayLamp.exe"'
assert app.autostart_command(r"C:\Python312\python.exe", frozen=False,
                             script=r"C:\Apps\app.pyw") == \
    r'"C:\Python312\pythonw.exe" "C:\Apps\app.pyw"'
assert app.autostart_command(r"C:\Python312\pythonw.exe", frozen=False,
                             script=r"C:\My Apps\app.pyw") == \
    r'"C:\Python312\pythonw.exe" "C:\My Apps\app.pyw"'

# реестр на моке winreg: включить, прочитать, выключить, выключить ещё раз
class FakeKey:
    def __enter__(self): return self
    def __exit__(self, *a): return False

class FakeWinreg:
    HKEY_CURRENT_USER = "HKCU"; KEY_READ = 1; KEY_SET_VALUE = 2; REG_SZ = 1
    def __init__(self): self.store = {}
    def OpenKey(self, root, path, reserved, access):
        assert root == "HKCU"
        assert path == r"Software\Microsoft\Windows\CurrentVersion\Run"
        return FakeKey()
    def QueryValueEx(self, key, name):
        if name not in self.store:
            raise FileNotFoundError(name)
        return self.store[name], self.REG_SZ
    def SetValueEx(self, key, name, reserved, typ, value):
        assert typ == self.REG_SZ
        self.store[name] = value
    def DeleteValue(self, key, name):
        if name not in self.store:
            raise FileNotFoundError(name)
        del self.store[name]

fake = FakeWinreg()
assert app.autostart_enabled(reg=fake) is False
app.set_autostart(True, reg=fake, command=r'"C:\Apps\AleievPlayLamp.exe"')
assert fake.store == {"AleievPlayLamp": r'"C:\Apps\AleievPlayLamp.exe"'}
assert app.autostart_enabled(reg=fake) is True
app.set_autostart(False, reg=fake)
assert app.autostart_enabled(reg=fake) is False
app.set_autostart(False, reg=fake)  # повторное выключение не падает

# иконка трея генерируется, если Pillow есть
if app.Image is not None:
    icon = app.make_tray_icon_image(64)
    assert icon.size == (64, 64) and icon.mode == "RGBA"

# методы трея/автозапуска не перекрывают Tk/CTk
for name in ("ensure_tray", "hide_to_tray", "show_from_tray", "quit_app",
             "on_close_to_tray_toggle", "on_autostart_toggle"):
    assert hasattr(app.App, name), name
print("tray/autostart tests ok")
