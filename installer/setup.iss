; The Cassette app's installer (Inno Setup 7). Built by tools\build_app.py, which passes:
;   AppName, AppVersion, SourceDir (the PyInstaller app folder), IconFile.
; Installs for the current user only (no admin prompt), into %LOCALAPPDATA%\Programs\Cassette.

#ifndef AppName
  #define AppName "Cassette"
#endif
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6C2B5F3A-9E41-4B8D-A7C2-3D5E8F1A2B46}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
DefaultDirName={localappdata}\Programs\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#AppName}.exe
UninstallDisplayName={#AppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; the running app holds this mutex (cassette.single_instance): setup and uninstall close it first
AppMutex=Local\{#AppName}Companion
CloseApplications=yes

[Tasks]
Name: "autostart"; Description: "Start {#AppName} with Windows (recommended: it runs quietly in the tray)"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
; the licence and the bundled libraries' notices go with the program
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppName}.exe"

[Registry]
; the same entry the app's own "Start with Windows" menu item uses
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppName}.exe"""; Tasks: autostart; Flags: uninsdeletevalue
; if it was turned on from the app's own menu instead: removed on uninstall too
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "{#AppName}"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "Start {#AppName} now"; Flags: nowait postinstall skipifsilent
; an update the app started itself (updates.py: /VERYSILENT /RELAUNCH=1): start the new app
Filename: "{app}\{#AppName}.exe"; Flags: nowait; Check: Relaunching

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
// Started by the app to update itself: it closed so it could be replaced, so start it again.
function Relaunching: Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;

// Uninstalling: offer to tidy up what the app made outside its own folder. Two questions, both
// optional, skipped in a silent uninstall:
//   - its settings and Spotify sign-in (%LOCALAPPDATA%\Cassette)
//   - the Cassette addon in World of Warcraft, in every game the app recorded in its settings,
//     and only folders that really are named Cassette

// The text of a JSON string that starts at P (its opening quote); P moves past the closing one.
function JsonString(Text: String; var P: Integer): String;
var
  C: Char;
begin
  Result := '';
  P := P + 1;
  while (P <= Length(Text)) and (Text[P] <> '"') do begin
    C := Text[P];
    if (C = '\') and (P < Length(Text)) then begin
      P := P + 1;
      C := Text[P];
      if C = 'u' then begin  // four hex digits: a letter outside plain ASCII
        C := Chr(StrToIntDef('$' + Copy(Text, P + 1, 4), 63));
        P := P + 4;
      end;
    end;
    Result := Result + C;
    P := P + 1;
  end;
  P := P + 1;
end;

// Adds an addon folder to the list if it's there, is named Cassette and isn't listed yet.
procedure AddAddonDir(Dirs: TStringList; Dir: String);
var
  I: Integer;
begin
  Dir := RemoveBackslash(Dir);
  if (Dir = '') or (CompareText(ExtractFileName(Dir), '{#AppName}') <> 0) or not DirExists(Dir) then Exit;
  for I := 0 to Dirs.Count - 1 do
    if CompareText(Dirs[I], Dir) = 0 then Exit;
  Dirs.Add(Dir);
end;

// The addon's folders from the app's settings (config.json): "addon_dirs", every game it was put
// in, and "addon_dir", the only one versions before 0.4.0 knew.
procedure AddonDirsFromConfig(ConfigFile: String; Dirs: TStringList);
var
  Raw: AnsiString;
  Text, Key: String;
  P: Integer;
begin
  if not LoadStringFromFile(ConfigFile, Raw) then Exit;
  Text := String(Raw);
  Key := '"addon_dir": "';
  P := Pos(Key, Text);
  if P > 0 then begin
    P := P + Length(Key) - 1;
    AddAddonDir(Dirs, JsonString(Text, P));
  end;
  Key := '"addon_dirs": [';
  P := Pos(Key, Text);
  if P = 0 then Exit;
  P := P + Length(Key);
  while (P <= Length(Text)) and (Text[P] <> ']') do
    if Text[P] = '"' then
      AddAddonDir(Dirs, JsonString(Text, P))
    else
      P := P + 1;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
  Dirs: TStringList;
  I: Integer;
begin
  if (CurUninstallStep <> usPostUninstall) or UninstallSilent then Exit;
  DataDir := ExpandConstant('{localappdata}\{#AppName}');
  Dirs := TStringList.Create;
  try
    AddonDirsFromConfig(DataDir + '\config.json', Dirs);  // (before the settings go)
    if DirExists(DataDir) and (MsgBox('Also remove your {#AppName} settings and Spotify sign-in from this PC?' + #13#10#13#10 +
        'Choose No to keep them, so a reinstall picks up where you left off.', mbConfirmation, MB_YESNO) = IDYES) then
      DelTree(DataDir, True, True, True);
    if (Dirs.Count > 0) and (MsgBox('Also remove the {#AppName} addon from World of Warcraft?' + #13#10#13#10 +
        Dirs.Text, mbConfirmation, MB_YESNO) = IDYES) then
      for I := 0 to Dirs.Count - 1 do
        DelTree(Dirs[I], True, True, True);
  finally
    Dirs.Free;
  end;
end;
