; Kill the backend.exe process before install/uninstall so DLLs are not locked.
; Tauri invokes these macros via !ifmacrodef NSIS_HOOK_* in the generated installer.
; Older builds shipped the main exe as "app.exe" or "Receipt Processor Pro.exe"; those are
; closed too so upgrades work. "app.exe" is matched by window title so unrelated programs
; with the same generic name are left alone.

!macro AUDITARK_KILL_RUNNING
  nsExec::ExecToLog 'taskkill /F /IM "backend.exe"'
  nsExec::ExecToLog 'taskkill /F /IM "AuditArk.exe"'
  nsExec::ExecToLog 'taskkill /F /FI "IMAGENAME eq app.exe" /FI "WINDOWTITLE eq AuditArk*"'
  nsExec::ExecToLog 'taskkill /F /IM "Receipt Processor Pro.exe"'
  ; Brief pause to let OS release file handles
  Sleep 1000
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro AUDITARK_KILL_RUNNING
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro AUDITARK_KILL_RUNNING
!macroend
