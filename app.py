"""Dark dashboard for BloxPatrol. Detection and hashing stay in Roblox_Game_Blocker.py."""
import base64, ctypes, json, re, secrets, subprocess, sys, threading, time
import urllib.error, urllib.request
import tkinter as tk
from tkinter import font as tkfont
from pathlib import Path
import pystray
from PIL import Image, ImageDraw
import Roblox_Game_Blocker as core

BG, PANEL, ROW, LINE = "#111114", "#1a1a1f", "#222229", "#32323d"
FG, MUTED, ACCENT, HOVER = "#f2f1f6", "#9c9aa8", "#8b5cf6", "#a78bfa"
GREEN, RED = "#4ade80", "#f87171"
F, FB, FH = ("Segoe UI", 10), ("Segoe UI Semibold", 10), ("Segoe UI Semibold", 15)
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP = "RobloxGameBlocker"
S = 1.0  # display scale
GAP, SIDE, ON = 1, "left", "white"
MAIL_URL = "https://relay-bloxpatrol.renzherebro.workers.dev/mail"
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I

def px(n): return int(n * S)

def label(parent, text="", font=F, fg=FG, **kw):
    return tk.Label(parent, text=text, font=font, fg=fg, bg=parent["bg"], **kw)

def button(parent, text, command, fill=ACCENT, hover=HOVER, fg=None):
    fg = fg or (ON if fill in (ACCENT, HOVER) else FG)
    w, h = tkfont.Font(font=FB).measure(text) + px(36), px(36)
    c = tk.Canvas(parent, width=w, height=h, bg=parent["bg"], highlightthickness=1,
                  highlightbackground=parent["bg"], highlightcolor=HOVER, cursor="hand2", takefocus=1)
    shape = c.create_image(0, 0, anchor="nw", image=pill(w, h, fill))
    c.create_text(w/2, h/2, text=text, fill=fg, font=FB)

    def paint(color):
        c.itemconfig(shape, image=pill(w, h, color))

    c.bind("<Enter>", lambda e: paint(hover))
    c.bind("<Leave>", lambda e: paint(fill))
    c.bind("<ButtonPress-1>", lambda e: paint(LINE))
    for ev in ("<ButtonRelease-1>", "<Return>", "<space>"):
        c.bind(ev, lambda e: (paint(fill), command()))
    return c

PILLS = {}

def pill(w, h, color):
    """A smooth rounded rectangle with a soft top highlight, drawn large and shrunk."""
    key = (w, h, color)
    if key not in PILLS:
        from PIL import Image, ImageDraw, ImageTk
        W, H = w * 4, h * 4
        light = "#" + "".join(f"{int(int(color[i:i+2], 16) * .86 + 255 * .14):02x}" for i in (1, 3, 5))
        top, low = Image.new("RGB", (W, H), light), Image.new("RGB", (W, H), color)
        fade = Image.linear_gradient("L").resize((W, H))
        face = Image.composite(low, top, fade).convert("RGBA")
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).rounded_rectangle((4, 4, W - 5, H - 5), radius=px(9) * 4, fill=255)
        face.putalpha(mask)
        PILLS[key] = ImageTk.PhotoImage(face.resize((w, h), 1))
    return PILLS[key]

def entry(parent, secret=False):
    """A text box inside a rounded outline; pack() places the whole thing."""
    shell = tk.Canvas(parent, width=px(120), height=px(36), bg=parent["bg"], highlightthickness=0)
    box = tk.Entry(shell, font=("Segoe UI", 11), bg=ROW, fg=FG, insertbackground=FG, relief="flat",
                   highlightthickness=0, show="•" if secret else "")
    item = shell.create_window(px(12), px(18), window=box, anchor="w")
    outline = [LINE]

    def draw(event=None):
        w = shell.winfo_width()
        shell.delete("bg")
        rounded(shell, 1, 1, w - 2, px(36) - 2, px(10), fill=ROW, outline=outline[0], tags="bg")
        shell.tag_lower("bg")
        shell.itemconfig(item, width=max(w - px(24), 1))

    def focus(color):
        outline[0] = color
        draw()

    shell.bind("<Configure>", draw)
    box.bind("<FocusIn>", lambda e: focus(ACCENT))
    box.bind("<FocusOut>", lambda e: focus(LINE))
    box.pack = lambda **kw: shell.pack(**{k: v for k, v in kw.items() if k != "ipady"})
    return box

def rounded(c, x1, y1, x2, y2, r, **kw):
    pts = [x1+r,y1, x1+r,y1, x2-r,y1, x2-r,y1, x2,y1, x2,y1+r, x2,y1+r, x2,y2-r, x2,y2-r, x2,y2,
           x2-r,y2, x2-r,y2, x1+r,y2, x1+r,y2, x1,y2, x1,y2-r, x1,y2-r, x1,y1+r, x1,y1+r, x1,y1]
    kw.setdefault("outline", "")
    return c.create_polygon(pts, smooth=True, **kw)

def dark_title(win):
    """Match the Windows title bar to the theme (full colour needs Windows 11)."""
    try:
        import ctypes
        u = ctypes.windll.user32
        u.GetParent.restype = ctypes.c_void_p
        u.GetParent.argtypes = [ctypes.c_void_p]
        hwnd = ctypes.c_void_p(u.GetParent(win.winfo_id()))
        ref = lambda c: int(c[5:7] + c[3:5] + c[1:3], 16)
        for attr, value in ((19, 1), (20, 1), (34, ref(BG)), (35, ref(BG)), (36, ref(FG))):
            v = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
    except (ImportError, AttributeError, OSError):
        pass

class Dashboard(core.Guard):
    busy = False
    tab = "Games"
    recovery_tries, recovery_blocked, mail_sent = 0, 0, 0

    def ask(self, title, fields=(), message="", ok="OK", link=None):
        """Modal dialog. Returns a list of values, None if cancelled, or "link" for the extra button."""
        if self.busy:
            return None
        self.busy = True
        win = tk.Toplevel(self.root, bg=PANEL, padx=px(22), pady=px(18))
        win.title(title)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        label(win, title, FH).pack(anchor="w")
        if message:
            label(win, message, fg=MUTED, wraplength=px(320), justify="left").pack(anchor="w", pady=(px(4), 0))
        boxes, result = [], []
        for text, secret, *init in fields:
            label(win, text, fg=MUTED).pack(anchor="w", pady=(px(10), px(3)))
            boxes.append(entry(win, secret))
            if init: boxes[-1].insert(0, init[0])
            boxes[-1].pack(fill="x", ipady=px(5))
        def done(e=None):
            result.append([b.get() for b in boxes])
            win.destroy()
        bar = tk.Frame(win, bg=PANEL)
        bar.pack(fill="x", pady=(px(18), 0))
        button(bar, ok, done).pack(side="right")
        button(bar, "Cancel", win.destroy, ROW, LINE).pack(side="right", padx=px(8))
        if link:
            def other():
                result.append("link")
                win.destroy()
            button(bar, link, other, PANEL, LINE).pack(side="left", padx=(0, px(8)))
        win.bind("<Return>", done)
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        w, h = max(px(370), win.winfo_reqwidth()), win.winfo_reqheight()
        win.geometry(f"{w}x{h}+{(win.winfo_screenwidth()-w)//2}+{(win.winfo_screenheight()-h)//3}")
        win.wait_visibility()
        win.grab_set()
        (boxes[0] if boxes else win).focus_force()
        self.root.wait_window(win)
        self.busy = False
        return result[0] if result else None

    # ----- password (same file, hashing and rules as before) -----
    def new_password(self, title):
        note = "Use at least 4 characters."
        while True:
            v = self.ask(title, [("New password", True), ("Confirm password", True)], note, "Save password")
            if v is None:
                return False
            if len(v[0]) < 4:
                note = "Too short. Use at least 4 characters."
            elif v[0] != v[1]:
                note = "The passwords did not match. Try again."
            else:
                self.save_password(v[0])
                return True

    def ensure_password(self):
        def themed(e):  # every window, including pop-ups, as it appears
            if hasattr(e.widget, "winfo_toplevel") and e.widget == e.widget.winfo_toplevel():
                dark_title(e.widget)
        self.root.bind_all("<Map>", themed, add="+")
        if not core.AUTH_FILE.exists():
            if not self.new_password("Create your password"):
                sys.exit()  # nothing is protected yet, so cancelling just closes the app
            self.new_recovery_code()

    def verify_password(self, reason="Enter your blocker password."):
        try:
            data = json.loads(core.AUTH_FILE.read_text(encoding="utf-8"))
            salt, expected = base64.b64decode(data["salt"]), base64.b64decode(data["hash"])
        except Exception:
            self.ask("Password error", message="The password file is missing or damaged.")
            return False
        v = self.ask("Password required", [("Password", True)], reason, "Unlock", "Forgot password?")
        if v == "link":
            return self.recover_password()
        if v is None:
            return False
        if secrets.compare_digest(self.hash_password(v[0], salt), expected):
            return True
        self.ask("Incorrect password", message="That password is incorrect.")
        return False

    # ----- password recovery (works offline; only a hash of the code is stored) -----
    def clean_code(self, text):
        return "".join(c for c in text.upper() if c in CODE_CHARS)

    def has_recovery(self):
        try:
            return "rhash" in json.loads(core.AUTH_FILE.read_text(encoding="utf-8"))
        except Exception:
            return False

    def store_recovery(self, code):
        """Save the hash of a new code, or remove the old one when code is None."""
        data = json.loads(core.AUTH_FILE.read_text(encoding="utf-8"))
        data.pop("rsalt", None)
        data.pop("rhash", None)
        if code:
            salt = secrets.token_bytes(16)
            data["rsalt"] = base64.b64encode(salt).decode()
            data["rhash"] = base64.b64encode(self.hash_password(self.clean_code(code), salt)).decode()
        core.AUTH_FILE.write_text(json.dumps(data), encoding="utf-8")

    def new_recovery_code(self):
        raw = "".join(secrets.choice(CODE_CHARS) for _ in range(16))
        code = "-".join(raw[i:i+4] for i in range(0, 16, 4))
        note = ("This is the only way back in if you forget your password. Write it down or photograph it, "
                "and keep it away from your child. It is shown only once.")
        if self.ask("Your recovery code", [("Recovery code", False, code)], note, "I saved it") is None:
            return False  # not confirmed, so nothing changes
        self.store_recovery(code)
        return True

    # ----- recovery email (the relay sends the message) -----
    def get_email(self):
        try:
            return json.loads(core.AUTH_FILE.read_text(encoding="utf-8")).get("email", "")
        except Exception:
            return ""

    def set_email(self, email):
        data = json.loads(core.AUTH_FILE.read_text(encoding="utf-8"))
        data.pop("email", None)
        if email:
            data["email"] = email
        core.AUTH_FILE.write_text(json.dumps(data), encoding="utf-8")

    def masked(self, email):
        name, _, site = email.partition("@")
        return name[:1] + "***@" + site

    def send_code(self, email, code, purpose):
        """Ask the relay to email the code. Returns None, or what went wrong."""
        body = json.dumps({"email": email, "code": code, "purpose": purpose}).encode()
        request = urllib.request.Request(MAIL_URL, body, {"User-Agent": "BloxPatrol", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=15):
                return None
        except urllib.error.HTTPError as e:
            if e.code == 429:
                return "Too many emails were requested today. Try again tomorrow."
            return "The email could not be sent. Try again later."
        except Exception:
            return "Could not connect. Check the internet and try again."

    def confirm_email(self, email, purpose):
        """Email a 6 digit code and ask for it. True only if it is typed correctly."""
        if time.time() - self.mail_sent < 60:
            self.ask("Please wait", message="Wait a minute before asking for another email.")
            return False
        code = "%06d" % secrets.randbelow(1000000)
        error = self.send_code(email, code, purpose)
        if error:
            self.ask("Email not sent", message=error)
            return False
        self.mail_sent = expires = time.time()
        expires += 600
        note = f"We sent a code to {self.masked(email)}. Check spam too. It works for 10 minutes."
        for _ in range(5):
            v = self.ask("Check your email", [("6-digit code", False)], note, "Continue")
            if v is None:
                return False
            if time.time() > expires:
                break
            if secrets.compare_digest(v[0].strip().encode(), code.encode()):
                return True
            note = "That code is not right. Check the email and try again."
        self.ask("Code expired", message="Ask for a new code and try again.")
        return False

    def email_setup(self):
        if not self.verify_password("Enter your password to change the recovery email."):
            return
        current = self.get_email()
        if current:
            v = self.ask("Recovery email", message=f"Current: {current}", ok="Change", link="Remove")
            if v is None:
                return
            if v == "link":
                self.set_email(None)
                self.refresh_settings()
                return
        v = self.ask("Recovery email", [("Your email", False)],
                     "Use an email your child cannot open. We will send it a code.", "Send code")
        if v is None:
            return
        email = v[0].strip()
        if not re.fullmatch(r'[^\s@<>,;"]+@[^\s@<>,;"]+\.[^\s@<>,;"]+', email):
            self.ask("Check the email", message="That does not look like an email address.")
        elif self.confirm_email(email, "verify"):
            self.set_email(email)
            self.refresh_settings()

    def recover_password(self):
        """Set a new password with the recovery code or an emailed code. True if it was changed."""
        email, saved = self.get_email(), self.has_recovery()
        if not saved and not email:
            self.ask("No recovery set up", message="No recovery code or email was set up, so the password cannot be reset here.")
            return False
        if not saved:
            v = "link" if self.ask("Forgot password", message=f"Email a code to {self.masked(email)}?", ok="Send code") is not None else None
        else:
            if not email and time.time() < self.recovery_blocked:
                self.ask("Please wait", message="Too many wrong codes. Try again in 5 minutes.")
                return False
            v = self.ask("Forgot password", [("Recovery code", False)], "Enter the code you saved.", "Continue",
                         "Email me a code" if email else None)
        if v is None:
            return False
        if v == "link":
            return self.confirm_email(email, "reset") and self.new_password("Set a new password")
        if time.time() < self.recovery_blocked:
            self.ask("Please wait", message="Too many wrong codes. Try again in 5 minutes.")
            return False
        data = json.loads(core.AUTH_FILE.read_text(encoding="utf-8"))
        given = self.hash_password(self.clean_code(v[0]), base64.b64decode(data["rsalt"]))
        if not secrets.compare_digest(given, base64.b64decode(data["rhash"])):
            self.recovery_tries += 1
            if self.recovery_tries >= 5:
                self.recovery_tries, self.recovery_blocked = 0, time.time() + 300
            self.ask("Wrong code", message="That recovery code is not right.")
            return False
        self.recovery_tries = 0
        if not self.new_password("Set a new password"):
            return False  # the code still works for another try
        self.store_recovery(None)  # each code works once
        self.new_recovery_code()
        return True

    def recovery_setup(self):
        if self.verify_password("Enter your password to create a recovery code."):
            self.new_recovery_code()
            self.refresh_settings()

    # ----- window -----
    def build(self):
        r = self.root
        r.title("BloxPatrol")
        r.configure(bg=BG)
        r.attributes("-topmost", False)
        r.geometry(f"{px(720)}x{px(520)}")
        r.minsize(px(600), px(420))
        r.protocol("WM_DELETE_WINDOW", r.withdraw)  # closing keeps monitoring
        nav = tk.Frame(r, bg=PANEL, padx=px(20), pady=px(12))
        nav.pack(fill="x")
        label(nav, "BloxPatrol", FH).pack(side="left", padx=(0, px(24)))
        self.tabs = {}
        for name in ("Games", "Settings"):
            t = label(nav, name, FB, cursor="hand2", takefocus=1, pady=px(4))
            t.pack(side="left", padx=px(10))
            for ev in ("<Button-1>", "<Return>"):
                t.bind(ev, lambda e, n=name: self.show(n))
            self.tabs[name] = t
        self.status = label(nav, font=FB)
        self.status.pack(side="right")
        tk.Frame(r, bg=LINE, height=1).pack(fill="x")
        self.body = tk.Frame(r, bg=BG, padx=px(20), pady=px(16))
        self.body.pack(fill="both", expand=True)
        self.query = tk.StringVar()
        self.query.trace_add("write", lambda *a: self.fill())
        self.show("Games")
        self.tick()

    def tick(self):
        self.status.config(text="● Monitoring" if self.running else "● Monitoring stopped",
                           fg=GREEN if self.running else RED)
        self.root.after(1000, self.tick)

    def show(self, name):
        self.tab = name
        for n, t in self.tabs.items():
            t.config(fg=HOVER if n == name else MUTED)
        for child in self.body.winfo_children():
            child.destroy()
        self.games_page() if name == "Games" else self.settings_page()

    def games_page(self):
        top = tk.Frame(self.body, bg=BG)
        top.pack(fill="x")
        button(top, "+ Add game", self.add_game).pack(side="right")
        label(top, "Search", fg=MUTED).pack(side="left", padx=(0, px(8)))
        search = entry(top)
        search.config(textvariable=self.query)
        search.pack(side="left", fill="x", expand=True, ipady=px(6), padx=(0, px(12)))
        self.count = label(self.body, fg=MUTED)
        self.count.pack(anchor="w", pady=px(10))
        holder = tk.Frame(self.body, bg=BG)
        holder.pack(fill="both", expand=True)
        canvas = self.canvas = tk.Canvas(holder, bg=BG, highlightthickness=0)
        bar = tk.Scrollbar(holder, command=canvas.yview)
        canvas.config(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.rows = tk.Frame(canvas, bg=BG)
        item = canvas.create_window(0, 0, window=self.rows, anchor="nw")
        self.rows.bind("<Configure>", lambda e: canvas.config(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(item, width=e.width))
        self.root.bind_all("<MouseWheel>", self.wheel)
        self.fill()

    def wheel(self, e):
        if self.tab == "Games" and self.rows.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def fill(self):
        if self.tab != "Games":
            return
        for child in self.rows.winfo_children():
            child.destroy()
        q = self.query.get().strip().lower()
        with self.lock:
            games = list(self.games)
        shown = [g for g in games if q in g["name"].lower() or q in g["id"]]
        self.count.config(text=f"Blocked games: {len(games)}")
        if not shown:
            text = "No games match your search." if games else "No blocked games yet. Choose Add game to block one."
            label(self.rows, text, fg=MUTED, pady=px(50)).pack()
        for g in shown:
            row = tk.Frame(self.rows, bg=ROW, padx=px(14), pady=px(10))
            row.pack(fill="x", pady=(0, px(8)))
            button(row, "Remove", lambda g=g: self.remove_game(g), PANEL, LINE, RED).pack(side="right")
            label(row, "Blocked", FB, HOVER).pack(side="right", padx=px(16))
            label(row, g["name"][:48], ("Segoe UI Semibold", 11)).pack(anchor="w")
            label(row, f"Place ID {g['id']}", fg=MUTED).pack(anchor="w")
        self.canvas.yview_moveto(0)

    def add_game(self):
        if not self.verify_password("Enter your password to add a game."):
            return
        note, fields = "The Place ID is the number in roblox.com/games/…", [("Game name", False), ("Place ID", False)]
        while True:
            v = self.ask("Add game", fields, note, "Add")
            if v is None:
                return
            name, gid = v[0].strip() or "Unnamed game", v[1].strip()
            if not (gid.isascii() and gid.isdigit()):
                note = "Enter a numeric Place ID."
            elif any(g["id"] == gid for g in self.games):
                note = "That Place ID is already blocked."
            else:
                with self.lock:
                    self.games.append({"id": gid, "name": name})
                    self.save_games()
                return self.fill()

    def remove_game(self, game):
        if self.verify_password(f"Enter your password to remove {game['name'][:40]}."):
            with self.lock:
                self.games = [g for g in self.games if g["id"] != game["id"]]
                self.save_games()
            self.fill()

    # ----- settings -----
    def settings_page(self):
        def line(title, note, text, command):
            row = self.card()
            button(row, text, command).pack(side="right")
            label(row, title, FB).pack(anchor="w")
            label(row, note, fg=MUTED).pack(anchor="w")
        on, auto = self.running, self.startup_enabled()
        line("Monitoring", "Running" if on else "Stopped", "Stop" if on else "Start",
             self.stop_monitoring if on else self.start_monitoring)
        line("Start with Windows", "On" if auto else "Off", "Turn off" if auto else "Turn on", self.toggle_startup)
        line("Desktop shortcut", "Add an icon to your desktop", "Create", self.shortcut)
        line("Password", "Protects changes, stopping and exiting", "Change", self.change_password)
        line("Exit", "Stops all blocking", "Exit app", self.quit)

    def refresh_settings(self):
        if self.tab == "Settings":
            self.show("Settings")

    def start_monitoring(self, icon=None, item=None):
        super().start_monitoring()
        self.root.after(50, self.refresh_settings)

    def stop_monitoring(self, icon=None, item=None):
        super().stop_monitoring()
        self.root.after(50, self.refresh_settings)

    def change_password(self, icon=None, item=None):
        def change():
            if self.verify_password("Enter your current password.") and self.new_password("Change password"):
                self.ask("Password changed", message="Your new password is saved.")
        self.root.after(0, change)

    def launch_parts(self):
        if getattr(sys, "frozen", False):
            return sys.executable, ""
        return str(Path(sys.executable).with_name("pythonw.exe")), f'"{Path(__file__).resolve()}"'

    def startup_enabled(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, APP)
            return True
        except (ImportError, OSError):
            return False

    def toggle_startup(self):
        if not self.verify_password("Enter your password to change startup."):
            return
        import winreg
        exe, args = self.launch_parts()
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if self.startup_enabled():
                winreg.DeleteValue(k, APP)
            else:
                winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, f'"{exe}" {args} --tray')
        self.refresh_settings()

    def shortcut(self):
        exe, args = (s.replace("'", "''") for s in self.launch_parts())
        script = ("$d=[Environment]::GetFolderPath('Desktop');"
                  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(\"$d\\BloxPatrol.lnk\");"
                  f"$s.TargetPath='{exe}';$s.Arguments='{args}';$s.Save()")
        encoded = base64.b64encode(script.encode("utf-16-le")).decode()
        r = subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", encoded],
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.ask("Desktop shortcut", message="Shortcut created." if r.returncode == 0 else "Windows could not create the shortcut.")

    # ----- tray -----
    def make_image(self):
        im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((2, 2, 62, 62), radius=16, fill=ACCENT)
        d.ellipse((15, 15, 49, 49), outline="white", width=6)
        d.line((21, 43, 43, 21), fill="white", width=6)
        return im

    def open_window(self, icon=None, item=None):
        self.root.after(0, lambda: (self.root.deiconify(), self.root.lift(), self.root.focus_force()))

    def quit(self, icon=None, item=None):
        def do_quit():
            if self.verify_password("Enter your password to exit."):
                self.stop_event.set()
                if self.icon:
                    self.icon.stop()
                self.root.destroy()
        self.root.after(0, do_quit)

    def run(self):
        self.build()
        menu = pystray.Menu(
            pystray.MenuItem("Open dashboard", self.open_window, default=True),
            pystray.MenuItem("Start monitoring", self.start_monitoring),
            pystray.MenuItem("Stop monitoring (password)", self.stop_monitoring),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit (password)", self.quit))
        self.icon = pystray.Icon(APP, self.make_image(), "BloxPatrol", menu)
        threading.Thread(target=self.icon.run, daemon=True).start()
        if "--tray" not in sys.argv:
            self.open_window()
        self.root.mainloop()

def main():
    global S
    if sys.platform == "win32":
        ctypes.windll.kernel32.CreateMutexW(None, False, APP)
        if ctypes.windll.kernel32.GetLastError() == 183:  # already running
            return
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        probe = tk.Tk()
        S = probe.winfo_fpixels("1i") / 96
        probe.destroy()
    Dashboard().run()

if __name__ == "__main__":
    main()
