#!/usr/bin/env python3
# Checks that relative link targets in Markdown files exist; external links are never fetched.
# Run from the repository root: python3 -I .github/scripts/check-markdown-links.py
import os
import re
import sys
from urllib.parse import unquote

FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
CODE_SPAN = re.compile(r"`+[^`]*`+")
INLINE = re.compile(
    r"\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*"
    r"(<[^<>\n]*>|[^\s()<>]+(?:\([^\s()]*\)[^\s()<>]*)*)"
    r"""(?:\s+(?:"[^"]*"|'[^']*'|\([^()]*\)))?\s*\)"""
)
REFDEF = re.compile(r"^\s{0,3}\[(?!\^)[^\]]+\]:\s*(<[^<>\n]*>|\S+)")
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")

root = os.path.realpath(".")


def broken(md_path, target):
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1]
    if not target or target.startswith(("#", "//")) or SCHEME.match(target):
        return False
    path = unquote(re.split(r"[#?]", target, maxsplit=1)[0])
    if not path:
        return False
    base = root if path.startswith("/") else os.path.dirname(md_path)
    resolved = os.path.realpath(os.path.join(base, path.lstrip("/")))
    inside = resolved == root or resolved.startswith(root + os.sep)
    return not inside or not os.path.exists(resolved)


errors = 0
for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = sorted(
        d for d in dirnames if not d.startswith(".") or d == ".github"
    )
    for name in sorted(filenames):
        if not name.endswith(".md"):
            continue
        md_path = os.path.join(dirpath, name)
        fence = None
        with open(md_path, encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                m = FENCE.match(line)
                if m:
                    marker = m.group(1)
                    if fence is None:
                        fence = marker
                    elif marker[0] == fence[0] and len(marker) >= len(fence):
                        fence = None
                    continue
                if fence is not None:
                    continue
                text = CODE_SPAN.sub("", line)
                targets = [t.group(1) for t in INLINE.finditer(text)]
                ref = REFDEF.match(text)
                if ref:
                    targets.append(ref.group(1))
                for target in targets:
                    if broken(md_path, target):
                        errors += 1
                        rel = os.path.relpath(md_path, root)
                        print(f"::error file={rel},line={lineno}::Broken relative link: {target}")

if errors:
    print(f"{errors} broken relative link(s)")
    sys.exit(1)
print("All relative links resolve")
