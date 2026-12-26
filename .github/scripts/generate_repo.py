#!/usr/bin/env python3
"""Generate Cydia APT metadata (Packages, Packages.bz2, Packages.gz, Release)
and sync the package table inside index.html and README.md."""

import bz2
import gzip
import hashlib
import html
import json
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEBS_DIR = os.path.join(ROOT, "debs")
CONFIG_PATH = os.path.join(ROOT, "repo.json")


def fmt_size(num_bytes):
    try:
        n = int(num_bytes)
    except Exception:
        return ""
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n} B"


def replace_block(path, start_marker, end_marker, replacement):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    pattern = re.compile(
        re.escape(start_marker) + r".*?" + re.escape(end_marker),
        re.DOTALL,
    )
    new_block = f"{start_marker}\n{replacement}\n{end_marker}"
    new_text, count = pattern.subn(lambda _: new_block, text, count=1)
    if count > 0 and new_text != text:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(new_text)


def main():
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

    packages_raw = packages_raw.replace(b"Filename: ./debs/", b"Filename: debs/")

    author_override = cfg.get("author")
    maintainer_override = cfg.get("maintainer")
    if author_override or maintainer_override:
        pkg_text = packages_raw.decode("utf-8", "ignore")
        if author_override:
            pkg_text = re.sub(r"(?m)^Author:\s*.*$", f"Author: {author_override}", pkg_text)
        if maintainer_override:
            pkg_text = re.sub(r"(?m)^Maintainer:\s*.*$", f"Maintainer: {maintainer_override}", pkg_text)
        packages_raw = pkg_text.encode("utf-8")

    bz2_data = bz2.compress(packages_raw, compresslevel=9)
    gz_data = gzip.compress(packages_raw, compresslevel=9, mtime=0)

    for name, data in [
        ("Packages", packages_raw),
        ("Packages.bz2", bz2_data),
        ("Packages.gz", gz_data),
    ]:
        with open(os.path.join(ROOT, name), "wb") as f:
            f.write(data)

    artifacts = [("Packages", packages_raw), ("Packages.bz2", bz2_data), ("Packages.gz", gz_data)]
    md5_lines = [f" {hashlib.md5(d).hexdigest()} {len(d)} {n}" for n, d in artifacts]
    sha1_lines = [f" {hashlib.sha1(d).hexdigest()} {len(d)} {n}" for n, d in artifacts]
    sha256_lines = [f" {hashlib.sha256(d).hexdigest()} {len(d)} {n}" for n, d in artifacts]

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

    # Parse package entries for index.html & README.md
    pkgs = []
    for block in packages_raw.decode("utf-8", "ignore").strip().split("\n\n"):
        if not block.strip():
            continue
        info = {}
        for line in block.splitlines():
            if ": " in line and not line.startswith(" "):
                k, v = line.split(": ", 1)
                info[k.strip()] = v.strip()
        if "Package" in info:
            pkgs.append({
                "id": info.get("Package", ""),
                "name": info.get("Name", info.get("Package", "")),
                "version": info.get("Version", ""),
                "section": info.get("Section", "Tweaks"),
                "description": info.get("Description", ""),
                "size": fmt_size(info.get("Size", "")),
                "filename": info.get("Filename", ""),
            })
    pkgs.sort(key=lambda x: x["name"].lower())

    # Render static HTML cards (instant load on iOS 6 Safari, zero extra JSON fetch)
    if pkgs:
        html_cards = []
        for p in pkgs:
            meta = f"{html.escape(p['section'])}" + (f" &middot; {html.escape(p['size'])}" if p["size"] else "")
            html_cards.append(
                '  <div class="pkg">\n'
                f'    <div class="pkg-head"><span class="pkg-name">{html.escape(p["name"])}</span>'
                f'<span class="pkg-ver">v{html.escape(p["version"])}</span></div>\n'
                f'    <div class="pkg-meta">{meta}</div>\n'
                f'    <div class="pkg-desc">{html.escape(p["description"])}</div>\n'
                '  </div>'
            )
        html_body = "\n".join(html_cards)
    else:
        html_body = '  <div class="pkg"><div class="pkg-desc">Chưa có gói .deb nào trong debs/.</div></div>'

    replace_block(os.path.join(ROOT, "index.html"), "<!-- PACKAGES_START -->", "<!-- PACKAGES_END -->", html_body)

    # Render README table
    if pkgs:
        md_rows = ["| Gói | Phiên bản | Danh mục | Dung lượng |", "| :--- | :--- | :--- | :--- |"]
        for p in pkgs:
            md_rows.append(f"| **{p['name']}** (`{p['id']}`) | `v{p['version']}` | {p['section']} | {p['size']} |")
        md_table = "\n".join(md_rows)
    else:
        md_table = "_Chưa có gói nào trong `debs/`._"

    replace_block(os.path.join(ROOT, "README.md"), "<!-- PACKAGES_START -->", "<!-- PACKAGES_END -->", md_table)
    print(f"Indexed {len(pkgs)} package(s) from {len(debs)} .deb file(s).")


if __name__ == "__main__":
    main()
