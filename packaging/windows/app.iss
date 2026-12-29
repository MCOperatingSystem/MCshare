; Inno Setup: the Windows installer of MC Share (built by build.ps1 in CI).
; Installs for the person who runs it, so Windows doesn't ask for an administrator.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

#ifdef Arm64
  #define Arch "arm64"
  #define Suffix "-windows-arm64-setup"
#else
  #define Arch "x64compatible"
  #define Suffix "-windows-setup"
#endif

[Setup]
AppId={{7D820CD4-3D48-56E4-8ECC-B857C21502FB}
AppName=MC Share
AppVersion={#AppVersion}
AppPublisher=MC OS
AppPublisherURL=https://github.com/MCOperatingSystem/MCshare
DefaultDirName={autopf}\MC Share
DisableProgramGroupPage=yes
DisableDirPage=auto
OutputDir=..\..\out
OutputBaseFilename=mc-share-{#AppVersion}{#Suffix}
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed={#Arch}
ArchitecturesInstallIn64BitMode={#Arch}
PrivilegesRequired=lowest
WizardStyle=modern
UninstallDisplayName=MC Share
CloseApplications=force
RestartApplications=no
#ifdef Sign
SignTool=mcos
#endif

[Tasks]
Name: "desktopicon"; Description: "Put MC Share on the desktop"; Flags: unchecked

[InstallDelete]
; an update must not leave the older version's files behind
Type: filesandordirs; Name: "{app}\buddies"

[Files]
Source: "..\..\dist-app\MC Share\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\MC Share"; Filename: "{app}\MC Share.exe"
Name: "{autodesktop}\MC Share"; Filename: "{app}\MC Share.exe"; Tasks: desktopicon

[Registry]
; magnet links and .torrent files, unless another program has them already
Root: HKCU; Subkey: "Software\Classes\MCShare.Torrent"; ValueType: string; ValueData: "Torrent"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\MCShare.Torrent\shell\open\command"; ValueType: string; ValueData: """{app}\MC Share.exe"" ""%1"""
Root: HKCU; Subkey: "Software\Classes\.torrent"; ValueType: string; ValueData: "MCShare.Torrent"; Flags: createvalueifdoesntexist
Root: HKCU; Subkey: "Software\Classes\.torrent\OpenWithProgids"; ValueType: string; ValueName: "MCShare.Torrent"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\MCShare.Magnet"; ValueType: string; ValueData: "Magnet link"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\MCShare.Magnet\shell\open\command"; ValueType: string; ValueData: """{app}\MC Share.exe"" ""%1"""
Root: HKCU; Subkey: "Software\Classes\magnet"; ValueType: string; ValueData: "Magnet link"; Flags: createvalueifdoesntexist; Check: NoMagnet
Root: HKCU; Subkey: "Software\Classes\magnet"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""; Flags: createvalueifdoesntexist; Check: NoMagnet
Root: HKCU; Subkey: "Software\Classes\magnet\shell\open\command"; ValueType: string; ValueData: """{app}\MC Share.exe"" ""%1"""; Check: NoMagnet
; so Windows' settings list it for both
Root: HKCU; Subkey: "Software\MC OS\MC Share\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "MC Share"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\MC OS\MC Share\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Download and share files with torrents, the easy way"
Root: HKCU; Subkey: "Software\MC OS\MC Share\Capabilities\FileAssociations"; ValueType: string; ValueName: ".torrent"; ValueData: "MCShare.Torrent"
Root: HKCU; Subkey: "Software\MC OS\MC Share\Capabilities\URLAssociations"; ValueType: string; ValueName: "magnet"; ValueData: "MCShare.Magnet"
Root: HKCU; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "MC Share"; ValueData: "Software\MC OS\MC Share\Capabilities"; Flags: uninsdeletevalue
; Backup buddies from every login on (it stops by itself without buddies)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "MC Share Backup buddies"; ValueData: """{app}\buddies\mc-share-buddies.exe"" --background"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\MC Share.exe"; Description: "Open MC Share"; Flags: nowait postinstall skipifsilent

[Code]
function NoMagnet(): Boolean;
var
  Command: String;
begin
  Result := not RegQueryStringValue(HKCR, 'magnet\shell\open\command', '', Command) or (Pos('MC Share.exe', Command) > 0);
end;

// the service must not keep its files in use
procedure StopBuddies();
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM mc-share-buddies.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopBuddies();
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Command: String;
begin
  if CurUninstallStep = usUninstall then begin
    StopBuddies();
    if RegQueryStringValue(HKCU, 'Software\Classes\magnet\shell\open\command', '', Command) and (Pos('MC Share.exe', Command) > 0) then
      RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\magnet');
    if RegQueryStringValue(HKCU, 'Software\Classes\.torrent', '', Command) and (Command = 'MCShare.Torrent') then
      RegDeleteValue(HKCU, 'Software\Classes\.torrent', '');
  end;
end;
