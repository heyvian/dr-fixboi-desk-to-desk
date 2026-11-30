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
AppPublisherURL=https://heyvian.github.io/dr-fixboir-desk-to-desk/
AppSupportURL=https://github.com/heyvian/dr-fixboir-desk-to-desk/issues
AppUpdatesURL=https://github.com/heyvian/dr-fixboir-desk-to-desk/releases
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
Filename: "{#PayloadDir}\python\pythonw.exe"; Parameters: "-B ""{#PayloadDir}\windows_setup.py"" --enable-sync"; WorkingDir: "{#PayloadDir}"; Flags: runhidden waituntilterminated skipifsilent
Filename: "{#PayloadDir}\python\pythonw.exe"; Parameters: "-B ""{#PayloadDir}\drive_link.py"""; WorkingDir: "{#PayloadDir}"; Description: "Launch Desk to Desk"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{#PayloadDir}\python\pythonw.exe"; Parameters: "-B ""{#PayloadDir}\windows_setup.py"" --disable-sync"; Flags: runhidden waituntilterminated skipifdoesntexist; RunOnceId: "RemoveDeskSyncFirewall"
Filename: "{#PayloadDir}\python\pythonw.exe"; Parameters: "-B ""{#PayloadDir}\engine.py"" --stop"; Flags: runhidden waituntilterminated skipifdoesntexist; RunOnceId: "StopVianSync"

[Code]
const
  StartupKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  StartupName = 'DrFixBoiDeskToDesk';

procedure CurStepChanged(CurStep: TSetupStep);
var
  Command: String;
begin
  if (CurStep = ssPostInstall) and RegValueExists(HKCU, StartupKey, StartupName) then
  begin
    Command := ExpandConstant('"{#PayloadDir}\python\pythonw.exe" -B "{#PayloadDir}\drive_link.py" --startup');
    if not RegWriteStringValue(HKCU, StartupKey, StartupName, Command) then
      Log('Could not update the existing Desk to Desk startup entry.');
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Command, InstalledPrefix: String;
begin
  if (CurUninstallStep = usPostUninstall) and RegQueryStringValue(HKCU, StartupKey, StartupName, Command) then
  begin
    InstalledPrefix := ExpandConstant('"{app}\versions\');
    if CompareText(Copy(Command, 1, Length(InstalledPrefix)), InstalledPrefix) = 0 then
      RegDeleteValue(HKCU, StartupKey, StartupName);
  end;
end;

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
