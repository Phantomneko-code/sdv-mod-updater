; Inno Setup script for Stardew Valley Mod Updater.
; Built by build_installer.bat (or the GitHub workflow). Needs Inno Setup 6.

#ifndef MyAppVersion
  #define MyAppVersion "1.2.0"
#endif
#define MyAppName "Stardew Valley Mod Updater"
#define MyAppPublisher "Phantomneko"
#define MyAppExe "SDV Mod Updater.exe"

[Setup]
AppId={{6C1D7A52-3F0B-4E5C-9A51-5D2B1E8F4A10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
; Installs for the current user only: no admin prompt.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\SDV Mod Updater
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=SDV Mod Updater Setup {#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExe}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "nxm"; Description: "Use this updater for Nexus 'Mod Manager Download' buttons (not recommended if you use Vortex)"; GroupDescription: "Nexus Mods:"; Flags: unchecked

[Files]
Source: "..\dist\SDV Mod Updater\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; DestName: "README.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\Update Stardew Valley Mods"; Filename: "{app}\{#MyAppExe}"
Name: "{group}\Check Stardew Valley Mods (no changes)"; Filename: "{app}\{#MyAppExe}"; Parameters: "--check"
Name: "{group}\Updater log and settings folder"; Filename: "{localappdata}\SDV Mod Updater"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Update Stardew Valley Mods"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Dirs]
Name: "{localappdata}\SDV Mod Updater"

[Run]
Filename: "{app}\{#MyAppExe}"; Parameters: "--register-nxm"; Flags: runhidden; Tasks: nxm
Filename: "{app}\{#MyAppExe}"; Description: "Update my Stardew Valley mods now"; Flags: postinstall nowait skipifsilent

[UninstallRun]
; Only removes the Mod Manager Download link if it points at this updater (Vortex's is left alone).
Filename: "{app}\{#MyAppExe}"; Parameters: "--unregister-nxm"; Flags: runhidden; RunOnceId: "UnregisterNxm"
