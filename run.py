import atexit
import os
import py_compile
import signal
import site
import socket
import subprocess
import sys
import time

# Ensure project root and user-installed Python site-packages are importable even under LocalSystem Windows Service
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)

for _extra_site in (
    os.getenv('HAUERP_SITE_PACKAGES', ''),
    r'C:\Users\HP\AppData\Roaming\Python\Python313\site-packages',
):
    if _extra_site and os.path.isdir(_extra_site) and _extra_site not in sys.path:
        site.addsitedir(_extra_site)


_SKIP_DIRS = {'__pycache__', '.git', '_git_sync', 'logs', 'backups', 'venv', '.venv', 'node_modules', 'uploads'}


def _scan_watch_mtimes():
    """Return {abs_path: mtime_ns} for all Python files under app/, run.py, and .env."""
    snap = {}
    for top_file in ('run.py', '.env'):
        p = os.path.join(_BASE_DIR, top_file)
        try:
            snap[p] = os.stat(p).st_mtime_ns
        except OSError:
            pass
    app_dir = os.path.join(_BASE_DIR, 'app')
    for root, dirs, files in os.walk(app_dir):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for fn in files:
            if fn.endswith('.py'):
                p = os.path.join(root, fn)
                try:
                    snap[p] = os.stat(p).st_mtime_ns
                except OSError:
                    pass
    return snap


def _wait_port_free(host, port, timeout=5.0):
    check_host = '127.0.0.1' if host in ('0.0.0.0', '', '::') else host
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.25)
            if s.connect_ex((check_host, port)) != 0:
                return True
        time.sleep(0.15)
    return False


def _run_supervisor(host, port):
    """
    Production-safe auto-reload supervisor for IIS + NSSM Windows Service.
    - HTML/CSS/JS edits reflect immediately via Jinja TEMPLATES_AUTO_RELOAD (no restart needed).
    - Python (.py) or .env edits are syntax-checked first (py_compile); if valid, the Waitress
      worker is seamlessly recycled (~1s) without restarting the Windows Service or IIS.
    """
    worker_cmd = [sys.executable, os.path.abspath(__file__), '--waitress', '--worker', '--parent-pid', str(os.getpid())]
    child = None
    stopping = False

    def _stop_child():
        nonlocal child
        if child is None:
            return
        if child.poll() is None:
            try:
                child.terminate()
                child.wait(timeout=5)
            except Exception:
                try:
                    child.kill()
                    child.wait(timeout=3)
                except Exception:
                    pass
        child = None

    def _handle_stop(signum, _frame):
        nonlocal stopping
        stopping = True
        print(f" * [Supervisor] Received signal {signum}; stopping worker...", flush=True)
        _stop_child()
        sys.exit(0)

    atexit.register(_stop_child)
    for sig_name in ('SIGINT', 'SIGTERM', 'SIGBREAK'):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_stop)
            except Exception:
                pass

    def _start_child():
        nonlocal child
        _wait_port_free(host, port, timeout=4.0)
        child = subprocess.Popen(worker_cmd, cwd=_BASE_DIR)
        print(f" * [Supervisor] Started Waitress worker PID={child.pid} on http://{host}:{port} (auto-reload ON)", flush=True)

    last_snap = _scan_watch_mtimes()
    _start_child()

    while not stopping:
        time.sleep(1.5)
        if stopping:
            break

        # Auto-revive worker if it exited unexpectedly
        if child is not None and child.poll() is not None:
            rc = child.returncode
            print(f" * [Supervisor] Worker exited unexpectedly (code={rc}); restarting in 2s...", flush=True)
            child = None
            time.sleep(2.0)
            if not stopping:
                last_snap = _scan_watch_mtimes()
                _start_child()
            continue

        cur_snap = _scan_watch_mtimes()
        changed = [
            p for p, mt in cur_snap.items()
            if last_snap.get(p) != mt
        ] + [p for p in last_snap if p not in cur_snap]

        if not changed:
            continue

        # Brief debounce so multi-file edits settle into one clean reload
        time.sleep(0.8)
        cur_snap = _scan_watch_mtimes()
        changed = [
            p for p, mt in cur_snap.items()
            if last_snap.get(p) != mt
        ] + [p for p in last_snap if p not in cur_snap]

        # Validate syntax of changed .py files BEFORE restarting live worker
        syntax_ok = True
        for p in changed:
            if p.endswith('.py') and os.path.isfile(p):
                try:
                    py_compile.compile(p, doraise=True)
                except py_compile.PyCompileError as ex:
                    print(f" * [Supervisor] Skipping reload due to syntax error in {os.path.relpath(p, _BASE_DIR)}: {ex}", flush=True)
                    syntax_ok = False
                    break

        last_snap = cur_snap
        if not syntax_ok:
            continue

        rel_list = ', '.join(os.path.relpath(p, _BASE_DIR) for p in changed[:5])
        if len(changed) > 5:
            rel_list += f" (+{len(changed) - 5} more)"
        print(f" * [Supervisor] Detected change in [{rel_list}] -> reloading worker...", flush=True)
        _stop_child()
        if not stopping:
            _start_child()


def _watch_parent_exit(parent_pid):
    """On Windows, exit cleanly if parent supervisor is ever force-terminated (prevents orphaned workers)."""
    if not parent_pid or os.name != 'nt':
        return
    import ctypes
    import threading
    def _waiter():
        SYNCHRONIZE = 0x00100000
        INFINITE = 0xFFFFFFFF
        h = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, int(parent_pid))
        if not h:
            return
        try:
            ctypes.windll.kernel32.WaitForSingleObject(h, INFINITE)
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
        os._exit(0)
    threading.Thread(target=_waiter, daemon=True, name='parent-watchdog').start()


def _serve_waitress(host, port):
    if '--parent-pid' in sys.argv:
        try:
            ppid = int(sys.argv[sys.argv.index('--parent-pid') + 1])
            _watch_parent_exit(ppid)
        except Exception:
            pass
    from app import app
    from waitress import serve
    threads = int(os.getenv('WAITRESS_THREADS', 48))
    conn_limit = int(os.getenv('WAITRESS_CONN_LIMIT', 2000))
    backlog = int(os.getenv('WAITRESS_BACKLOG', 2048))
    print(f" * Starting CCS HAU ERP (Waitress WSGI) on http://{host}:{port} [threads={threads}, conn_limit={conn_limit}, backlog={backlog}]", flush=True)
    serve(
        app,
        host=host,
        port=port,
        threads=threads,
        connection_limit=conn_limit,
        backlog=backlog,
        channel_timeout=90,
        ident='CCS-HAU-ERP',
    )


if __name__ == "__main__":
    force_waitress = '--waitress' in sys.argv
    is_worker = '--worker' in sys.argv
    no_reload = '--no-reload' in sys.argv
    auto_reload = (not no_reload) and (os.getenv('HAUERP_AUTO_RELOAD', 'true').lower() != 'false')
    port = int(os.getenv('PORT', 5012))
    debug_mode = False if force_waitress else (os.getenv('DEBUG', 'false').lower() == 'true')
    host = os.getenv('HOST', '0.0.0.0')
    use_waitress = force_waitress or (os.getenv('USE_WAITRESS', 'true').lower() == 'true' and not debug_mode)

    if use_waitress:
        if auto_reload and not is_worker:
            _run_supervisor(host, port)
        else:
            _serve_waitress(host, port)
    else:
        from app import app
        app.run(debug=debug_mode, host=host, port=port, threaded=True)
