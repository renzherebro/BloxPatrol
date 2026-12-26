"""Customization Center: themes, accent, layout and sounds, applied without a restart."""
import json, re, sys
from pathlib import Path
import tkinter as tk
from tkinter import colorchooser, filedialog
import app, parental, schedules, extra, features, suite, pro, Roblox_Game_Blocker as core

FILE = suite.ROOT / "custom.json"
THEMES = {  # background, panel, card, line, text, muted text
    "Dark": ("#111114", "#1a1a1f", "#222229", "#32323d", "#f2f1f6", "#9c9aa8"),
    "Light": ("#f4f4f7", "#e8e8ee", "#ffffff", "#d3d3dc", "#1b1b22", "#5c5a68"),
    "Midnight": ("#0b1020", "#111831", "#18213f", "#2a355c", "#eef1ff", "#97a0c4"),
    "OLED Black": ("#000000", "#000000", "#101012", "#26262b", "#f5f5f5", "#9a9a9a")}
ACCENTS = {"Purple": "#8b5cf6", "Blue": "#3b82f6", "Green": "#16a34a", "Red": "#dc2626",
           "Orange": "#ea580c", "Cyan": "#0891b2", "Pink": "#db2777"}
CHOICES = {"theme": ["Dark", "Light", "Midnight", "OLED Black", "System Default"], "density": ["Comfortable", "Compact"],
           "scale": [90, 100, 115, 130], "sidebar": ["left", "right"], "columns": [1, 2],
           "sound": ["Default", "Asterisk", "Question", "Hand", "Custom file"]}
SECTIONS = {"schedule": "Schedule status", "usage": "Today's usage", "playing": "Now playing",
            "counts": "Game counts", "played": "Played today"}
DEFAULT = {"theme": "Dark", "accent": "#8b5cf6", "density": "Comfortable", "scale": 100, "sidebar": "left",
           "columns": 1, "sound": "Default", "wav": "", "order": list(SECTIONS), "hidden": []}

def clean(data):
    """Keep only known, safe values (settings may come from an imported backup)."""
    out = dict(DEFAULT)
    if not isinstance(data, dict):
        return out
    for key, options in CHOICES.items():
        if data.get(key) in options:
            out[key] = data[key]
    if re.fullmatch(r"#[0-9a-fA-F]{6}", str(data.get("accent"))):
        out["accent"] = data["accent"]
    wav = str(data.get("wav", ""))
    if wav.lower().endswith(".wav") and not wav.startswith(("\\\\", "//")):  # no network paths
        out["wav"] = wav
    order = [s for s in data.get("order", []) if s in SECTIONS]
    out["order"] = list(dict.fromkeys(order + list(SECTIONS)))
    out["hidden"] = [s for s in data.get("hidden", []) if s in SECTIONS]
    return out

def palette(look):
    name = look["theme"]
    if name == "System Default":
        name = "Dark"
        try:
            import winreg
            key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                name = "Light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "Dark"
        except (ImportError, OSError):
            pass
    accent = look["accent"]
    r, g, b = (int(accent[i:i + 2], 16) for i in (1, 3, 5))
    hover = "#%02x%02x%02x" % tuple(c + (255 - c) // 5 for c in (r, g, b))
    colors = dict(zip(("BG", "PANEL", "ROW", "LINE", "FG", "MUTED"), THEMES[name]), ACCENT=accent, HOVER=hover)
    colors["ON"] = "#111111" if r * .3 + g * .6 + b * .1 > 160 else "#ffffff"
    return colors

class Custom(pro.Pro):
    base = None

    def __init__(self):
        suite.ROOT.mkdir(parents=True, exist_ok=True)
        saved = features.read(FILE, {})
        self.look = clean(saved.get("look"))
        self.previous = clean(saved.get("previous"))
        self.draft = dict(self.look)
        self.base = app.S
        self.apply_look()
        super().__init__()
        safety = suite.ROOT / "backup-before-v2.1.bpbackup"
        if not saved and not safety.exists():
            safety.write_text(json.dumps(self.backup_data()), encoding="utf-8")

    def apply_look(self):
        look, z = self.look, self.look["scale"] / 100
        values = palette(look)
        values.update(F=("Segoe UI", round(10 * z)), FB=("Segoe UI Semibold", round(10 * z)),
                      FH=("Segoe UI Semibold", round(15 * z)), BIG=("Segoe UI Semibold", round(24 * z)),
                      GAP=.6 if look["density"] == "Compact" else 1, SIDE=look["sidebar"])
        for module in (app, parental, schedules, extra, features, suite, pro, sys.modules[__name__]):
            for name, value in values.items():
                if module is app or hasattr(module, name):
                    setattr(module, name, value)
        app.S = self.base * z
        app.button.__defaults__ = (values["ACCENT"], values["HOVER"], None)
        app.label.__defaults__ = ("", values["F"], values["FG"])
        features.SHADES[:] = [values["ROW"], values["LINE"], values["MUTED"], values["HOVER"], values["ACCENT"]]

    def redraw(self):
        for child in self.root.winfo_children():
            child.destroy()
        self.tick = lambda: None  # the existing one-second timer keeps running
        try:
            self.build()
        finally:
            del self.tick
        app.dark_title(self.root)
        self.show("Customize")

    # ----- Overview layout -----
    def overview(self):
        name = self.studying()
        app.label(self.body, f"Profile: {self.profile_name()}" + (f"   |   Study Mode: {name}" if name else ""),
                  fg=app.MUTED).pack(anchor="w", pady=(0, app.px(8)))
        def playing():
            g = self.title(self.place) if self.place else "Roblox is open" if self.open else "Nothing detected"
            self.stat("Now playing", g)
        def counts():
            blocked = sum(x["mode"] == "block" or self.reached(x) for x in self.games)
            self.stat("Games managed / blocked", f"{len(self.games)} / {blocked}")
        draw = {"schedule": self.schedule_status, "usage": self.usage_card, "playing": playing,
                "counts": counts, "played": self.play_list}
        page = self.body
        grid = tk.Frame(page, bg=app.BG)
        grid.pack(fill="x")
        columns = [tk.Frame(grid, bg=app.BG) for _ in range(self.look["columns"])]
        for i, column in enumerate(columns):
            column.grid(row=0, column=i, sticky="new", padx=(0, app.px(8)))
            grid.columnconfigure(i, weight=1, uniform="c")
        shown = [s for s in self.look["order"] if s not in self.look["hidden"]]
        try:
            for i, section in enumerate(shown):
                self.body = columns[i % len(columns)]
                draw[section]()
        finally:
            self.body = page

    # ----- the page -----
    def change(self, **values):
        self.draft.update(values)
        self.fill()

    def move(self, section, step):
        order = list(self.draft["order"])
        i = order.index(section)
        j = max(0, min(len(order) - 1, i + step))
        order[i], order[j] = order[j], order[i]
        self.change(order=order)

    def pick_color(self):
        color = colorchooser.askcolor(self.draft["accent"], parent=self.root)[1]
        if color:
            self.change(accent=color)

    def pick_wav(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("Sound", "*.wav")])
        if path:
            self.change(sound="Custom file", wav=path)

    def customize_page(self):
        d = self.draft
        c = palette(d)
        preview = tk.Frame(self.body, bg=c["BG"], padx=12, pady=12)
        preview.pack(fill="x")
        app.label(preview, "Preview", fg=c["FG"]).pack(anchor="w")
        card = tk.Frame(preview, bg=c["ROW"], padx=12, pady=4 if d["density"] == "Compact" else 12)
        card.pack(fill="x")
        app.label(card, "Today's Roblox usage", fg=c["MUTED"]).pack(side="left")
        tk.Label(card, text="Button", bg=c["ACCENT"], fg=c["ON"], padx=12, pady=4).pack(side="right")
        names = {"theme": "Theme", "density": "Spacing", "scale": "Scale %", "sidebar": "Sidebar side",
                 "columns": "Overview columns", "sound": "Notification sound"}
        for key, title in names.items():
            app.label(self.body, title, fg=app.MUTED).pack(anchor="w", pady=(app.px(8), 0))
            self.chips([(o, str(o).title()) for o in CHOICES[key]], d[key], lambda v, k=key: self.change(**{k: v}))
        app.button(self.body, "Choose .wav file", self.pick_wav, app.ROW, app.LINE).pack(anchor="w")
        app.label(self.body, "Accent colour", fg=app.MUTED).pack(anchor="w", pady=(app.px(8), 0))
        self.chips([(v, k) for k, v in ACCENTS.items()], d["accent"], lambda v: self.change(accent=v))
        app.button(self.body, "Custom colour", self.pick_color, app.ROW, app.LINE).pack(anchor="w")
        app.label(self.body, "Overview sections", app.FH).pack(anchor="w", pady=app.px(8))
        for s in d["order"]:
            row = self.card()
            on = s not in d["hidden"]
            for text, cmd in (("Down", lambda s=s: self.move(s, 1)), ("Up", lambda s=s: self.move(s, -1)),
                              ("Shown" if on else "Hidden", lambda s=s: self.change(
                                  hidden=list(set(d["hidden"]) ^ {s})))):
                app.button(row, text, cmd, app.PANEL, app.LINE).pack(side="right", padx=(app.px(6), 0))
            app.label(row, SECTIONS[s], app.FB).pack(anchor="w")
        bar = tk.Frame(self.body, bg=app.BG)
        bar.pack(anchor="w", pady=app.px(10))
        for text, look in (("Apply", None), ("Reset to default", DEFAULT), ("Restore previous", self.previous)):
            app.button(bar, text, lambda x=look: self.commit(x)).pack(side="left", padx=(0, app.px(8)))

    def commit(self, look=None):
        if not self.verify_password("Enter your password to change the appearance."):
            return
        self.previous, self.look = self.look, clean(look or self.draft)
        self.draft = dict(self.look)
        features.write(FILE, {"look": self.look, "previous": self.previous})
        self.apply_look()
        self.redraw()

    # ----- sound and backup -----
    def play_sound(self):
        try:
            import winsound
            if self.look["sound"] == "Custom file" and Path(self.look["wav"]).is_file():
                winsound.PlaySound(self.look["wav"], winsound.SND_FILENAME | winsound.SND_ASYNC)
            else:
                flag = {"Asterisk": "MB_ICONASTERISK", "Question": "MB_ICONQUESTION", "Hand": "MB_ICONHAND"}
                winsound.MessageBeep(getattr(winsound, flag.get(self.look["sound"], "MB_ICONEXCLAMATION")))
        except (ImportError, RuntimeError):
            pass

    def backup_data(self):
        return dict(super().backup_data(), custom=self.look)

    def restore(self, data):
        super().restore(data)
        if "custom" in data:
            self.previous, self.look = self.look, clean(data["custom"])
            self.draft = dict(self.look)
            features.write(FILE, {"look": self.look, "previous": self.previous})
            self.apply_look()
            self.redraw()

    def launch_parts(self):
        exe, args = super().launch_parts()
        return exe, args and f'"{Path(__file__).resolve()}"'

def main():
    app.Dashboard = Custom
    app.main()

if __name__ == "__main__":
    main()
