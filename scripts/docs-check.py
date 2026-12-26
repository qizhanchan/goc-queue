#!/usr/bin/env python3
"""Every document is there in both languages, with links that lead somewhere."""
import os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "*.md"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
docs = [f for f in files if not f.startswith(".github/") and os.path.exists(os.path.join(ROOT, f))]
bad = []


def read(f):
    text = open(os.path.join(ROOT, f), encoding="utf-8").read()
    return re.sub(r"```.*?```", "", text, flags=re.S)


def anchors(f):
    out = set()
    for title in re.findall(r"^#+ (.+)$", read(f), re.M):
        title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title).strip().lower()
        out.add(re.sub(r"[^\w\- ]", "", title).replace(" ", "-"))
    return out


for f in docs:
    other = f[:-6] + ".md" if f.endswith(".zh.md") else f[:-3] + ".zh.md"
    if other not in docs:
        bad.append(f"{f}: {other} is missing")
    elif len(re.findall(r"^#+ ", read(f), re.M)) != len(re.findall(r"^#+ ", read(other), re.M)) and not f.endswith(".zh.md"):
        bad.append(f"{f} and {other} have different sections")
    for link in re.findall(r"\]\(([^)\s]+)\)", read(f)):
        if re.match(r"[a-z]+:", link):
            continue
        path, _, anchor = link.partition("#")
        target = os.path.normpath(os.path.join(os.path.dirname(f), path)) if path else f
        if not os.path.exists(os.path.join(ROOT, target)):
            bad.append(f"{f}: no {link}")
        elif anchor and anchor not in anchors(target):
            bad.append(f"{f}: no section {link}")
print("\n".join(bad) or f"{len(docs)} documents are fine")
sys.exit(bool(bad))
