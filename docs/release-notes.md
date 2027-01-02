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

- **HUD & FPS overlay fallback:** If an overlay (such as Razer Cortex, NVIDIA stats, MSI
  Afterburner/RivaTuner, or Discord) covers the top-left corner of WoW, Cassette now automatically
  moves its signal strip to another screen edge or corner until it gets through. You can also pick
  any of the six edges/corners manually under **Signal strip position** in `/cassette options`.
- **Docs & wording:** Clarified in the setup, options, and descriptions that playlists, liked songs,
  and search are Spotify-only because YouTube Music and the Windows Apple Music app don't let other
  apps browse or start playlists.
