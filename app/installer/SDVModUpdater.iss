; Inno Setup script for SDV Mod Updater
; Build with build_installer.bat, which puts SDVModUpdater.exe in dist\ first.

#define AppName "SDV Mod Updater"
; build_installer.bat passes the version in (/DAppVersion=...). The default below is only for a
; manual compile; tools/bump_version.py keeps it in step with launcher.py.
#ifndef AppVersion
  #define AppVersion "1.2.1"
#endif
#define EngineVersion "1.2.3"
#define AppExe "SDVModUpdater.exe"
#define AppPublisher "Phantomneko"
#define AppCopyright "MIT License"
#define AppRepo "https://github.com/Phantomneko-code/sdv-mod-updater"
#define AppURL AppRepo

[Setup]
AppId={{9C1B7A54-3F0E-4D2B-9E7A-5B8C2D1F6A31}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion} (updater engine {#EngineVersion})
AppPublisher={#AppPublisher}
AppCopyright={#AppCopyright}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=SDV Mod Updater Setup {#AppVersion}
SetupIconFile=app.ico
VersionInfoVersion={#AppVersion}.0
VersionInfoCompany={#AppPublisher}
VersionInfoDescription={#AppName} Setup
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoCopyright={#AppCopyright}
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
; No 'install for all users' option: that mode runs per machine, ignores /DIR, installs into
; %LOCALAPPDATA%\Programs anyway, and then cannot start the app from the folder it reports.
PrivilegesRequiredOverridesAllowed=
UsePreviousPrivileges=no
; Updating an existing install: same AppId, so this setup finds the copy already there, keeps its
; folder and shortcuts, and replaces the files - it is an upgrade, not a second install. If the
; app is open it is closed for the file swap and started again afterwards, so an update can be
; run with the app running. The settings (API key, Mods folder) are never touched.
UsePreviousAppDir=yes
CloseApplications=yes
RestartApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startup"; Description: "Start the updater when I sign in to Windows"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
; The app is a folder (SDVModUpdater.exe plus _internal), not one self-unpacking exe: antivirus tools
; flag self-unpacking exes far more often.
Source: "..\dist\SDVModUpdater\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\sdv_mod_updater.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme
Source: "..\ui\*"; DestDir: "{app}\ui"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "app.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\app.ico"
Name: "{group}\Updater log and settings folder"; Filename: "{localappdata}\SDV Mod Updater"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\app.ico"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: startup

[InstallDelete]
; An update replaces the whole _internal folder, so no file from an older version is left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName} now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Settings, log and (optionally) backups stay in %LOCALAPPDATA%\SDV Mod Updater, so an update
; keeps the API key. Nothing is removed here: the code below asks, and deletes only on Yes.

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Answer: Integer;
  Handler: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    // If this app handles "Mod Manager Download" (nxm://) links, stop it pointing at a deleted exe.
    // Vortex or another manager registers itself again the next time it starts.
    if RegQueryStringValue(HKCU, 'Software\Classes\nxm\shell\open\command', '', Handler) then
      if Pos('sdvmodupdater', Lowercase(Handler)) > 0 then
        RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\nxm');
  end;
  if CurUninstallStep = usPostUninstall then
  begin
    if DirExists(ExpandConstant('{localappdata}\SDV Mod Updater')) then
    begin
      Answer := MsgBox('Also delete your saved settings, log and API key?' + #13#10 +
                       'Your mod backups (ModBackups next to the Mods folder) are never touched.',
                       mbConfirmation, MB_YESNO);
      if Answer = IDYES then
        DelTree(ExpandConstant('{localappdata}\SDV Mod Updater'), True, True, True);
    end;
  end;
end;
