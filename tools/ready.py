"""What a project still lacks before others can use it, as a list an agent can work through. Changes nothing.

usage: ready product|research [FOLDER]     what is missing, most urgent first, each with what to ask an agent
       ready split SUBFOLDER               what ties this folder to the rest, and a brief for making it a project of its own
       ready merge OTHER_PROJECT           what clashes between this project and another, and a brief for joining them

It looks for signs, such as a file that is there. "Found nothing missing" does not prove the project works elsewhere.
"""
import re
import subprocess
import sys
from pathlib import Path

TEXT_MAX, BIG_MB, README_WORDS = 500_000, 10, 1200
SECRET = re.compile(r"AKIA[0-9A-Z]{16}|\bgh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{50}|\bsk-[A-Za-z0-9_-]{32,}|xox[bp]-[\w-]{20}|-----BEGIN [A-Z ]*PRIVATE KEY-----")
HOME = re.compile(r"(?:(?<![\w.])[A-Z]:[\\/]+Users[\\/]+|(?<![\w.])/home/|(?<![\w.:])/Users/)(?!(?:user|you|me|name|username|runner|\W))\w[\w.-]*", re.IGNORECASE)
LOCKS = {"package.json": ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb"), "Cargo.toml": ("Cargo.lock",), "go.mod": ("go.sum",)}


class Project:
    """The files of a project that git would publish, read once."""

    def __init__(self, folder):
        self.root = Path(folder).resolve()
        r = subprocess.run(["git", "-C", str(self.root), "ls-files", "-z"], capture_output=True, text=True, encoding="utf-8", check=False)
        if r.returncode:
            raise SystemExit(f"{self.root} is not a git repository: start one first, so it is clear which files would be published")
        self.files = [f for f in r.stdout.split("\0") if f and (self.root / f).is_file()]
        self.read = {}

    def text(self, f):
        if f not in self.read:
            p = self.root / f
            data = p.read_bytes() if p.stat().st_size <= TEXT_MAX else b"\0"
            self.read[f] = "" if b"\0" in data[:4000] else data.decode("utf-8", "replace")
        return self.read[f]

    def has(self, pattern):
        return [f for f in self.files if re.search(pattern, f, re.IGNORECASE)]

    def readme(self):
        return next((self.text(f) for f in self.has(r"^readme(\.\w+)?$")), "")

    def lines(self, rx, skip=None):
        """`file:line` of every match, never the match itself."""
        return [f"{f}:{n}" for f in self.files if not (skip and re.search(skip, f, re.IGNORECASE)) and rx.search(self.text(f))
                for n, ln in enumerate(self.text(f).splitlines(), 1) if rx.search(ln)]


def some(where, what):
    return f"{what}: {', '.join(where[:4])}{f' and {len(where) - 4} more' if len(where) > 4 else ''}" if where else None


def secrets(p):
    return some(p.has(r"(^|/)(\.env(\.(?!example|sample|template)\w+)?|id_rsa|.*\.(pem|p12|pfx))$") + p.lines(SECRET), "Looks like a password or key in")


def licence(p):
    return None if p.has(r"^(licen[cs]e|copying)(\.\w+)?$") else "No licence, so nobody may legally use it"


def one_computer(p):
    return some(p.lines(HOME, skip=r"(^|/)(changelog|.*\.lock$|package-lock)"), "Paths that exist on one computer only in")


def start(p):
    if not p.readme():
        return "No readme"
    return None if re.search(r"^(```|~~~|    \S)", p.readme(), re.MULTILINE) else "The readme gives no command to start with"


def length(p):
    n = len(p.readme().split())
    return f"The readme is {n} words long" if n > README_WORDS else None


def pinned(p):
    out = [f"{need} has no lock file" for need, locks in LOCKS.items() if need in p.files and not set(locks) & set(p.files)]
    loose = [f for f in p.has(r"^requirements[\w-]*\.txt$") if any(re.match(r"[A-Za-z]", ln) and not re.search(r"[=<>@]", ln) for ln in p.text(f).splitlines())]
    return "; ".join(out + [f"{f} names packages without a version" for f in loose]) or None


def tests(p):
    return None if p.has(r"(^|/)(tests?|__tests__|spec)/|(^|/|_|\.|-)(test|spec)s?[_.-]|(^|/)test_") else "No tests"


def ci_text(p):
    return "\n".join(p.text(f) for f in p.has(r"^\.github/workflows/.*\.ya?ml$|^\.gitlab-ci\.yml$|^azure-pipelines\.yml$|^\.circleci/"))


def ci(p):
    return None if ci_text(p) else "Nothing tests a change automatically"


def systems(p):
    found = [n for n in ("ubuntu", "windows", "macos") if n in ci_text(p).lower()]
    return f"Tested automatically only on {found[0]}" if len(found) == 1 else None


def versions(p):
    lacks = [] if p.has(r"^(changelog|changes|history|news)(\.\w+)?$") else ["changelog"]
    r = subprocess.run(["git", "-C", str(p.root), "tag"], capture_output=True, text=True, check=False)
    lacks += [] if r.stdout.strip() else ["tagged version"]
    return f"No {' and no '.join(lacks)}" if lacks else None


def big(p):
    return some([f for f in p.files if (p.root / f).stat().st_size > BIG_MB * 2 ** 20], f"Files over {BIG_MB} MB in git")


def cite(p):
    return None if p.has(r"^citation\.cff$") or re.search(r"@(article|misc|inproceedings|software)\{", p.readme()) else "No way to cite it"


def reproduce(p):
    return None if re.search(r"reproduc|replicat", p.readme(), re.IGNORECASE) else "The readme does not say how to reproduce the results"


def data(p):
    return None if re.search(r"^#+ .*\bdata", p.readme(), re.IGNORECASE | re.MULTILINE) else "The readme does not say where the data comes from or on what terms"


BOTH, PRODUCT, RESEARCH = ("product", "research"), ("product",), ("research",)
CHECKS = [   # (kinds, check, what to ask an agent), most urgent first
    (BOTH, secrets, "Check each place. If it is a real secret, stop and tell me to replace it at its source first: deleting the file leaves it in the history."),
    (BOTH, licence, "Explain in a few lines which licences fit this project and its dependencies, and ask me to choose. Don't choose for me."),
    (BOTH, one_computer, "Replace each with a setting, a relative path or the user's home folder, with a default that works on a clean computer."),
    (BOTH, start, "Write the shortest path from a clean computer to a first result, and run it exactly as written in a new folder before you finish."),
    (BOTH, pinned, "Pin what is installed, so that the same versions are used elsewhere, and check that a fresh install works."),
    (BOTH, tests, "Add tests for the few things a user would notice first if they broke."),
    (BOTH, ci, "Run the install and the tests automatically on every change."),
    (PRODUCT, systems, "Run the tests on Windows, macOS and Linux too, and fix what fails; or say in the readme which systems are supported."),
    (RESEARCH, reproduce, "Give one command that remakes each main result from the published inputs, run it, and compare with the stated numbers."),
    (RESEARCH, data, "State each dataset's source, version, licence and how to get it."),
    (RESEARCH, cite, "Add a CITATION.cff. Ask me for the authors and title."),
    (PRODUCT, versions, "Write a changelog from the git history and propose a version number. Don't tag or publish it without my yes."),
    (BOTH, big, "Say which are needed. Move the others out of git and give a download step. Ask me before rewriting history."),
    (BOTH, length, "Shorten it to what a new user needs, and move the rest to a guide. Lose no facts."),
]


def gaps(folder, kind):
    """[{id, what, ask}] of what is missing for a `product` or for `research`."""
    p = Project(folder)
    return [{"id": check.__name__, "what": what, "ask": ask} for kinds, check, ask in CHECKS if kind in kinds and (what := check(p))]


CODE = r"\.(py|[jt]sx?|mjs|cjs|go|rs|rb|java|kt|cs|php|sh|ps1|sql|ya?ml|toml|env[\w.]*|tf|ini|cfg|json)$|(^|/)(Dockerfile|Makefile|\.env[\w.]*)$"
TIES = {    # what two parts can share without importing each other: how code names it
    "setting": re.compile(r"(?:environ(?:\.get)?[\[(]\s*|getenv\(\s*|env::var\(\s*|ENV\[\s*)[\"']([A-Z][A-Z0-9_]{2,})|process\.env\.([A-Z][A-Z0-9_]{2,})|import\.meta\.env\.([A-Z][A-Z0-9_]{2,})|\$\{([A-Z][A-Z0-9_]{2,})"),
    "config key": re.compile(r"\b(?:config|cfg|conf|settings|options)(?:\.get\(\s*|\[\s*)[\"']([\w.-]{3,})[\"']", re.IGNORECASE),
    "database table": re.compile(r"\b(?:CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?|INSERT\s+INTO|DELETE\s+FROM|SELECT\b[^;\"'\n]*?\bFROM|JOIN|ALTER\s+TABLE)\s+[\"'`\[]?([A-Za-z_][\w.]{2,})|__tablename__\s*=\s*[\"'](\w+)|\bUPDATE\s+[\"'`\[]?([A-Za-z_]\w{2,})[\"'`\]]?\s+SET\b"),
    "data file": re.compile(r"[\"']([\w./\\-]*\w\.(?:db|sqlite3?|csv|tsv|parquet|jsonl?|npz|npy|pkl|h5|lock|ya?ml|toml))[\"']"),
    "port": re.compile(r"(?:localhost|127\.0\.0\.1|0\.0\.0\.0):(\d{2,5})|\bport\s*[=:]\s*[\"']?(\d{4,5})\b", re.IGNORECASE),
    "address": re.compile(r"[\"'](/api/[\w/-]{2,})")}
COMMON = {"package.json", "tsconfig.json", "pyproject.toml", "path", "home", "user", "node_env", "ci"}


def names(p, files):
    """{(kind, name): first file:line} for what these files share by name rather than by import."""
    out = {}
    for f in files:
        if re.search(CODE, f, re.IGNORECASE) and not re.search(r"(^|/)tests?/|(^|[/_.-])(test|spec|conftest)[_.-]", f):
            for n, ln in enumerate(p.text(f).splitlines(), 1):
                for kind, rx in TIES.items():
                    for m in rx.finditer(ln):
                        name = next(g for g in m.groups() if g)
                        name = Path(name.replace("\\", "/")).name if kind == "data file" else name
                        if name.lower() not in COMMON:
                            out.setdefault((kind, name), f"{f}:{n}")
    return out


def shared(a, b, say):
    """One line per kind of thing both sides name, with where each does."""
    return [some([f"{name} ({a[kind, name]} and {b[kind, name]})" for k, name in sorted(a.keys() & b.keys()) if k == kind], say.format(kind=kind)) for kind in TIES]


def split(folder, sub):
    p, sub = Project(folder), Path(sub).as_posix().strip("/")
    inside = [f for f in p.files if f.startswith(sub + "/")]
    if not inside:
        raise SystemExit(f"git tracks nothing in {sub}")
    outside = [f for f in p.files if f not in inside]

    def ties(users, used):
        names = {Path(f).stem for f in used if Path(f).suffix in (".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs")} - {"__init__", "index", "main", "conftest"}
        rx = re.compile(rf"\b(import|from|require|use|include)\b.*\b({'|'.join(map(re.escape, sorted(names)))})\b") if names else None
        return [f for f in users if rx and Path(f).suffix in (".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs") and any(rx.search(ln) for ln in p.text(f).splitlines())]
    return [some(ties(inside, outside), f"{sub} seems to use the rest, in"), some(ties(outside, inside), f"The rest seems to use {sub}, in"),
            *shared(names(p, inside), names(p, outside), "Both sides use the same {kind}")], (
        f"Make {sub} a project of its own. First list what it shares with the rest: imports, data files, settings, secrets, CI steps and deployment. "
        "Show me the plan and wait for my yes. Keep its git history (git subtree split), give it its own readme, licence, tests and CI, leave no copy behind, "
        "and finish only when both projects pass their tests from a clean clone.")


def merge(folder, other):
    a, b = Project(folder), Project(other)
    same = sorted({f.split("/")[0] for f in a.files} & {f.split("/")[0] for f in b.files} - {".gitignore", ".github", ".gitattributes"})

    def terms(p):
        return next((" ".join(p.text(f).split()[:3]) for f in p.has(r"^(licen[cs]e|copying)(\.\w+)?$")), "none")
    return [some(same, "Both have"), None if terms(a) == terms(b) else f"Licences differ: {terms(a)} and {terms(b)}",
            *shared(names(a, a.files), names(b, b.files), "Both use the same {kind}, maybe for different things")], (
        f"Bring {b.root.as_posix()} into {a.root.as_posix()} as a folder of its own. First compare their dependencies, settings, licences, names and CI. "
        "Show me the plan and wait for my yes. Keep both git histories (git subtree add), move one thing at a time with the tests passing after each, "
        "and join duplicate code only once a test covers it. Don't delete the old project.")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) in (1, 2) and argv[0] in BOTH:
        found = gaps(argv[1] if len(argv) == 2 else ".", argv[0])
        for n, g in enumerate(found, 1):
            print(f"{n}. {g['what']}\n   Ask: {g['ask']}")
        print(f"{len(found)} of {sum(argv[0] in c[0] for c in CHECKS)} checks found something missing")
        return 1 if found else 0
    if len(argv) == 2 and argv[0] in ("split", "merge"):
        facts, brief = {"split": split, "merge": merge}[argv[0]](".", argv[1])
        print("\n".join([f for f in facts if f] or ["Found nothing in common by name; there may still be ties."]) + f"\n\nAsk an agent:\n{brief}")
        return 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
