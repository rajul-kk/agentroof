# Setup: installing, settings and shared files

The list of every tool is in [../README.md](../README.md).

## install.py

Links every `core/*` skill and each configured module into each harness skills folder (a junction on Windows), and
adds the seven hooks to each account's `settings.json`, run by the interpreter that ran the installer (an account
with the `devloop@agentroof` plugin enabled gets none, and loses any it had, since the plugin brings them). A module left
out of `--modules` (`all`, `none` or a list) has its links removed. A folder in the way, or a file it rewrites, is
backed up first. With no config file, `--apply` writes `~/.devstack.json` with the defaults (and `--modules`), lists in it every `~/.claude*` folder that
holds `projects` and `settings.json` as an account, copies
`LOCAL.example.md` to `LOCAL.md` if missing. The starter lints in `lints/` are copied into `memory_dir` when it has
no `INDEX.md` yet. Each run is recorded in `~/.devstack/install-<time>.json` for `--rollback`, which leaves any
file changed since the install as it is; running it twice changes nothing.
It exits 1 while a skill is missing or not linked; `untangle-codebase`, someone else's skill, is only mentioned.

`suite.py` is the installed package's `devloop`: `setup` downloads the suite and runs `install.py` with the core and `jobs` on a first
install, with the config's add-ons later, and with every add-on but a `commit-queue` that has no scheduler for `--all`.

## pack.py and hook.sh

`pack.py` writes the Claude Code marketplace (`.claude-plugin/marketplace.json`: a `devloop` plugin with `core/` and
every hook in `install.py`'s list, `devloop-skills` with only the skills that work alone, plus one plugin per module and extension, all sharing the repo root) and the
Codex plugin files (`.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, core only). `--check` exits 1
while any is stale; the suite runs it. The plugin hooks call `sh hook.sh <hook>`, which runs `hooks.py` with the first
of `python3`, `python`, `py` that starts. In a plugin hook (`CLAUDE_PLUGIN_ROOT` set) `skillcheck` expects no skill
links, and `stackconfig` takes `skills_dir` from where the tools sit when that folder holds `core/`.

## onboard.py

`onboard.py` (`devloop.py onboard`, `devloop.py detect`) is preview-first: it detects config, machine resources,
tools, harnesses, projects and active threads without mutating files or reading secrets. Presets (`autonomy`:
`supervised`, `balanced`, `autonomous`) map onto `stop_nudges`, `resume_idle_min` and `resume_max_per_day` while
preserving custom overrides unless `--force-preset` is given. `loop <full|no-triage> [--set step=value]` sets the
owner's loop (`loop` key, checked by `stackconfig.loop_steps`). With `--project <folder>` it holds for that project only. `settings
[name=value]... [--project <folder>]` lists or changes the switches in `stackconfig.SETTINGS`: checks, queue order and priority, and the house rules, whose
text is in `OPTIONAL.md`. A project's value wins over the machine's (`settings`, `projects` keys). `install.py` writes the house rules that are on for the machine into the
instruction files; the session hook adds or lifts those that differ in a project, so tools without that hook only follow the machine's. `enroll-agent`, `unenroll-agent`, `enroll-project` and
`unenroll-project` validate changes and write only on `--apply` under `<config>.lock`, backing up the
old file and writing a digest-checked rollback record beside the event log (`onboard rollback <record>` spares edits
made since apply). Default `autonomy` (`""`), `resources` (`{}`) and `loop` (`{}`) are omitted on write for older-release
compatibility. `resources` and `budgets` are edited in the file
itself; a bad value is refused when it is read.

## stackconfig.py and stalelock.py

`stackconfig` reads `~/.devstack.json` (or `$DEVSTACK_CONFIG`) over defaults under the home folder; values of the wrong type (except `loop`, which falls back to the full loop) and unknown keys
are an error, so a typo can't fall back to a default silently. `names` gives a project folder another name on the dashboard. `loop_steps` resolves the owner's `loop` (a preset
from `LOOP_PRESETS` plus step overrides) over the full loop; an invalid value gets the full loop, and `strict`
raises instead (onboarding's check). `agents for triage` returns no one while `triage` is off. `stalelock` holds OS file locks (`FileLock`, which `taskgraph.locked` extends for shared graphs), atomic writes and,
for the slot directories, renames a stale lock to a unique name before deleting it, so only one waiter wins, and puts it back
if a live holder took it meanwhile.
