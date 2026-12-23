; Script de instalacao Inno Setup 6 para o Gravador Leve
; Compilar preferencialmente via build_release.ps1
; Ou manualmente: ISCC.exe /DMyAppVersion=1.0.2 installer.iss

#ifndef MyAppVersion
  #define MyAppVersion "1.0.9"
#endif

#ifndef BundleFFmpeg
  #define BundleFFmpeg "1"
#endif

#ifndef OutputPrefix
  #define OutputPrefix "GravadorLeve-Setup"
#endif

#define MyAppName "Gravador Leve"
#define MyAppExeName "GravadorLeve.exe"
#define MyAppPublisher "Gravador Leve"
#define MyAppId "{{8C4E9B2D-7F14-4A6A-9E3B-2D5C8A1F6E40}"
#define MyAppUninstallKey "Software\Microsoft\Windows\CurrentVersion\Uninstall\{8C4E9B2D-7F14-4A6A-9E3B-2D5C8A1F6E40}_is1"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\GravadorLeve
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
OutputDir=installer_output
OutputBaseFilename={#OutputPrefix}-{#MyAppVersion}
SetupIconFile=icone-gravador.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
CloseApplicationsFilter={#MyAppExeName}
RestartApplications=no
VersionInfoVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}
VersionInfoDescription=Instalador do Gravador Leve

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\GravadorLeve\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#if BundleFFmpeg == "1"
#if FileExists("vendor\ffmpeg.exe")
Source: "vendor\ffmpeg.exe"; DestDir: "{app}"; Flags: ignoreversion
#endif
#endif

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\Desinstalar {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyAppExeName}"; Flags: nowait; Check: WizardSilent

[Code]
function RemoveOldInstallFromRoot(RootKey: Integer; const KeyPath: String; RequireAdmin: Boolean): Boolean;
var
  UninstallStr: String;
  OldLocation: String;
  NewLocation: String;
  ResultCode: Integer;
begin
  Result := False;
  if not RegQueryStringValue(RootKey, KeyPath, 'UninstallString', UninstallStr) then
    Exit;

  UninstallStr := RemoveQuotes(Trim(UninstallStr));
  if (UninstallStr = '') or (not FileExists(UninstallStr)) then
    Exit;

  OldLocation := '';
  RegQueryStringValue(RootKey, KeyPath, 'InstallLocation', OldLocation);
  NewLocation := AddBackslash(ExpandConstant('{app}'));
  if OldLocation <> '' then
  begin
    OldLocation := AddBackslash(Trim(OldLocation));
    // Se ja esta no mesmo diretorio, o proprio Inno Setup sobrescreve sem precisar desinstalar.
    if CompareText(OldLocation, NewLocation) = 0 then
      Exit;
  end;

  // Para instalacoes antigas em Program Files (HKLM/HKLM64), usa ShellExec('runas') para elevar UAC uma unica vez.
  if RequireAdmin then
    Result := ShellExec('runas', UninstallStr, '/VERYSILENT /NORESTART /SUPPRESSMSGBOXES', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0)
  else if Exec(UninstallStr, '/VERYSILENT /NORESTART /SUPPRESSMSGBOXES', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    Result := (ResultCode = 0);
end;

function HasFFmpegInPath(): Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec(
    ExpandConstant('{cmd}'),
    '/C (where ffmpeg >nul 2>&1) || (dir /s /b "%LOCALAPPDATA%\Microsoft\WinGet\Packages\*ffmpeg.exe" >nul 2>&1)',
    '',
    SW_HIDE,
    ewWaitUntilTerminated,
    ResultCode
  ) and (ResultCode = 0);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    // Remove copias antigas em outro diretorio (ex.: migracao admin/Program Files -> por usuario).
    RemoveOldInstallFromRoot(HKCU, '{#MyAppUninstallKey}', False);
    RemoveOldInstallFromRoot(HKLM, '{#MyAppUninstallKey}', True);
    RemoveOldInstallFromRoot(HKLM64, '{#MyAppUninstallKey}', True);
  end;

  if (CurStep = ssPostInstall) and (not WizardSilent()) then
  begin
    if (not FileExists(ExpandConstant('{app}\ffmpeg.exe'))) and (not HasFFmpegInPath()) then
    begin
      MsgBox(
        'O FFmpeg não foi embutido neste instalador e não foi encontrado no PATH.' + #13#10 + #13#10 +
        'Para gravar vídeos, instale o FFmpeg (ex.: winget install Gyan.FFmpeg) ' +
        'ou copie o ffmpeg.exe para a pasta de instalação.',
        mbInformation,
        MB_OK
      );
    end;
  end;
end;
