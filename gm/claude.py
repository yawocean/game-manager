"""Run one headless Claude Code turn on the owner's subscription login.

API key variables are removed, so a stray key can never silently switch billing to the API."""
import json, os, subprocess, threading, time, shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import osproc
from . import freedom, mcp, models, quota

API_KEY_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


LIVE = {}         # thread id -> running CLI process, so a Stop button can end it
LAST_LIMIT = {}   # last rate-limit event the CLI reported


class UsageLimit(RuntimeError):
    """Provider limit reached; carry the session ID for a safe continuation."""
    def __init__(self, message, session_id=""):
        super().__init__(message)
        self.session_id = session_id


@dataclass
class Result:
    ok: bool = False
    text: str = ""
    data: dict | None = None
    session_id: str = ""
    served: str = ""
    error: str = ""
    usage: dict = field(default_factory=dict)
    cost_usd: float = 0.0     # CLI's estimate; a subscription is not billed per call
    seconds: float = 0.0


def binary():
    if os.environ.get("GM_CLAUDE_BIN"):
        return os.environ["GM_CLAUDE_BIN"]
    if not osproc.WINDOWS:
        return "claude"
    # the native installer does not always add itself to PATH
    home = Path.home() / ".local" / "bin" / "claude.exe"
    found = shutil.which("claude.exe") or (str(home) if home.is_file() else shutil.which("claude"))
    if found and found.lower().endswith((".cmd", ".bat")):
        # a batch shim mangles quotes and newlines in prompts and schemas
        raise RuntimeError("Yak needs the native Claude Code (claude.exe), not the npm claude.cmd")
    return found or "claude"


def run(prompt, *, cwd, model, effort, tools=(), allowed=(), schema=None, resume=None, system=None,
        on_event=None, ledger=None, role="", verify_model=True, timeout=1800, skills=False, connect=False, also=()):
    if not models.calls_enabled():
        raise models.ModelCallsDisabled("model calls are disabled")
    argv = [binary(), "-p", "--output-format", "stream-json", "--verbose",
            "--model", model, "--effort", effort,
            # "user" loads the owner's skills and plugins (and their user settings); never a repo's
            "--setting-sources", "user" if skills else "", "--strict-mcp-config"]
    full = connect and freedom.on()  # every built-in tool, and no allow list to be held to
    if not full:
        argv += ["--tools", ",".join([*tools, *(["Skill"] if skills else [])])]
    extra, connected = mcp.arguments(cwd) if connect else ([], [])
    argv += extra
    if (allowed or connected) and not full:
        argv += ["--allowedTools", ",".join([*allowed, *connected, *(["Skill"] if skills else [])]),
                 "--permission-mode", "acceptEdits"]
    if full:
        argv += ["--permission-mode", "bypassPermissions"]
        note = freedom.LEAD_NOTE if role == "lead" else freedom.NOTE
        system = f"{system}\n\n{note}" if system else note
    for folder in also:  # may be written to besides the working folder
        argv += ["--add-dir", str(folder)]
    if schema:
        argv += ["--json-schema", json.dumps(schema)]
    if resume:
        argv += ["--resume", resume]
    if system:
        argv += ["--append-system-prompt", system]
    env = {k: v for k, v in os.environ.items() if k not in API_KEY_VARS}
    out, t0 = Result(), time.time()
    proc = subprocess.Popen(argv, cwd=cwd, env=env, text=True, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    LIVE[threading.get_ident()] = proc
    killer = threading.Timer(timeout, proc.kill)
    killer.start()
    limited, noise = False, []
    try:
        proc.stdin.write(prompt)
        proc.stdin.close()
        for line in proc.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                noise.append(line.strip())
                continue
            kind = e.get("type")
            if kind == "system" and e.get("subtype") == "init":
                out.served = e.get("model", "")
                out.session_id = e.get("session_id", "")
                if verify_model and out.served.split("[")[0] != model:
                    proc.kill()
                    out.error = f"asked for {model}, CLI would serve {out.served}: not substituting"
                    break
            elif kind == "rate_limit_event":
                LAST_LIMIT.update(e.get("rate_limit_info") or {})
                limited = LAST_LIMIT.get("status") == "rejected"
                try:
                    quota.observe(e.get("rate_limit_info") or {}, request_started_at=t0)
                except (OSError, ValueError):
                    pass
            elif kind == "assistant" and on_event:
                for block in e.get("message", {}).get("content", []):
                    if block.get("type") == "tool_use":
                        on_event("tool", block["name"], block.get("input", {}))
            elif kind == "result":
                out.ok = not e.get("is_error") and e.get("subtype") == "success"
                out.text, out.data = e.get("result") or "", e.get("structured_output")
                out.session_id = e.get("session_id", out.session_id)
                out.usage, out.cost_usd = e.get("usage") or {}, e.get("total_cost_usd") or 0.0
                if not out.ok:
                    out.error = out.text or e.get("subtype", "error")
        proc.wait()
    finally:
        killer.cancel()
        LIVE.pop(threading.get_ident(), None)
        if proc.poll() is None:
            proc.kill()
    out.seconds = time.time() - t0
    if not out.ok and not out.error:
        out.error = f"claude exit {proc.returncode}: " + " ".join(noise)[-400:]
    if ledger:
        with open(ledger, "a") as f:
            f.write(json.dumps({"t": t0, "role": role, "model": out.served, "ok": out.ok,
                                "seconds": round(out.seconds, 1), "cost_usd_estimate": out.cost_usd,
                                **{k: out.usage.get(k, 0) for k in
                                   ("input_tokens", "output_tokens", "cache_read_input_tokens")}}) + "\n")
    if not out.ok and (limited or "usage limit" in out.error.lower()):
        raise UsageLimit(out.error, out.session_id)
    return out


def cancel(thread_id):
    proc = LIVE.get(thread_id)
    if proc and proc.poll() is None:
        proc.kill()


def usage(state):
    path, total = Path(state) / "usage.jsonl", {}
    for line in path.read_text().splitlines() if path.exists() else []:
        r = json.loads(line)
        t = total.setdefault(r["role"], {"calls": 0, "input_tokens": 0, "output_tokens": 0,
                                         "cache_read_input_tokens": 0, "cost_usd_estimate": 0.0})
        t["calls"] += 1
        for k in t:
            if k != "calls":
                t[k] = round(t[k] + r.get(k, 0), 4)
    return total
