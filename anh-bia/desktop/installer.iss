; Bộ cài Windows cho app Ảnh bìa YouTube (Inno Setup 6). Build tự động: .github/workflows/anh-bia-windows.yml
;   iscc /DAppVersion=1.0.0 /DSrcDir=..\dist\AnhBia /DOutDir=..\dist installer.iss
; Cài cho riêng người dùng hiện tại (không cần quyền quản trị) vào %LOCALAPPDATA%\Programs\AnhBia.
; Dữ liệu (%LOCALAPPDATA%\AnhBia) KHÔNG bị xóa khi gỡ app.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef SrcDir
  #define SrcDir "..\dist\AnhBia"
#endif
#ifndef OutDir
  #define OutDir "..\dist"
#endif

[Setup]
AppId={{CEA0A462-2991-45A3-B28D-4BD8FDCC68E8}
AppName=Ảnh bìa YouTube
AppVersion={#AppVersion}
AppPublisher=Nhạc Trịnh Tân Thời
DefaultDirName={localappdata}\Programs\AnhBia
DefaultGroupName=Ảnh bìa YouTube
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename=AnhBia-Setup-{#AppVersion}
SetupIconFile=anhbia.ico
UninstallDisplayIcon={app}\AnhBia.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Tạo biểu tượng ngoài màn hình (Desktop)"; GroupDescription: "Biểu tượng:"

[Files]
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Ảnh bìa YouTube"; Filename: "{app}\AnhBia.exe"
Name: "{group}\Gỡ Ảnh bìa YouTube"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Ảnh bìa YouTube"; Filename: "{app}\AnhBia.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AnhBia.exe"; Description: "Mở Ảnh bìa YouTube"; Flags: nowait postinstall skipifsilent
