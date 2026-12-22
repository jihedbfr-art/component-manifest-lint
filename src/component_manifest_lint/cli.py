"""Command line: component-manifest-lint PATH [PATH ...]"""
import argparse
from fnmatch import fnmatch
from functools import lru_cache
from glob import glob
import json
import sys
from pathlib import Path

from .lint import ERROR, WARN, lint_text
from .sarif import report

SUFFIXES = (".yaml", ".yml")
LABELS = {
    "en": {"head": "| File | Rule | Severity | Where | Message |", "none": "No findings.", "nocomp": "no Component found in {path}"},
    "fr": {"head": "| Fichier | Règle | Gravité | Où | Message |", "none": "Aucun constat.", "nocomp": "aucun Component trouvé dans {path}"},
}


def _inputs(names, excluded):
    """Expand directories and glob patterns to (path, found) pairs, sorted and without duplicates.

    `found` is True for a file met while walking a directory: the caller may skip it with a warning.
    """
    out = {}
    for name in names:
        if Path(name).is_dir():
            matches = [(p, p.relative_to(name).as_posix(), True) for p in Path(name).rglob("*")
                       if p.is_file() and p.suffix.lower() in SUFFIXES]
        elif not Path(name).exists() and any(c in name for c in "*?["):
            matches = [(Path(p), Path(p).as_posix(), False) for p in glob(name, recursive=True) if Path(p).is_file()]
            if not matches:
                raise ValueError(f"no file matches {name}")
        else:
            out[Path(name)] = False  # named explicitly: never excluded, errors are not skipped
            continue
        for path, relative, found in matches:
            if not any(fnmatch(relative, pattern) or fnmatch(path.as_posix(), pattern) for pattern in excluded):
                out[path] = out.get(path, True) and found
    return sorted(out.items(), key=lambda item: item[0].as_posix())


@lru_cache(maxsize=1)
def _parser():
    parser = argparse.ArgumentParser(prog="component-manifest-lint",
                                     description="Check Component manifests (YAML) against the published schema. Offline.")
    parser.add_argument("files", nargs="+", metavar="PATH", help="file, directory or glob pattern")
    parser.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                        help="glob pattern of files to leave out of directories and patterns; repeatable")
    parser.add_argument("--lang", choices=("en", "fr"), default="en")
    parser.add_argument("--format", choices=("text", "json", "md", "sarif"), default="text")
    parser.add_argument("--fail-on", choices=("error", "warn", "never"), default="error")
    return parser


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    rows, sarif_rows, status = [], [], 0
    try:
        inputs = _inputs(args.files, args.exclude)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    checked = 0
    for path, found in inputs:
        try:
            results, count = lint_text(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            reason = f"cannot read {path}: {error.strerror or error}" if isinstance(error, OSError) else f"{path}: {error}"
            if not found:
                print(f"error: {reason}", file=sys.stderr)
                return 2
            print(f"warning: skipped, {reason}", file=sys.stderr)
            continue
        checked += 1
        if count == 0:
            print("warning: " + LABELS[args.lang]["nocomp"].format(path=path), file=sys.stderr)
        sarif_rows.extend((path, index, finding) for index, finding in results)
        rows.extend((f"{path}#{index}" if count > 1 else str(path), index, finding) for index, finding in results)
    if not checked:
        print("error: no readable YAML file in " + ", ".join(args.files), file=sys.stderr)
        return 2
    bad = {"error": (ERROR,), "warn": (ERROR, WARN), "never": ()}[args.fail_on]
    if any(f.severity in bad for _, _, f in rows):
        status = 1
    if args.format == "sarif":
        print(json.dumps(report(sarif_rows, args.lang), ensure_ascii=False, indent=2))
    elif args.format == "json":
        print(json.dumps([{"file": p, "document": i, "rule": f.rule, "severity": f.severity, "where": f.where,
                           "message": f.message(args.lang)} for p, i, f in rows], ensure_ascii=False, indent=2))
    elif args.format == "md":
        print(LABELS[args.lang]["head"] + "\n|---|---|---|---|---|")
        for p, _, f in rows:
            print(f"| {p} | {f.rule} | {f.severity} | `{f.where}` | {f.message(args.lang)} |")
    else:
        for p, _, f in rows:
            print(f"{f.severity.upper():5} {f.rule} {p} {f.where}: {f.message(args.lang)}")
        if not rows:
            print(LABELS[args.lang]["none"])
    return status


if __name__ == "__main__":
    sys.exit(main())
