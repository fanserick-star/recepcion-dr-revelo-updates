[Setup]
AppId=DrReveloRecoveryV3Preview
AppName=Consultorio Dr. Armando Revelo - Recuperacion
AppVersion=3.0.2-preview
DefaultDirName={tmp}\DrReveloRecoveryV3
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
WizardStyle=modern
Uninstallable=no
OutputDir=output
OutputBaseFilename=CONSULTORIO_DR_REVELO_RECUPERACION_V3_PREVIEW
ArchitecturesAllowed=x64compatible
[Files]
Source: "recovery.py"; DestDir: "{tmp}\DrReveloRecoveryV3"; Flags: deleteafterinstall
Source: "start.ps1"; DestDir: "{tmp}\DrReveloRecoveryV3"; Flags: deleteafterinstall
[Run]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{tmp}\DrReveloRecoveryV3\start.ps1"" -PackageDir ""{src}"""; Flags: waituntilterminated; StatusMsg: "Preparando centro de recuperación..."
