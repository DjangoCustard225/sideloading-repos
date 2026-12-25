#!/usr/bin/env python3
"""Builds madeira.json, an AltStore-style source for Madeira, from its GitHub releases.

Every release with an IPA becomes a version, with its release notes. The newest IPA is
read over HTTP range requests (not the whole file) for the app's permissions, bundle ID
and minimum iOS. The icon and screenshots come from Madeira's repository.
"""
import io
import json
import plistlib
import re
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "scripts" / "madeira-cache.json"  # what each IPA holds, by download link
REPO = "willfaust/Madeira"
TINT = "7B68EE"
RAW = f"https://raw.githubusercontent.com/{REPO}/main/"
ICON = RAW + "app/Madeira/Assets.xcassets/AppIcon.appiconset/AppIcon-1024.png"
SCREENSHOTS = [RAW + f"docs/assets/screenshots/{n}.png" for n in ("library", "store", "settings", "search")]
ENTITLEMENTS = RAW + "app/Madeira/Madeira.entitlements"
MIN_OS = "26.0"  # the README's requirement; the Info.plist may allow older versions that do not run it

DESCRIPTION = """Madeira runs x86-64 and x86 Windows PC games on an iPhone without a jailbreak, using FEX-Emu, Wine and DXMT.

Requirements
• iOS 26 or later
• JIT, through StikDebug or the built-in StikJIT helper
• An Apple ID to sideload it

Source code: https://github.com/willfaust/Madeira"""


def get(url, headers=None):
    request = urllib.request.Request(url, headers={"User-Agent": "sideloading-repos", **(headers or {})})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read(), response.geturl()


class RemoteFile(io.RawIOBase):
    """A seekable, read-only view of a file on a web server, fetched with Range requests."""
    BLOCK = 512 * 1024

    def __init__(self, url, size):
        self.url, self.size, self.pos, self.blocks, self.resolved = url, size, 0, {}, False

    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos

    def seek(self, offset, whence=0):
        self.pos = {0: offset, 1: self.pos + offset, 2: self.size + offset}[whence]
        return self.pos

    def _block(self, n):
        if n not in self.blocks:
            start = n * self.BLOCK
            end = min(start + self.BLOCK, self.size) - 1
            data, final = get(self.url, {"Range": f"bytes={start}-{end}"})
            if not self.resolved:  # GitHub redirects to its file host: follow that only once
                self.url, self.resolved = final, True
            self.blocks[n] = data
        return self.blocks[n]

    def readinto(self, buffer):
        end = min(self.pos + len(buffer), self.size)
        done = 0
        while self.pos < end:
            block = self._block(self.pos // self.BLOCK)
            at = self.pos % self.BLOCK
            piece = block[at:at + end - self.pos]
            if not piece:
                break
            buffer[done:done + len(piece)] = piece
            done += len(piece)
            self.pos += len(piece)
        return done


def read_ipa(url, size):
    """Version, minimum iOS, bundle ID and privacy descriptions from the IPA's Info.plist."""
    with zipfile.ZipFile(io.BufferedReader(RemoteFile(url, size), 512 * 1024)) as z:
        name = next(n for n in z.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n))
        info = plistlib.loads(z.read(name))
    privacy = [{"name": re.sub(r"^NS|UsageDescription$", "", key), "usageDescription": value}
               for key, value in sorted(info.items())
               if key.endswith("UsageDescription") and isinstance(value, str) and value.strip()]
    return {
        "version": info.get("CFBundleShortVersionString"),
        "build": info.get("CFBundleVersion"),
        "minOS": info.get("MinimumOSVersion"),
        "bundleID": info.get("CFBundleIdentifier"),
        "privacy": privacy,
    }


def notes(body, tag):
    """The release notes as plain text, without the donation footer."""
    body = re.split(r"\n-{3,}\s*\n", body.replace("\r", ""))[0]
    body = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", body)
    lines = [re.sub(r"`([^`]*)`", r"\1", line).replace("**", "").rstrip() for line in body.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines).strip())
    return text or f"Madeira {tag}"


def main():
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    data, _ = get(f"https://api.github.com/repos/{REPO}/releases?per_page=100",
                  {"Accept": "application/vnd.github+json"})
    releases = [r for r in json.loads(data) if not r.get("draft") and not r.get("prerelease")]

    versions, facts = [], None
    for release in releases:  # newest first
        asset = next((a for a in release["assets"] if a["name"].endswith(".ipa")), None)
        if not asset:
            continue
        url = asset["browser_download_url"]
        if facts is None:  # only the newest IPA is opened; older ones keep their cached facts
            if url not in cache:
                print("reading", asset["name"])
                cache[url] = read_ipa(url, asset["size"])
            facts = cache[url]
        known = cache.get(url, {})
        version = known.get("version") or release["tag_name"].lstrip("v")
        entry = {
            "version": version,
            "date": release["published_at"],
            "localizedDescription": notes(release.get("body") or "", release["tag_name"]),
            "downloadURL": url,
            "size": asset["size"],
            "minOSVersion": MIN_OS,
        }
        if known.get("build"):
            entry["buildVersion"] = known["build"]
        versions.append(entry)

    if not versions:
        raise SystemExit("No releases with an IPA asset found.")

    plist, _ = get(ENTITLEMENTS)
    app = {
        "name": "Madeira",
        "bundleIdentifier": facts["bundleID"],
        "developerName": "Will Faust",
        "subtitle": "Windows PC games on iPhone",
        "localizedDescription": DESCRIPTION,
        "iconURL": ICON,
        "tintColor": TINT,
        "category": "games",
        "screenshots": SCREENSHOTS,
        "versions": versions,
        "appPermissions": {"entitlements": sorted(plistlib.loads(plist)), "privacy": facts.get("privacy", [])},
    }
    source = {
        "name": "Madeira",
        "identifier": "io.github.djangocustard225.madeira",
        "subtitle": "Windows PC games on iPhone, no jailbreak.",
        "description": f"Every release from github.com/{REPO}, updated every hour.",
        "iconURL": ICON,
        "website": f"https://github.com/{REPO}",
        "tintColor": TINT,
        "featuredApps": [app["bundleIdentifier"]],
        "apps": [app],
        "news": [],
    }
    out = ROOT / "madeira.json"
    out.write_text(json.dumps(source, indent=2, ensure_ascii=False) + "\n")
    CACHE.write_text(json.dumps(cache, indent=1, sort_keys=True) + "\n")
    print(f"Madeira: {len(versions)} versions -> {out.name}")


if __name__ == "__main__":
    main()
