#!/usr/bin/env python3
"""Builds armsx2-nightly.json, an AltStore-style source for ARMSX2 Nightly iOS builds.

Every nightly (prerelease) GitHub release with an IPA becomes a version, with its release
notes. The newest IPA is read over HTTP range requests (a few hundred KB, not the whole
file) for the app's permissions and minimum iOS.
"""
import io
import json
import plistlib
import re
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "scripts" / "armsx2-nightly-cache.json"  # what each IPA holds, by download link
REPO = "ARMSX2/ARMSX2"
ICON = "https://raw.githubusercontent.com/ARMSX2/ARMSX2/master/platforms/ios/assets/Assets.xcassets/AppIcon.appiconset/icon-1024.png"
TINT = "2C5AA0"

DESCRIPTION = """ARMSX2 is a PlayStation 2 emulator for ARM64 platforms (nightly iOS builds).

• Plays PS2 games on iPhone and iPad
• Supports external controllers, touch controls and gyroscope camera
• PS2 online play through DEV9 sockets over local network
• Automated nightly builds for community testing (unsigned)

Website: https://armsx2.net
Source code: https://github.com/ARMSX2/ARMSX2"""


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
    """The release notes as plain text."""
    lines = [re.sub(r"`([^`]*)`", r"\1", line).replace("**", "").rstrip()
             for line in body.replace("\r", "").split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines).strip())
    return text or f"ARMSX2 {tag}"


def main():
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    data, _ = get(f"https://api.github.com/repos/{REPO}/releases?per_page=100",
                  {"Accept": "application/vnd.github+json"})
    releases = [r for r in json.loads(data)
                if not r.get("draft") and r.get("prerelease") and r.get("tag_name", "").startswith("nightly-")]

    versions, facts = [], None
    for release in releases:  # newest first
        asset = next((a for a in release["assets"]
                      if a["name"].endswith(".ipa") and "ios" in a["name"].lower()), None)
        if not asset:
            continue
        url = asset["browser_download_url"]
        if facts is None:  # only the newest IPA is opened; older ones keep their cached facts
            if url not in cache:
                print("reading", asset["name"])
                cache[url] = read_ipa(url, asset["size"])
            facts = cache[url]
        known = cache.get(url, {})
        tag = release["tag_name"]
        date_stamp = tag.replace("nightly-", "")
        version = known.get("version") or date_stamp
        build = known.get("build") or date_stamp
        entry = {
            "version": version,
            "buildVersion": str(build),
            "date": release["published_at"],
            "localizedDescription": notes(release.get("body") or "", tag),
            "downloadURL": url,
            "size": asset["size"],
        }
        if known.get("minOS"):
            entry["minOSVersion"] = known["minOS"]
        versions.append(entry)

    if not versions:
        raise SystemExit("No nightly releases with an iOS IPA asset found.")

    app = {
        "name": "ARMSX2 Nightly",
        "bundleIdentifier": facts.get("bundleID") or "com.armsx2.ios.nightly",
        "developerName": "ARMSX2",
        "subtitle": "PS2 emulator for iPhone and iPad (nightly)",
        "localizedDescription": DESCRIPTION,
        "iconURL": ICON,
        "tintColor": TINT,
        "category": "games",
        "versions": versions,
        "appPermissions": {"entitlements": [], "privacy": facts.get("privacy", [])},
    }
    source = {
        "name": "ARMSX2 Nightly",
        "identifier": "io.github.djangocustard225.armsx2-nightly",
        "subtitle": "Nightly iOS builds of ARMSX2, a PS2 emulator.",
        "description": "Every nightly iOS build from github.com/ARMSX2/ARMSX2, updated every six hours.",
        "iconURL": ICON,
        "website": "https://armsx2.net",
        "tintColor": TINT,
        "featuredApps": [app["bundleIdentifier"]],
        "apps": [app],
        "news": [],
    }
    out = ROOT / "armsx2-nightly.json"
    out.write_text(json.dumps(source, indent=2, ensure_ascii=False) + "\n")
    CACHE.write_text(json.dumps(cache, indent=1, sort_keys=True) + "\n")
    print(f"ARMSX2 Nightly: {len(versions)} versions -> {out.name}")


if __name__ == "__main__":
    main()
