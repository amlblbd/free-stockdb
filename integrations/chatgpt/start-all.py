"""Update release snapshots, start StockDB, then connect the ChatGPT tunnel."""
import argparse
import ctypes
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / "stockdb"
TUNNEL_ID = "tunnel_6b0ed9385444819188c9d1d571deafa4"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def say(message):
    print(message, flush=True)


def processes():
    query = (
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); "
        "@(Get-CimInstance Win32_Process | Where-Object { $_.Name -in "
        "@('stockdb.exe','tunnel-client.exe','python.exe') } | "
        "Select-Object ProcessId,ExecutablePath,CommandLine) | ConvertTo-Json -Compress"
    )
    result = subprocess.run(["powershell", "-NoProfile", "-Command", query],
                            capture_output=True, encoding="utf-8", errors="replace",
                            creationflags=NO_WINDOW, check=True, timeout=30)
    result = json.loads(result.stdout or "[]")
    # Windows PowerShell unwraps a one-element pipeline before ConvertTo-Json.
    return [result] if isinstance(result, dict) else (result or [])


def normalized(path):
    return os.path.normcase(os.path.abspath(path or ""))


def stop_pid(pid):
    # Only callers that matched exact project paths may invoke this.
    result = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                            capture_output=True, creationflags=NO_WINDOW, timeout=20)
    if result.returncode not in (0, 128):
        raise RuntimeError("Could not stop project process PID " + str(pid))


def stop_services():
    owned = processes()
    client_path = normalized(ROOT / ".tools/tunnel-client/bin/tunnel-client.exe")
    db_path = normalized(RELEASE / "stockdb.exe")
    server_path = str(ROOT / "integrations/chatgpt/stockdb_mcp.py").replace("\\", "/").lower()
    for item in owned:
        path, command = normalized(item.get("ExecutablePath")), item.get("CommandLine") or ""
        if path == client_path and "local-stockdb" in command and " run " in command:
            say("Stopping the existing project tunnel...")
            stop_pid(item["ProcessId"])
    # A tunnel may have left an orphaned MCP child behind.
    for item in processes():
        command = (item.get("CommandLine") or "").replace("\\", "/").lower()
        if server_path in command and item["ProcessId"] != os.getpid():
            stop_pid(item["ProcessId"])
    for item in owned:
        if normalized(item.get("ExecutablePath")) == db_path:
            say("Stopping the project database before updating...")
            stop_pid(item["ProcessId"])
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not port_open():
            return
        time.sleep(.5)
    raise RuntimeError("Port 7899 is still occupied; no update was started.")


def port_open():
    try:
        with socket.create_connection(("127.0.0.1", 7899), timeout=.5):
            return True
    except OSError:
        return False


def active_directories(release):
    sources = [line.strip() for line in (release / "sync_url.txt").read_text(
        encoding="utf-8-sig").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if not sources:
        raise RuntimeError("sync_url.txt has no configured sources.")
    active = []
    for index, _ in enumerate(sources):
        folder = release / ("data" + (str(index) if index else ""))
        if (folder / "disable").exists():
            say("Update disabled by existing marker: " + str(folder / "disable"))
        else:
            active.append(folder)
    return active


def manifest_files(folder):
    manifest = folder / ".sync_manifest.json"
    document = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not isinstance(document.get("files"), list) or not document["files"]:
        raise ValueError("Empty or invalid synchronization manifest")
    files = []
    for entry in document["files"]:
        relative = Path(entry["path"])
        resolved = (folder / relative).resolve()
        if relative.is_absolute() or folder.resolve() not in resolved.parents:
            raise ValueError("Unsafe path in synchronization manifest")
        if not resolved.is_file() or resolved.stat().st_size != entry["size"]:
            raise ValueError("Snapshot file missing or incomplete: " + entry["path"])
        digest = entry.get("sha256", "")
        if len(digest) != 64 or any(c not in "0123456789abcdefABCDEF" for c in digest):
            raise ValueError("Missing SHA-256 in synchronization manifest")
        files.append((resolved, digest.lower()))
    return manifest, files


def verify_files(files):
    for path, expected in files:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
                digest.update(block)
        if digest.hexdigest() != expected:
            raise ValueError("Snapshot SHA-256 mismatch: " + path.name)


def update_data(run_dir, timeout):
    folders = active_directories(RELEASE)
    if not folders:
        say("All configured data directories are disabled; nothing to synchronize.")
        return
    updater = RELEASE / "数据更新.exe"
    for item in processes():
        if normalized(item.get("ExecutablePath")) == normalized(updater):
            raise RuntimeError("A data updater is already running. Close it before retrying.")
    started = time.time_ns()
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = 0
    with (run_dir / "updater.log").open("wb") as log:
        process = subprocess.Popen([str(updater)], cwd=RELEASE, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log, startupinfo=info)
        try:
            deadline = time.monotonic() + timeout
            last_report = 0
            while time.monotonic() < deadline:
                try:
                    snapshots = []
                    for folder in folders:
                        manifest, files = manifest_files(folder)
                        if manifest.stat().st_mtime_ns < started:
                            raise ValueError("Waiting for a fresh manifest: " + folder.name)
                        snapshots.append((manifest, manifest.stat().st_mtime_ns, files))
                    say("Fresh manifests received; verifying snapshot SHA-256 checksums...")
                    for _, _, files in snapshots:
                        verify_files(files)
                    time.sleep(2)
                    if any(p.stat().st_mtime_ns != stamp for p, stamp, _ in snapshots):
                        raise ValueError("Snapshot manifest changed during verification")
                    for folder in folders:
                        manifest_files(folder)
                    say("Update verified: " + ", ".join(p.name for p in folders))
                    return
                except (OSError, ValueError, KeyError, TypeError) as error:
                    if time.monotonic() - last_report >= 15:
                        say("Waiting for update: " + str(error))
                        last_report = time.monotonic()
                if process.poll() is not None:
                    raise RuntimeError("Updater exited before a complete fresh snapshot was verified.")
                time.sleep(2)
            raise RuntimeError("Update timed out; database and tunnel were not started. "
                               "Run stockdb/数据更新.exe to inspect its status, then retry.")
        finally:
            # The GUI updater remains in the tray even after a successful sync.
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


def start_database(run_dir):
    log = (run_dir / "database.log").open("wb")
    try:
        process = subprocess.Popen([str(RELEASE / "stockdb.exe")], cwd=RELEASE,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                   creationflags=NO_WINDOW)
    finally:
        log.close()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Database exited; see " + str(run_dir / "database.log"))
        if port_open():
            # Exercise the real native SDK through the same wrapper used by MCP.
            probe = "import runpy; m=runpy.run_path(" + repr(str(ROOT / "integrations/chatgpt/stockdb_mcp.py")) + "); assert m['rd'].get('股票代码').do()"
            result = subprocess.run([sys.executable, "-c", probe], capture_output=True,
                                    encoding="utf-8", errors="replace", timeout=20,
                                    creationflags=NO_WINDOW)
            if result.returncode == 0:
                say("Database ready on 127.0.0.1:7899 (SDK query passed).")
                return process.pid
            raise RuntimeError("Database port opened but SDK query failed; check data and SDK.")
        time.sleep(.5)
    raise RuntimeError("Database did not become ready within 30 seconds.")


def start_tunnel(run_dir, key_file):
    health_file = run_dir / "health.url"
    command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(ROOT / "integrations/chatgpt/start-tunnel.ps1"), "-TunnelId", TUNNEL_ID,
               "-PythonExecutable", sys.executable, "-ApiKeyFile", str(key_file),
               "-HealthUrlFile", str(health_file)]
    with (run_dir / "tunnel.log").open("wb") as log:
        process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log, creationflags=NO_WINDOW)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Tunnel startup failed; see " + str(run_dir / "tunnel.log"))
        if health_file.exists():
            url = health_file.read_text(encoding="utf-8-sig").strip()
            if not url.startswith("http://127.0.0.1:"):
                raise RuntimeError("Unexpected tunnel health URL")
            try:
                with HTTP.open(url.rstrip("/") + "/readyz", timeout=2) as response:
                    if response.status == 200:
                        say("Tunnel readiness check passed.")
                        return process.pid, url
            except OSError:
                pass
        time.sleep(2)
    raise RuntimeError("Tunnel not ready after 180 seconds; it is still running. See " + str(run_dir / "tunnel.log"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key-file", type=Path, default=ROOT / "tunnel_api_key.txt")
    parser.add_argument("--update-timeout", type=int, default=1800)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    if os.name != "nt":
        raise RuntimeError("This launcher is for Windows.")
    required = [args.key_file, RELEASE / "stockdb.exe", RELEASE / "数据更新.exe",
                ROOT / ".tools/tunnel-client/bin/tunnel-client.exe",
                ROOT / "integrations/chatgpt/start-tunnel.ps1"]
    for path in required:
        if not path.is_file():
            raise RuntimeError("Required file missing: " + str(path))
    if args.check_only:
        active_directories(RELEASE)
        say("Required files found. No services changed; secret contents were not read.")
        return
    run_dir = ROOT / ".tools/startup" / (time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    run_dir.mkdir(parents=True)
    lock_path = ROOT / ".tools/start-all.lock"
    with lock_path.open("a+b") as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0"); lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("Another one-click startup is already running.")
        say("[1/4] Stopping existing project services...")
        stop_services()
        say("[2/4] Updating data (up to 30 minutes by default)...")
        update_data(run_dir, args.update_timeout)
        say("[3/4] Starting database...")
        db_pid = start_database(run_dir)
        say("[4/4] Starting ChatGPT tunnel using the local key file...")
        tunnel_pid, health_url = start_tunnel(run_dir, args.key_file.resolve())
        state = {"database_pid": db_pid, "tunnel_launcher_pid": tunnel_pid,
                 "health_url": health_url, "logs": str(run_dir), "tunnel_id": TUNNEL_ID}
        (ROOT / ".tools/startup/latest.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
        say("READY: enable the existing local StockDB plugin in ChatGPT.")
        say("Services run in the background; you may close this launcher window.")
        say("Logs: " + str(run_dir))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except KeyboardInterrupt:
        say("Startup interrupted.")
        sys.exit(130)
    except Exception as error:
        say("ERROR: " + str(error))
        sys.exit(1)
