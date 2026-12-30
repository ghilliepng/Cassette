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

- **Every WoW version:** Cassette now works with Retail, Classic Era, MoP Classic and TBC Anniversary as
  well as WoW Forever. One app looks after them all, even two open at once. It puts the addon in each
  one you have installed; delete it from a game and it stays out.
- **Keybinds:** play/pause, next, previous, volume, mute, shuffle, like, show or hide the player, and the
  music browser. Set them in Cassette's options under Keybinds, or in WoW's own Key Bindings page.
- **Uninstalling** offers to remove the addon from every game it was put in.
- **Offhand dual-monitor support:** Cassette now works alongside the Offhand addon (and other
  asymmetrical multi-monitor spans) by tracking where the game's visible area sits on screen.
