"""Autonomy presets, the loop, enrollment and rollback, and a look at what detection.py finds.

CLI: python onboard.py [status [--json]]
     | detect [--roots DIR ...] [--max-depth N] [--json]
     | preset <supervised|balanced|autonomous> [--force-preset] [--apply] [--json]
     | loop <full|no-triage> [--set STEP=VALUE]... [--apply] [--json]
     | enroll-agent <name> --roles r1,r2 [--channel STR] [--apply] [--json]
     | unenroll-agent <name> [--apply] [--json]
     | enroll-project [DIR | --here] [--default-tasks] [--init-tasks] [--orchestration] [--apply] [--json]
     | unenroll-project [DIR | --here] [--apply] [--json]
     | rollback <record.json>
"""
import argparse
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

import agents
import eventlog
import flags
import handoffs
import slots
import stackconfig
import taskgraph
from detection import describe, detect, is_staged

PRESETS = {
    "supervised": {"stop_nudges": 0, "resume_idle_min": 60, "resume_max_per_day": 0},
    "balanced": {"stop_nudges": 4, "resume_idle_min": 30, "resume_max_per_day": 4},
    "autonomous": {"stop_nudges": 8, "resume_idle_min": 15, "resume_max_per_day": 12},
}
OMIT_IF_DEFAULT = {"autonomy": "", "resources": {}, "loop": {}, "settings": {}, "projects": {}}


def _norm(path):
    return Path(path).resolve().as_posix()


def read_raw_config(cfg_path=None):
    """Read raw config JSON if present and verify keys against stackconfig.DEFAULTS."""
    path = Path(cfg_path) if cfg_path else stackconfig.config_path()
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected a JSON object")
    unknown = sorted(set(raw) - set(stackconfig.DEFAULTS))
    if unknown:
        raise ValueError(f"{path}: unknown keys {unknown}; known: {sorted(stackconfig.DEFAULTS)}")
    return raw


def _merged_cfg(raw, base=None):
    cfg = dict(stackconfig.DEFAULTS if base is None else base)
    cfg.update(raw)
    return cfg


def validate_budgets(budgets):
    """Validate CFG['budgets'] entries with the same contract as usage.budgets()."""
    if budgets is None or budgets == {}:
        return {}
    if not isinstance(budgets, dict):
        raise ValueError('budgets: must be {"<resource>": {"limit": 30, "per": "7d", "warn": 0.8}}')
    out = {}
    for name, e in budgets.items():
        try:
            assert re.fullmatch(r"\w[\w.-]*", name) and isinstance(e, dict) and set(e) <= {"limit", "per", "warn"}
            limit = e["limit"]
            warn = e.get("warn", 0.8)
            assert all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (limit, warn))
            assert math.isfinite(limit) and limit > 0 and 0 < warn <= 1
            flags.hours(e["per"])
            out[name] = dict(e)
        except (AssertionError, KeyError, TypeError, ValueError, argparse.ArgumentTypeError):
            raise ValueError(f"budgets.{name}: needs limit > 0, per like 5h or 7d, optional warn in (0, 1]; got {e!r}") from None
    return out


def validate_config_obj(raw):
    """Validate the full config values managed by onboarding."""
    if "autonomy" in raw and raw["autonomy"] not in ("", *PRESETS):
        raise ValueError(f"autonomy: expected '', {', '.join(PRESETS)}; got {raw['autonomy']!r}")
    if "loop" in raw:
        stackconfig.loop_steps(raw, strict=True)
    if bad := stackconfig.settings_problem(raw):
        raise ValueError(bad)
    if "resources" in raw:
        slots.validate_resources(raw["resources"])
    if "budgets" in raw:
        validate_budgets(raw["budgets"])
    if "agents" in raw:
        agents.registry(_merged_cfg(raw))
    if "orchestration" in raw and (
        not isinstance(raw["orchestration"], list) or not all(isinstance(p, str) and p.strip() for p in raw["orchestration"])
    ):
        raise ValueError("orchestration: expected a list of absolute folder strings")


def _clean_for_write(raw):
    out = dict(raw)
    for k, default in OMIT_IF_DEFAULT.items():
        if k in out and out[k] == default:
            del out[k]
    return out


def preset_patch(name, raw_cfg, force=False):
    """Build updated config setting `autonomy` preset while preserving owner overrides."""
    if name not in PRESETS:
        raise ValueError(f"unknown preset {name!r}; expected {', '.join(PRESETS)}")
    out = dict(raw_cfg)
    old = raw_cfg.get("autonomy", "")
    old_vals = PRESETS.get(old, {})
    preserved, warnings = [], []
    out["autonomy"] = name
    for k, target in PRESETS[name].items():
        if force or k not in raw_cfg or raw_cfg[k] == stackconfig.DEFAULTS[k] or raw_cfg[k] == old_vals.get(k):
            out[k] = target
        else:
            preserved.append(k)
    if preserved:
        warnings.append(f"preserved custom overrides: {', '.join(preserved)} (use --force-preset to replace)")
    if name == "autonomous" and not out.get("resume_cmd"):
        warnings.append("resume_cmd is empty: automatic idle relaunch stays off until you set it")
    return out, preserved, warnings


def project_key(raw_cfg, folder):
    """How the config spells this project's folder: as it is there already, else its main checkout's full path."""
    home = stackconfig.project_folder(folder)
    return next((k for k in raw_cfg.get("projects", {}) if stackconfig.same(k, home)), home.as_posix())


def settings_patch(raw_cfg, sets, project=None):
    """Config with `name=value` settings changed, for the machine or one project; `default` takes a setting out again."""
    projects = dict(raw_cfg.get("projects", {}))
    key = project_key(raw_cfg, project) if project else None
    mine = dict(projects.get(key, {}) if project else raw_cfg.get("settings", {}))
    for s in sets:
        k, eq, v = s.partition("=")
        if not eq or k not in stackconfig.SETTINGS:
            raise ValueError(f"expected name=value; got {s!r}. Settings: {', '.join(stackconfig.SETTINGS)}")
        if v == "default":
            mine.pop(k, None)
        else:
            mine[k] = {"on": True, "true": True, "off": False, "false": False}.get(v.lower(), v)
    out = {**raw_cfg, "projects": {**{k: v for k, v in projects.items() if k != key}, **({key: mine} if mine else {})}} if project else {**raw_cfg, "settings": mine}
    if bad := stackconfig.settings_problem(out):
        raise ValueError(bad)
    return out


def settings_text(cfg, project=None):
    """Every setting with its value here and where that comes from."""
    here = cfg["projects"].get(project_key(cfg, project), {}) if project else {}
    out = [f"Settings for {project_key(cfg, project) if project else 'every project on this computer'}:"]
    for name, (values, what) in stackconfig.SETTINGS.items():
        now = stackconfig.setting(name, project, cfg if project else {**cfg, "projects": {}})
        said = {True: "on", False: "off"}.get(now, now)
        source = "this project" if name in here else "every project" if name in cfg["settings"] else "default"
        out.append(f"  {name:17} {said:9} {what} ({source}{'; or ' + ', '.join(v for v in values if v != now) if isinstance(now, str) else ''})")
    return "\n".join([*out, "Change one: agentroof settings <name>=<on|off|value|default> [--project .] [--apply]"])


def loop_patch(raw_cfg, preset, sets=(), project=None):
    """Config with `loop` set to `preset` plus `step=value` changes (on/off, or a review mode), checked before use."""
    new = {} if preset == "full" else {"preset": preset}
    for s in sets:
        k, eq, v = s.partition("=")
        if not eq or k == "preset":
            raise ValueError(f"--set expects step=value for a step, not the preset; got {s!r}")
        new[k] = v if k == "review" else {"on": True, "true": True, "off": False, "false": False}.get(v.lower(), v)
    stackconfig.loop_steps({"loop": new}, strict=True)
    if not project:
        return {**raw_cfg, "loop": new}
    key, projects = project_key(raw_cfg, project), raw_cfg.get("projects", {})
    out = {**raw_cfg, "projects": {**projects, key: {**projects.get(key, {}), "loop": new}}}
    return out


def enroll_agent_patch(raw_cfg, name, roles, channel=""):
    """Add or update an agent entry in config after validating via agents.registry."""
    out = dict(raw_cfg)
    ag = dict(raw_cfg.get("agents", {}))
    entry = {"roles": list(roles)}
    if channel:
        entry["channel"] = channel
    ag[name] = entry
    out["agents"] = ag
    agents.registry(_merged_cfg(out))
    return out


def unenroll_agent_patch(raw_cfg, name):
    """Remove `name` from config agents, warning about open handoffs."""
    ag = dict(raw_cfg.get("agents", {}))
    if name not in ag:
        raise ValueError(f"agent {name!r} is not registered")
    del ag[name]
    out = dict(raw_cfg)
    out["agents"] = ag
    warnings = []
    try:
        open_ho = [h for h, x in handoffs.load().items() if x.get("agent") == name and x.get("state") in handoffs.OPEN]
        if open_ho:
            warnings.append(f"{name} has open handoffs: {', '.join(open_ho)}")
    except Exception:  # noqa: BLE001
        pass
    return out, warnings


def enroll_project_patch(raw_cfg, folder, *, default_tasks=False, orchestration=False, cfg=None):
    """Add a project to default `tasks` and/or `orchestration` without touching `modules`."""
    p = Path(folder).resolve()
    if not p.is_dir():
        raise ValueError(f"project folder does not exist: {p}")
    out = dict(raw_cfg)
    warnings = []
    if default_tasks:
        out["tasks"] = (p / "tasks.json").as_posix()
    if orchestration:
        cur = [_norm(o) for o in raw_cfg.get("orchestration", [])]
        target = p.as_posix()
        if target not in cur:
            cur.append(target)
        out["orchestration"] = cur
        eff_cfg = _merged_cfg(out, cfg)
        if stackconfig.EXT not in eff_cfg.get("modules", []):
            warnings.append("orchestration-ext is not in modules; enable it with install.py --modules ...,orchestration-ext")
    return out, warnings


def unenroll_project_patch(raw_cfg, folder):
    """Remove exact resolved folder match from `orchestration`."""
    target = _norm(folder)
    cur = list(raw_cfg.get("orchestration", []))
    kept = [o for o in cur if _norm(o) != target]
    if len(kept) == len(cur):
        raise ValueError(f"project {target} is not in orchestration")
    out = dict(raw_cfg)
    out["orchestration"] = kept
    return out


def render_diff(old_raw, new_raw, cfg_path):
    """Unified diff between serialized old and new config dicts."""
    old_c, new_c = _clean_for_write(old_raw), _clean_for_write(new_raw)
    if old_c == new_c:
        return ""
    old_txt = json.dumps(old_c, indent=2) + "\n" if old_c else ""
    new_txt = json.dumps(new_c, indent=2) + "\n" if new_c else ""
    return "".join(difflib.unified_diff(
        old_txt.splitlines(True), new_txt.splitlines(True),
        fromfile=f"{cfg_path} (current)", tofile=f"{cfg_path} (proposed)",
    ))


def apply_config(cfg_path, new_raw, *, record_dir=None, init_tasks=None, write_cfg=True, expect=None):
    """Validate, back up, atomically write config and record a sha256 rollback entry; LookupError, with nothing
    written, if the config is no longer `expect`."""
    path = Path(cfg_path).resolve()
    validate_config_obj(new_raw)
    cleaned = _clean_for_write(new_raw)
    text = json.dumps(cleaned, indent=2) + "\n"
    rec_root = Path(record_dir) if record_dir else Path(eventlog.LOG).parent
    rec_root.mkdir(parents=True, exist_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
    rec = {"time": stamp, "path": path.as_posix(), "wrote_config": bool(write_cfg), "existed": False, "backup": None, "sha": None}
    if write_cfg:
        with taskgraph.locked(path):
            if expect is not None and read_raw_config(path) != expect:
                raise LookupError("the config changed since this preview; preview it again")
            existed = path.exists()
            backup = None
            if existed:
                bdir = rec_root / f"backup-onboard-{stamp}"
                bdir.mkdir(parents=True, exist_ok=True)
                backup = bdir / path.name
                shutil.copy2(path, backup)
            taskgraph.write_atomic(path, text)
            rec.update(existed=existed, backup=backup.as_posix() if backup else None,
                       sha=hashlib.sha256(path.read_bytes()).hexdigest())
    if init_tasks is not None:
        tp = Path(init_tasks).resolve()
        if not tp.exists():
            tp.parent.mkdir(parents=True, exist_ok=True)
            taskgraph.write_atomic(tp, json.dumps({"tasks": {}, "ambitions": {}}, indent=2) + "\n")
            rec["init_tasks"] = {"path": tp.as_posix(), "sha": hashlib.sha256(tp.read_bytes()).hexdigest()}
    rec_path = rec_root / f"onboard-{stamp}.json"
    taskgraph.write_atomic(rec_path, json.dumps(rec, indent=2) + "\n")
    return rec_path


def rollback_config(record_path):
    """Restore config and remove created tasks.json from a record unless edited since apply."""
    rec = json.loads(Path(record_path).read_text(encoding="utf-8"))
    path = Path(rec["path"])
    if rec.get("wrote_config", True):
        with taskgraph.locked(path):
            if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() != rec.get("sha"):
                raise SystemExit(f"kept, changed since onboarding: {path} (backup: {rec.get('backup') or 'none'})")
            if rec.get("existed") and rec.get("backup"):
                taskgraph.write_atomic(path, Path(rec["backup"]).read_text(encoding="utf-8"))
            elif not rec.get("existed") and path.exists():
                path.unlink()
    if init := rec.get("init_tasks"):
        tp = Path(init["path"])
        if tp.exists():
            if hashlib.sha256(tp.read_bytes()).hexdigest() != init.get("sha"):
                raise SystemExit(f"kept, changed since onboarding: {tp}")
            tp.unlink()
    return path


def release_warning(raw, new_raw, cfg):
    added = [k for k in OMIT_IF_DEFAULT if k not in raw and k in _clean_for_write(new_raw)]
    if added and is_staged(cfg["tools_dir"]):
        return [f"staged release detected: writing {added} requires rollback targets with updated stackconfig.py"]
    return []


def _preview_or_apply(cfg_file, raw, new_raw, warnings, *, apply=False, as_json=False, init_tasks=None, cfg=None):
    warnings = list(warnings) + release_warning(raw, new_raw, cfg or stackconfig.load(cfg_file))
    diff = render_diff(raw, new_raw, cfg_file)
    will_init = Path(init_tasks).resolve().as_posix() if init_tasks is not None else None
    changed = bool(diff or will_init)
    rec = None
    if apply and changed:
        rec = apply_config(cfg_file, new_raw, init_tasks=init_tasks, write_cfg=bool(diff))
    payload = {"path": cfg_file.as_posix(), "applied": bool(rec), "changed": changed,
               "diff": diff, "init_tasks": will_init, "warnings": warnings,
               "record": rec.as_posix() if rec else None}
    if as_json:
        print(json.dumps(payload, indent=2, allow_nan=False))
        return 0
    if diff:
        print(diff)
    if will_init:
        print(f"would create {will_init}" if not rec else f"created {will_init}")
    if not changed:
        print("no config changes")
    for w in warnings:
        print(f"warning: {w}")
    if rec:
        print(f"applied; rollback record: {rec}")
    elif changed:
        print("preview only (re-run with --apply to write)")
    return 0


def _resolve_project_arg(ap, folder, here, init_tasks=False, allow_init=False):
    if folder and here:
        ap.error("use either a folder path or --here, not both")
    if here:
        found = taskgraph.project_tasks(os.getcwd(), default=False)
        if found:
            return found.resolve().parent
        if init_tasks:
            return Path(os.getcwd()).resolve()
        hint = " (pass --init-tasks or a folder)" if allow_init else " (pass a folder)"
        ap.error(f"--here found no tasks.json above the current folder{hint}")
    return Path(folder or os.getcwd()).resolve()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv) or ["status"]
    ap = argparse.ArgumentParser(prog="onboard.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("detect")
    p.add_argument("--roots", nargs="*", default=[])
    p.add_argument("--max-depth", type=int, default=2)
    p.add_argument("--no-processes", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("preset")
    p.add_argument("name", choices=sorted(PRESETS))
    p.add_argument("--force-preset", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("loop")
    p.add_argument("preset", choices=sorted(stackconfig.LOOP_PRESETS))
    p.add_argument("--set", action="append", default=[], metavar="STEP=VALUE")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p.add_argument("--project", metavar="FOLDER")

    p = sub.add_parser("settings")
    p.add_argument("sets", nargs="*", metavar="NAME=VALUE")
    p.add_argument("--project", metavar="FOLDER")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("enroll-agent")
    p.add_argument("name")
    p.add_argument("--roles", required=True)
    p.add_argument("--channel", default="")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("unenroll-agent")
    p.add_argument("name")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("enroll-project")
    p.add_argument("folder", nargs="?")
    p.add_argument("--here", action="store_true")
    p.add_argument("--default-tasks", action="store_true")
    p.add_argument("--init-tasks", action="store_true")
    p.add_argument("--orchestration", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("unenroll-project")
    p.add_argument("folder", nargs="?")
    p.add_argument("--here", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("rollback")
    p.add_argument("record")

    a = ap.parse_args(argv)
    cfg_file = stackconfig.config_path()
    try:
        if a.cmd == "rollback":
            print(f"restored: {rollback_config(a.record)}")
            return 0
        raw = read_raw_config(cfg_file)
        if a.cmd in ("status", "detect"):
            roots = a.roots if a.cmd == "detect" else ()
            depth = a.max_depth if a.cmd == "detect" else 2
            procs = not a.no_processes if a.cmd == "detect" else False
            info = detect(cfg_path=cfg_file, roots=roots, max_depth=depth, include_processes=procs)
            print(json.dumps(info, indent=2, allow_nan=False) if a.json else describe(info))
            return 0
        if a.cmd == "preset":
            new_raw, _, warnings = preset_patch(a.name, raw, force=a.force_preset)
            return _preview_or_apply(cfg_file, raw, new_raw, warnings, apply=a.apply, as_json=a.json)
        if a.cmd == "loop":
            return _preview_or_apply(cfg_file, raw, loop_patch(raw, a.preset, a.set, a.project), [], apply=a.apply, as_json=a.json)
        if a.cmd == "settings":
            if not a.sets:
                print(settings_text(_merged_cfg(raw), a.project))
                return 0
            code = _preview_or_apply(cfg_file, raw, settings_patch(raw, a.sets, a.project), [], apply=a.apply, as_json=a.json)
            if a.apply and not a.project and {s.split("=")[0] for s in a.sets} & set(stackconfig.optional_rules(stackconfig.CFG["skills_dir"])):
                print("run `agentroof setup --apply` too, so agents without the session hook read the new rules")
            return code
        if a.cmd == "enroll-agent":
            roles = [r.strip() for r in a.roles.split(",") if r.strip()]
            new_raw = enroll_agent_patch(raw, a.name, roles, a.channel)
            return _preview_or_apply(cfg_file, raw, new_raw, [], apply=a.apply, as_json=a.json)
        if a.cmd == "unenroll-agent":
            new_raw, warnings = unenroll_agent_patch(raw, a.name)
            return _preview_or_apply(cfg_file, raw, new_raw, warnings, apply=a.apply, as_json=a.json)
        if a.cmd == "enroll-project":
            target = _resolve_project_arg(ap, a.folder, a.here, a.init_tasks, allow_init=True)
            new_raw, warnings = enroll_project_patch(raw, target, default_tasks=a.default_tasks, orchestration=a.orchestration)
            init_path = (target / "tasks.json") if a.init_tasks and not (target / "tasks.json").exists() else None
            if a.init_tasks and init_path is None:
                warnings.append(f"{target / 'tasks.json'} already exists; left untouched")
            return _preview_or_apply(cfg_file, raw, new_raw, warnings, apply=a.apply, as_json=a.json, init_tasks=init_path)
        if a.cmd == "unenroll-project":
            target = _resolve_project_arg(ap, a.folder, a.here)
            new_raw = unenroll_project_patch(raw, target)
            return _preview_or_apply(cfg_file, raw, new_raw, [], apply=a.apply, as_json=a.json)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    return 0


if __name__ == "__main__":
    sys.exit(main())
