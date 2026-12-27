"""The visual layer: sidebar, icons, page headers and the Overview. Behaviour is inherited."""
import datetime as dt
from pathlib import Path
import tkinter as tk
from PIL import Image, ImageDraw
import shield, app, parental, custom, logo, updater, sys, threading, time
from version import VERSION

custom.THEMES["Dark"] = ("#0c0b17", "#121022", "#1a1830", "#2d2950", "#f2f0ff", "#a5a1cc")
AMBER = "#fbbf24"
# Line icons on a 24-unit grid: l = line, c = circle/ellipse, r = rounded box
ICONS = {
    "Overview": [("l", 3, 11, 12, 3, 21, 11), ("l", 5, 10, 5, 21, 19, 21, 19, 10), ("l", 10, 21, 10, 15, 14, 15, 14, 21)],
    "Game Management": [("r", 2, 7, 22, 18, 5), ("l", 6, 12.5, 10, 12.5), ("l", 8, 10.5, 8, 14.5), ("c", 14.5, 12, 16.5, 14), ("c", 17, 10, 19, 12)],
    "Time Limits": [("c", 3, 3, 21, 21), ("l", 12, 7, 12, 12, 16, 14)],
    "Schedules": [("r", 3, 5, 21, 21, 3), ("l", 3, 10, 21, 10), ("l", 8, 3, 8, 7), ("l", 16, 3, 16, 7)],
    "Study Mode": [("l", 12, 6, 3, 4, 3, 18, 12, 20, 21, 18, 21, 4, 12, 6, 12, 20)],
    "Age Ratings": [("l", 12, 3, 15, 9, 21, 9.5, 16.5, 14, 18, 20.5, 12, 17, 6, 20.5, 7.5, 14, 3, 9.5, 9, 9, 12, 3)],
    "Activity Reports": [("l", 5, 21, 5, 13), ("l", 12, 21, 12, 4), ("l", 19, 21, 19, 9)],
    "Customize": [("l", 4, 6, 20, 6), ("l", 4, 12, 20, 12), ("l", 4, 18, 20, 18), ("c", 7, 4, 11, 8), ("c", 13, 10, 17, 14), ("c", 8, 16, 12, 20)],
    "Settings": [("c", 8.5, 8.5, 15.5, 15.5), ("c", 4, 4, 20, 20), ("l", 12, 1, 12, 4), ("l", 12, 20, 12, 23), ("l", 1, 12, 4, 12), ("l", 20, 12, 23, 12)],
    "shield": [("l", 12, 2, 20, 5, 20, 12, 17, 18, 12, 22, 7, 18, 4, 12, 4, 5, 12, 2), ("l", 8, 12, 11, 15, 16, 9)],
    "play": [("c", 3, 3, 21, 21), ("l", 10, 8, 16, 12, 10, 16, 10, 8)],
    "ban": [("c", 3, 3, 21, 21), ("l", 6, 6, 18, 18)],
}
SUBTITLES = {
    "Game Management": "Add, block and organise games.", "Time Limits": "Daily allowances and extra time.",
    "Schedules": "Choose when Roblox may be played.", "Study Mode": "Block Roblox for homework, sleep or family time.",
    "Age Ratings": "Block games by the maturity label you record.", "Activity Reports": "Recorded playtime, reports and notifications.",
    "Customize": "Change how BloxPatrol looks and sounds.", "Settings": "Protection, remote access, profiles and backups."}

def mix(a, b, t):
    return "#" + "".join(f"{round(int(a[i:i+2], 16) * t + int(b[i:i+2], 16) * (1 - t)):02x}" for i in (1, 3, 5))

def draw_icon(name, color, size):
    k = 4 * size / 24
    im = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
    d, w = ImageDraw.Draw(im), max(int(1.8 * k), 1)
    for kind, *v in ICONS[name]:
        if kind == "l":
            d.line([x * k for x in v], fill=color, width=w, joint="curve")
        elif kind == "c":
            d.ellipse([x * k for x in v], outline=color, width=w)
        else:
            d.rounded_rectangle([x * k for x in v[:4]], radius=v[4] * k, outline=color, width=w)
    return im.resize((size, size), 1)

def draw_banner(width, height, bg, accent):
    """Original art: a moon and a blocky skyline fading in from the left."""
    im = Image.new("RGB", (width, height), bg)
    d = ImageDraw.Draw(im)
    for i in range(12, 0, -1):
        r = height * (.5 + i * .09)
        d.ellipse((width * .72 - r, height - r, width * .72 + r, height + r), fill=mix(accent, bg, .05 + (12 - i) * .025))
    block, dark = max(height // 9, 4), mix(accent, bg, .12)
    for n, x in enumerate(range(width * 2 // 5, width, block * 2)):
        top = height - block * (1 + (n * 7 + n // 3) % 4)
        d.rectangle((x, top, x + block * 2, height), fill=dark)
        if n % 3 == 0:
            d.rectangle((x + block // 2, top - block, x + block, top), fill=dark)
    return im

class Skinned(shield.Shielded):
    since, state_shown = None, None
    update_ready, update_note = False, ""

    # ----- updates (with Tamper Protection on, a Windows task does this instead) -----
    def run(self):
        threading.Thread(target=self.update_loop, daemon=True).start()
        super().run()

    def update_loop(self):
        time.sleep(30)
        while not self.update_ready:
            self.check_update()
            time.sleep(600)  # every 10 minutes

    def check_update(self):
        if not getattr(sys, "frozen", False) or VERSION == "0" or shield.DATA.exists():
            return
        try:
            found = updater.newer(VERSION)
            if found:
                updater.install(found[1], sys.executable)
                self.update_ready = True  # the main thread restarts the app
            self.update_note = "Installing…" if found else "Up to date"
        except Exception:
            self.update_note = "Could not check for updates"
            self.log_error()

    def apply_update(self):
        self.save_usage()
        updater.restart_after_exit(sys.executable)
        self.stop_event.set()
        if self.icon:
            self.icon.stop()
        self.root.destroy()

    def recovery_section(self):
        """Its own block at the very top of Settings, so parents don't miss it."""
        saved = self.has_recovery()
        app.label(self.body, "Password Recovery", app.FH).pack(anchor="w", pady=(0, app.px(8)))
        c = self.card()
        app.button(c, "Replace code" if saved else "Create recovery code", self.recovery_setup).pack(side="right")
        app.label(c, "✓ Recovery code created" if saved else "⚠ No recovery code yet", app.FH,
                  app.GREEN if saved else AMBER).pack(anchor="w")
        app.label(c, "Keep it somewhere your child can't find it." if saved else
                  "Without it, a forgotten password can't be reset.", fg=app.MUTED).pack(anchor="w")
        email = self.get_email()
        c = self.card()
        app.button(c, "Change or remove" if email else "Add email", self.email_setup).pack(side="right")
        app.label(c, "Recovery email", app.FH).pack(anchor="w")
        app.label(c, email or "Optional. Get a reset code by email.", fg=app.MUTED).pack(anchor="w")

    def settings_page(self):
        self.recovery_section()
        super().settings_page()
        c = self.card()
        app.button(c, "Check for updates", lambda: threading.Thread(target=self.check_update, daemon=True).start()).pack(side="right")
        app.label(c, f"Version {VERSION if VERSION != '0' else '(test build)'}", app.FB).pack(anchor="w")
        app.label(c, self.update_note or "Updates install automatically.", fg=app.MUTED).pack(anchor="w")

    def make_image(self):  # tray icon
        return logo.image(64)

    def set_icon(self):
        try:
            self.ico = parental.core.APP_DIR / "icon.ico"
            logo.save_ico(self.ico)
            self.root.iconbitmap(default=str(self.ico))  # pop-ups
            self.root.bind("<Map>", lambda e: e.widget is self.root and self.root.after(100, self.sharp_icon), add="+")
        except Exception as e:
            print(e)

    def sharp_icon(self):
        """Hand Windows an icon at exactly the size the taskbar draws, so it never rescales."""
        try:
            import ctypes
            u = ctypes.windll.user32
            u.GetParent.restype = u.LoadImageW.restype = ctypes.c_void_p
            u.GetParent.argtypes = [ctypes.c_void_p]
            u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
            hwnd = u.GetParent(self.root.winfo_id())
            scale = u.GetDpiForWindow(ctypes.c_void_p(hwnd)) / 96
            for which, base in ((0, 16), (1, 24)):  # title bar, then taskbar
                n = round(base * scale)
                handle = u.LoadImageW(None, str(self.ico), 1, n, n, 0x10)
                if handle:
                    u.SendMessageW(hwnd, 0x80, which, handle)
        except (ImportError, AttributeError, OSError):
            pass

    def glyph(self, name, color, size):
        from PIL import ImageTk
        key = (name, color, size)
        if key not in self.glyphs:
            art = logo.image(app.px(size)) if name == "shield" else draw_icon(name, color, app.px(size))
            self.glyphs[key] = ImageTk.PhotoImage(art)
        return self.glyphs[key]

    # ----- window and sidebar -----
    def build(self):
        self.glyphs, self.state_shown = {}, None
        app.PILLS.clear()
        super().build()
        r = self.root
        h = min(app.px(720), r.winfo_screenheight() - 80) if isinstance(r.winfo_screenheight(), int) else 720
        r.geometry(f"{app.px(1060)}x{h}")
        r.minsize(app.px(860), min(app.px(640), h))
        r.winfo_children()[0].destroy()  # the old sidebar
        side = tk.Frame(r, bg=app.PANEL, padx=app.px(14), pady=app.px(14))
        side.pack(side=app.SIDE, fill="y", before=self.canvas)
        tk.Label(side, image=self.glyph("shield", app.HOVER, 44), bg=app.PANEL).pack()
        app.label(side, "BloxPatrol", app.FH).pack()
        app.label(side, "Play safe.", fg=app.MUTED).pack(pady=(0, app.px(10)))
        box = tk.Frame(side, bg=app.ROW, padx=app.px(10), pady=app.px(8), highlightthickness=1, highlightbackground=app.LINE)
        box.pack(side="bottom", fill="x")
        self.status = app.label(box, "", app.FB)
        self.status.pack(anchor="w")
        self.since_label = app.label(box, "", fg=app.MUTED)
        self.since_label.pack(anchor="w")
        self.switch_holder = tk.Frame(box, bg=app.ROW)
        self.switch_holder.pack(fill="x", pady=(app.px(4), 0))
        self.tabs = {}
        for name in list(ICONS)[:9]:
            t = tk.Canvas(side, width=app.px(188), height=app.px(36), bg=app.PANEL, highlightthickness=0, cursor="hand2", takefocus=1)
            t.pack(pady=1)
            app.rounded(t, 0, 0, app.px(187), app.px(35), app.px(18), fill=app.PANEL, tags="shape")
            t.create_image(app.px(20), app.px(18), image=self.glyph(name, app.MUTED, 18), tags="icon")
            t.create_text(app.px(40), app.px(18), text=name, anchor="w", font=app.FB, fill=app.MUTED, tags="text")
            for event in ("<Button-1>", "<Return>"):
                t.bind(event, lambda e, n=name: self.show(n))
            t.bind("<Enter>", lambda e, n=name: n != self.tab and e.widget.itemconfig("shape", fill=app.ROW))
            t.bind("<Leave>", lambda e, n=name: n != self.tab and e.widget.itemconfig("shape", fill=app.PANEL))
            self.tabs[name] = t
        self.refresh_status()
        self.show(self.tab)

    def refresh_status(self):
        if not hasattr(self, "since_label"):
            return
        on = self.running
        self.status.config(text="● Monitoring active" if on else "● Monitoring stopped", fg=app.GREEN if on else AMBER)
        if on != self.state_shown:
            self.state_shown, self.since = on, dt.datetime.now()
            self.since_label.config(text=f"Since {self.since:%I:%M %p}")
            for child in self.switch_holder.winfo_children():
                child.destroy()
            app.button(self.switch_holder, "Stop monitoring" if on else "Start monitoring",
                       self.stop_monitoring if on else self.start_monitoring,
                       app.LINE if on else app.ACCENT, app.HOVER).pack()

    def tick(self):
        if self.update_ready and not self.busy:
            return self.apply_update()
        super().tick()
        self.refresh_status()

    def show(self, name):
        super().show(name)
        for n, t in getattr(self, "tabs", {}).items():
            active = n == name
            if not hasattr(self, "since_label"):
                return
            t.itemconfig("shape", fill=mix(app.ACCENT, app.PANEL, .45) if active else app.PANEL)
            t.itemconfig("text", fill=app.FG if active else app.MUTED)
            t.itemconfig("icon", image=self.glyph(n, app.FG if active else app.MUTED, 18))
        children = self.body.winfo_children()
        if not self.locked and name in SUBTITLES and children:
            app.label(self.body, SUBTITLES[name], fg=app.MUTED).pack(anchor="w", after=children[0], pady=(0, app.px(12)))

    # ----- Overview -----
    def count(self, seconds):
        super().count(seconds)
        if self.place or self.open:  # real time per hour, for today's graph
            hours, hour = self.usage.setdefault("hours", {}), str(dt.datetime.now().hour)
            hours[hour] = hours.get(hour, 0) + seconds

    def graph(self, parent, values, height, width=None, labels=()):
        c = tk.Canvas(parent, width=app.px(width or 120), height=app.px(height), bg=app.ROW, highlightthickness=0)

        def draw(event=None):
            c.delete("all")
            w, h = c.winfo_width(), app.px(height)
            base, top = h - app.px(16 if labels else 2), max(max(values), 1)
            points = [(4 + i * (w - 8) / (len(values) - 1), base - v / top * (base - app.px(10))) for i, v in enumerate(values)]
            c.create_polygon([(4, base)] + points + [(w - 4, base)], fill=mix(app.ACCENT, app.ROW, .2))
            c.create_line(points, fill=app.HOVER, width=2)
            for i, text in enumerate(labels):
                x = 4 + i * (w - 8) / (len(labels) - 1)
                c.create_text(x, h - app.px(7), text=text, fill=app.MUTED, anchor="w" if not i else "e" if i == len(labels) - 1 else "center")
        c.bind("<Configure>", draw)
        return c

    def tile(self, icon, color, title, big, note, action=None, spark=None):
        c = self.card()
        tk.Label(c, image=self.glyph(icon, color, 34), bg=app.ROW).pack(side="left", padx=(0, app.px(14)))
        if action:
            app.button(c, action[0] + "  →", lambda: self.show(action[1]), mix(app.ACCENT, app.ROW, .55), app.ACCENT).pack(side="right")
        if spark:
            self.graph(c, spark, 56, 150).pack(side="right")
        app.label(c, title, fg=app.MUTED).pack(anchor="w")
        app.label(c, big, app.FH).pack(anchor="w")
        app.label(c, note, fg=app.MUTED).pack(anchor="w")
        return c

    def profile_menu(self, widget):
        menu = tk.Menu(self.root, tearoff=0, bg=app.ROW, fg=app.FG, activebackground=app.ACCENT)
        for p in self.profiles["list"]:
            menu.add_command(label=p["name"], command=lambda i=p["id"]: i != self.profiles["active"] and self.switch(i))
        menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())

    def overview(self):
        for child in self.body.winfo_children():
            child.destroy()  # the banner carries the page title
        head = tk.Canvas(self.body, width=app.px(120), height=app.px(96), bg=app.BG, highlightthickness=0)
        head.pack(fill="x", pady=(0, app.px(10)))
        chosen = app.button(head, f"Profile: {self.profile_name()}  ▾", lambda: self.profile_menu(chosen), app.ROW, app.LINE)

        def paint(event=None):
            from PIL import ImageTk
            head.delete("all")
            self.art = ImageTk.PhotoImage(draw_banner(max(head.winfo_width(), 10), app.px(96), app.BG, app.ACCENT))
            head.create_image(0, 0, image=self.art, anchor="nw")
            head.create_text(2, app.px(28), text="Overview", anchor="w", font=app.BIG, fill=app.FG)
            head.create_window(0, app.px(74), window=chosen, anchor="w")
        head.bind("<Configure>", paint)

        def schedule():
            if not self.plan["on"]:
                title, note, color = "Play schedule is off", "Set a schedule to limit playtime.", app.HOVER
            else:
                ok, change = self.allowed(), self.next_change()
                title, color = ("Roblox is allowed now", app.GREEN) if ok else ("Outside allowed hours", app.RED)
                note = f"Changes {change:%a %I:%M %p}" if change else "No change scheduled"
            study = self.studying()
            if study:
                title, note, color = f"Study Mode: {study}", "Roblox is blocked.", AMBER
            self.tile("Schedules", color, "Schedule", title, note, ("Set schedule", "Schedules"))

        def usage():
            used, on = self.used("_total"), self.overall["on"]
            total = self.overall_limit() if on else 0
            note = "Overall limit is off" if not on else f"{parental.hm(max(total - used, 0) + 59)} left of {parental.hm(total)}" if used < total else "Daily limit reached"
            c = self.tile("Time Limits", app.RED if on and used >= total else app.HOVER, "Today's Roblox usage",
                          f"{parental.hm(used)} used", note, spark=[self.summary([d])[0] for d in self.last(7)])
            if on:
                self.bar(c, used / max(total, 1), app.RED if used >= total else app.ACCENT)

        def playing():
            title = self.title(self.place) if self.place else "Roblox is open" if self.open else "Nothing detected"
            self.tile("play", app.GREEN if self.place or self.open else app.MUTED, "Now playing", title[:36], "Detected from Roblox's activity." if self.place or self.open else "No running games right now.")

        def counts():
            blocked = sum(g["mode"] == "block" or self.reached(g) for g in self.games)
            self.tile("ban", app.RED, "Games managed / blocked", f"{len(self.games)} / {blocked}",
                      f"Total games: {len(self.games)}  •  Blocked: {blocked}", ("Manage", "Game Management"))

        def played():
            row = tk.Frame(self.body, bg=app.BG)
            row.pack(fill="x", pady=app.px(6))
            app.label(row, "Played today", app.FH).pack(side="left")
            app.button(row, "View reports  →", lambda: self.show("Activity Reports"), app.ROW, app.LINE).pack(side="right")
            c = self.card()
            hours = self.usage.get("hours", {})
            app.label(c, "Minutes played each hour" if hours else "No play recorded yet today", fg=app.MUTED).pack(anchor="w")
            self.graph(c, [hours.get(str(h), 0) / 60 for h in range(24)], 110, labels=("12AM", "6AM", "12PM", "6PM", "11PM")).pack(fill="x")
            for name, seconds in self.played()[:5]:
                app.label(c, f"{name[:44]}   {parental.hm(seconds)}").pack(anchor="w")

        sections = {"schedule": schedule, "usage": usage, "playing": playing, "counts": counts, "played": played}
        shown = [s for s in self.look["order"] if s not in self.look["hidden"]]
        page = self.body
        grid = tk.Frame(page, bg=app.BG)
        grid.pack(fill="x")
        columns = [tk.Frame(grid, bg=app.BG) for _ in range(self.look["columns"])]
        for i, column in enumerate(columns):
            column.grid(row=0, column=i, sticky="new", padx=(0, app.px(8)))
            grid.columnconfigure(i, weight=1, uniform="c")
        try:
            for i, name in enumerate(shown):
                self.body = columns[i % len(columns)]
                sections[name]()
        finally:
            self.body = page

    def launch_parts(self):
        exe, args = super().launch_parts()
        return exe, args and f'"{Path(__file__).resolve()}"'

def main():
    app.Dashboard = Skinned
    app.main()

if __name__ == "__main__":
    main()
