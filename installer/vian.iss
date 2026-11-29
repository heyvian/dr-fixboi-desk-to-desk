#ifndef VianVersion
  #error Supply VianVersion on the compiler command line
#endif
#ifndef VianPayload
  #error Supply VianPayload on the compiler command line
#endif

#define PayloadDir "{app}\versions\" + VianVersion

[Setup]
AppId={{C9090600-4124-4DF5-A2B1-944EAFC66C41}
AppName=Desk to Desk
AppVersion={#VianVersion}
AppPublisher=Dr. FixBoi
AppPublisherURL=https://heyvian.github.io/dr-fixboir-VIAN/
AppSupportURL=https://github.com/heyvian/dr-fixboir-VIAN/issues
AppUpdatesURL=https://github.com/heyvian/dr-fixboir-VIAN/releases
DefaultDirName={localappdata}\Programs\VIAN
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
AppMutex=Local\DrFixBoiDriveLink
DisableProgramGroupPage=yes
DisableDirPage=yes
OutputBaseFilename=Desk-to-Desk-Windows-x64-Setup
SetupIconFile={#VianPayload}\desk-to-desk.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Desk to Desk
UninstallDisplayIcon={#PayloadDir}\desk-to-desk.ico
VersionInfoVersion={#VianVersion}
VersionInfoDescription=Desk to Desk Windows Setup
RestartApplications=no

[Files]
Source: "{#VianPayload}\*"; DestDir: "{#PayloadDir}"; Excludes: "Install Desk to Desk.cmd,install_vian.py,Launch.cmd,__pycache__"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Desk to Desk"; Filename: "{#PayloadDir}\python\pythonw.exe"; Parameters: "-B ""{#PayloadDir}\drive_link.py"""; WorkingDir: "{#PayloadDir}"; IconFilename: "{#PayloadDir}\desk-to-desk.ico"; AppUserModelID: "DrFixBoi.DeskToDesk"

[Run]
Filename: "{#PayloadDir}\python\pythonw.exe"; Parameters: "-B ""{#PayloadDir}\drive_link.py"""; WorkingDir: "{#PayloadDir}"; Description: "Launch Desk to Desk"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{#PayloadDir}\python\pythonw.exe"; Parameters: "-B ""{#PayloadDir}\engine.py"" --stop"; Flags: runhidden waituntilterminated skipifdoesntexist; RunOnceId: "StopVianSync"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Python, Engine: String;
  ExitCode: Integer;
begin
  Result := '';
  Python := ExpandConstant('{#PayloadDir}\python\pythonw.exe');
  Engine := ExpandConstant('{#PayloadDir}\engine.py');
  if FileExists(Python) and FileExists(Engine) then
    if (not Exec(Python, '-B "' + Engine + '" --stop', '', SW_HIDE, ewWaitUntilTerminated, ExitCode))
       or (ExitCode <> 0) then
      Result := 'Desk to Desk could not stop its sync engine. Restart Windows and try Setup again.';
end;
