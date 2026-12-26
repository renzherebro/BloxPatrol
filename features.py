"""Statistics, weekly calendar, notification choices, backup and restore."""
import base64, datetime as dt, json, os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog
import app, parental, schedules, Roblox_Game_Blocker as core
from app import BG, PANEL, ROW, LINE, FG, MUTED, ACCENT, HOVER, RED, FB, FH, px, label, button, rounded

HISTORY = core.APP_DIR / "history.json"
PREFS = core.APP_DIR / "notify.json"
KINDS = {"limit": "Daily Roblox limit reached", "game": "Game limit reached", "warning": "Approaching a limit",
         "schedule_start": "Play schedule started", "schedule_end": "Play schedule ended",
         "outside": "Roblox opened outside allowed hours", "extra": "Extra playtime granted"}
SHADES = [ROW, "#3b2d66", "#55409a", "#7250cf", ACCENT]

def read(path, empty):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return empty

def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)

def number(v, top):
    return type(v) is int and 0 <= v <= top

def check_backup(data):
    """Raise unless every part of a backup has the expected shape."""
    assert data["app"] == "BloxPatrol" and data["version"] == 1
    for g in data["games"]:
        assert g["id"].isdecimal() and all(i.isdecimal() for i in g["ids"]) and isinstance(g["name"], str)
        assert g["mode"] in ("block", "limit", "allow") and number(g["limit"], 1440)
    assert type(data["overall"]["on"]) is bool and number(data["overall"]["minutes"], 1440)
    assert type(data["schedule"]["on"]) is bool
    for s in data["schedule"]["schedules"]:
        assert isinstance(s["name"], str) and type(s["on"]) is bool and all(number(d, 6) for d in s["days"])
        assert number(s["start"], 1439) and number(s["end"], 1439)
        if s.get("date"):
            dt.date.fromisoformat(s["date"])
    assert all(k in KINDS and type(v) is bool for k, v in data["notify"].items())
    assert len(base64.b64decode(data["auth"]["salt"])) == 16 and len(base64.b64decode(data["auth"]["hash"])) == 32

class Features(parental.Parental):
    history = {}
    prefs = {}
    view, period, week, day = "Statistics", 7, 0, None
    was_allowed, told_outside = None, False

    # ----- history -----
    def load_usage(self):
        self.history, self.prefs = read(HISTORY, {}), read(PREFS, {})
        super().load_usage()

    def record(self):
        sec = self.usage.get("sec", {})
        if not sec:
            return
        self.history[self.usage["date"]] = {"total": sec.get("_total", 0), "games": {
            k: [self.title(k), v] for k, v in list(sec.items()) if k != "_total"}}
        for old in sorted(self.history)[:-366]:
            del self.history[old]
        write(HISTORY, self.history)

    def new_day(self):
        if self.usage.get("date") not in (None, dt.date.today().isoformat()):
            self.record()  # keep the finished day before it is cleared
        super().new_day()

    def save_usage(self):
        super().save_usage()
        self.record()

    def summary(self, dates):
        total, games = 0, {}
        for date in dates:
            entry = self.history.get(date.isoformat(), {})
            total += entry.get("total", 0)
            for key, (name, seconds) in entry.get("games", {}).items():
                name = self.names.get(key, name)
                games[name] = games.get(name, 0) + seconds
        return total, sorted(games.items(), key=lambda x: -x[1])

    def last(self, n):
        return [dt.date.today() - dt.timedelta(i) for i in range(n - 1, -1, -1)]

    # ----- notifications -----
    def notify(self, text, kind=None):
        if not kind:
            kind = "warning" if "remaining" in text else "limit" if text.startswith("Daily Roblox") else "game"
        if self.prefs.get(kind, True):
            super().notify(text)

    def enforce(self):
        ok = self.allowed()
        if self.plan and self.plan["on"] and self.was_allowed not in (None, ok):
            self.notify("Allowed play time has started." if ok else "Allowed play time has ended.",
                        "schedule_start" if ok else "schedule_end")
        self.was_allowed = ok
        if ok:
            self.told_outside = False
        elif (self.place or self.open) and not self.told_outside:
            self.told_outside = True
            self.notify("Roblox was detected outside allowed hours and will be closed.", "outside")
        super().enforce()

    def grant(self, key, minutes):
        done = super().grant(key, minutes)
        if done:
            self.notify(f"{minutes} extra minutes granted for today.", "extra")
        return done

    # ----- Activity Reports page -----
    def chips(self, options, current, choose):
        row = tk.Frame(self.body, bg=BG)
        row.pack(anchor="w", pady=(0, px(10)))
        for value, text in options:
            on = value == current
            button(row, text, lambda v=value: choose(v), ACCENT if on else ROW,
                   HOVER if on else LINE).pack(side="left", padx=(0, px(6)))

    def pick(self, **change):
        self.__dict__.update(change)
        self.fill()

    def activity(self):
        self.chips([("Statistics", "Statistics"), ("Calendar", "Weekly calendar")], self.view,
                   lambda v: self.pick(view=v))
        self.statistics() if self.view == "Statistics" else self.calendar()

    def breakdown(self, total, games):
        other = total - sum(s for _, s in games)
        rows = games[:8] + ([("Other games", sum(s for _, s in games[8:]))] if games[8:] else [])
        if other >= 60:
            rows.append(("Home screen or unidentified", other))
        for name, seconds in rows:
            c = self.card()
            label(c, f"{name[:44]}   {parental.hm(seconds)}", FB).pack(anchor="w")
            self.bar(c, seconds / max(total, 1), ACCENT)

    def statistics(self):
        self.chips([(1, "Today"), (7, "7 Days"), (30, "30 Days")], self.period, lambda v: self.pick(period=v))
        hm = parental.hm
        self.stat("Total playtime", "   |   ".join(
            f"{t}: {hm(self.summary(self.last(n))[0])}" for n, t in ((1, "Today"), (7, "7 days"), (30, "30 days"))))
        total, games = self.summary(self.last(self.period))
        first = dt.date.fromisoformat(min(self.history)) if self.history else dt.date.today()
        days = max(min(self.period, (dt.date.today() - first).days + 1), 1)
        self.stat(f"Daily average (over {days} day{'s' if days > 1 else ''} since records began)", hm(total / days))
        self.stat("Most played", games[0][0][:44] if games else "Nothing recorded")
        if self.period > 1:
            self.chart(self.last(self.period))
        self.breakdown(total, games)

    def chart(self, dates):
        c = self.card()
        label(c, "Daily playtime", fg=MUTED).pack(anchor="w")
        g = tk.Canvas(c, width=px(120), height=px(150), bg=ROW, highlightthickness=0)
        g.pack(fill="x")
        values = [self.history.get(d.isoformat(), {}).get("total", 0) for d in dates]
        top = max(values + [60])

        def draw(event=None):
            g.delete("all")
            slot, base = g.winfo_width() / len(dates), px(128)
            g.create_text(0, px(8), text=parental.hm(top), anchor="w", fill=MUTED)
            for i, (date, v) in enumerate(zip(dates, values)):
                x = i * slot
                if v:
                    g.create_rectangle(x + slot * .2, base - max(v / top * px(105), 2), x + slot * .8, base,
                                       fill=ACCENT, outline="")
                if len(dates) <= 7 or i % 5 == 4:
                    g.create_text(x + slot / 2, px(140), text=f"{date:%d}", fill=MUTED)

        g.bind("<Configure>", draw)

    def calendar(self):
        monday = dt.date.today() - dt.timedelta(dt.date.today().weekday()) + dt.timedelta(weeks=self.week)
        dates = [monday + dt.timedelta(i) for i in range(7)]
        chosen = self.day if self.day in dates else (dt.date.today() if self.week == 0 else monday)
        nav = tk.Frame(self.body, bg=BG)
        nav.pack(fill="x", pady=(0, px(10)))
        button(nav, "< Previous", lambda: self.pick(week=self.week - 1), ROW, LINE).pack(side="left")
        if self.week < 0:
            button(nav, "Next >", lambda: self.pick(week=self.week + 1), ROW, LINE).pack(side="right")
        label(nav, f"{monday:%d %b} – {dates[-1]:%d %b %Y}", FB).pack()
        g = tk.Canvas(self.body, width=px(120), height=px(90), bg=BG, highlightthickness=0, cursor="hand2")
        g.pack(fill="x", pady=(0, px(10)))

        totals = [self.history.get(d.isoformat(), {}).get("total", 0) for d in dates]

        def draw(event=None):
            g.delete("all")
            slot = g.winfo_width() / 7
            for i, date in enumerate(dates):
                total = totals[i]
                level = 0 if total < 60 else 1 + sum(total >= m * 60 for m in (30, 60, 120))
                rounded(g, i * slot + 3, 2, (i + 1) * slot - 3, px(86), px(12), fill=SHADES[level],
                        outline=FG if date == chosen else "")
                g.create_text((i + .5) * slot, px(45), fill=FG, justify="center",
                              text=f"{date:%a %d}\n\n{parental.hm(total) if total >= 60 else '–'}")

        g.bind("<Configure>", draw)
        g.bind("<Button-1>", lambda e: self.pick(day=dates[min(int(e.x / (g.winfo_width() / 7)), 6)]))
        total, games = self.summary([chosen])
        self.stat(f"{chosen:%A, %d %B}", parental.hm(total) if total else "No activity recorded")
        self.breakdown(total, games)

    # ----- settings: notifications and backup -----
    def settings_page(self):
        super().settings_page()
        label(self.body, "Notifications", FH).pack(anchor="w", pady=px(8))
        for kind, text in KINDS.items():
            c = self.card()
            on = self.prefs.get(kind, True)
            button(c, "On" if on else "Off", lambda k=kind: self.toggle_note(k),
                   ACCENT if on else LINE, HOVER).pack(side="right")
            label(c, text, FB).pack(anchor="w")
        label(self.body, "Backup and restore", FH).pack(anchor="w", pady=px(8))
        c = self.card()
        button(c, "Export Backup", self.export_backup).pack(side="left")
        button(c, "Import Backup", self.import_backup, PANEL, LINE).pack(side="left", padx=px(8))
        label(self.body, "Keep backups where the child can't open them.", fg=MUTED).pack(anchor="w")

    def toggle_note(self, kind):
        if self.verify_password("Enter your password to change notifications."):
            self.prefs[kind] = not self.prefs.get(kind, True)
            write(PREFS, self.prefs)
            self.fill()

    def backup_data(self):
        return {"app": "BloxPatrol", "version": 1, "games": self.games, "overall": self.overall,
                "schedule": self.plan, "notify": self.prefs, "auth": read(core.AUTH_FILE, {})}

    def export_backup(self):
        if not self.verify_password("Enter your password to export a backup."):
            return
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".bpbackup",
                                            initialfile=f"BloxPatrol-{dt.date.today()}.bpbackup")
        if path:
            try:
                write_to = Path(path)
                write_to.write_text(json.dumps(self.backup_data(), indent=1), encoding="utf-8")
                self.ask("Backup saved", message="Your settings were exported.")
            except OSError:
                self.ask("Backup failed", message="That location could not be written to.")

    def import_backup(self):
        if not self.verify_password("Enter your current password to restore a backup."):
            return
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("BloxPatrol backup", "*.bpbackup")])
        if not path:
            return
        try:
            assert Path(path).stat().st_size < 1_000_000
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            check_backup(data)
        except Exception:
            self.ask("Can't restore", message="That file is damaged or isn't a compatible BloxPatrol backup.")
            return
        v = self.ask("Restore backup?", [("Password used when this backup was made", True)],
                     f"Backup made: {str(data.get('created', 'unknown'))[:30]}. This overwrites your games, limits, schedules, notifications and password.", "Restore")
        if v is None:
            return
        salt = base64.b64decode(data["auth"]["salt"])
        if self.hash_password(v[0], salt) != base64.b64decode(data["auth"]["hash"]):
            self.ask("Not restored", message="That isn't the backup's password. Nothing was changed.")
            return
        try:
            self.restore(data)
        except ValueError:
            self.ask("Can't restore", message="That backup is damaged. Nothing was changed.")
            return
        self.ask("Restored", message="Your settings have been restored.")

    def restore(self, data):
        with self.lock:
            self.games, self.overall = data["games"], data["overall"]
            self.plan, self.prefs = data["schedule"], data["notify"]
            self.save_games()
            for path, value in ((parental.OVERALL, self.overall), (schedules.FILE, self.plan),
                                (PREFS, self.prefs), (core.AUTH_FILE, data["auth"])):
                write(path, value)
        self.fill()

    def launch_parts(self):
        exe, args = super().launch_parts()
        return exe, args and f'"{Path(__file__).resolve()}"'

def main():
    app.Dashboard = Features
    app.main()

if __name__ == "__main__":
    main()
