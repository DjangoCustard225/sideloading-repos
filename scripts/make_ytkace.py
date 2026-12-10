#!/usr/bin/env python3
"""Builds ytkace.json and ytkace-ios16.json, AltStore-style sources for YTKACE, from its GitHub releases.

Every release with an IPA becomes a version, with its release notes. The newest IPA of
each build is read over HTTP range requests (a few hundred KB, not the whole file) for
the app's permissions and minimum iOS. The icon is YouTube's own, from the App Store.
"""
import io
import json
import plistlib
import re
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "scripts" / "ytkace-cache.json"  # what each IPA holds, by download link
REPO = "itzzace/YTKACE"
RAW = f"https://raw.githubusercontent.com/{REPO}/main/screenshots/source"
TINT = "FF0033"

SCREENSHOTS = [
    "glass-home.jpg", "video-player.png", "video-download-menu.jpg", "download-library.jpg",
    "audio-player.jpg", "audio-queue.jpg", "glass-menu.jpg", "glass-quality-sheet.jpg",
    "shorts-download-menu.jpg", "sponsorblock-settings.jpg", "player-settings.jpg",
    "glass-settings.jpg", "tab-editor.jpg",
]

DESCRIPTION = """YTKACE is a free, open-source YouTube enhancer and downloader with SponsorBlock, background playback, player controls and Liquid Glass.

• Downloads: video, audio, Shorts and whole playlists, saved to the library, Photos or the share sheet, with backup and restore
• Queue: play next or play last without Premium, with reorder, shuffle, loop and clear
• Playback: background playback, PiP, loop, speed controls, gestures, tap to seek and an HLS mode
• SponsorBlock: category controls, progress markers, skip modes and alerts
• Interface: OLED mode, overlay controls, navigation cleanup and native share sheets
• Liquid Glass: glass tab bar, top bar buttons, menus, sheets and player buttons on iOS 26
• Tabs: hide, reorder and add YouTube destinations
• Library: downloaded video, Shorts and audio players with resume support
• Settings: searchable, in 15 languages, with a section inside YouTube's own settings

Open the YTKACE tab and tap the gear, or open YouTube Settings and choose YTKACE.

Source code: https://github.com/itzzace/YTKACE"""

# Each release has two builds: YouTube's newest needs iOS 17, the other runs on iOS 16.
# Each gets its own source, so the two never sit side by side (they share a bundle ID).
VARIANTS = [
    {"name": "YTKACE", "file": "ytkace.json", "id": "ytkace", "match": lambda n: not re.search(r"iOS1\d", n),
     "about": "YTKACE on YouTube's newest version, for iOS 17 and newer.",
     "subtitle": "YouTube with downloads, SponsorBlock and Liquid Glass"},
    {"name": "YTKACE for iOS 16", "file": "ytkace-ios16.json", "id": "ytkace-ios16",
     "match": lambda n: "iOS16" in n,
     "about": "YTKACE on YouTube 21.33.6, the last YouTube for iOS 16.",
     "subtitle": "For iOS 16: YouTube with downloads and SponsorBlock"},
]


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


def youtube_icon():
    data, _ = get("https://itunes.apple.com/lookup?bundleId=com.google.ios.youtube&country=us")
    art = json.loads(data)["results"][0]["artworkUrl512"]
    return re.sub(r"/\d+x\d+bb\.\w+$", "/1024x1024bb.png", art)


def youtube_version(asset_name):
    """The YouTube base in an asset name such as YTKACE_1.2.1_YouTube_iOS16_21.33.6.ipa."""
    match = re.search(r"_(\d+\.\d+\.\d+)(?:\[.*\])?\.ipa$", urllib.parse.unquote(asset_name))
    return match.group(1) if match else None


def notes(body, tag):
    """The release's What's new and Fixed sections, as plain text."""
    lines = []
    for line in body.replace("\r", "").split("\n"):
        if re.match(r"^\s*by @", line):
            continue
        if re.search(r"requires iOS \d+, so there are two IPAs", line):
            break  # the rest only explains which IPA to pick
        lines.append(re.sub(r"`([^`]*)`", r"\1", line).replace("**", "").rstrip())
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines).strip())
    return text or f"YTKACE {tag}"


def main():
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    data, _ = get(f"https://api.github.com/repos/{REPO}/releases?per_page=100",
                  {"Accept": "application/vnd.github+json"})
    releases = [r for r in json.loads(data) if not r.get("draft") and not r.get("prerelease")]
    icon = youtube_icon()

    for variant in VARIANTS:
        versions, facts = [], None
        for release in releases:  # newest first
            asset = next((a for a in release["assets"]
                          if a["name"].endswith(".ipa") and variant["match"](a["name"])), None)
            if not asset:
                continue
            url = asset["browser_download_url"]
            if facts is None:  # only the newest IPA is opened; older ones keep their cached facts
                if url not in cache:
                    print("reading", asset["name"])
                    cache[url] = read_ipa(url, asset["size"])
                facts = cache[url]
            known = cache.get(url, {})
            ytkace = release["tag_name"].lstrip("v")
            youtube = known.get("version") or youtube_version(asset["name"]) or ytkace
            entry = {
                "version": youtube,
                "buildVersion": known.get("build") or youtube,
                "marketingVersion": ytkace,
                "date": release["published_at"],
                "localizedDescription": f"YTKACE {ytkace} on YouTube {youtube}\n\n"
                                        + notes(release.get("body") or "", release["tag_name"]),
                "downloadURL": url,
                "size": asset["size"],
            }
            if known.get("minOS"):
                entry["minOSVersion"] = known["minOS"]
            versions.append(entry)
        if not versions:
            continue
        app = {
            "name": variant["name"],
            "bundleIdentifier": facts.get("bundleID") or "com.google.ios.youtube",
            "developerName": "itzzace",
            "subtitle": variant["subtitle"],
            "localizedDescription": DESCRIPTION,
            "iconURL": icon,
            "tintColor": TINT,
            "category": "entertainment",
            "screenshots": {"iphone": [f"{RAW}/{name}" for name in SCREENSHOTS]},
            "versions": versions,
            "appPermissions": {"entitlements": [], "privacy": facts.get("privacy", [])},
        }
        source = {
            "name": variant["name"],
            "identifier": f"io.github.djangocustard225.{variant['id']}",
            "subtitle": variant["about"],
            "description": variant["about"] + " Every release from github.com/itzzace/YTKACE, updated every six hours.",
            "iconURL": icon,
            "website": "https://github.com/itzzace/YTKACE",
            "tintColor": TINT,
            "featuredApps": [app["bundleIdentifier"]],
            "apps": [app],
            "news": [],
        }
        out = ROOT / variant["file"]
        out.write_text(json.dumps(source, indent=2, ensure_ascii=False) + "\n")
        print(f"{variant['name']}: {len(versions)} versions -> {out.name}")

    CACHE.write_text(json.dumps(cache, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
