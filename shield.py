"""Tamper Protection: restart within seconds, and keep data where a standard user can't delete it."""
import base64, os, re, subprocess, sys, time
from pathlib import Path

HOME = Path(r"C:\ProgramData\BloxPatrol")  # fixed on purpose: a child can change environment variables
DATA = HOME / "RobloxGameBlocker"
CHILD_APPDATA = os.environ.get("APPDATA", "")
if DATA.exists():
    os.environ["APPDATA"] = str(HOME)  # must happen before the other modules are imported

_replace = os.replace

def replace(src, dst):
    """The protected folder forbids deleting, so fall back to writing in place."""
    try:
        _replace(src, dst)
    except PermissionError:
        Path(dst).write_bytes(Path(src).read_bytes())

os.replace = replace

import app, features, pro, ratings
from version import VERSION

q = lambda s: "'" + str(s).replace("'", "''") + "'"

INSTALL = r"""$ErrorActionPreference='Stop'
try {
$dir="C:\Program Files\BloxPatrol"; $home_='C:\ProgramData\BloxPatrol'; $data="$home_\RobloxGameBlocker"
'BloxPatrol Guard','BloxPatrol App' | % { Stop-ScheduledTask $_ -EA 0 }
Stop-Process -Name BloxPatrol -Force -EA 0; Start-Sleep 2
New-Item -ItemType Directory -Force $dir,$data | Out-Null
Copy-Item -LiteralPath $exe "$dir\BloxPatrol.exe" -Force
if (-not (Test-Path "$data\auth.json")) { Copy-Item "$old\*" $data -Recurse -Force }
icacls $data /inheritance:r /grant '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "${user}:(OI)(CI)(RX,W)" '*S-1-3-4:(OI)(CI)(RX,W)' | Out-Null
icacls "$data\*" /reset /T | Out-Null
@"
while (`$true) {
  foreach (`$e in Get-Process explorer -IncludeUserName -EA 0 | ? { `$_.UserName -eq '$($user.Replace("'","''"))' }) {
    if (-not (Get-Process BloxPatrol -EA 0 | ? SessionId -eq `$e.SessionId)) { Start-ScheduledTask 'BloxPatrol App'; Start-Sleep 5 }
  }
  Start-Sleep 2
}
"@ | Set-Content "$dir\guard.ps1" -Encoding UTF8
$s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask 'BloxPatrol App' -Force -Settings $s -Action (New-ScheduledTaskAction -Execute "$dir\BloxPatrol.exe" -Argument '--tray') -Principal (New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive) | Out-Null
Register-ScheduledTask 'BloxPatrol Guard' -Force -Settings $s -Trigger @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -AtLogOn)) -Action (New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$dir\guard.ps1`"") -Principal (New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest) | Out-Null
Start-ScheduledTask 'BloxPatrol Guard'
Set-Content "$dir\version.txt" $ver
@'
[Net.ServicePointManager]::SecurityProtocol='Tls12'
$dir='C:\Program Files\BloxPatrol'
$r=Invoke-RestMethod 'https://api.github.com/repos/renzherebro/BloxPatrol/releases/latest' -Headers @{'User-Agent'='BloxPatrol'}
$a=$r.assets | ? name -eq 'BloxPatrol.exe'
$v=$r.tag_name.TrimStart('v')
if(-not $a.digest -or [version]$v -le [version](Get-Content "$dir\version.txt")){return}
Invoke-WebRequest $a.browser_download_url -OutFile "$dir\new.exe" -UseBasicParsing
if(('sha256:'+(Get-FileHash "$dir\new.exe").Hash) -ne $a.digest){Remove-Item "$dir\new.exe";return}
Remove-Item "$dir\old.exe" -EA 0
Rename-Item "$dir\BloxPatrol.exe" 'old.exe'
Move-Item "$dir\new.exe" "$dir\BloxPatrol.exe"
Set-Content "$dir\version.txt" $v
Stop-Process -Name BloxPatrol -Force -EA 0
'@ | Set-Content "$dir\update.ps1" -Encoding UTF8
Register-ScheduledTask 'BloxPatrol Update' -Force -Trigger (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 10)) -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries) -Action (New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$dir\update.ps1`"") -Principal (New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest) | Out-Null
Write-Host 'Tamper Protection is on.'
} catch { Write-Host "FAILED: $_" -ForegroundColor Red }
Read-Host 'Press Enter to close'
"""

REMOVE = r"""$ErrorActionPreference='Stop'
try {
'BloxPatrol Update','BloxPatrol Guard','BloxPatrol App' | % { Stop-ScheduledTask $_ -EA 0; Unregister-ScheduledTask $_ -Confirm:$false -EA 0 }
Stop-Process -Name BloxPatrol -Force -EA 0; Start-Sleep 2
New-Item -ItemType Directory -Force $old | Out-Null
Copy-Item 'C:\ProgramData\BloxPatrol\RobloxGameBlocker\*' $old -Recurse -Force
Remove-Item 'C:\ProgramData\BloxPatrol','C:\Program Files\BloxPatrol' -Recurse -Force
Write-Host 'Tamper Protection is off. Open BloxPatrol again.'
} catch { Write-Host "FAILED: $_" -ForegroundColor Red }
Read-Host 'Press Enter to close'
"""

def same_name(name):
    """'[FREE] Blox Fruits' and 'Blox Fruits' are the same game."""
    return re.sub(r"\W+", "", re.sub(r"\[.*?\]|【.*?】", "", name)).lower() or name.strip().lower()

class Shielded(ratings.Rated):
    # ----- one row per game on the age rating lists -----
    def rated_rows(self):
        groups = []
        for row in super().rated_rows():
            keys = {same_name(row["name"])} | ({row["universe"]} if row["universe"] else set())
            match = [g for g in groups if g["keys"] & keys]
            merged = {"keys": keys, "rows": [row]}
            for g in match:  # join everything that shares a name or experience ID
                merged["keys"] |= g["keys"]
                merged["rows"] += g["rows"]
                groups.remove(g)
            groups.append(merged)
        out = []
        for g in groups:
            rows = g["rows"]
            row = dict(next((r for r in rows if r["blocked"]), rows[0]), ids=[r["id"] for r in rows])
            row["name"] = min((r["name"] for r in rows), key=len)
            row["rating"] = max((r["rating"] for r in rows), key=lambda x: ratings.RANK.get(x, 0))
            for field in ("icon", "universe", "checked"):
                row[field] = next((r[field] for r in rows if r[field]), row[field])
            out.append(row)
        return sorted(out, key=lambda r: r["name"].lower())

    def same_game(self, place):
        return next((r["ids"] for r in self.rated_rows() if place in r["ids"]), [place])

    def set_rating(self, place, rating):
        parent = super()
        return all([parent.set_rating(i, rating) for i in self.same_game(place)])

    def set_override(self, place, value):
        ids = self.same_game(place)
        over = {k: v for k, v in self.age["over"].items() if k not in ids}
        if value:
            over.update({i: value for i in ids})
        return self.set_age(over=over)

    # ----- games played, each with a block button -----
    def recently_played(self, days=7, order="secs", top=20):
        rows = {}
        for date in self.last(days):
            for key, (name, seconds) in self.history.get(date.isoformat(), {}).get("games", {}).items():
                shown = self.title(key) if key in self.names or self.game_for(key) else name
                row = rows.setdefault(same_name(shown), {"name": shown, "secs": 0, "ids": [], "last": 0})
                row["name"] = min(row["name"], shown, key=len)
                row["secs"] += seconds  # areas of one experience share a row
                row["last"] = max(row["last"], self.recent.get(key, time.mktime(date.timetuple())))
                game = self.game_for(key)
                row["ids"] += [i for i in (game["ids"] if game else [key]) if i not in row["ids"]]
        for row in rows.values():
            games = [self.game_for(i) for i in row["ids"]]
            row.update(id=row["ids"][0], listed=any(games), blocked=all(g and g["mode"] == "block" for g in games))
        return sorted(rows.values(), key=lambda r: -r[order])[:top]

    def set_played(self, row, block):
        with self.lock:
            games = [g for g in self.games if set(g["ids"]) & set(row["ids"])]
            if not games:
                games = [{"id": row["ids"][0], "ids": [], "name": row["name"][:40], "mode": "block", "limit": 0}]
                self.games += games
            games[0]["ids"] += [i for i in row["ids"] if not self.game_for(i) and i not in games[0]["ids"]]
            for game in games:
                game["mode"] = "block" if block else "limit" if game["limit"] else "allow"
            self.save_games()

    def toggle_played(self, row):
        verb = "unblock" if row["blocked"] else "block"
        if self.verify_password(f"Enter your password to {verb} {row['name'][:30]}."):
            self.set_played(row, not row["blocked"])
            self.fill()

    def action(self, q):  # the website's Block buttons cover every area too
        kind = q.get("action")
        if kind == "add" or (kind == "game" and q.get("mode") in ("block", "allow")):
            raw = str(q.get("id", "")).strip()
            link = re.search(r"games/(\d+)", raw)  # a pasted Roblox link works too
            place = link[1] if link else raw
            if not place.isdecimal():  # a game name: find it among games already played
                wanted = same_name(raw or str(q.get("name") or "")) if (raw or q.get("name")) else ""
                known = self.recently_played(days=30, top=100)
                found = [r for r in known if wanted and same_name(r["name"]) == wanted] or \
                        [r for r in known if len(wanted) > 2 and wanted in same_name(r["name"])]
                if len(found) != 1:
                    return False, "That game isn't in the last 30 days of play. Paste its Roblox link in the Place ID box."
                place = found[0]["id"]
            row = next((r for r in self.recently_played() if place in r["ids"]), None)
            game = self.game_for(place) or next((g for g in self.games if g["id"] == place), None)
            if not row and (kind == "add" or game):
                ids = game["ids"] if game else [place]
                typed = str(q.get("name") or "").strip()
                row = {"id": ids[0], "ids": ids, "name": typed or self.title(place)}
            if row:
                self.set_played(row, kind == "add" or q["mode"] == "block")
                try:
                    self.show(self.tab)
                except Exception:  # already saved; only the desktop redraw failed
                    self.log_error()
                return True, "Saved on the child's PC."
        ok, message = super().action(q)
        if not ok:  # record what was refused, so it can be traced
            with open(ratings.suite.ROOT / "remote_error.log", "a", encoding="utf-8") as f:
                f.write(f"--- refused: action={kind!r} id={q.get('id')!r} mode={q.get('mode')!r}: {message}\n")
        return ok, message

    def join_areas(self):
        """A new area of a listed experience (same experience ID) gets the same rules."""
        place = self.place
        universe = place and not self.game_for(place) and self.library.get(place, {}).get("universe")
        if universe:
            for game in self.games:
                if any(self.library.get(i, {}).get("universe") == universe for i in game["ids"]):
                    game["ids"].append(place)
                    self.save_games()
                    return

    def enforce(self):
        self.join_areas()
        super().enforce()

    # ----- the six most recently played, on Game Management -----
    def load_usage(self):
        self.recent = features.read(pro.here("recent.json"), {})
        super().load_usage()

    def count(self, seconds):
        super().count(seconds)
        if self.place:
            game = self.game_for(self.place)
            self.recent[game["id"] if game else self.place] = time.time()

    def save_usage(self):
        super().save_usage()
        features.write(pro.here("recent.json"), self.recent)

    def management(self):
        super().management()  # your games and categories first
        app.label(self.body, "Recently played", app.FH).pack(anchor="w", pady=app.px(8))
        played = self.recently_played(days=30, order="last", top=6)
        if not played:
            app.label(self.body, "Nothing played yet.", fg=app.MUTED).pack(anchor="w", pady=(0, app.px(10)))
        for row in played:
            c = self.card()
            app.button(c, "Unblock" if row["blocked"] else "Block", lambda r=row: self.toggle_played(r)).pack(side="right")
            app.label(c, row["name"][:40], app.FB).pack(anchor="w")
            app.label(c, "Blocked" if row["blocked"] else "Not blocked here", fg=app.RED if row["blocked"] else app.MUTED).pack(anchor="w")

    def remote_status(self):
        return dict(super().remote_status(), played=self.recently_played())

    def run_as_admin(self, script, **values):
        head = "".join(f"${k}={q(v)}\n" for k, v in values.items())
        encoded = base64.b64encode((head + script).encode("utf-16-le")).decode()
        subprocess.Popen(["powershell", "-NoProfile", "-Command",
                          f"Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -EncodedCommand {encoded}'"],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def protect(self):
        if not getattr(sys, "frozen", False):
            return self.ask("Build the EXE first", message="Tamper Protection works with BloxPatrol.exe.")
        if not self.verify_password("Enter your BloxPatrol password. Windows will then ask for the administrator password."):
            return
        self.remove_old_startup()
        self.save_usage()
        real = CHILD_APPDATA + r"\RobloxGameBlocker"
        user = os.environ.get("USERDOMAIN", ".") + "\\" + os.environ.get("USERNAME", "")
        self.run_as_admin(INSTALL, exe=sys.executable, old=real, user=user, ver=VERSION if VERSION != "0" else "0.0")

    def unprotect(self):
        if self.verify_password("Enter your password to turn off Tamper Protection."):
            self.run_as_admin(REMOVE, old=CHILD_APPDATA + r"\RobloxGameBlocker")

    def quit(self, icon=None, item=None):
        leave = super().quit  # asks for the password, then exits

        def check():
            if not DATA.exists() or self.ask(
                    "Tamper Protection is on", ok="Exit anyway",
                    message="BloxPatrol will reopen within seconds. To close it, first turn off "
                            "Tamper Protection in Settings. To pause blocking, use Stop monitoring.") is not None:
                leave()
        self.root.after(0, check)

    # ----- start with Windows: on unless the parent turns it off -----
    def run(self):
        self.ensure_startup()
        super().run()

    def ensure_startup(self):
        # rewritten on every launch, so a moved or newly downloaded EXE is the one that starts
        if getattr(sys, "frozen", False) and not DATA.exists() and not (ratings.suite.ROOT / "no_autostart").exists():
            self.start_with_windows()

    def toggle_startup(self):
        super().toggle_startup()
        flag = ratings.suite.ROOT / "no_autostart"
        if self.startup_enabled():
            flag.unlink(missing_ok=True)
        else:
            flag.write_text("off", encoding="utf-8")

    def remove_old_startup(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, app.RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, app.APP)
        except (ImportError, OSError):
            pass

    def start_with_windows(self):
        if not DATA.exists():
            super().start_with_windows()

    def settings_page(self):
        app.label(self.body, "Tamper Protection", app.FH).pack(anchor="w", pady=(0, app.px(8)))
        on, c = DATA.exists(), self.card()
        app.button(c, "Turn off" if on else "Turn on", self.unprotect if on else self.protect).pack(side="right")
        app.label(c, "On" if on else "Off", app.FB).pack(anchor="w")
        app.label(c, "Needs the child to use a standard Windows account.", fg=app.MUTED).pack(anchor="w")
        super().settings_page()

    def launch_parts(self):
        exe, args = super().launch_parts()
        return exe, args and f'"{Path(__file__).resolve()}"'

def main():
    app.Dashboard = Shielded
    app.main()

if __name__ == "__main__":
    main()
