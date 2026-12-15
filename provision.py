"""Plan and provision a small declarative local lab without replacing files."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys

MAX_SPEC = 2 * 1024 * 1024
MAX_RESOURCES = 200
PART = re.compile(r"[A-Za-z0-9._-]{1,100}")
RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("LPT", "COM") for i in range(1, 10)}


def path_parts(path):
    if not isinstance(path, str) or not path or len(path) > 400:
        raise ValueError("Resource path must be a nonempty relative path")
    parts = tuple(path.split("/"))
    if len(parts) > 8 or any(not PART.fullmatch(s) or s.endswith(".") or s.split(".")[0].upper() in RESERVED for s in parts):
        raise ValueError(f"Use a portable relative resource path: {path!r}")
    return parts


def unique_keys(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("Duplicate JSON key in specification")
        data[key] = value
    return data


def decode(spec):
    if (not isinstance(spec, dict) or set(spec) != {"version", "resources"}
            or type(spec["version"]) is not int or spec["version"] != 1
            or not isinstance(spec["resources"], list) or not 1 <= len(spec["resources"]) <= MAX_RESOURCES):
        raise ValueError("Expected version 1 and 1–200 resource declarations")
    declared = {}
    for item in spec["resources"]:
        if not isinstance(item, dict) or not {"path", "kind"} <= item.keys():
            raise ValueError("Resource requires path and kind")
        key = path_parts(item["path"])
        if key in declared:
            raise ValueError(f"Duplicate resource: {item['path']}")
        kind = item["kind"]
        if kind == "directory" and item.keys() == {"path", "kind"}:
            declared[key] = None
        elif kind == "file" and item.keys() == {"path", "kind", "content"} and isinstance(item["content"], str):
            declared[key] = item["content"].encode("utf-8")
        else:
            raise ValueError("A resource must be a directory or a UTF-8 file with content")
    resources = dict(declared)
    spellings = {}
    for key in declared:
        for i in range(1, len(key) + 1):
            path = key[:i]
            folded = tuple(s.casefold() for s in path)
            if spellings.setdefault(folded, path) != path:
                raise ValueError("Resource paths differ only in letter case")
            if i < len(key) and resources.setdefault(path, None) is not None:
                raise ValueError(f"A file cannot be a resource parent: {'/'.join(path)}")
    return resources


def load_spec(path):
    with path.open("rb") as handle:
        raw = handle.read(MAX_SPEC + 1)
    if len(raw) > MAX_SPEC:
        raise ValueError("Specification exceeds 2 MiB")
    return decode(json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys))


def verified_root(path):
    root = path.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Lab root must be an existing directory")
    return root


def stat_or_none(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def inspect(root, resources):
    root = verified_root(root)
    rows = []
    blocked = set()
    for parts in sorted(resources, key=lambda p: (len(p), p)):
        contents = resources[parts]
        location = root.joinpath(*parts)
        row = {"path": "/".join(parts), "kind": "directory" if contents is None else "file"}
        if contents is not None:
            row["desired_sha256"] = hashlib.sha256(contents).hexdigest()
        if any(parts[:i] in blocked for i in range(1, len(parts))):
            rows.append(dict(row, action="conflict", reason="An ancestor is blocked"))
            continue
        info = stat_or_none(location)
        if info is None:
            rows.append(dict(row, action="create"))
            continue
        if contents is None and stat.S_ISDIR(info.st_mode):
            rows.append(dict(row, action="no_change"))
        elif contents is not None and stat.S_ISREG(info.st_mode) and info.st_size == len(contents):
            # Avoid reading unrelated large files or special devices.
            if location.read_bytes() == contents:
                rows.append(dict(row, action="no_change"))
            else:
                rows.append(dict(row, action="conflict", reason="Existing file has different contents"))
                blocked.add(parts)
        else:
            rows.append(dict(row, action="conflict", reason="Existing resource differs or is unsafe to follow"))
            blocked.add(parts)
    return rows


def apply(root, resources):
    root = verified_root(root)
    planned = inspect(root, resources)
    if any(row["action"] == "conflict" for row in planned):
        return {"applied": False, "resources": planned, "created": []}
    created = []
    for row in planned:
        if row["action"] != "create":
            continue
        parts = path_parts(row["path"])
        current = root
        for parent in parts[:-1]:
            current = current / parent
            if not stat.S_ISDIR(current.lstat().st_mode):
                raise ValueError("Resource parent is no longer an ordinary directory")
        target = current / parts[-1]
        if row["kind"] == "directory":
            target.mkdir()
        else:
            with target.open("xb") as handle:
                try:
                    handle.write(resources[parts])
                    handle.flush()
                except BaseException:
                    handle.close()
                    target.unlink(missing_ok=True)
                    raise
        created.append(row["path"])
    return {"applied": True, "resources": planned, "created": created}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("plan", "apply"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--spec", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        resources = load_spec(args.spec)
        if args.operation == "plan":
            report = {"resources": inspect(args.root, resources)}
        else:
            report = apply(args.root, resources)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"local-iac: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 1 if any(item["action"] == "conflict" for item in report["resources"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
