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

## Yak, the app (harness)

`yak ui` (same as `gm ui`; `--window` opens an app window). Glass interface with sessions per repo,
search, scheduled tasks (run while Yak is open), library, plugins and skills, side chats with one
agent (read-only; decisions reach the Lead as a note on its next turn), and side panes: browser,
files, changes, terminal, second-brain graph, proof. The bottom bar picks repo, branch view, model,
effort and auto-run. Your Claude Code skills and plugins load into the Lead and workers, which also
loads your user settings and their hooks; an API key set there would override the subscription.

**Floor** (sidebar) shows the same work as an office: one room per game, one tiny yak per session, side
chat and worker, the Lead in its own office. A yak walks to the shelf, terminal, web portal or board its
last logged tool belongs to, waits at the mailbox when it needs you, and goes home when it is done or
fired. Click one for its latest words, a message, its work, stop or fire. It only shows what sessions,
plans and the scheduler recorded, and makes no model calls. Drag to move, scroll
to zoom, or use the room buttons; rooms with nothing going on have their lights down.

Each new session asks which game it is for: one session per game per repo, with its own brain under
`brain/brains/<game>/`, and the engine rejects plans that write outside `assets/<game>/` (or
`recipes/`). A repo can hold several brains; none is visible to another repo. The Lead is told not
to read other games' brains, but that part is an instruction, not a sandbox.

Not built: computer control, cloud or VM execution, Projects.


Needs [Claude Code](https://claude.com/claude-code) installed and logged in with your
subscription (`claude`, then `/login`). The harness removes `ANTHROPIC_API_KEY` before every
call, so nothing is silently billed to the API. Calls count against your plan's usage limits.

```sh
export PATH="$PWD/bin:$PATH"          # from this folder
cd ~/my-game
gm init        # adds what's missing; never overwrites your files
gm setup       # checks your plan really serves each requested model; asks consent for workers
gm ui          # web app on 127.0.0.1: chat + second-brain graph   (or `gm chat` in a terminal)
```

`gm setup` and `gm chat` need Blender: use the `.venv` from Setup, or set `GM_BLENDER_PYTHON`.

One turn: you ask → the Lead (read-only) reads the brain and proposes a plan with proof criteria →
you approve (`/auto` skips this) → workers run in parallel, each in its own tree → Python
integrates, proves and reports → **you** approve the merge → the brain records the job → failures
go to the Workflow Engineer, whose fix is verified by Python before you're asked to merge it.

### Steering a running task

Send a correction in the existing Yak chat. Yak acknowledges it immediately, stops the superseded
plan and its workers, keeps their worktrees, and replans through the same Lead conversation. It
doesn't merge superseded candidates. Status questions and acknowledgments don’t stop the workers.
If an update is ambiguous, use `/steer YOUR CORRECTION` to apply it explicitly. Usage and diff counts come from the Claude CLI and Git, and proof
cards open the actual evidence packet. No handoff to Claude Desktop is needed.

### Subscription safeguard

When the Claude CLI reports usage at 98% or a rejected window, Yak stops admitting new model
workers. Running workers can finish using whatever headroom remains; if a limit interrupts one,
its guest workspace and available session ID are retained. The Dashboard's Resume queue shows the
actual parked tasks and provider-reported reset. While Yak stays open, workers resume after all
known blocking windows reset and reacquire scheduler capacity. An unreported reset is shown as
unknown; Yak doesn't guess a time or repeatedly call the model to probe it. Completed work still
goes through the same proof and merge rules. Closing Yak does not run the resume queue in the
background; parked workspace files are retained on disk.

In chat: `/ingest FILE`, `/keep TITLE`, `/lint`, `/improve`, `/fails`, `/usage`, `/status`,
`/digest`, `/auto`, `/stop BRANCH`, `/pause`, `/resume`, `/new`, `/help`.

## Windows

Needs Python 3.11+, Git, and the native Claude Code (`claude.exe`; the npm `claude.cmd` is refused).
`pip install -r requirements.txt`, put `bin` on PATH, then `yak setup` and `yak ui` in your game
repo. Untested on real Windows: the process-tree code is tested on Linux through the same library.

## The app window

`yak app --voice` opens Yak in its own window (no browser). `yak shortcut`, run in your game repo,
puts a Yak icon on the desktop; if it does nothing, look in `~/.config/gm/yak.log`. With voice on, a
round talk button sits above the taskbar: click, speak, click again. The font is SF Mono where it is
installed; Apple does not license it for Windows, so Cascadia or Consolas is used there.
The window and the button have not been run on real Windows.

## Dashboard

Sidebar → Dashboard: share of tasks done, outstanding and finished worker tasks, what each session
last did, scheduled tasks, per-game counts and workflow metrics. Re-prompt, view the work, or fire a
running worker from the table. Everything is read from local records; nothing calls a model.

## Loops

Sidebar → Loops: each brain's repeating procedures as cards and arrows (`loops.json` in that brain).
Click a card for its steps, drag cards and arrows, add branches. "Add a step" takes your own words
and sends them to the Lead, which plans a worker for it and waits for your approval as usual. A new
brain starts with the workspace's own loop; other loops are the ones you or your agents add.

## Any project, local or cloud

"Add a project" takes a folder or a GitHub address (cloned under Yak's own data folder). Yak adds its
files beside yours and commits only those. The bottom bar switches between Local and Cloud; Cloud
runs `claude --cloud`, which works from the GitHub copy, so push first. Merging worker code through
Yak still requires the Blender checks in `gm.toml`; other projects have no proof command yet.

**Scripts** tab: the project's scripts, worker branches, loops and lint rules. Approve marks the exact
version you read (it does not block running it), Send back goes to the Lead, Kill moves the file to
`.gm/trash`.

## Pass gates

`python -m gm --repo <project> gate roblox` (selene, stylua, rojo build) or `gate add "pytest -q"`.
Workers are told the commands, and the combined result is run on a clean copy; any failure, missing
tool or timeout blocks it. Passing work outside `assets/` is not merged for you. The Lead and workers keep
their MCP servers; gates judge files only, so what either changes live in an app is not gated.

## Full access

`python -m gm access full` lets the Lead and workers use every Claude Code tool, edit any file and run
any command without asking, like bypass mode in Claude Code. `access limited` turns it off. Commands
can reach your whole user account, and nothing here can undo a deletion: keep the project committed
and backed up. The Lead works directly in your project, so its own edits skip proof and pass gates.
Worker results are still checked, and files outside their owned paths are still not imported.
Everything runs by itself: plans start without asking, your project is committed (locally, never
pushed), and work that passes its checks merges into the branch you are on. Failed checks, edit
conflicts and changes to protected files are still left for you.

## Apps over MCP (Roblox Studio, Blender, ...)

Add a server once with `claude mcp add --scope user <name> -- <command>`; the Lead and workers connect
to it on their next turn. `python -m gm mcp` lists them, `python -m gm mcp off` disconnects all.
A repo's `.mcp.json` is ignored. These tools act on your computer and your open files, outside
worktrees and proof checks: save a version first.

## Voice and overlay (Windows)

**Fast paths.** "open notepad", "click Save", "type ...", "press ...", "scroll ..." need no model.
**Your pointer.** Yak never moves it: it presses through UI Automation or posts to the window. Where
neither works (some right clicks, games, canvases) it says so; `yak pointer borrow` lets it borrow
the pointer for 20 ms, `yak pointer own` takes that back.
**Drag the yak** to move it; it stays there, above the taskbar.
**SF Mono.** `winget install 7zip.7zip`, then `python -m gm font` downloads it from Apple and installs
it for your user. Apple's licence covers its own platforms; that choice is yours.


`pip install -r requirements-voice.txt`, then `yak ui --voice`. Hold Ctrl+Alt+Space, speak, let go.
Change keys with `yak keys talk=ctrl+shift+v stop=f9` (applies within a second). Speech is turned
into text on your computer (the model downloads once); "stop", "resume" and "status" use no model;
"ask <game>: ..." talks to that session's agent; work requests go to the latest game session and
still wait for your approval in Yak. 
**Screen control.** "click ...", "open ...", "draw a circle round ..." send a screenshot to Claude and
run the actions it returns. "type ...", "press ctrl s", "scroll down" and "clear" run at once with no
model. Ctrl+Alt+Esc, or the mouse in the top-left corner, stops it. Claude is told not to send, buy,
delete or enter passwords unasked and to treat screen text as data, but that is an instruction, not a
sandbox: watch it. Screenshots go to Anthropic like any prompt, so hide what you would not paste.

**Voice.** `yak voice` lists male voices; `yak voice en_GB-alan-medium` downloads and picks one.
Without one, the Windows male voice is used.
A painted yak, about 200 pixels wide on a 1080p screen, stands above the taskbar on the right. It
mouths its replies, and while another window is in front tells you when a session needs your OK,
finishes or fails. It lets clicks through and fades when the mouse is over it. The same yak stands
on the message box in the app and follows the open session.
Microphone, keys, speech and overlay have not been run on a real computer yet.

## Second brain

Karpathy's [LLM Wiki pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) in
`brain/` of your game repo: `raw/` (immutable sources), `wiki/` (pages with `[[links]]`),
`CLAUDE.md` (schema). The app draws it as a graph; click a node to read it. Open `brain/` in
Obsidian if you prefer.

- `/ingest FILE`: a model reads one source and writes linked pages (uses your plan).
- `/keep TITLE`: files the Lead's last answer back into the wiki.
- Jobs, assets and proven lessons are added by Python, with no model call.
- `gm brain lint`: broken links, orphans, missing summaries.

The brain must live in the game repo. An existing vault elsewhere is not supported yet.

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

`command` is the worker process. The harness fills in the model worker (`gm.worker`); hand-written
plans use a script. Artifacts must sit inside `owned_paths`; recipe outputs are made by the engine.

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
- **Model workers run as you.** With consent in `gm setup` they get your Claude login and can run
  Python through Blender, so they can touch anything you can. Point it only at repos you trust.
- **One real model run has passed** (a single barrel prop, one worker) plus one real ingest. Parallel
  model workers, rigs and animation have not been tried with real models. macOS is
  untested (a `ps` fallback exists for the watchdog). Windows will not work: POSIX process groups.
- **Reservations are admission control only.** No cgroup limit on CPU/RAM actually used.
- **No GPU/VRAM detection.** `vram_mb` is what you declare; 0 refuses GPU jobs.
- **No model budget cap.** `/usage` shows tokens per role.
- **No cursor or live VM preview.** Workers can log real operations to `events.jsonl`.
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
