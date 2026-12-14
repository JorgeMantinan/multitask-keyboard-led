' Arranca Keybow Desk SIN consola (pythonw) y sin ventana de cmd.
' Lo usan: el acceso directo con icono, run.bat y la tarea programada
' que se dispara al conectar el teclado por USB.
'
' Si ya hay una instancia viva, NO se arranca otra (pelearían por COM4):
' keybow_desk --if-not-running se encarga de eso.
Option Explicit

Dim sh, fso, here, bat, log
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

' carpeta de este .vbs = carpeta del proyecto
here = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = here

bat = here & "\pythonw.exe"
If Not fso.FileExists(bat) Then
    ' pythonw puede no estar junto al .vbs: se busca en el PATH
    bat = "pythonw.exe"
End If

' los errores de arranque van a un fichero: sin consola no hay dónde
' verlos si algo falla (el propio keybow_desk también escribe ahí)
log = sh.ExpandEnvironmentStrings("%APPDATA%") & "\keybow-desk\arranque.log"

On Error Resume Next
sh.Run """" & bat & """ -m keybow_desk --if-not-running", 0, False
If Err.Number <> 0 Then
    Dim f
    Set f = fso.OpenTextFile(log, 8, True)
    f.WriteLine Now & "  error al arrancar: " & Err.Description
    f.Close
End If
On Error GoTo 0
