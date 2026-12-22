#!/usr/bin/env python3
"""Builds xenios.json, an AltStore-style source for XeniOS, from its GitHub releases.

Every release with an IPA becomes a version, with its release notes. The newest IPA is
read over HTTP range requests (a few hundred KB, not the whole file) for the app's
permissions and minimum iOS.
"""
import io
import json
import plistlib
import re
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "scripts" / "xenios-cache.json"  # what each IPA holds, by download link
REPO = "xenios-jp/XeniOS"
ICON = "https://raw.githubusercontent.com/xenios-jp/XeniOS/xenios/assets/apple/XeniOSAssets.xcassets/AppIconLight.appiconset/Icon1024.png"
TINT = "107C10"

DESCRIPTION = """XeniOS is the iOS and iPadOS port of Xenia, the Xbox 360 Emulator Research project.

• Plays Xbox 360 games on iPhone and iPad with JIT compilation
• Supports external controllers and touch controls
• System Link multiplayer over local network or XLink Kai
• Spatial audio with head tracking support via PHASE
• Voice chat microphone support

Setup guides and documentation: https://xenios.jp
Source code: https://github.com/xenios-jp/XeniOS"""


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


def parse_tag(tag):
    """Extract (version, build) from a tag like release-v2.4.7-build-12582."""
    match = re.search(r"v?(\d+\.\d+(?:\.\d+)?)(?:-build-(\d+))?", tag)
    if match:
        return match.group(1), match.group(2)
    return tag.lstrip("v"), None


def notes(body, tag):
    """The release notes as plain text, stopping before the Build details section."""
    lines = []
    for line in body.replace("\r", "").split("\n"):
        if re.match(r"^\s*##\s+Build details\b", line, re.IGNORECASE):
            break
        lines.append(re.sub(r"`([^`]*)`", r"\1", line).replace("**", "").rstrip())
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines).strip())
    return text or f"XeniOS {tag}"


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
        tag_version, tag_build = parse_tag(release["tag_name"])
        version = known.get("version") or tag_version
        build = known.get("build") or tag_build or version
        entry = {
            "version": version,
            "buildVersion": str(build),
            "date": release["published_at"],
            "localizedDescription": notes(release.get("body") or "", release["tag_name"]),
            "downloadURL": url,
            "size": asset["size"],
        }
        if known.get("minOS"):
            entry["minOSVersion"] = known["minOS"]
        versions.append(entry)

    if not versions:
        raise SystemExit("No releases with an IPA asset found.")

    app = {
        "name": "XeniOS",
        "bundleIdentifier": facts.get("bundleID") or "com.xenios.jp",
        "developerName": "xenios-jp",
        "subtitle": "Xbox 360 emulator for iPhone and iPad",
        "localizedDescription": DESCRIPTION,
        "iconURL": ICON,
        "tintColor": TINT,
        "category": "games",
        "versions": versions,
        "appPermissions": {"entitlements": [], "privacy": facts.get("privacy", [])},
    }
    source = {
        "name": "XeniOS",
        "identifier": "io.github.djangocustard225.xenios",
        "subtitle": "Xbox 360 emulator for iPhone and iPad.",
        "description": "Every release of XeniOS from github.com/xenios-jp/XeniOS, updated every six hours.",
        "iconURL": ICON,
        "website": "https://xenios.jp",
        "tintColor": TINT,
        "featuredApps": [app["bundleIdentifier"]],
        "apps": [app],
        "news": [],
    }
    out = ROOT / "xenios.json"
    out.write_text(json.dumps(source, indent=2, ensure_ascii=False) + "\n")
    CACHE.write_text(json.dumps(cache, indent=1, sort_keys=True) + "\n")
    print(f"XeniOS: {len(versions)} versions -> {out.name}")


if __name__ == "__main__":
    main()
