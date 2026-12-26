import contextlib, hashlib, io, json, os, subprocess, tarfile, tempfile, time
from pathlib import Path

from . import osproc


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data) -> str:
    if not isinstance(data, bytes):
        data = canonical(data)
    return hashlib.sha256(data).hexdigest()


def file_digest(path) -> str:
    return digest(Path(path).read_bytes())


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "wb") as f:
        f.write(data.encode() if isinstance(data, str) else data)
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(50):
        try:
            return os.replace(tmp, path)
        except PermissionError:  # Windows: a reader still has the target open
            if not osproc.WINDOWS or attempt == 49:
                raise
            time.sleep(0.02)


def write_json(path, obj):
    atomic_write(path, json.dumps(obj, indent=2, sort_keys=True) + "\n")


def read_json(path, default=None):
    path = Path(path)
    return json.loads(path.read_text()) if path.exists() else default


@contextlib.contextmanager
def locked(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as f:
        osproc.lock_file(f)
        try:
            yield
        finally:
            osproc.unlock_file(f)


def git(cwd, *args, check=True) -> str:
    # Hooks in a repo a worker touched must never run inside the control plane.
    p = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "core.autocrlf=false", "-c", "core.quotepath=off", *args], cwd=cwd,
                       capture_output=True, encoding="utf-8", errors="replace")
    if check and p.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip() or p.stdout.strip()}")
    return p.stdout.strip()


def export_tree(repo, commit, dest):
    """Materialize a commit with no .git, so guests never see repository metadata."""
    dest = Path(dest)
    dest.mkdir(parents=True)
    archive = subprocess.run(["git", "-c", "core.autocrlf=false", "archive", commit], cwd=repo,
                             capture_output=True, check=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(dest, filter="tar")


def under(path: str, prefixes) -> bool:
    return any(path == p or (p.endswith("/") and path.startswith(p)) for p in prefixes)
