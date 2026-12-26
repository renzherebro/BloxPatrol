"""Website access from anywhere through your own relay, end-to-end encrypted (AES-GCM)."""
import base64, json, os, secrets, threading, time, urllib.request
from pathlib import Path
import tkinter as tk
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import app, features, suite, remote, Roblox_Game_Blocker as core

FILE = suite.ROOT / "relay.json"
RELAY = "https://relay-bloxpatrol.renzherebro.workers.dev"  # built in, so parents set up nothing
b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
unb = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

def new_link():
    return {"chan": b64(secrets.token_bytes(24)), "key": b64(secrets.token_bytes(32))}

class Cloud(remote.Remote):
    generation, online, tries, blocked, fast_until = 0, False, 0, 0, 0

    def __init__(self):
        self.relay = features.read(FILE, {"on": False, "url": "", **new_link()})
        self.relay["url"] = self.relay["url"] or RELAY
        self.nonces, self.good = {}, None
        super().__init__()

    def run(self):
        self.restart()
        super().run()

    def restart(self):
        features.write(FILE, self.relay)
        self.generation += 1
        self.online = False
        if self.relay["on"] and self.relay["url"]:
            threading.Thread(target=self.client, args=(self.generation,), daemon=True).start()

    def client(self, generation):
        url, replies = f"{self.relay['url']}/c/{self.relay['chan']}/poll", []
        while generation == self.generation:
            try:
                request = urllib.request.Request(url, json.dumps({"replies": replies}).encode(),
                                                 {"User-Agent": "BloxPatrol", "Content-Type": "application/json"})
                with urllib.request.urlopen(request, timeout=10) as r:
                    jobs = json.load(r)["jobs"]
                self.online, replies = True, []
                for job in jobs:
                    answer = self.handle(job["data"])
                    if answer:
                        replies.append({"n": job["n"], "data": answer})
                if jobs:
                    self.fast_until = time.time() + 120
                if not replies:  # quick while a parent is using it, gentle on the relay otherwise
                    time.sleep(2 if time.time() < self.fast_until else 10)
            except Exception:
                self.log_error()  # details go to remote_error.log
                self.online, replies = False, []
                time.sleep(15)

    def handle(self, blob):
        """Decrypt one request, check it, run it on the main thread, encrypt the answer."""
        box, raw = AESGCM(unb(self.relay["key"])), unb(blob)
        try:
            q = json.loads(box.decrypt(raw[:12], raw[12:], b"req"))
        except Exception:
            return None  # not made with our key
        now, ident = time.time(), str(q.get("id"))  # "id" here is the request number
        if "target" in q:
            q["id"] = q.pop("target")  # the game or profile the parent chose
        self.nonces = {k: t for k, t in self.nonces.items() if now - t < 300}
        if ident in self.nonces:
            return None  # replayed
        self.nonces[ident] = now
        if abs(now - float(q.get("ts", 0))) > 120:
            reply = {"message": "Check the date and time on both devices."}
        elif not self.password_ok(str(q.pop("password", ""))):
            reply = {"signin": True, "message": "Wrong password, or too many attempts (wait 5 minutes)."}
        else:
            reply = {"done": threading.Event(), "deadline": now + 8}
            self.jobs.put((q, reply))
            if not reply["done"].wait(8):
                reply = {"message": "The PC did not respond. Check before retrying."}
        reply = {k: v for k, v in reply.items() if k not in ("done", "deadline")}
        iv = os.urandom(12)
        return b64(iv + box.encrypt(iv, json.dumps(dict(reply, id=ident)).encode(), b"res"))

    def password_ok(self, password):
        if time.time() < self.blocked:
            return False
        auth = features.read(core.AUTH_FILE, {})
        fingerprint = (remote.digest(password), auth.get("hash"))
        if fingerprint != self.good:
            if not auth or self.hash_password(password, base64.b64decode(auth["salt"])) != base64.b64decode(auth["hash"]):
                self.tries += 1
                if self.tries >= 5:
                    self.tries, self.blocked = 0, time.time() + 300
                return False
            self.good = fingerprint
        self.tries = 0
        return True

    # ----- desktop controls -----
    def link(self):
        return f"{self.relay['url']}/#{self.relay['chan']}.{self.relay['key']}"

    def overview(self):
        if not self.relay["on"]:
            app.button(self.body, "Set up Remote Access", self.connect).pack(anchor="w", pady=(0, app.px(10)))
        super().overview()

    def settings_page(self):
        app.label(self.body, "Remote Access", app.FH).pack(anchor="w", pady=(0, app.px(8)))
        c, on = self.card(), self.relay["on"]
        state = ("Ready" if self.online else "Connecting… (needs internet)") if on else "Not connected"
        app.label(c, state, app.FB).pack(anchor="w")
        app.label(c, "Check on Roblox and change limits from anywhere.", fg=app.MUTED).pack(anchor="w")
        row = tk.Frame(c, bg=app.ROW)
        row.pack(anchor="w", pady=(app.px(8), 0))
        app.button(row, "Show QR code" if on else "Connect your phone",
                   self.show_link if on else self.connect).pack(side="left")
        if on:
            app.button(row, "Disconnect all phones", self.disconnect, app.PANEL, app.LINE).pack(side="left", padx=app.px(8))
        super().settings_page()

    def connect(self):
        if not self.verify_password("Enter your password to connect a phone."):
            return
        self.relay["on"] = True
        self.restart()
        if not self.startup_enabled():
            self.start_with_windows()
        self.show(self.tab)
        self.open_qr()

    def start_with_windows(self):
        try:
            import winreg
            exe, args = self.launch_parts()
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, app.RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, app.APP, 0, winreg.REG_SZ, f'"{exe}" {args} --tray')
        except (ImportError, OSError):
            pass

    def disconnect(self):
        if self.verify_password("Every connected phone will lose access. Enter your password."):
            self.relay.update(new_link(), on=False)
            self.restart()
            self.show(self.tab)

    def show_link(self):
        if self.verify_password("Enter your password to show the QR code."):
            self.open_qr()

    def open_qr(self):
        import qrcode
        code = qrcode.QRCode(border=3)
        code.add_data(self.link())
        matrix = code.get_matrix()
        win = tk.Toplevel(self.root, bg=app.PANEL, padx=16, pady=16)
        win.title("Scan with your phone")
        size = 5
        canvas = tk.Canvas(win, width=len(matrix) * size, height=len(matrix) * size, bg="white", highlightthickness=0)
        canvas.pack()
        for y, line in enumerate(matrix):
            for x, dark in enumerate(line):
                if dark:
                    canvas.create_rectangle(x * size, y * size, (x + 1) * size, (y + 1) * size, fill="black", outline="")
        app.label(win, "Scan with your phone camera, sign in, then bookmark the page.\nStarts with Windows. Keep this code private.", fg=app.MUTED).pack(pady=8)

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.link())
        app.button(win, "Copy link", copy).pack()

    def launch_parts(self):
        exe, args = super().launch_parts()
        return exe, args and f'"{Path(__file__).resolve()}"'

def main():
    app.Dashboard = Cloud
    app.main()

if __name__ == "__main__":
    main()
