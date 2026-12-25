#!/usr/bin/env python3
import bz2
import gzip
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEBS_DIR = os.path.join(ROOT, "debs")
CONFIG_PATH = os.path.join(ROOT, "repo.json")

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    cfg = json.load(f)

os.makedirs(DEBS_DIR, exist_ok=True)
debs = sorted(f for f in os.listdir(DEBS_DIR) if f.endswith(".deb"))

if debs:
    proc = subprocess.run(
        ["dpkg-scanpackages", "-m", "debs"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    packages_raw = proc.stdout.replace(b"\r\n", b"\n")
else:
    packages_raw = b""

# Normalize Filename: ./debs/... -> debs/...
packages_raw = packages_raw.replace(b"Filename: ./debs/", b"Filename: debs/")

packages_path = os.path.join(ROOT, "Packages")
packages_bz2_path = os.path.join(ROOT, "Packages.bz2")
packages_gz_path = os.path.join(ROOT, "Packages.gz")

with open(packages_path, "wb") as f:
    f.write(packages_raw)

bz2_data = bz2.compress(packages_raw, compresslevel=9)
with open(packages_bz2_path, "wb") as f:
    f.write(bz2_data)

gz_data = gzip.compress(packages_raw, compresslevel=9, mtime=0)
with open(packages_gz_path, "wb") as f:
    f.write(gz_data)

artifacts = [
    ("Packages", packages_raw),
    ("Packages.bz2", bz2_data),
    ("Packages.gz", gz_data),
]

md5_lines = []
sha1_lines = []
sha256_lines = []
for name, data in artifacts:
    size = len(data)
    md5_lines.append(f" {hashlib.md5(data).hexdigest()} {size} {name}")
    sha1_lines.append(f" {hashlib.sha1(data).hexdigest()} {size} {name}")
    sha256_lines.append(f" {hashlib.sha256(data).hexdigest()} {size} {name}")

release_text = (
    f"Origin: {cfg['origin']}\n"
    f"Label: {cfg['label']}\n"
    f"Suite: {cfg.get('suite', 'stable')}\n"
    f"Version: {cfg.get('version', '1.0')}\n"
    f"Codename: {cfg.get('codename', 'ios')}\n"
    f"Architectures: {cfg.get('architectures', 'iphoneos-arm')}\n"
    f"Components: {cfg.get('components', 'main')}\n"
    f"Description: {cfg['description']}\n"
    f"MD5Sum:\n" + "\n".join(md5_lines) + "\n"
    f"SHA1:\n" + "\n".join(sha1_lines) + "\n"
    f"SHA256:\n" + "\n".join(sha256_lines) + "\n"
)

with open(os.path.join(ROOT, "Release"), "wb") as f:
    f.write(release_text.encode("utf-8"))

# Also export lightweight packages_list.json for index.html preview
pkg_cards = []
for block in packages_raw.decode("utf-8", "ignore").strip().split("\n\n"):
    if not block.strip():
        continue
    info = {}
    for line in block.splitlines():
        if ": " in line and not line.startswith(" "):
            k, v = line.split(": ", 1)
            info[k.strip()] = v.strip()
    if "Package" in info:
        pkg_cards.append({
            "package": info.get("Package", ""),
            "name": info.get("Name", info.get("Package", "")),
            "version": info.get("Version", ""),
            "section": info.get("Section", "Tweaks"),
            "description": info.get("Description", ""),
            "size": info.get("Size", ""),
        })

with open(os.path.join(ROOT, "packages.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump({"origin": cfg["origin"], "description": cfg["description"], "packages": pkg_cards}, f, ensure_ascii=False, indent=2)

print(f"Indexed {len(pkg_cards)} package(s) from {len(debs)} .deb file(s).")
