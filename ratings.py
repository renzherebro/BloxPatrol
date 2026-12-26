"""Age Rating Protection. Ratings are entered by the parent from the game's Roblox page."""
import datetime as dt, json, threading, time, urllib.request, webbrowser
from pathlib import Path
import tkinter as tk
import app, parental, features, suite, pro, cloud

LEVELS = ["Minimal", "Mild", "Moderate", "Content May Vary", "Restricted"]
RANK = {"Minimal": 1, "Mild": 2, "Moderate": 3, "Content May Vary": 3, "Restricted": 4}  # "may vary" can reach Moderate
LIBRARY, THUMBS = suite.ROOT / "ratings.json", suite.ROOT / "thumbs"
pro.PROFILE_FILES += ("age.json",)
features.KINDS["age"] = "Game blocked by age rating"

def valid_age(a):
    return (type(a["on"]) is bool and a["max"] in LEVELS and a["unknown"] in ("block", "allow")
            and all(k.isdecimal() and v in ("allow", "block") for k, v in a["over"].items()))

class Rated(cloud.Cloud):
    told, order, only, search = None, "Name", "All", ""

    def load_usage(self):
        self.library = features.read(LIBRARY, {})
        self.age = features.read(pro.here("age.json"), {"on": False, "max": "Moderate", "unknown": "allow", "over": {}})
        self.asked, self.images = getattr(self, "asked", {}), {}
        super().load_usage()

    # ----- game information (name, experience ID, icon), looked up once -----
    def lookup_info(self, place):
        def get(url):
            with urllib.request.urlopen(url, timeout=8) as r:
                return r.read()
        try:
            universe = json.loads(get(f"https://apis.roblox.com/universes/v1/places/{place}/universe"))["universeId"]
            info = {"universe": universe, "name": json.loads(get(f"https://games.roblox.com/v1/games?universeIds={universe}"))["data"][0]["name"]}
            icons = f"https://thumbnails.roblox.com/v1/games/icons?universeIds={universe}&size=150x150&format=Png"
            info["icon"] = json.loads(get(icons))["data"][0]["imageUrl"]
            THUMBS.mkdir(exist_ok=True)
            (THUMBS / f"{int(universe)}.png").write_bytes(get(info["icon"]))
        except Exception:
            return  # retried later; an unrated game follows the "unknown" rule meanwhile
        same = next((e for e in list(self.library.values()) if e.get("universe") == universe and e.get("rating")), {})
        entry = self.library.setdefault(place, {})
        entry.update(info)
        if same and not entry.get("rating"):
            entry.update(rating=same["rating"], checked=same["checked"])
        features.write(LIBRARY, self.library)

    def seen_game(self, place):
        entry = self.library.setdefault(place, {})
        if "icon" not in entry and time.time() - self.asked.get(place, 0) > 300:
            self.asked[place] = time.time()
            threading.Thread(target=self.lookup_info, args=(place,), daemon=True).start()

    def verdict(self, place):
        """(blocked, the rule that decided)"""
        forced = self.age["over"].get(place)
        if forced:
            return forced == "block", f"Always {forced} (parent override)"
        if not self.age["on"]:
            return False, "Age protection is off"
        rating = self.library.get(place, {}).get("rating")
        if not rating:
            return self.age["unknown"] == "block", "Not rated yet"
        over = RANK[rating] > RANK[self.age["max"]]
        return over, f"{rating} is {'above' if over else 'within'} {self.age['max']}"

    def enforce(self):
        if self.place:
            self.seen_game(self.place)
            blocked, why = self.verdict(self.place)
            if blocked:  # separate from time limits, so extra time cannot unlock it
                self.hit = True
                if self.told != self.place:
                    self.notify(f"Blocked {self.title(self.place)}: {why}.", "age")
            self.told = self.place if blocked else None
        super().enforce()

    # ----- changes (shared by the desktop page and the website) -----
    def set_age(self, **values):
        new = dict(self.age, **values)
        if not valid_age(new):
            return False
        self.age = new
        features.write(pro.here("age.json"), new)
        return True

    def set_rating(self, place, rating):
        if rating not in LEVELS + [""] or not str(place).isdecimal():
            return False
        entry = self.library.setdefault(place, {})
        if entry.get("rating") and entry["rating"] != rating:
            self.notify(f"Rating for {self.title(place)} changed from {entry['rating']} to {rating or 'unrated'}.", "age")
        for other in list(self.library.values()):  # every place in the same experience
            if other is entry or (entry.get("universe") and other.get("universe") == entry["universe"]):
                other.update(rating=rating, checked=f"{dt.date.today()}")
        features.write(LIBRARY, self.library)
        return True

    def set_override(self, place, value):
        over = {k: v for k, v in self.age["over"].items() if k != place}
        if value:
            over[place] = value
        return self.set_age(over=over)

    def rated_rows(self):
        places = set(self.library) | {i for g in self.games for i in g["ids"]}
        out = []
        for p in places:
            e, (blocked, why) = self.library.get(p, {}), self.verdict(p)
            out.append({"id": p, "name": self.title(p), "rating": e.get("rating", ""), "checked": e.get("checked", ""),
                        "icon": e.get("icon", ""), "universe": e.get("universe"), "blocked": blocked, "why": why})
        return sorted(out, key=lambda r: r["name"].lower())

    def remote_status(self):
        return dict(super().remote_status(), age=self.age, library=self.rated_rows()[:100])

    def action(self, q):
        kind = q.get("action")
        if kind not in ("age", "rating", "override"):
            return super().action(q)
        with self.lock:
            if kind == "age":
                ok = self.set_age(**{k: q[k] for k in ("on", "max", "unknown") if k in q})
            elif kind == "rating":
                ok = self.set_rating(q.get("id"), q.get("value"))
            else:
                ok = str(q.get("id")).isdecimal() and q.get("value") in ("allow", "block", "") and \
                     self.set_override(q["id"], q["value"])
        self.show(self.tab)
        return bool(ok), "Saved on the child's PC." if ok else "That could not be done."

    # ----- desktop page -----
    def protected(self, change, *args, **kw):
        if self.verify_password("Enter your password to change age protection."):
            with self.lock:
                change(*args, **kw)
            self.fill()

    def ask_rating(self, place):
        v = self.ask("Set rating", [("1 Minimal, 2 Mild, 3 Moderate, 4 Content May Vary, 5 Restricted, 0 unknown", False)],
                     "Copy the maturity label shown on the game's Roblox page.", "Save")
        if v and v[0].strip() in list("012345"):
            n = int(v[0])
            self.protected(self.set_rating, place, LEVELS[n - 1] if n else "")

    def ask_search(self):
        v = self.ask("Search", [("Name or Place ID", False, self.search)])
        if v is not None:
            self.pick(search=v[0].strip().lower())

    def ratings_page(self):
        a, app_ = self.age, app
        c = self.card()
        app.button(c, "Turn off" if a["on"] else "Turn on", lambda: self.protected(self.set_age, on=not a["on"])).pack(side="right")
        app.label(c, f"Protection is {'on' if a['on'] else 'off'}", app.FH).pack(anchor="w")
        app.label(c, "Ratings are entered by you, not fetched from Roblox.", fg=app.MUTED).pack(anchor="w")
        app.label(self.body, "Highest rating allowed", fg=app.MUTED).pack(anchor="w")
        self.chips([(x, x) for x in LEVELS if x != "Content May Vary"], a["max"], lambda v: self.protected(self.set_age, max=v))
        app.label(self.body, "Games with no rating", fg=app.MUTED).pack(anchor="w")
        self.chips([("block", "Block"), ("allow", "Allow")], a["unknown"], lambda v: self.protected(self.set_age, unknown=v))
        app.button(self.body, f"Search: {self.search or 'all'}", self.ask_search, app.ROW, app.LINE).pack(anchor="w")
        self.chips([(x, x) for x in ["All", "Unrated"] + LEVELS[:3] + LEVELS[4:]], self.only, lambda v: self.pick(only=v))
        self.chips([("Name", "Sort by name"), ("Rating", "Sort by rating")], self.order, lambda v: self.pick(order=v))
        rows = [r for r in self.rated_rows() if (self.search in r["name"].lower() or self.search in r["id"])
                and (self.only == "All" or (r["rating"] or "Unrated") == self.only)]
        if self.order == "Rating":
            rows.sort(key=lambda r: RANK.get(r["rating"], 0))
        if not rows:
            app.label(self.body, "No games detected yet.", fg=app.MUTED).pack(anchor="w")
        for r in rows[:40]:
            card = self.card()
            path = THUMBS / f"{r['universe']}.png"
            if path.exists():
                try:
                    self.images[r["id"]] = image = tk.PhotoImage(file=str(path)).subsample(3)
                    tk.Label(card, image=image, bg=app.ROW).pack(side="left", padx=(0, app.px(10)))
                except tk.TclError:
                    pass
            app.label(card, r["name"][:40], app.FB).pack(anchor="w")
            old = r["checked"] and (dt.date.today() - dt.date.fromisoformat(r["checked"])).days > 30
            app.label(card, f"ID {r['id']}  |  {r['rating'] or 'Unrated'}  {r['checked']}{'  (re-check)' if old else ''}",
                      fg=app.MUTED).pack(anchor="w")
            app.label(card, ("Blocked: " if r["blocked"] else "Allowed by age rules: ") + r["why"],
                      fg=app.RED if r["blocked"] else app.GREEN).pack(anchor="w")
            row = tk.Frame(card, bg=app.ROW)
            row.pack(anchor="w")
            p = r["id"]
            for text, cmd in (("Set rating", lambda p=p: self.ask_rating(p)),
                              ("Allow", lambda p=p: self.protected(self.set_override, p, "allow")),
                              ("Block", lambda p=p: self.protected(self.set_override, p, "block")),
                              ("Clear", lambda p=p: self.protected(self.set_override, p, "")),
                              ("Page", lambda p=p: webbrowser.open(f"https://www.roblox.com/games/{p}"))):
                app.button(row, text, cmd, app.PANEL, app.LINE).pack(side="left", padx=(0, app.px(4)))

    def check_full(self, data):
        super().check_full(data)
        assert all(valid_age(f["age.json"]) for f in data["files"].values() if "age.json" in f)

    def launch_parts(self):
        exe, args = super().launch_parts()
        return exe, args and f'"{Path(__file__).resolve()}"'

def main():
    app.Dashboard = Rated
    app.main()

if __name__ == "__main__":
    main()
