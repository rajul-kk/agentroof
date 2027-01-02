"""What a task cost in tokens, at the API's list prices, read from the transcripts of the session that held it (docs/tasks.md)."""
import contextlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
from stackconfig import CFG

# $ per million tokens (platform.claude.com pricing, 1 Jan 2027): input, output, cache read as a share of input; the first name that fits counts
PRICES = (("fable-5-2", 8, 40, .025), ("mythos-5-2", 8, 40, .025), ("fable-5-1", 10, 50, .025), ("mythos-5-1", 10, 50, .025), ("fable", 10, 50, .1), ("mythos", 10, 50, .1),
          ("opus-5-5", 4, 20, .05), ("opus-5-6", 4, 20, .05), ("opus", 5, 25, .1),
          ("sonnet-5-5", 2, 10, .05), ("sonnet-5-6", 2, 10, .05), ("sonnet-5", 2, 10, .1), ("sonnet", 3, 15, .1),
          ("haiku-5", .1, .5, .1), ("haiku", 1, 5, .1))
LONG_PROMPT, LONG_TIMES = 100_000, 5    # Haiku 5.5 alone costs more past this length


def dollars(model, usage):
    """The list price of one reply; 0 for a model without a known price."""
    name, into, out, cached = next((p for p in PRICES if p[0] in model), ("", 0, 0, 0))
    new, wrote, read = (usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    times = (LONG_TIMES if name == "haiku-5" and new + wrote + read > LONG_PROMPT else 1) * (2 if usage.get("speed") == "fast" else 1)
    return times * (into * (new + 1.25 * (wrote - hour) + 2 * hour + cached * read) + out * (usage.get("output_tokens") or 0)) / 1e6


def replies(path, cache):
    """{message id: (time, $)} of one transcript; `cache` keeps what was read, so a growing file is read once."""
    at, seen = cache.get(path, (0, {}))
    if path.stat().st_size > at:
        with open(path, "rb") as fh:
            fh.seek(at)
            for line in fh:
                if not line.endswith(b"\n"):    # still being written
                    break
                at += len(line)
                if b'"usage"' not in line or b'"assistant"' not in line:
                    continue
                with contextlib.suppress(json.JSONDecodeError):
                    rec = json.loads(line)
                    msg = rec.get("message")
                    if rec.get("type") == "assistant" and msg.get("usage"):
                        # a reply is written once per block, each line with the whole reply's count so far
                        seen[msg["id"]] = (datetime.fromisoformat(rec["timestamp"].replace("Z", "+00:00")), dollars(msg["model"], msg["usage"]))
        cache[path] = (at, seen)
    return seen


def last_day(transcripts, cache, now=None):
    """{session prefix: $} of the last 24 hours, its helpers included."""
    since, out, seen = (now or datetime.now()).astimezone() - timedelta(days=1), {}, set()
    recent = [(tr.stat().st_mtime, tr) for tr in transcripts]
    for _, tr in sorted(r for r in recent if r[0] >= since.timestamp()):
        total = 0
        for f in (tr, *tr.with_suffix("").glob("subagents/**/*.jsonl")):
            for mid, (when, usd) in replies(f, cache).items():
                if when >= since and mid not in seen:    # a forked session repeats its parent's replies
                    seen.add(mid)
                    total += usd
        out[tr.name[:8]] = out.get(tr.name[:8], 0) + total
    return out


def held(agent, events):
    """[(start, end, graph, task)] of each time `agent` held a task, as far back as the event log goes."""
    out, going = [], {}
    for e in events:
        if e.get("job") != "taskgraph" or not e.get("task"):
            continue
        key, at = (e.get("tasks"), e["task"]), datetime.fromisoformat(e["t"]).astimezone()
        if e["event"] in ("claimed", "renewed"):
            mine = going.get(key)
            until = datetime.fromisoformat(e["until"]).astimezone() if e.get("until") else None
            if e.get("agent") != agent:
                until = None
            elif mine and (not mine[1] or at <= mine[1]):
                going[key] = (mine[0], until)
                continue
            if mine:
                out.append((mine[0], min(at, mine[1] or at), *key))
                del going[key]
            if e.get("agent") == agent:
                going[key] = (at, until)
        elif key in going:
            start, until = going.pop(key)
            out.append((start, min(at, until or at), *key))
    return out + [(start, until, *key) for key, (start, until) in going.items()]


def spent(graph, tid, claim, at=None, events=None, cache=None):
    """$ for one claim up to `at`, or None when its session has no transcript here. Tasks held at the same moment share it equally."""
    sid, cache = claim["agent"].split(":")[-1], {} if cache is None else cache
    if "at" not in claim or not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f-]+)?", sid):
        return None
    files = [f for acct in CFG["account_dirs"] for p in (f"{sid}*.jsonl", f"{sid}*/subagents/**/*.jsonl") for f in Path(acct, "projects").glob("*/" + p)]
    if not files:
        return None
    start, end = datetime.fromisoformat(claim["at"]).astimezone(), (at or datetime.now()).astimezone()
    end = min(end, datetime.fromisoformat(claim["until"]).astimezone())
    others = [s for s in held(claim["agent"], eventlog.tail(0) if events is None else events) if s[2:] != (graph, tid)]
    found = {}
    for f in files:
        if f.stat().st_mtime >= start.timestamp():
            found.update(replies(f, cache))
    return sum(usd / (1 + sum(s[0] <= when and (s[1] is None or when <= s[1]) for s in others)) for when, usd in found.values() if start <= when <= end)
