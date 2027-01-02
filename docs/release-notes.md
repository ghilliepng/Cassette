## {name} {version}

**Download:** `{setup}`, below. Run it, and Cassette goes in your Start menu and system tray. It
finds the WoW versions on your PC (WoW Forever, Retail, Classic Era, MoP Classic and TBC Anniversary) and
installs the addon in each one that doesn't have it yet.

### "Windows protected your PC"?

That's expected. Cassette isn't signed with a paid code-signing certificate, so Windows doesn't
know its publisher yet. Click **More info**, then **Run anyway**.

Cassette is free, and all its code is public: everything in this release is built from the code in this
repository. To check that your download is this exact file, run this in PowerShell (with your
download's path):

```
Get-FileHash "$env:USERPROFILE\Downloads\{setup}"
```

It should print this SHA-256:

```
{sha256}
```

### What's new

- **Native Talking Heads dialogue ducking:** Cassette's dialogue volume reduction now covers WoW's
  native Talking Heads (Retail) alongside the Spoken addon, using the same single toggle, volume
  level, and hold-time settings. Overlapping Spoken and Talking Heads lines won't double-duck or
  restore too early.
- **Pause during cinematics and cutscenes:** New independent setting (on by default) that pauses
  your music (Spotify, YouTube Music, or Apple Music) during in-engine cinematics and pre-rendered
  movies and restores playback when they finish or are skipped—without restarting music if you were
  already paused or manually changed playback during the cutscene.
