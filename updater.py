"""Self-update from GitHub Releases. Only a download matching GitHub's SHA-256 is installed."""
import hashlib, json, os, re, subprocess, sys, urllib.request

REPO = "renzherebro/BloxPatrol"
number = lambda v: [int(x) for x in re.findall(r"\d+", v)]

def get(url, limit=200_000_000):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "BloxPatrol"}), timeout=60) as r:
        return r.read(limit)

def newer(current):
    """(version, asset) for a newer published release, else None. Pre-releases are not offered."""
    release = json.loads(get(f"https://api.github.com/repos/{REPO}/releases/latest"))
    asset = next((a for a in release["assets"] if a["name"] == "BloxPatrol.exe"), None)
    version = release["tag_name"].lstrip("v")
    return (version, asset) if asset and number(version) > number(current) else None

def install(asset, exe):
    data = get(asset["browser_download_url"])
    if not asset["browser_download_url"].startswith(f"https://github.com/{REPO}/releases/download/") \
            or "sha256:" + hashlib.sha256(data).hexdigest() != asset.get("digest"):
        raise ValueError("the download did not match the release")
    new, old = exe + ".new", exe + ".old"
    with open(new, "wb") as f:
        f.write(data)
    if os.path.exists(old):
        os.remove(old)
    os.rename(exe, old)  # Windows lets a running program be renamed, not overwritten
    try:
        os.rename(new, exe)
    except OSError:
        os.rename(old, exe)
        raise

def restart_after_exit(exe):
    quoted = exe.replace("'", "''")
    subprocess.Popen(["powershell", "-NoProfile", "-Command",
                      f"Wait-Process -Id {os.getpid()} -EA 0; Start-Sleep 2; Start-Process '{quoted}' -ArgumentList '--tray'"],
                     env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
