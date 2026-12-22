#!/usr/bin/env python3
"""Builds redditfilter.json, an AltStore-style source for RedditFilter, from its GitHub releases.

Every release with an IPA becomes a version, with its release notes. The newest IPA is
read over HTTP range requests (a few hundred KB, not the whole file) for the app's
permissions and minimum iOS. The icon is Reddit's own, from the App Store.
"""
import io
import json
import plistlib
import re
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "scripts" / "redditfilter-cache.json"  # what each IPA holds, by download link
REPO = "and101/RedditFilter"
TINT = "FF4500"

DESCRIPTION = """RedditFilter is a free, open-source iOS tweak for Reddit that filters unwanted content from your feed.

• Hides promoted posts and comment ads
• Keyword, subreddit and NSFW filtering on newer feed cards
• Direct-play RedGIFs with sound
• Sideload-friendly login workarounds

Source code: https://github.com/and101/RedditFilter"""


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


def reddit_icon():
    data, _ = get("https://itunes.apple.com/lookup?bundleId=com.reddit.Reddit&country=us")
    art = json.loads(data)["results"][0]["artworkUrl512"]
    return re.sub(r"/\d+x\d+bb\.\w+$", "/1024x1024bb.png", art)


def parse_tag(tag):
    """Extract (reddit_version, tweak_version) from a tag like v2026.50.0-1.4.5."""
    clean = tag.lstrip("v")
    if "-" in clean:
        reddit, tweak = clean.split("-", 1)
        return reddit, tweak
    return clean, clean


def notes(body, tag):
    """The release notes as plain text."""
    lines = [re.sub(r"`([^`]*)`", r"\1", line).replace("**", "").rstrip()
             for line in body.replace("\r", "").split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines).strip())
    return text or f"RedditFilter {tag}"


def main():
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    data, _ = get(f"https://api.github.com/repos/{REPO}/releases?per_page=100",
                  {"Accept": "application/vnd.github+json"})
    releases = [r for r in json.loads(data) if not r.get("draft") and not r.get("prerelease")]
    icon = reddit_icon()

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
        tag_reddit, tag_tweak = parse_tag(release["tag_name"])
        reddit_ver = known.get("version") or tag_reddit
        entry = {
            "version": reddit_ver,
            "buildVersion": known.get("build") or reddit_ver,
            "marketingVersion": tag_tweak,
            "date": release["published_at"],
            "localizedDescription": f"RedditFilter {tag_tweak} on Reddit {reddit_ver}\n\n"
                                    + notes(release.get("body") or "", release["tag_name"]),
            "downloadURL": url,
            "size": asset["size"],
        }
        if known.get("minOS"):
            entry["minOSVersion"] = known["minOS"]
        versions.append(entry)

    if not versions:
        raise SystemExit("No releases with an IPA asset found.")

    app = {
        "name": "RedditFilter",
        "bundleIdentifier": facts.get("bundleID") or "com.reddit.Reddit",
        "developerName": "and101",
        "subtitle": "Reddit with ad and content filtering",
        "localizedDescription": DESCRIPTION,
        "iconURL": icon,
        "tintColor": TINT,
        "category": "social",
        "versions": versions,
        "appPermissions": {"entitlements": [], "privacy": facts.get("privacy", [])},
    }
    source = {
        "name": "RedditFilter",
        "identifier": "io.github.djangocustard225.redditfilter",
        "subtitle": "Reddit with ad, keyword and NSFW filtering.",
        "description": "Every release from github.com/and101/RedditFilter, updated every hour.",
        "iconURL": icon,
        "website": "https://github.com/and101/RedditFilter",
        "tintColor": TINT,
        "featuredApps": [app["bundleIdentifier"]],
        "apps": [app],
        "news": [],
    }
    out = ROOT / "redditfilter.json"
    out.write_text(json.dumps(source, indent=2, ensure_ascii=False) + "\n")
    CACHE.write_text(json.dumps(cache, indent=1, sort_keys=True) + "\n")
    print(f"RedditFilter: {len(versions)} versions -> {out.name}")


if __name__ == "__main__":
    main()
