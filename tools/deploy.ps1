# Copies the addon into every installed WoW game's AddOns folder, or into one game's with -Game.
# Leaves the companion's live\ folders alone. In game, /reload picks up the changes.
#
#   tools\deploy.ps1                      every game (the ones the app finds: companion\wowfind.py)
#   tools\deploy.ps1 -Game Retail         one: its name or its folder's (Retail, _retail_, "WoW Forever")
#   tools\deploy.ps1 -List                only say which games there are
#   tools\deploy.ps1 -AddOns <folder>     this AddOns folder, wherever it is
param(
  [string]$Game,
  [string]$AddOns,
  [switch]$List
)
$src = Join-Path $PSScriptRoot "..\addon\Cassette"
if ($AddOns) {
  $targets = @([pscustomobject]@{ Name = "Cassette"; Flavor = ""; AddOns = $AddOns })
} else {
  $python = Join-Path $PSScriptRoot "..\companion\.venv\Scripts\python.exe"
  if (-not (Test-Path $python)) { $python = "python" }   # (wowfind needs nothing installed)
  $targets = @(& $python (Join-Path $PSScriptRoot "..\companion\wowfind.py") | ForEach-Object {
    $name, $flavor, $folder = $_ -split "`t"
    [pscustomobject]@{ Name = $name; Flavor = $flavor; AddOns = Join-Path $folder "Interface\AddOns" }
  })
  if ($LASTEXITCODE -ne 0) { throw "couldn't look for the games (python code $LASTEXITCODE)" }
  if ($Game) {
    $plain = { param($s) ($s -replace "[_ ]", "").ToLower() }
    $want = & $plain $Game
    $found = $targets
    $targets = @($found | Where-Object { $want -in @((& $plain $_.Name), (& $plain $_.Flavor)) })
    if (-not $targets) { throw "no installed game is called '$Game'. There are: $(($found | ForEach-Object Name) -join ', ')" }
  }
  if (-not $targets) { throw "no installed WoW games were found (give an AddOns folder with -AddOns)" }
}
if ($List) { $targets | ForEach-Object { "$($_.Name): $($_.AddOns)" }; exit 0 }
foreach ($t in $targets) {
  $dst = Join-Path $t.AddOns "Cassette"
  robocopy $src $dst /E /XD live /NJH /NJS /NP /NDL | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "copying to $dst failed (robocopy code $LASTEXITCODE)" }
  Write-Output "$($t.Name): addon copied to $dst"
}
exit 0  # robocopy's 1-7 mean success
