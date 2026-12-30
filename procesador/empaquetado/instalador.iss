; Instalador de «Enviar a mi biblioteca» (CLAUDE.md §20, tarea 5). Lo compila construir.py con ISCC:
;   /DAppVersion=0.7.0 /DSourceDir=<programa armado> /DOutputDir=<salida> /DTermsFile=<condiciones con BOM>
;   /DIconFile=<icono propio del proyecto>
; Se instala solo para el usuario (sin administrador). No trae el paquete de Microsoft Visual C++: al
; abrirse comprueba que esté la versión 14.44 o más nueva y, si falta, no instala nada y lleva a la página
; oficial de descarga de Microsoft (decisión del 29 dic. 2026).

#ifndef AppVersion
  #error Falta /DAppVersion
#endif

#define AppName "Enviar a mi biblioteca"
#define AppExe "EnviarAMiBiblioteca.exe"
#define AppMutexName "EnviarAMiBiblioteca-programa"

[Setup]
AppId={{1D426466-5C88-48E5-8CFC-8E1C837E4CE8}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Sistema de apoyo a la investigación
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription=Instalador de {#AppName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile={#TermsFile}
OutputDir={#OutputDir}
OutputBaseFilename=Instalar-Enviar-a-mi-biblioteca-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
AppMutex={#AppMutexName}
UninstallDisplayIcon={app}\{#AppExe}
SetupIconFile={#IconFile}
; Al terminar avisa a Windows de que cambiaron los iconos: si no, al actualizar encima el acceso
; directo y la barra de tareas siguen con el icono guardado en su caché (visto en el Sandbox).
ChangesAssociations=yes
UninstallDisplayName={#AppName}
SetupLogging=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: escritorio

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Antes de borrar los archivos: cierra la sesión en el servidor (si hay conexión) y borra los datos del
; programa en este PC (acceso guardado, envíos sin terminar y registro). Actualizar no pasa por aquí.
Filename: "{app}\{#AppExe}"; Parameters: "--cerrar-sesion"; Flags: runhidden waituntilterminated; RunOnceId: "CerrarSesion"

[Code]
const
  VcMinMajor = 14;
  VcMinMinor = 44;
  VcKey = 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64';
  VcDownloadPage = 'https://learn.microsoft.com/es-es/cpp/windows/latest-supported-vc-redist';

function VcRuntimeOk(): Boolean;
var
  Installed, Major, Minor: Cardinal;
begin
  { Clave documentada por Microsoft («Redistributing Visual C++ files»), en la vista de 32 bits. }
  Result := RegQueryDWordValue(HKLM32, VcKey, 'Installed', Installed) and (Installed = 1)
    and RegQueryDWordValue(HKLM32, VcKey, 'Major', Major)
    and RegQueryDWordValue(HKLM32, VcKey, 'Minor', Minor)
    and ((Major > VcMinMajor) or ((Major = VcMinMajor) and (Minor >= VcMinMinor)));
end;

function InitializeSetup(): Boolean;
var
  Labels: TArrayOfString;
  Code: Integer;
begin
  Result := VcRuntimeOk();
  if Result then
    Exit;
  Log('Falta Microsoft Visual C++ 14.44 o más nuevo: no se instala nada.');
  SetArrayLength(Labels, 2);
  Labels[0] := 'Cerrar';  // primero: es el que responde a Enter (aquí Inno no deja elegir otro)
  Labels[1] := 'Abrir la página de descarga de Microsoft';
  if SuppressibleTaskDialogMsgBox('Falta un componente de Microsoft que el programa necesita',
      'El programa necesita «Microsoft Visual C++ Redistributable» para x64, versión 14.44 o más nueva, '
      + 'y este PC no lo tiene. No se instaló nada.' + #13#10#13#10
      + 'Para instalarlo:' + #13#10
      + '1. Pulsa «Abrir la página de descarga de Microsoft».' + #13#10
      + '2. En la página, descarga el archivo de la fila X64 (vc_redist.x64.exe), ábrelo e instálalo. '
      + 'Windows puede pedir permiso de administrador; si no lo tienes, pide ayuda a quien administre este PC.' + #13#10
      + '3. Cuando termine, vuelve a abrir este instalador.',
      mbError, MB_YESNO, Labels, 0, IDYES) = IDNO then
    ShellExecAsOriginalUser('open', VcDownloadPage, '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

function InitializeUninstall(): Boolean;
begin
  Result := True;
  if FileExists(ExpandConstant('{localappdata}\processor\pendiente.json')) then
    Result := SuppressibleMsgBox('Hay un envío sin terminar en este programa. Si desinstalas, se borra lo ya '
      + 'procesado y tendrás que enviar ese documento de nuevo desde el principio.' + #13#10#13#10
      + '¿Desinstalar de todos modos?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
end;
