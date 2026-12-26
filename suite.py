"""Phase 1 of v2.0: child profiles and Study Mode, layered on features.py."""
import datetime as dt, json, shutil, time, types, uuid
from pathlib import Path
import tkinter as tk
import app, parental, schedules, features, Roblox_Game_Blocker as core
from app import BG, PANEL, ROW, LINE, MUTED, ACCENT, GREEN, RED, FB, FH, px, label, button

ROOT = core.APP_DIR
PROFILES, STUDY = ROOT / "profiles.json", ROOT / "study.json"
features.KINDS.update(study_start="Study Mode started", study_end="Study Mode ended")

def use_profile(pid):
    """Point every per-profile file at this profile's folder (Default stays where it was)."""
    folder = ROOT if pid == "default" else ROOT / "profiles" / pid
    folder.mkdir(parents=True, exist_ok=True)
    core.CONFIG_FILE = folder / "blocked_games.json"
    parental.USAGE, parental.OVERALL = folder / "usage.json", folder / "overall.json"
    schedules.FILE, features.HISTORY = folder / "schedule.json", folder / "history.json"

class Suite(features.Features):
    was_studying = None

    def __init__(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        self.profiles = features.read(PROFILES, {"active": "default", "list": [{"id": "default", "name": "Default"}]})
        self.study = features.read(STUDY, {"until": 0, "name": "", "periods": [], "skip": False})
        use_profile(self.profiles["active"])
        super().__init__()

    # ----- Study Mode (beats schedules, limits and extra time) -----
    def period_now(self):
        for p in self.study["periods"]:
            plan = types.SimpleNamespace(plan={"on": True, "schedules": [p]})
            if schedules.Schedules.allowed(plan):  # same day and overnight logic as play schedules
                return p["name"]

    def studying(self):
        """Name of the active Study Mode, or None."""
        period = self.period_now()
        if not period:
            self.study["skip"] = False
        if self.study["until"] > time.time():
            return self.study["name"]
        return None if self.study["skip"] else period

    def enforce(self):
        name = self.studying()
        if self.was_studying is not None and bool(name) != self.was_studying:
            self.notify("Study Mode started." if name else "Study Mode ended.", "study_start" if name else "study_end")
        self.was_studying = bool(name)
        if name and (self.place or self.open):
            self.kill()
            self.hit = self.open = False
        else:
            super().enforce()

    def save_study(self):
        features.write(STUDY, self.study)
        self.fill()

    def start_study(self, minutes):
        if not self.verify_password("Enter your password to start Study Mode."):
            return
        title, amount = "Study Mode", minutes
        v = self.ask("Start Study Mode", [("Name", False, "Homework"), ("Minutes", False, str(minutes or 45))], ok="Start")
        if v is None:
            return
        if not (v[1].strip().isdecimal() and 1 <= int(v[1]) <= 1440):
            self.ask("Not started", message="Enter minutes from 1 to 1440.")
            return
        self.study.update(until=time.time() + int(v[1]) * 60, name=v[0].strip() or title, skip=False)
        self.save_study()

    def end_study(self):
        if self.verify_password("Enter your password to end Study Mode early."):
            self.study.update(until=0, skip=self.period_now() is not None)
            self.save_study()

    def add_period(self):
        if not self.verify_password("Enter your password to change Study Mode.") or self.busy:
            return
        self.busy = True
        try:
            item = self.schedule_dialog(None)
        finally:
            self.busy = False
        if item:
            self.study["periods"].append(item)
            self.save_study()

    def delete_period(self, item):
        if self.verify_password(f"Enter your password to delete {item['name'][:30]}."):
            self.study["periods"].remove(item)
            self.save_study()

    # ----- profiles -----
    def profile_name(self):
        return next((p["name"] for p in self.profiles["list"] if p["id"] == self.profiles["active"]), "Default")

    def switch(self, pid):
        if not self.verify_password("Enter your password to switch profiles."):
            return
        self.do_switch(pid)
        self.fill()

    def do_switch(self, pid):
        with self.lock:
            self.save_usage()  # finish the old profile's records first
            use_profile(pid)
            self.games = self.load_games()
            self.load_usage()
            self.was_allowed = None
        self.profiles["active"] = pid
        features.write(PROFILES, self.profiles)

    def edit_profile(self, profile=None):
        if not self.verify_password("Enter your password to manage profiles."):
            return
        v = self.ask("Rename profile" if profile else "New profile",
                     [("Name", False, profile["name"] if profile else "")], ok="Save")
        if not v or not v[0].strip():
            return
        if profile:
            profile["name"] = v[0].strip()[:30]
        else:
            self.profiles["list"].append({"id": uuid.uuid4().hex, "name": v[0].strip()[:30]})
        features.write(PROFILES, self.profiles)
        self.fill()

    def delete_profile(self, profile):
        if self.verify_password(f"This permanently deletes {profile['name']}'s settings and history. Enter your password."):
            self.profiles["list"].remove(profile)
            features.write(PROFILES, self.profiles)
            shutil.rmtree(ROOT / "profiles" / profile["id"], ignore_errors=True)
            self.fill()

    # ----- pages -----
    def signature(self):
        left = int(max(self.study["until"] - time.time(), 0) // 60)
        return super().signature(), self.studying(), left

    def overview(self):
        name = self.studying()
        label(self.body, f"Profile: {self.profile_name()}" + (f"   |   Study Mode: {name}" if name else ""),
              fg=RED if name else MUTED).pack(anchor="w", pady=(0, px(8)))
        super().overview()

    def study_page(self):
        c, name = self.card(), self.studying()
        label(c, f"Active: {name}" if name else "Not active", FH, RED if name else ACCENT).pack(anchor="w")
        label(c, "Blocks Roblox for every profile, even with extra time.", fg=MUTED).pack(anchor="w")
        if name:
            left = self.study["until"] - time.time()
            label(c, f"{parental.hm(left + 59)} remaining" if left > 0 else "Recurring period in progress").pack(anchor="w")
            button(c, "End early", self.end_study).pack(anchor="w", pady=(px(8), 0))
        else:
            row = tk.Frame(c, bg=ROW)
            row.pack(anchor="w", pady=(px(8), 0))
            for text, minutes in (("30 min", 30), ("1 hour", 60), ("2 hours", 120), ("3 hours", 180), ("Custom", 0)):
                button(row, text, lambda m=minutes: self.start_study(m), PANEL, LINE).pack(side="left", padx=(0, px(6)))
        label(self.body, "Recurring periods", FH).pack(anchor="w", pady=px(8))
        button(self.body, "+ Add Study Period", self.add_period).pack(anchor="w", pady=(0, px(10)))
        for item in self.study["periods"]:
            c = self.card()
            button(c, "Delete", lambda x=item: self.delete_period(x), PANEL, LINE, RED).pack(side="right")
            button(c, "On" if item["on"] else "Off", lambda x=item: self.toggle_period(x),
                   ACCENT if item["on"] else LINE).pack(side="right", padx=px(8))
            label(c, item["name"][:30], FB).pack(anchor="w")
            label(c, f"{schedules.days_text(item['days'])}, {schedules.fmt(item['start'])} – {schedules.fmt(item['end'])}",
                  fg=MUTED).pack(anchor="w")

    def toggle_period(self, item):
        if self.verify_password("Enter your password to change Study Mode."):
            item["on"] = not item["on"]
            self.save_study()

    def settings_page(self):
        label(self.body, "Profiles", FH).pack(anchor="w", pady=(0, px(8)))
        for p in self.profiles["list"]:
            active = p["id"] == self.profiles["active"]
            folder = ROOT if p["id"] == "default" else ROOT / "profiles" / p["id"]
            usage = features.read(folder / "usage.json", {})
            today = usage.get("sec", {}).get("_total", 0) if usage.get("date") == dt.date.today().isoformat() else 0
            c = self.card()
            if not active:
                button(c, "Switch", lambda i=p["id"]: self.switch(i)).pack(side="right")
                if p["id"] != "default":
                    button(c, "Delete", lambda x=p: self.delete_profile(x), PANEL, LINE, RED).pack(side="right", padx=px(8))
            button(c, "Rename", lambda x=p: self.edit_profile(x), PANEL, LINE).pack(side="right", padx=px(8))
            label(c, p["name"], FB, GREEN if active else app.FG).pack(anchor="w")
            label(c, ("Active, " if active else "") + f"{parental.hm(today)} played today", fg=MUTED).pack(anchor="w")
        button(self.body, "+ New profile", self.edit_profile).pack(anchor="w", pady=(0, px(14)))
        super().settings_page()

    def launch_parts(self):
        exe, args = super().launch_parts()
        return exe, args and f'"{Path(__file__).resolve()}"'

def main():
    app.Dashboard = Suite
    app.main()

if __name__ == "__main__":
    main()
