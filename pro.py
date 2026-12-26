"""Lock, categories, notification history, comparisons, weekly reports, full backup."""
import datetime as dt, json, re, time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog
from PIL import Image, ImageDraw, ImageFont
import app, parental, schedules, features, suite, Roblox_Game_Blocker as core
from app import BG, PANEL, ROW, LINE, MUTED, ACCENT, HOVER, RED, FB, FH, px, label, button

ROOT, hm, read, write = suite.ROOT, parental.hm, features.read, features.write
SETTINGS, NOTICES = ROOT / "app_settings.json", ROOT / "notices.json"
PROFILE_FILES = ("blocked_games.json", "overall.json", "schedule.json", "categories.json")
features.KINDS.update(started="Roblox started", stopped="Roblox stopped", detected="A game was detected")

def here(name):
    return core.CONFIG_FILE.parent / name

class Pro(suite.Suite):
    locked, touched, last_place, was_open, viewing, game = False, 0, None, None, None, None
    settings = {"lock": 0, "warn": [10, 5, 1], "sound": True}

    def load_usage(self):
        self.settings = read(SETTINGS, dict(Pro.settings))
        self.categories = read(here("categories.json"), [])
        self.reports = read(here("reports.json"), {})
        super().load_usage()

    # ----- categories: a game is in at most one; the strictest rule applies -----
    def category(self, key):
        return next((c for c in self.categories if key in c["ids"]), None)

    def used(self, key):
        if key.startswith("cat:"):
            c = next((c for c in self.categories if "cat:" + c["name"] == key), None)
            return sum(super(Pro, self).used(i) for i in c["ids"]) if c else 0
        return super().used(key)

    def category_blocks(self, g):
        c = g and self.category(g["id"])
        return bool(c) and (c["rule"] == "block" or
                            (c["rule"] == "limit" and self.used("cat:" + c["name"]) >= c["limit"] * 60))

    def count(self, seconds):
        super().count(seconds)
        g = self.game_for(self.place) if self.place else None
        c = g and self.category(g["id"])
        if c and c["rule"] == "limit":
            self.warn("cat:" + c["name"], c["name"] + " category", c["limit"] * 60)

    def enforce(self):
        running = bool(self.place or self.open)
        if self.was_open is not None and running != self.was_open:
            self.notify("Roblox started." if running else "Roblox stopped.", "started" if running else "stopped")
        if self.place and self.place != self.last_place:
            self.notify(f"Game detected: {self.title(self.place)}", "detected")
        self.was_open, self.last_place = running, self.place
        if self.place and self.category_blocks(self.game_for(self.place)):
            self.hit = True
        super().enforce()

    # ----- notifications -----
    def warn(self, key, name, limit):
        left = limit - self.used("_total" if key == "_overall" else key)
        done = self.usage["warned"].setdefault(key, [])
        steps = [m * 60 for m in self.settings["warn"]] + [0]
        due = [t for t in steps if left <= t and t not in done and (t == 0 or limit > t)]
        if due:
            done.extend(due)
            t = min(due)
            self.notify(f"{name}: " + (f"{t // 60} min remaining." if t else "time limit reached."))

    def notify(self, text, kind=None):
        kind = kind or ("warning" if "remaining" in text else "limit" if text.startswith("Daily Roblox") else "game")
        events = self.usage.setdefault("events", {})
        if kind in ("limit", "game", "outside"):
            name = "outside" if kind == "outside" else "limits"
            events[name] = events.get(name, 0) + 1
        if not self.prefs.get(kind, True):
            return
        log = read(NOTICES, [])[-99:] + [[f"{dt.datetime.now():%d %b %H:%M}", text]]
        write(NOTICES, log)
        if self.settings["sound"]:
            super().notify(text, kind)
        elif self.icon:
            self.icon.notify(text, "BloxPatrol")

    def record(self):
        super().record()
        day = self.history.get(self.usage.get("date"))
        if day:
            day["events"] = dict(self.usage.get("events", {}), extra=sum(self.usage.get("extra", {}).values()))
            write(features.HISTORY, self.history)

    # ----- dashboard lock -----
    def lock_now(self):
        self.locked = True
        self.show(self.tab)

    def unlock(self):
        if self.verify_password("Enter your password to unlock the dashboard."):
            self.locked, self.touched = False, time.time()
            self.show(self.tab)

    def build(self):
        self.locked, self.touched = bool(self.settings["lock"]), time.time()
        for event in ("<Motion>", "<Button>", "<Key>"):
            self.root.bind_all(event, lambda e: setattr(self, "touched", time.time()), add="+")
        super().build()

    def tick(self):
        super().tick()
        minutes = self.settings["lock"]
        if minutes and not self.locked and time.time() - self.touched > minutes * 60:
            self.lock_now()
        self.weekly()

    def show(self, name):
        if not self.locked:
            return super().show(name)
        self.tab, self.seen = name, self.signature()
        for child in self.body.winfo_children():
            child.destroy()
        label(self.body, "Dashboard locked", FH).pack(anchor="w", pady=px(10))
        label(self.body, "Monitoring is still running.", fg=MUTED).pack(anchor="w", pady=(0, px(10)))
        button(self.body, "Unlock", self.unlock).pack(anchor="w")

    # ----- category page section -----
    def management(self):
        super().management()
        label(self.body, "Categories", FH).pack(anchor="w", pady=px(8))
        label(self.body, "A blocked game or category always wins. Game, category and overall limits each apply separately.",
              fg=MUTED, wraplength=px(560), justify="left").pack(anchor="w", pady=(0, px(8)))
        button(self.body, "+ New category", self.edit_category).pack(anchor="w", pady=(0, px(10)))
        for c in self.categories:
            card = self.card()
            button(card, "Delete", lambda c=c: self.delete_category(c), PANEL, LINE, RED).pack(side="right")
            button(card, "Edit", lambda c=c: self.edit_category(c), PANEL, LINE).pack(side="right", padx=px(8))
            rule = {"none": "No rule", "block": "Blocked"}.get(c["rule"], f"{c['limit']} min shared a day")
            names = ", ".join(g["name"] for g in self.games if g["id"] in c["ids"]) or "No games"
            label(card, f"{c['name']}  ({rule})", FB).pack(anchor="w")
            label(card, names[:70], fg=MUTED).pack(anchor="w")

    def edit_category(self, old=None):
        if not self.verify_password("Enter your password to change categories."):
            return
        numbered = ", ".join(f"{i}={g['name'][:16]}" for i, g in enumerate(self.games, 1))
        inside = ",".join(str(i) for i, g in enumerate(self.games, 1) if old and g["id"] in old["ids"])
        start = {"block": "block", "none": ""}.get(old["rule"], str(old["limit"])) if old else ""
        v = self.ask("Category", [("Name", False, old["name"] if old else ""), ("Game numbers, e.g. 1,3", False, inside),
                                  ("Rule: empty, block, or minutes a day", False, start)], numbered or "Add games first.", "Save")
        if not v or not v[0].strip():
            return
        name, rule = v[0].strip()[:30], v[2].strip().lower()
        picks = [int(n) for n in re.findall(r"\d+", v[1])]
        limit = int(rule) if rule.isdecimal() else 0
        if (rule not in ("", "block") and not 1 <= limit <= 1440) or any(not 1 <= n <= len(self.games) for n in picks) \
                or any(c["name"] == name and c is not old for c in self.categories):
            self.ask("Not saved", message="Check the game numbers and rule, and use a unique name.")
            return
        ids = [self.games[n - 1]["id"] for n in picks]
        with self.lock:
            for c in self.categories:
                c["ids"] = [i for i in c["ids"] if i not in ids]  # moving a game
            new = {"name": name, "ids": ids, "limit": limit, "rule": "limit" if limit else rule or "none"}
            if old:
                self.categories[self.categories.index(old)] = new
            else:
                self.categories.append(new)
            write(here("categories.json"), self.categories)
        self.fill()

    def delete_category(self, c):
        if self.verify_password(f"Delete the category {c['name']}? Games stay. Enter your password."):
            self.categories.remove(c)
            write(here("categories.json"), self.categories)
            self.fill()

    # ----- settings -----
    def settings_page(self):
        c = self.card()
        button(c, "Lock now", self.lock_now).pack(side="right")
        button(c, "Change", self.edit_settings, PANEL, LINE).pack(side="right", padx=px(8))
        s = self.settings
        label(c, "Lock, warnings and sound", FB).pack(anchor="w")
        label(c, f"Auto-lock: {s['lock'] or 'off'} min, warnings at {', '.join(map(str, s['warn']))} min, "
                 f"sound {'on' if s['sound'] else 'off'}", fg=MUTED).pack(anchor="w")
        super().settings_page()

    def edit_settings(self):
        if not self.verify_password("Enter your password to change these settings."):
            return
        s = self.settings
        v = self.ask("Settings", [("Auto-lock after minutes (0 = off)", False, str(s["lock"])),
                                  ("Warn at minutes left", False, ",".join(map(str, s["warn"]))),
                                  ("Sound (on or off)", False, "on" if s["sound"] else "off")], ok="Save")
        if v and v[0].strip().isdecimal():
            warns = sorted({int(n) for n in re.findall(r"\d+", v[1]) if 0 < int(n) <= 120}, reverse=True)
            self.settings = {"lock": min(int(v[0]), 240), "warn": warns or [5], "sound": v[2].strip().lower() != "off"}
            write(SETTINGS, self.settings)
            self.fill()

    # ----- activity: profile filter, comparisons, reports, notification log -----
    def activity(self):
        self.chips([("Statistics", "Statistics"), ("Calendar", "Calendar"), ("Reports", "Weekly reports"),
                    ("Log", "Notifications")], self.view, lambda v: self.pick(view=v))
        if self.view == "Reports":
            return self.reports_view()
        if self.view == "Log":
            for when, text in reversed(read(NOTICES, [])[-30:]):
                self.stat(when, text[:70])
            return
        active = self.profiles["active"]
        shown = self.viewing or active
        if len(self.profiles["list"]) > 1:
            self.chips([(p["id"], p["name"]) for p in self.profiles["list"]], shown, lambda i: self.pick(viewing=i))
        with self.lock:  # the monitor must not save while another profile's history is loaded
            own = self.history
            if shown != active:
                folder = ROOT if shown == "default" else ROOT / "profiles" / shown
                self.history = read(folder / "history.json", {})
            try:
                if self.view == "Calendar":
                    self.calendar()
                else:
                    self.statistics()
                    self.comparisons()
            finally:
                self.history = own

    def comparisons(self):
        today = dt.date.today()
        monday, first = today - dt.timedelta(today.weekday()), today.replace(day=1)
        before = (first - dt.timedelta(1)).replace(day=1)
        span = lambda a, b: self.summary([a + dt.timedelta(i) for i in range((b - a).days)])[0]
        tomorrow = today + dt.timedelta(1)
        self.stat("This week / last week", f"{hm(span(monday, tomorrow))} / {hm(span(monday - dt.timedelta(7), monday))}")
        self.stat("This month / last month", f"{hm(span(first, tomorrow))} / {hm(span(before, first))}")
        days = {d: e["total"] for d, e in self.history.items() if e.get("total")}
        if days:
            top, low = max(days, key=days.get), min(days, key=days.get)
            self.stat("Highest and lowest recorded days", f"{top}: {hm(days[top])}   {low}: {hm(days[low])}")
        months = {}
        for d, total in days.items():
            months[d[:7]] = months.get(d[:7], 0) + total
        if months:
            c = self.card()
            label(c, "Monthly trend", fg=MUTED).pack(anchor="w")
            for month in sorted(months)[-6:]:
                label(c, f"{month}   {hm(months[month])}").pack(anchor="w")
                self.bar(c, months[month] / max(months.values()), ACCENT)
        games = self.summary([dt.date.fromisoformat(d) for d in self.history])[1]
        self.stat("Games played since records began", str(len(games)))
        if games:
            names = [n for n, _ in games[:4]]
            self.chips([(n, n[:14]) for n in names], self.game, lambda n: self.pick(game=n))
            if self.game in names:
                self.stat(self.game[:44], "   |   ".join(
                    f"{t}: {hm(dict(self.summary(self.last(n))[1]).get(self.game, 0))}"
                    for n, t in ((1, "Today"), (7, "7 days"), (30, "30 days"))))

    def report(self, monday):
        dates = [monday + dt.timedelta(i) for i in range(7)]
        passed = [d for d in dates if d <= dt.date.today()]
        total, games = self.summary(passed)
        entries = [self.history.get(d.isoformat(), {}) for d in dates]
        count = lambda k: sum(e.get("events", {}).get(k, 0) for e in entries)
        lines = [f"Period: {dates[0]:%d %b} to {dates[-1]:%d %b %Y}", f"Generated: {dt.date.today():%d %b %Y}",
                 f"Total playtime: {hm(total)}", f"Daily average: {hm(total / len(passed))}",
                 f"Most played: {games[0][0] if games else 'none'}",
                 f"Least played: {games[-1][0] if games else 'none'}",
                 f"Limits reached: {count('limits')}", f"Blocked outside schedule: {count('outside')}",
                 f"Extra time granted: {hm(count('extra'))}"]
        return {"lines": lines, "days": [e.get("total", 0) for e in entries]}

    def make_report(self, monday):
        self.reports[monday.isoformat()] = self.report(monday)
        write(here("reports.json"), self.reports)

    def weekly(self):
        today = dt.date.today()
        last = today - dt.timedelta(today.weekday() + 7)
        if last.isoformat() not in self.reports and any(
                (last + dt.timedelta(i)).isoformat() in self.history for i in range(7)):
            with self.lock:
                self.make_report(last)

    def reports_view(self):
        def now():
            self.make_report(dt.date.today() - dt.timedelta(dt.date.today().weekday()))
            self.fill()
        button(self.body, "Generate this week's report", now).pack(anchor="w", pady=(0, px(10)))
        for key in sorted(self.reports, reverse=True)[:8]:
            r, c = self.reports[key], self.card()
            button(c, "Export PDF", lambda k=key: self.export_pdf(k), PANEL, LINE).pack(anchor="e")
            for line in r["lines"]:
                label(c, line[:70]).pack(anchor="w")
            for i, seconds in enumerate(r["days"]):
                label(c, f"{schedules.DAYS[i][:3]}  {hm(seconds)}", fg=MUTED).pack(anchor="w")
                self.bar(c, seconds / max(max(r["days"]), 1), ACCENT)

    def pdf(self, key, path):
        def font(size):
            try:
                return ImageFont.truetype("segoeui.ttf", size)
            except OSError:
                return ImageFont.load_default()
        r = self.reports[key]
        page = Image.new("RGB", (1240, 1754), "white")
        d = ImageDraw.Draw(page)
        d.text((90, 80), f"BloxPatrol weekly report: {self.profile_name()}", font=font(44), fill="#222")
        for i, line in enumerate(r["lines"]):
            d.text((90, 190 + i * 52), line, font=font(30), fill="#222")
        for i, seconds in enumerate(r["days"]):
            y = 720 + i * 80
            d.text((90, y), schedules.DAYS[i][:3], font=font(28), fill="#222")
            d.rectangle((200, y, 200 + int(750 * seconds / max(max(r["days"]), 1)), y + 36), fill=ACCENT)
            d.text((980, y), hm(seconds), font=font(28), fill="#222")
        page.save(path, "PDF", resolution=150)

    def export_pdf(self, key):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".pdf",
                                            initialfile=f"BloxPatrol-week-{key}.pdf")
        if path:
            try:
                self.pdf(key, path)
                self.ask("Report saved", message="The PDF was exported.")
            except OSError:
                self.ask("Export failed", message="That location could not be written to.")

    # ----- full backup: every profile -----
    def backup_data(self):
        data = super().backup_data()
        files = {}
        for p in self.profiles["list"]:
            folder = ROOT if p["id"] == "default" else ROOT / "profiles" / p["id"]
            files[p["id"]] = {n: read(folder / n, None) for n in PROFILE_FILES if (folder / n).exists()}
        data.update(created=f"{dt.datetime.now():%d %b %Y %H:%M}", profiles=self.profiles, study=self.study,
                    settings=self.settings, files=files)
        return data

    def check_full(self, data):
        ids = [p["id"] for p in data["profiles"]["list"]]
        assert "default" in ids and data["profiles"]["active"] in ids and set(data["files"]) <= set(ids)
        assert all(i == "default" or re.fullmatch(r"[0-9a-f]{32}", i) for i in ids)
        assert all(isinstance(p["name"], str) for p in data["profiles"]["list"])
        for files in data["files"].values():
            assert set(files) <= set(PROFILE_FILES)
            features.check_backup(dict(data, games=files.get("blocked_games.json", []),
                                       overall=files.get("overall.json", data["overall"]),
                                       schedule=files.get("schedule.json", data["schedule"])))
            for c in files.get("categories.json", []):
                assert isinstance(c["name"], str) and c["rule"] in ("none", "block", "limit")
                assert features.number(c["limit"], 1440) and all(i.isdecimal() for i in c["ids"])
        study, s = data["study"], data["settings"]
        features.check_backup(dict(data, schedule={"on": True, "schedules": study["periods"]}))
        assert isinstance(study["until"], (int, float)) and isinstance(study["name"], str)
        assert features.number(s["lock"], 240) and all(features.number(n, 120) for n in s["warn"])
        assert type(s["sound"]) is bool

    def restore(self, data):
        if "files" not in data:  # older single-profile backup
            return super().restore(data)
        try:
            self.check_full(data)
        except Exception:
            raise ValueError("damaged backup")
        with self.lock:
            for pid, files in data["files"].items():
                folder = ROOT if pid == "default" else ROOT / "profiles" / pid
                folder.mkdir(parents=True, exist_ok=True)
                for name, value in files.items():
                    write(folder / name, value)
            self.profiles, self.study, self.prefs = data["profiles"], data["study"], data["notify"]
            for path, value in ((suite.PROFILES, self.profiles), (suite.STUDY, self.study), (SETTINGS, data["settings"]),
                                (features.PREFS, self.prefs), (core.AUTH_FILE, data["auth"])):
                write(path, value)
            suite.use_profile(self.profiles["active"])
            self.games = self.load_games()
            self.load_usage()
        self.fill()

    def launch_parts(self):
        exe, args = super().launch_parts()
        return exe, args and f'"{Path(__file__).resolve()}"'

def main():
    app.Dashboard = Pro
    app.main()

if __name__ == "__main__":
    main()
