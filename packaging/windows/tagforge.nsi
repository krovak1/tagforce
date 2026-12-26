; Soubor musí zůstat v UTF-8 s BOM, jinak NSIS na Windows rozbije háčky a čárky.
; makensis -DVER=1.0.0 -DSRC=<složka s TagForge.exe> -DOUT=<soubor.exe> tagforge.nsi
Unicode true
SetCompressor /SOLID lzma
!include "MUI2.nsh"
!include "x64.nsh"
!define REG "Software\Microsoft\Windows\CurrentVersion\Uninstall\TagForge"
!define EXE "$INSTDIR\TagForge.exe"

Name "TagForge ${VER}"
OutFile "${OUT}"
InstallDir "$PROGRAMFILES64\TagForge"
InstallDirRegKey HKLM "${REG}" "InstallLocation"
RequestExecutionLevel admin
ManifestDPIAware true
VIProductVersion "${VER}.0"
VIAddVersionKey /LANG=0 "ProductName" "TagForge"
VIAddVersionKey /LANG=0 "FileDescription" "Instalátor aplikace TagForge"
VIAddVersionKey /LANG=0 "FileVersion" "${VER}"
VIAddVersionKey /LANG=0 "LegalCopyright" "GPL-3.0-or-later"

!define MUI_ICON "tagforge.ico"
!define MUI_UNICON "tagforge.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION RunApp
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Czech"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "TagForge vyžaduje 64bitové Windows 10 nebo 11." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
FunctionEnd
Function un.onInit
  SetRegView 64
FunctionEnd

; Aplikaci spustí Průzkumník, aby neběžela s právy správce po instalátoru.
Function RunApp
  Exec '"$WINDIR\explorer.exe" "${EXE}"'
FunctionEnd

!macro CLOSEAPP
  nsExec::Exec '"$SYSDIR\taskkill.exe" /F /IM TagForge.exe'
  Pop $0
  Sleep 400
!macroend

!macro MENU CLS
  WriteRegStr HKLM "Software\Classes\${CLS}\shell\TagForge" "" "Opravit tagy (TagForge)"
  WriteRegStr HKLM "Software\Classes\${CLS}\shell\TagForge" "Icon" "${EXE}"
  WriteRegStr HKLM "Software\Classes\${CLS}\shell\TagForge" "MultiSelectModel" "Player"
  WriteRegStr HKLM "Software\Classes\${CLS}\shell\TagForge\command" "" '"${EXE}" "%1"'
!macroend
!macro UNMENU CLS
  DeleteRegKey HKLM "Software\Classes\${CLS}\shell\TagForge"
!macroend

Section "TagForge" SEC_APP
  SectionIn RO
  SetShellVarContext all
  !insertmacro CLOSEAPP
  RMDir /r "$INSTDIR\_internal"
  SetOutPath "$INSTDIR"
  File /r "${SRC}\*.*"
  WriteUninstaller "$INSTDIR\uninstall.exe"
  CreateShortcut "$SMPROGRAMS\TagForge.lnk" "${EXE}"
  WriteRegStr HKLM "${REG}" "DisplayName" "TagForge"
  WriteRegStr HKLM "${REG}" "DisplayVersion" "${VER}"
  WriteRegStr HKLM "${REG}" "Publisher" "Marek Chromý"
  WriteRegStr HKLM "${REG}" "DisplayIcon" "${EXE}"
  WriteRegStr HKLM "${REG}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${REG}" "URLInfoAbout" "https://github.com/krovak1/tagforce"
  WriteRegStr HKLM "${REG}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKLM "${REG}" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
  WriteRegDWORD HKLM "${REG}" "NoModify" 1
  WriteRegDWORD HKLM "${REG}" "NoRepair" 1
  SectionGetSize ${SEC_APP} $0
  WriteRegDWORD HKLM "${REG}" "EstimatedSize" $0
SectionEnd

Section "Ikona na ploše" SEC_DESK
  SetShellVarContext all
  CreateShortcut "$DESKTOP\TagForge.lnk" "${EXE}"
SectionEnd

Section "Nabídka v Průzkumníku" SEC_MENU
  !insertmacro MENU "SystemFileAssociations\.mp3"
  !insertmacro MENU "SystemFileAssociations\.flac"
  !insertmacro MENU "SystemFileAssociations\.ogg"
  !insertmacro MENU "SystemFileAssociations\.opus"
  !insertmacro MENU "SystemFileAssociations\.m4a"
  !insertmacro MENU "SystemFileAssociations\.wma"
  !insertmacro MENU "Directory"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd

Section "Uninstall"
  SetShellVarContext all
  !insertmacro CLOSEAPP
  !insertmacro UNMENU "SystemFileAssociations\.mp3"
  !insertmacro UNMENU "SystemFileAssociations\.flac"
  !insertmacro UNMENU "SystemFileAssociations\.ogg"
  !insertmacro UNMENU "SystemFileAssociations\.opus"
  !insertmacro UNMENU "SystemFileAssociations\.m4a"
  !insertmacro UNMENU "SystemFileAssociations\.wma"
  !insertmacro UNMENU "Directory"
  ; maže se jen to, co nainstaloval instalátor – ne celá zvolená složka
  RMDir /r "$INSTDIR\_internal"
  Delete "${EXE}"
  Delete "$INSTDIR\LICENSE.txt"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\TagForge.lnk"
  Delete "$DESKTOP\TagForge.lnk"
  DeleteRegKey HKLM "${REG}"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd
