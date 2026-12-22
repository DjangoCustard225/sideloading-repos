# sideloading-repos

AltStore-style sources for sideloading apps. They work in AltStore, SideStore, Feather and Autosign.

## Sources

| Source | Add this URL |
|---|---|
| YTKACE (iOS 17 and newer) | `https://raw.githubusercontent.com/DjangoCustard225/sideloading-repos/main/ytkace.json` |
| YTKACE for iOS 16 | `https://raw.githubusercontent.com/DjangoCustard225/sideloading-repos/main/ytkace-ios16.json` |
| XeniOS | `https://raw.githubusercontent.com/DjangoCustard225/sideloading-repos/main/xenios.json` |
| ARMSX2 Nightly | `https://raw.githubusercontent.com/DjangoCustard225/sideloading-repos/main/armsx2-nightly.json` |

## YTKACE

Every release from [itzzace/YTKACE](https://github.com/itzzace/YTKACE), in two sources:

- **YTKACE**, on YouTube's newest version (iOS 17 and newer)
- **YTKACE for iOS 16**, on YouTube 21.33.6

Both builds use YouTube's bundle ID, so add only the source for your iOS version.

Each version carries its release notes. Downloads link straight to the IPAs on YTKACE's GitHub releases; this repository holds no IPAs. Screenshots come from YTKACE's repository and the icon is YouTube's App Store icon.

A GitHub Actions workflow runs `scripts/make_ytkace.py` every six hours and commits any change. To update by hand, run the **Update sources** workflow from the Actions tab, or locally:

```
python3 scripts/make_ytkace.py
```

## XeniOS

Every release from [xenios-jp/XeniOS](https://github.com/xenios-jp/XeniOS), the iOS and iPadOS port of Xenia (Xbox 360 emulator).

Each version carries its release notes. Downloads link straight to the IPAs on XeniOS's GitHub releases; this repository holds no IPAs.

The **Update sources** workflow runs `scripts/make_xenios.py` every six hours alongside YTKACE. To run it locally:

```
python3 scripts/make_xenios.py
```

## ARMSX2 Nightly

Every nightly iOS build from [ARMSX2/ARMSX2](https://github.com/ARMSX2/ARMSX2), a PlayStation 2 emulator for ARM64 platforms.

Each version carries its release notes. Downloads link straight to the IPAs on ARMSX2's GitHub releases; this repository holds no IPAs.

The **Update sources** workflow runs `scripts/make_armsx2_nightly.py` every six hours alongside the other sources. To run it locally:

```
python3 scripts/make_armsx2_nightly.py
```
