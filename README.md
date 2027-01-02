[![Donate](https://img.shields.io/badge/Donate-Ko--fi-FF5E5B?style=for-the-badge&logo=ko-fi&logoColor=white)](https://ko-fi.com/ghilliepng)

<p align="center"><img src="docs/logo.png" width="140" alt="Cassette logo"></p>

# Cassette

**Control your music from inside World of Warcraft:** Spotify, or YouTube Music and Apple Music in beta. A
compact player with the song that's playing, its cover, a live progress bar you can click to jump around the song, and the controls,
right in your UI. It can also turn
your music down during WoW's native Talking Heads and [Spoken](https://www.curseforge.com/wow/addons/spoken)
NPC dialogue, and pause it during cinematics and cutscenes.

Works with **WoW Forever, Retail, Classic Era, MoP Classic and TBC Anniversary**. Windows only.

## Features

- **The player:** song, artist and cover, updated the moment the song changes, with play/pause,
  previous, next, shuffle and volume. Six layouts (bar, stacked with the controls below, stacked with them above, slim, card, and compact, which opens when you point at it) and three themes:
  Classic, Modern and EllesmereUI. An option swaps the cover for an equalizer.
- **Like songs** (Spotify): a heart beside the title saves the song to your Liked Songs, in the
  stacked, card and compact layouts; `/cassette like` works in any.
- **Spotify, YouTube Music or Apple Music:** pick one in the options. YouTube Music and Apple
  Music are in **beta**, so they may not work fully yet. YouTube Music works in a
  browser, its installed web app or a desktop app; Apple Music in its app or iTunes. See
  [Music apps](#music-apps).
- **The browser** (the ☰ button, Spotify only): your playlists, playlists you've saved, liked songs, and search
  for songs, albums and artists. Lists scroll; the song that's playing shows in your accent colour.
- **Quieter during dialogue:** turns your music down during WoW's native Talking Heads (Retail) and
  while Spoken reads NPC dialogue, and brings it back up when they finish, even if you walk away.
- **Pauses during cinematics & cutscenes:** pauses your music (Spotify, YouTube Music, or Apple
  Music) during in-engine cinematics and pre-rendered movies, and resumes when they finish or are
  skipped — without restarting if you were already paused or changed playback yourself.
- **Keybinds:** play/pause, next, previous, volume, mute, shuffle, like, show or hide the player, and
  the music browser. Set them in Cassette's options under **Keybinds**, or in WoW's own Key Bindings
  page.
- **Every WoW version at once:** one app looks after all the versions you have installed, even two
  open at the same time.
- **Settings:** right-click the player, or type `/cassette options`.
- **Keeps itself up to date:** when there's a new version of the app, a window in game offers it
  (the tray says so too), and one click installs it without leaving the game.

## How it works (and why there's an app)

WoW addons can't talk to other programs, so Cassette comes in two parts:

1. **The addon** draws the player in game.
2. **The Cassette app** runs quietly in your system tray. It talks to your music app on your PC and
   hands the song, cover and lists to the addon. The addon passes your clicks back by drawing a
   thin line of coloured pixels at an edge of the screen (top-left by default, moving automatically
   if covered), which the app reads.

The app doesn't read or change the game's memory, inject anything, or press keys in the game.

## Install

1. Download **Cassette-Setup.exe** from the [Releases](../../releases) page and run it.
2. **Windows will probably show a blue "Windows protected your PC" screen.** That's expected:
   click **More info**, then **Run anyway**. (See below for why.)
3. The installer puts Cassette in your Start menu and can start it with Windows. It runs quietly
   in the system tray.
4. The app finds the WoW versions on your PC and installs the addon in each one that doesn't have it
   yet. You can also get the addon from CurseForge or Wago.
5. Start WoW, or type `/reload` if it's already open. A short setup window walks you through the rest.

If the app says it couldn't find World of Warcraft, start the game and it finds it then, or choose
**Find World of Warcraft...** in the tray icon's menu and pick your World of Warcraft folder.

Don't want Cassette in one of them? Delete the `Cassette` folder from that game's
`Interface\AddOns`, and the app leaves it out from then on. To have it back, choose
**Find World of Warcraft...** and pick that game's folder (`_retail_`, for example).

A PTR or beta gets Cassette's music once you've put the addon in it yourself.

To remove Cassette, uninstall it from Windows Settings > Apps like any other program. It offers to
remove the addon from your games too.

### Updates

The app checks this page for a new version when it starts and twice a day. When there is one,
it asks if you'd like to update now, and Cassette says so in game too: install it any time with
**Update app** in the options (or `/cassette update`, or **Update** in the tray icon's menu). The app downloads it, checks it
against the checksum GitHub lists, installs it and restarts, while your music and the game carry
on. Update the addon from CurseForge or Wago as usual.

Version 0.1.0 can't update itself: install 0.1.1 or newer by hand once, and it's automatic
from then on. To turn the checks off, set `"check_updates": false` in
`%LOCALAPPDATA%\Cassette\config.json`.

### About the "Windows protected your PC" warning

Windows shows that screen for any app that isn't signed with a paid code-signing certificate, or
that it hasn't seen many people download yet. It isn't a sign that anything is wrong with the file.
Cassette is free, so it isn't signed: a certificate costs money every year.

If you'd like to check before running it:

- **All its code is public.** Everything is in this repository, and each release is built from it.
- **Check the download is the real one.** Every release lists its installer's SHA-256 checksum.
  In PowerShell, run `Get-FileHash "$env:USERPROFILE\Downloads\Cassette-Setup-0.1.0.exe"` (with
  the version you downloaded) and compare the long number with the one on the release page.
- **What it does on your PC.** It installs into your own user folder, with no admin rights
  needed. It reads the song from Windows' media controls and a thin strip of pixels from the WoW
  window, and writes small files into the Cassette addon's folder. It never touches the game's
  memory or sends keypresses.

Some antivirus programs are wary of new, unsigned apps too. If yours stops the installer, you can
report the file to them as a false positive, or ask on the Issues page.

## Music apps

Choose yours under **Music app** in Cassette's options, or in the first-time setup. Switching
pauses the one you leave.

### Spotify

- **Play, pause, skip and volume** work with any Spotify account, through Windows' own media
  controls. No sign-in is needed.
- **Playlists, liked songs, search and the like button** need **Spotify Premium** and a one-time connection.
  Spotify asks every player to create their own (free) developer app for this. The *Connect
  Spotify* window in the Cassette app walks you through it in about two minutes.

### YouTube Music (beta)

In beta: it may not work fully yet. If something doesn't, please say on the Issues page.

- Play it in a browser (Chrome, Edge, Brave, Firefox, Opera or Vivaldi), in YouTube Music's
  installed web app (the browser's **Install** option), or in a desktop app such as Pear Desktop
  or YTMDesktop. Play, pause, skip and volume work with any account, with no sign-in.
- **In a browser,** Cassette shows whatever the browser is playing, so pause videos in other
  tabs. The volume button and the dip during dialogue change the whole browser's volume. (The
  desktop apps have their own.)
- **Shuffle** stays in YouTube Music itself: browsers don't let other apps change it.
- **Playlists, liked songs and search** are Spotify's only: YouTube Music doesn't let other apps
  browse or start your music.

### Apple Music (beta)

In beta: it may not work fully yet. If something doesn't, please say on the Issues page.

- Play it in the Apple Music app (or iTunes). Play, pause, skip, shuffle and volume work from
  the player.
- **Playlists, liked songs and search** are Spotify's only: the Windows Apple Music app doesn't
  let other apps browse or start your music.

Your Spotify sign-in is stored only on your PC, encrypted with your Windows account. Cassette
talks only to Spotify, and to GitHub to look for new versions of the app. It sends nothing about
you anywhere.

## Troubleshooting

- **HUD/FPS overlays covering a corner:** If an overlay (such as Razer Cortex, NVIDIA stats, MSI
  Afterburner/RivaTuner, or Discord's overlay) covers the top-left corner of WoW, Cassette
  automatically tries the other screen edges and corners until it finds a clear spot — or you can
  pick one manually under **Signal strip position** in `/cassette options`.

## Commands

| Command | What it does |
|---|---|
| `/cassette` | show or hide the player |
| `/cassette options` | settings |
| `/cassette setup` | the first-time setup again |
| `/cassette like`, `/cassette unlike` | save the song that's playing to your Liked Songs, or take it out (Spotify) |
| `/cassette update` | install a new version of the app, when there is one |
| `/cassette duck 30` | how low the music goes during dialogue (% of your volume) |
| `/cassette cinematic [on\|off]` | pause music during cinematics and cutscenes |
| `/cassette status` | connection details, for troubleshooting |

## Building from source

- **Addon:** the `addon/Cassette` folder. `tools\deploy.ps1` copies it into every installed game's
  `Interface\AddOns`, or into one with `-Game Retail`.
- **App:** Python 3.12. `companion\cassette.py` is the app; `tools\build_app.py` builds
  `Cassette.exe` and the installer (needs PyInstaller and Inno Setup 7).
- **Tests:** `tools\luatest\run_all.py` (the addon, against a WoW stand-in), plus
  `tools\sim_protocol.py` and every `tools\test_*.py` (the app).

## Screenshots

**Three themes:** Classic, Modern and EllesmereUI.

<img src="docs/screenshots/themes.png" width="480" alt="The player in the Classic, Modern and EllesmereUI themes">

**Six layouts:** bar (above), card, stacked with the controls below or above, compact, and slim.

<img src="docs/screenshots/layouts.png" width="640" alt="The card, stacked, compact and slim layouts">

**Compact** shows just the song until you point at it, then opens into the full player.

<img src="docs/screenshots/compact.gif" width="351" alt="The compact layout opening under the mouse">

**Search** for songs, albums and artists, and play them from the list.

<img src="docs/screenshots/search.png" width="480" alt="Search results in the browser">

**Options**, and the **first-time setup** that walks new players through it.

<img src="docs/screenshots/options.png" width="480" alt="The options window"> <img src="docs/screenshots/setup.png" width="380" alt="The first-time setup window">

## Licence

Copyright (C) 2026 ghilliepng. All rights reserved. Cassette is free to download and use, and
its code is public so you can see exactly what it does, but it may not be copied, re-uploaded,
modified or sold without permission. See [LICENSE](LICENSE) for the details.

The app bundles some third-party libraries, each under its own licence: see
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Not affiliated with Spotify, Google (YouTube Music), Apple or Blizzard Entertainment.
