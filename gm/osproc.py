"""Everything that differs between Windows and Unix: file locks and worker process groups.

On Windows a "group" is the worker's process tree, found by parent pid through psutil. A process
whose parent exited between two looks can escape it; use a Job Object if that ever matters."""
import os, subprocess

WINDOWS = os.name == "nt"

if WINDOWS:
    import msvcrt

    def lock_file(f):
        f.seek(0)
        while True:  # LK_LOCK gives up after 10s; keep waiting like flock does
            try:
                return msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            except OSError:
                pass

    def unlock_file(f):
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def lock_file(f):
        fcntl.flock(f, fcntl.LOCK_EX)

    def unlock_file(f):
        fcntl.flock(f, fcntl.LOCK_UN)


def new_group():
    """Popen arguments that give a worker its own group."""
    if WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def tree(root):
    """root and every descendant still alive (psutil Process objects)."""
    import psutil
    children = {}
    # one snapshot: asking each process for its parent takes over a second a pass on Windows
    for pid, ppid in psutil._ppid_map().items():
        children.setdefault(ppid, []).append(pid)
    found, queue, seen = [], [root], set()
    while queue:
        pid = queue.pop()
        if pid in seen:
            continue
        seen.add(pid)
        queue += children.get(pid, [])
        try:
            p = psutil.Process(pid)
            if p.status() != psutil.STATUS_ZOMBIE:
                found.append(p)
        except psutil.Error:
            pass
    return found


def tree_stats(root):
    import psutil
    pids, ticks = [], 0
    for p in tree(root):
        try:
            t = p.cpu_times()
        except psutil.Error:
            continue
        pids.append(p.pid)
        ticks += int((t.user + t.system) * 100)
    return pids, ticks


def signal_tree(root, action):
    """action: suspend, resume, terminate or kill."""
    import psutil
    for p in tree(root):
        try:
            getattr(p, action)()
        except psutil.Error:
            pass
