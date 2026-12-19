#!/usr/bin/env python3
"""Map changed files to project pipelines via .claude/pipelines.json.

Usage:
  git status --short | python3 .claude/scripts/map_pipelines.py
  python3 .claude/scripts/map_pipelines.py path/one.py path/two.md

Input: raw `git status --short` lines (status prefix + rename arrows are
stripped) or bare repo-relative paths.

Output:
  1. Per-pipeline hit list with role (`owner` via `paths`, `dependency` via
     `dependency_paths`, or legacy `inherited` via `parent`), docs, and inline rules.
  2. `RULE_FILE:` list — rule markdown files from pipeline `rule_files` or
     `.claude/rules/**/*.md` whose frontmatter `paths:` globs match the input
     (reviewers Read each in full and report `Rules read:`).
  3. `test consumers` — test files referencing touched source modules (mechanical
     candidate list for Step 4 targeted tests; prune by judgment).
  4. `unregistered` bucket for files with no owning pipeline.

Deterministic stdlib-only logic — the model reads the output and acts on it.
"""
import fnmatch
import json
import sys
from pathlib import Path

SOURCE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".kt", ".java", ".rs"}
TEST_DIRS = ("tests", "test", "__tests__", "spec")
SKIP_PARTS = {"_seal", "node_modules", ".git", "__pycache__", "dist", "build", "target"}
GENERIC_STEMS = {"index", "main", "init", "__init__", "mod", "lib", "app", "types", "utils"}


def find_registry():
    """Walk up from CWD to find .claude/pipelines.json."""
    cwd = Path.cwd().resolve()
    for parent in [cwd, *cwd.parents]:
        candidate = parent / ".claude" / "pipelines.json"
        if candidate.is_file():
            return candidate
    script_dir = Path(__file__).resolve().parent.parent
    candidate = script_dir / "pipelines.json"
    if candidate.is_file():
        return candidate
    return None


def normalize(line):
    """Extract the file path from a git-status line or bare path."""
    line = line.rstrip("\n")
    if not line.strip():
        return None
    if len(line) > 3 and line[2] == " ":
        line = line[3:]
    if " -> " in line:
        line = line.split(" -> ", 1)[1]
    return line.strip().strip('"').replace("\\", "/")


def matches(path, patterns):
    """Check if a path matches any of the glob patterns."""
    for pat in patterns:
        pat = pat.replace("\\", "/")
        if fnmatch.fnmatch(path, pat):
            return True
        if pat.endswith("/**") and path.rstrip("/") == pat[:-3]:
            return True
    return False


def expand_dirs(project_root, files):
    """Expand trailing-slash untracked directory entries so file globs match."""
    expanded = []
    for f in files:
        if f.endswith("/"):
            d = project_root / f.rstrip("/")
            if d.is_dir():
                children = [
                    str(p.relative_to(project_root)).replace("\\", "/")
                    for p in sorted(d.rglob("*"))
                    if p.is_file() and not (SKIP_PARTS & set(p.parts))
                ]
                if children:
                    expanded.extend(children)
                    continue
        expanded.append(f)
    return expanded


def resolve_parent_child(owner_names, reg):
    """Legacy fallback for registries that still use `"parent": "<P>"`.

    When a file matches both parent P and child C (where C declares
    `"parent": "P"`), C stays `"owner"` and P becomes `"inherited"`.
    """
    names = list(owner_names)
    if len(names) <= 1:
        return [(n, "owner") for n in names]
    parents_of = {n: reg[n].get("parent") for n in names}
    children = {n for n in names if parents_of[n] and parents_of[n] in names}
    inherited = {parents_of[n] for n in children}
    result = []
    for n in names:
        if n in inherited and n not in children:
            result.append((n, "inherited"))
        else:
            result.append((n, "owner"))
    return result


def classify(path, reg):
    """Classify one file into owner, inherited (legacy), and dependency hits."""
    raw_owners = [n for n, e in reg.items() if matches(path, e.get("paths", []))]
    resolved = resolve_parent_child(raw_owners, reg)
    owners = [n for n, role in resolved if role == "owner"]
    inherited = [n for n, role in resolved if role == "inherited"]
    already = set(raw_owners)
    dependencies = [
        n for n, e in reg.items()
        if n not in already and matches(path, e.get("dependency_paths", []))
    ]
    return {"owner": owners, "inherited": inherited, "dependency": dependencies}


def parse_frontmatter_paths(md_path):
    """Extract `paths:` or `globs:` list from YAML frontmatter (stdlib-only)."""
    try:
        lines = md_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    if not lines or lines[0].strip() != "---":
        return []
    fm = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        fm.append(line)
    patterns = []
    in_list = False
    for line in fm:
        stripped = line.strip()
        if stripped.startswith(("paths:", "globs:")):
            rest = stripped.split(":", 1)[1].strip()
            if rest.startswith("[") and rest.endswith("]"):
                for item in rest[1:-1].split(","):
                    cleaned = item.strip().strip('"').strip("'")
                    if cleaned:
                        patterns.append(cleaned)
                in_list = False
            elif rest:
                cleaned = rest.strip('"').strip("'")
                if cleaned:
                    patterns.append(cleaned)
                in_list = False
            else:
                in_list = True
        elif in_list:
            if stripped.startswith("- "):
                cleaned = stripped[2:].strip().strip('"').strip("'")
                if cleaned:
                    patterns.append(cleaned)
            elif stripped and not stripped.startswith("#"):
                in_list = False
    return patterns


def print_rule_files(project_root, files, hits, pipelines):
    """Print deduped RULE_FILE entries from pipelines and .claude/rules/**/*.md."""
    hit_by = {}

    for name, info in hits.items():
        entry = pipelines[name]
        matched_files = info["owner"] + info["inherited"] + info["dependency"]
        for rf in entry.get("rule_files", []):
            rf_norm = rf.replace("\\", "/")
            hit_by.setdefault(rf_norm, [])
            for f in matched_files:
                if f not in hit_by[rf_norm]:
                    hit_by[rf_norm].append(f)

    rules_dir = project_root / ".claude" / "rules"
    if rules_dir.is_dir():
        expanded = expand_dirs(project_root, files)
        for md in sorted(rules_dir.rglob("*.md")):
            pats = parse_frontmatter_paths(md)
            if not pats:
                continue
            rel = str(md.relative_to(project_root)).replace("\\", "/")
            for f in expanded:
                if matches(f, pats):
                    hit_by.setdefault(rel, [])
                    if f not in hit_by[rel]:
                        hit_by[rel].append(f)

    if not hit_by:
        return
    print("== rule files (Read each in full; reviewers report `Rules read:`) ==")
    for rule in sorted(hit_by):
        print(f"  RULE_FILE: {rule}  <- {', '.join(hit_by[rule])}")
    print()


def is_test_path(path):
    parts = set(Path(path).parts)
    if parts & set(TEST_DIRS):
        return True
    name = Path(path).name.lower()
    return (
        name.startswith("test_")
        or name.endswith(("_test.py", "_test.go", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.js"))
    )


def print_test_consumers(project_root, files):
    """Scan test directories for files referencing touched source modules."""
    src = [
        f for f in files
        if Path(f).suffix in SOURCE_EXTS and not is_test_path(f)
    ]
    if not src:
        return

    needles = {}
    for f in src:
        p = Path(f)
        stem = p.stem
        dotted = str(p.with_suffix("")).replace("/", ".")
        pats = set()
        if len(dotted) >= 4 and "/" in f:
            pats.add(dotted)
        if len(stem) >= 4 and stem.lower() not in GENERIC_STEMS:
            pats.add(stem)
        if pats:
            needles[f] = pats
    if not needles:
        return

    test_files = []
    for dirname in TEST_DIRS:
        tdir = project_root / dirname
        if tdir.is_dir():
            for tf in sorted(tdir.rglob("*")):
                if tf.is_file() and tf.suffix in SOURCE_EXTS and not (SKIP_PARTS & set(tf.parts)):
                    test_files.append(tf)
    if not test_files:
        return

    hits = {}
    for tf in test_files:
        try:
            text = tf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = str(tf.relative_to(project_root)).replace("\\", "/")
        for f, pats in needles.items():
            if any(pat in text for pat in pats):
                hits.setdefault(f, []).append(rel)

    if not hits:
        return
    print("== test consumers (targeted test candidates; prune by judgment) ==")
    for f in sorted(hits):
        names = hits[f]
        more = (
            f" (+{len(names) - 12} more -> grep -rn <symbol> across tests manually)"
            if len(names) > 12 else ""
        )
        print(f"  {f}  <- {', '.join(names[:12])}{more}")
    print()


def main():
    registry_path = find_registry()
    if not registry_path:
        print("ERROR: .claude/pipelines.json not found.")
        print("Run this script from your project root, or create the registry first.")
        print("See README.md for setup instructions.")
        return 1

    project_root = registry_path.parent.parent
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    pipelines = data.get("pipelines", data)

    raw = sys.argv[1:] or sys.stdin.read().splitlines()
    files = [f for f in (normalize(line) for line in raw) if f]
    if not files:
        print("No input files.")
        return 1

    hits, unregistered = {}, []
    for f in files:
        c = classify(f, pipelines)
        for role in ("owner", "inherited", "dependency"):
            for name in c[role]:
                hits.setdefault(name, {"owner": [], "inherited": [], "dependency": []})
                hits[name][role].append(f)
        if not c["owner"] and not c["inherited"]:
            unregistered.append(f)

    for name in sorted(hits):
        entry = pipelines[name]
        info = hits[name]
        if info["owner"]:
            role = "owner"
        elif info["inherited"]:
            role = "inherited"
        else:
            role = "dependency"
        tags = [role]
        if entry.get("group"):
            tags.append(f"group={entry['group']}")
        if entry.get("criticality"):
            tags.append(f"criticality={entry['criticality']}")
        if entry.get("parent"):
            tags.append(f"parent={entry['parent']}")
        print(f"== {name} ({'; '.join(tags)}) ==")
        if entry.get("summary"):
            print(f"  ({entry['summary']})")
        for f in info["owner"]:
            print(f"  file: {f}")
        for f in info["inherited"]:
            print(f"  inherited: {f}")
        for f in info["dependency"]:
            print(f"  dependency of: {f}")
        for d in entry.get("docs", []):
            print(f"  doc: {d}")
        for d in entry.get("external_docs", []):
            print(f"  external_doc: {d}")
        for r in entry.get("rules", []):
            print(f"  RULE: {r}")
        print()

    print_rule_files(project_root, files, hits, pipelines)
    print_test_consumers(project_root, files)

    if unregistered:
        print("== unregistered (consider adding to pipelines.json) ==")
        for f in unregistered:
            print(f"  {f}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
