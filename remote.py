"""Carries out requests from the parent's phone (cloud.py receives them)."""
import traceback, datetime as dt, hashlib, queue, time
from pathlib import Path
import app, parental, schedules, features, suite, pro, custom

digest = lambda t: hashlib.sha256(t.encode()).hexdigest()

class Remote(custom.Custom):
    def __init__(self):
        self.jobs = queue.Queue()
        super().__init__()

    # ----- actions (always run on the app's main thread) -----
    def remote_status(self):
        left = self.overall_limit() - self.used("_total") if self.overall["on"] else None
        schedule = "off" if not self.plan["on"] else "allowed now" if self.allowed() else "outside allowed hours"
        return {"running": bool(self.place or self.open), "game": self.title(self.place) if self.place else "no game detected",
                "today": self.used("_total"), "left": None if left is None else max(left, 0), "schedule": schedule,
                "study": self.studying(), "profile": self.profiles["active"], "profiles": self.profiles["list"],
                "games": self.games, "targets": [t[:2] for t in self.targets()],
                "month": [[f"{d:%a %d}", self.summary([d])[0]] for d in self.last(30)],
                "top": self.summary(self.last(7))[1][:6],
                "log": features.read(pro.NOTICES, [])[-10:][::-1]}

    def action(self, q):
        kind = q.get("action")
        if kind == "status":
            return True, ""
        minutes = q.get("minutes", q.get("limit", 0))
        if not features.number(minutes, 1440):
            return False, "Enter a whole number of minutes, up to 1440."
        game = next((g for g in self.games if g["id"] == q.get("id")), None)
        with self.lock:
            if kind == "study" and minutes:
                self.study.update(until=time.time() + minutes * 60, name="Study Mode", skip=False)
                features.write(suite.STUDY, self.study)
            elif kind == "endstudy":
                self.study.update(until=0, skip=self.period_now() is not None)
                features.write(suite.STUDY, self.study)
            elif kind == "overall":
                self.overall = {"on": minutes > 0, "minutes": minutes or self.overall["minutes"]}
                features.write(parental.OVERALL, self.overall)
                self.usage["warned"].pop("_overall", None)
            elif kind == "schedules" and (self.plan["on"] or self.plan["schedules"]):
                self.plan["on"] = not self.plan["on"]
                features.write(schedules.FILE, self.plan)
            elif kind == "game" and game and q.get("mode") in ("block", "allow", "limit"):
                if q["mode"] == "limit" and not minutes:
                    return False, "Enter the minutes first."
                game["mode"] = q["mode"]
                if q["mode"] == "limit":
                    game["limit"] = minutes
                self.save_games()
            elif kind == "add" and not game and str(q.get("id")).isdecimal():
                gid = str(q["id"])
                if self.game_for(gid):
                    return False, "That game is already listed."
                self.games.append({"id": gid, "ids": [gid], "mode": "block", "limit": 0,
                                   "name": str(q.get("name") or "Unnamed game")[:40]})
                self.save_games()
            elif kind not in ("grant", "profile"):
                return False, "That could not be done."
        if kind == "grant" and not (minutes and self.grant(q.get("key"), minutes)):
            return False, "Choose a limit and the minutes first."
        if kind == "profile":
            if q.get("id") not in [p["id"] for p in self.profiles["list"]]:
                return False, "Unknown profile."
            self.do_switch(q["id"])
        try:
            self.show(self.tab)
        except Exception:  # the change is already saved; only the desktop redraw failed
            self.log_error()
        return True, "Done on the child's PC."

    def log_error(self):
        with open(suite.ROOT / "remote_error.log", "a", encoding="utf-8") as f:
            f.write(f"--- {dt.datetime.now()}\n{traceback.format_exc()}")

    def pump(self):
        while not self.jobs.empty():
            q, reply = self.jobs.get()
            if time.time() > reply["deadline"]:
                continue
            try:
                ok, message = self.action(q)
                reply.update(ok=ok, message=message, data=self.remote_status())
            except Exception as e:
                self.log_error()
                reply.update(ok=False, message=f"The PC could not complete that ({type(e).__name__}). "
                                               "See remote_error.log on the child's PC.")
            reply["done"].set()
    def poll(self):
        self.pump()
        self.root.after(300, self.poll)

    def run(self):
        self.root.after(300, self.poll)
        super().run()

    def launch_parts(self):
        exe, args = super().launch_parts()
        return exe, args and f'"{Path(__file__).resolve()}"'

def main():
    app.Dashboard = Remote
    app.main()

if __name__ == "__main__":
    main()
