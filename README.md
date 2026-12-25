# game-manager

Local-first, proof-driven agent workspace for a Blender game pipeline.
**A model may propose; the Python engine executes; independent evidence decides what ships.**

## Setup

```sh
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt   # real Blender 5.1.2 as `bpy`
python3 -m gm demo /tmp/gm-demo          # acceptance demo, ~90 s, no model calls
.venv/bin/python -m pytest -q tests
```

To use a Blender binary instead, set `[blender] binary` and `required_version` in `gm.toml`.
Run `gm` from this folder (or put it on `PYTHONPATH`) and point it at your game repo with
`python3 -m gm --repo <path> ...`. The repo needs `gm.toml`, `game/manifest.json`,
`recipes/`, `rules/` and `.gm/` in its `.gitignore`; `sandbox_template/` shows the layout.

## Talking to it

Open Claude Code here: that session is your one chat (the Lead, per `CLAUDE.md`).
`pip install anthropic`, sign in, then `python3 -m gm agents`. It looks up your requested
labels in the provider catalog and writes `.claude/agents/` only for exact matches.
Anything else is shown as unavailable; pin an `id` in `gm.toml` if you want a different one.

## Commands

| command | does |
|---|---|
| `plan FILE` | validate a task graph |
| `dispatch FILE --job J --recipe R` | parallel worktrees, import, integrate, prove, admit |
| `run R` / `dry-run R` | run a recipe (cached) / show steps and cache key |
| `evidence R` / `verify PACKET COMMIT` | produce a proof packet / review it with a clean rerun |
| `accept R` / `replay R` | owner accepts a result / rerun it with model calls disabled |
| `models`, `agents` | resolve model labels |
| `status`, `watchdog`, `pause`, `resume`, `stop BRANCH`, `takeover BRANCH` | control |
| `digest` | shipped, prevented, rules, open exceptions |

### Plan shape

```json
{"tasks": [{
  "id": "asset", "brief": "crate prop, object crate_body, collection Game",
  "role": "builder", "deps": [], "inputs": {"blender": "5.1.2"},
  "owned_paths": ["assets/"], "artifacts": ["assets/crate.blend"],
  "criteria": ["required checks PASS on the integrated commit"],
  "resources": {"cpu": 2, "ram_mb": 4096, "vram_mb": 0}, "timeout_s": 900,
  "if_blocked": "report; do not widen scope",
  "command": []
}]}
```

An empty `command` means a model worker. A non-empty one is a scripted worker.

## Settings

Everything editable is in [`gm.toml`](gm.toml): models and effort, host limits and headroom,
10-minute start-by lease, merge mode, low-risk and protected paths, required checks, budgets for
meshes and tolerances. Ships with `mode = "report-only"`. Changing policy, checks or rules makes
earlier proof stale.

## What a result means

- **Same result** (export recipes): identical names, hierarchy facts and triangle counts; numbers
  within `position_tolerance`. GLB bytes and preview pixels are not compared.
- **PASS** needs: all required checks, matching Blender version, a positive control that passes,
  a negative control that fails, a signed packet for that exact commit, and an agreeing clean rerun.
- A preview shows appearance from one angle. It proves nothing about hierarchy, speed or taste.
- Example: [summary](docs/example_packet/summary.md) ·
  [packet](docs/example_packet/packet.json) · [preview](docs/example_packet/preview.png)

## Self-improvement

`gm/incidents.py`: `log()` deduplicates failures and names the narrowest fix type.
Key steps (task, run, proof, integrate) record their time and any failure automatically. In
Claude Code, `.claude/settings.json` also records failed Blender/pytest/pip commands and skills,
and stops the Lead once from finishing while a failure is unhandled.

| command | does |
|---|---|
| `improve` | open failures, resolved, deferred, fixes that did not hold, step timings |
| `resolve ID lint\|regression\|refactor\|recipe` | close with proof |
| `defer ID --why` | hand to the owner |

A regression fix needs a test that fails without it and passes with it. A fix that removes test
or rule lines, or changes policy or limits, is refused. A recurrence reopens the incident. A step
taking over twice its usual time is recorded as an incident too. Solved mistakes are listed in
`improvements.jsonl` and added to every worker brief.

`incidents.propose_rule()` writes a declarative lint to `rules/` only after it fails a bad fixture
and passes a good one and your known-good assets. New rules are report-only until **you** add them
to `policy.required_checks`.

Limits: the stop hook blocks only once per stop, so it is a strong prompt and not a lock. No tool
can guarantee a mistake never recurs; this makes recurrence visible and guarded.

## NOT enforced or NOT built (read before trusting)

Built and tested on a 4-CPU Linux container with no KVM, no GPU, no Docker daemon.

- **No VMs.** The only worker backend is a plain process group: own tree without `.git`, own
  `HOME`, scrubbed environment. Same user, full host filesystem and network access. A hostile
  worker or export script could read the signing key in `.gm/` or write anywhere. The broker only
  controls what gets *imported*. No VM image, boot budget, snapshot reset or VM preview.
- **No live model worker has been run.** The demo uses scripted stand-ins. The model command path
  is refused by default (`allow_model_credentials = false`) since credentials would sit in the guest.
- **Reservations are admission control only.** No cgroup limit on CPU/RAM actually used.
- **No GPU/VRAM detection.** `vram_mb` is what you declare; 0 refuses GPU jobs.
- **No token/cost ledger or model budget cap.**
- **No cursor or live preview UI.** Workers can log real operations to `events.jsonl`.
- **No side-by-side review view** for animation feel or design choices; the Lead has to show them.
- **No flake, false-positive or model-call metrics** (only step timings and failures). Writing the
  fix is the agent's job; `gm` checks the proof.
- **Model escalation** (reason, sample, budget) is not implemented.
- **No notifications.** Exceptions and digest are pulled with `gm digest` (the Lead does this).
- **No hosted merge queue or branch protection.** Admission is a local lock, a target check and a
  fast-forward. Anyone with git access can bypass it; protect `main` on your host too.
- **Lead and reviewer behaviour is instruction, not enforcement.** `gm` reviews proof
  mechanically; Claude Code itself is not restricted by `gm.toml`.
- **Watchdog:** runs inside `dispatch`, or as `gm watchdog` (start it yourself; not a service).
- Recipes shipped: inspect, asset lint, export/reimport smoke test, preview. One export recipe.
