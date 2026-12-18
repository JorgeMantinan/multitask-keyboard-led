[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

<p align="center">
  <img src="logo.png" alt="multitask keyboard led" width="160">
</p>

# multitask keyboard led

> 🇬🇧 English · 🇪🇸 [Español](README.md)

**4×4 macropad with one LED per key + desktop panel** for the
**Pimoroni Keybow 2040 «Venus Dust»** (RP2040, MX switches, USB-C,
CircuitPython).

A Windows app is the **brain** (what each LED means and when it lights up)
and the keyboard firmware is the **muscle** (LEDs, HID keys and USB
communication). Everything runs at **full brightness**: the keys cover the
LEDs, so the state is told apart by *blinking*, never by lowering the
brightness.

With a single keypress you can: see which **OpenCode** projects are
running, dismiss **Gmail** / **Teams** / **GitHub PR** notifications,
control **Spotify**, switch your **LG monitor**'s mode, open every project
in **VS Code** with its terminal, and rearrange windows across monitors.

---

## Contents

- [Requirements](#requirements)
- [Getting started](#getting-started)
- [Key map](#key-map)
- [LED states](#led-states)
- [PC ↔ Keybow protocol](#pc--keybow-protocol)
- [Integrations](#integrations)
- [Rearranging windows between screens](#rearranging-windows-between-screens)
- [Automatic start when the keyboard is connected](#automatic-start-when-the-keyboard-is-connected)
- [Configuration files](#configuration-files)
- [Troubleshooting](#troubleshooting)
- [Project structure](#project-structure)
- [License](#license)

---

## Requirements

- **Windows 10/11** with **Python 3.14** on the PATH.
- The Keybow connected over USB-C (it shows up as the `CIRCUITPY` drive).
- The `code.py` firmware copied onto the keyboard (**not included in the
  repo**: you must copy/obtain it separately; it is not in the repository
  yet).
- `gh` (GitHub CLI) only if you want the PR integration.
- `opencode` only if you want the project LEDs.

```bat
python -m pip install -r requirements.txt     <- una sola vez
```

---

## Getting started

| Action | How |
|---|---|
| **Normal (no console)** | double-click **`run.bat`** or the desktop shortcut **«Keybow Desk»** |
| **With console** (for debugging) | `depurar.bat` |
| **Automatic** | the scheduled task *Keybow Desk (auto al conectar)* launches it when you plug in the keyboard |

`run.bat` uses **`pythonw`** and `CREATE_NO_WINDOW`: no black window ever
appears. If something fails at startup (and there is no console to show it),
the error is dumped to
`%APPDATA%\keybow-desk\arranque.log`.

`python -m keybow_desk --replace` closes the previous instance (frees the
COM port) and starts with the latest code.

---

## Key map

Layout **v2** (starting from scratch, the first row is the USB cable row):

```
  3        7       11      15      Mover · VS Code · LG · libre     cian/violeta/naranja
  2        6       10      14      Gmail · Teams · Spotify · PR     amarillo/azul/verde/magenta
  1        5        9      13      P5 · P6 · P7 · P8                BLANCO
  0        4        8      12      P1 · P2 · P3 · P4                BLANCO
```

| Key | Owner | Color | What pressing it does |
|---|---|---|---|
| 3 | **Move windows** | `#00FFFF` cyan | toggles the VS Code windows to the other screen, in a grid |
| 7 | Open in VS Code | `#B14BFF` violet | opens all projects + `opencode` terminal |
| 11 | LG screen | `#FF7A00` orange | cycles Gamer 1 → Gamer 2 → Vivid |
| 2 | Gmail | `#FFFF00` yellow | turns off the mail notification |
| 6 | Teams | `#3B82FF` blue | turns off the notification |
| 10 | Spotify | `#00FF00` pure green | play / pause |
| 14 | GitHub PR | `#FF3DC8` magenta | acknowledges the notification |
| 1, 5, 9, 13 | Projects 5-8 | `#FFFFFF` white (max light) | brings that project to the front and clears «TERMINADO» |
| 0, 4, 8, 12 | Projects 1-4 | `#FFFFFF` white (max light) | same |
| 15 | free | off | — |

Every key is **editable** (click on the keyboard drawing): action, value,
owner and idle color. **Save** writes the configuration **and**
`keymap.json` to the keyboard's drive, so the Keybow boots the same even if
the app is not open.

> **Note:** the firmware cannot write to its own FS (`Errno 30
> Read-only filesystem` while the drive is mounted in Windows), so
> `keymap.json` is written by the **app from Windows** and the firmware only
> **reads** it at boot. That is why there is no «Save» button on the keyboard.

---

## LED states

| State | LED | Label on the panel |
|---|---|---|
| nothing pending or **still running** | **off** | `sin actividad` / `trabajando…` |
| session open, idle | off | `sesión abierta` |
| **just finished** | **blink** (slot color) | `TERMINADO` |
| **the AI is waiting for you** (permission or form) | white **blink** | `¡la IA te pregunta!` |
| activity (mail, PR, playing…) | **solid** | that integration's notification |

The project name **always** appears next to the label
(`sin actividad · MantiJudicial`), also after pressing the key.

**Self-healing**: every 6 s the app asks the keyboard which LED it has and
fixes the ones that do not match (in the log: `DESAJUSTE` → `CORREGIDO`).
There are two buttons for that: **«Comprobar LED»** and **«Probar LED
(verde/azul/rojo/blanco)»**.

---

## PC ↔ Keybow protocol

### Commands (PC → Keybow)

```
PING                                  -> PONG
STATUS                                -> OK STATUS fw=1 keys=16 bright=100
LED <n> <r> <g> <b>  |  LED <n> OFF   LED ALL <r> <g> <b> | LED ALL OFF
BLINK <n> <r> <g> <b> <on_ms> <off_ms> <count>    (count 0 = infinito)
PULSE <n> <r> <g> <b>                             (respiración)
BRIGHT <0-100>
GETLED                                    -> LEDSTATE con los 16 LED
MAP <n> <accion>[|propietario]   MAPRESET / SAVE / REBOOT
```

### Events (Keybow → PC)

```
BOOT fw=1 keys=16
EVT DOWN <n>   EVT UP <n>
```

### Per-key actions

| Action | Example |
|---|---|
| `none` | nothing, LED only |
| `panel` | only notifies the PC (no HID key) |
| `key:` | `key:F13`, `key:SPACE`, `key:ESC` |
| `combo:` | `combo:CTRL+S`, `combo:CTRL+SHIFT+T` |
| `media:` | `media:PLAY_PAUSE`, `media:VOLUME_UP`, `media:MUTE` |

---

## Integrations

### OpenCode — 8 LEDs, one per project

1. **Discovery**: panel URL → `%USERPROFILE%\.local\state\opencode\service.json`
   → `opencode api get /api/info` → last URL in the log.
2. **Authenticated API**: HTTP Basic with user `opencode` and the `password`
   from that file. If OpenCode restarts and changes the password, it is
   re-read automatically on a 401.
3. **SSE events** (`GET /api/event`) plus a **watchdog thread** that
   refreshes `GET /api/session/active` every 3 s in case the SSE goes silent.
4. **What counts as an «open project»** (important):
   - the sessions from `/api/session/active` → `{"type":"running"}`, that is
     **only the ones that are running**;
   - **plus** the folders with an **open VS Code window**, so idle projects
     still get a button.
5. **System** folders do not take up a button: `ignore` in the config
   (`%USERPROFILE%`, `%SystemDrive%\`, `%WINDIR%`…). So, for example,
   `C:\Users\Jorge` never sneaks in.
6. **«Recargar proyectos»** re-reads the server, discards the automatic
   assignment and **drops projects that are already closed**: if you close
   one, its button disappears. It also **opens in VS Code the projects from
   the list above** (the 8 rows P1..P8) that had no window, through the same
   path as the VS Code button. «Descubrir» only refreshes the server.

**States** (see the table above). Assign each slot to a project with the
dropdown or leave it on «(automático)».

> **Actually killing a session**: closing the VS Code window (or pressing
> «Una sola terminal») only detaches the **TUI** — the session stays alive
> in the service. To delete it:
>
> ```bat
> opencode session list                 :: ver los IDs
> opencode session delete <ID>          :: borrar esa sesión (y sus hijas)
> opencode service stop                 :: parar el servicio entero
> ```
>
> The same is written **in small print** inside the panel's OpenCode card.

### Gmail — yellow button

IMAP with the standard library (polling every 60 s).

1. **myaccount.google.com/apppasswords** (requires 2-Step Verification) →
   16-letter app password.
2. Type the account above and press **«Contraseña de aplicación…»**.

The button takes the account **from the field at that moment** and checks
that the password has 16 letters (ignores spaces and dashes, since Google
puts them in groups of 4). It is stored in
`%APPDATA%\keybow-desk\secrets.json`.

### Microsoft Teams — blue button

Listens for the **notifications (toasts)** that Teams publishes in Windows
(`UserNotificationListener`). All local, no cloud or licences.

⚠️ **You must grant permission once**: «Abrir ajustes de notificaciones» →
*Settings → Privacy & security → Notifications → allow **python.exe***.

### Spotify — green button

1. **SMTC** (`winrt-Windows.Media.Control`): real play/pause *on Spotify*,
   even when it is not in the foreground, and it knows whether it is
   playing.
2. If Spotify has never played, there is no SMTC session: the app opens
   `spotify:` and sends `VK_MEDIA_PLAY_PAUSE`.

Pure green `#00FF00` (zero blue: with blue, that LED read as cyan).

### LG screen — one button cycles Gamer 1 → Gamer 2 → Vivid

**It only writes to the selected screen** (by EDID: `GSM7766` =
LG ULTRAGEAR, `BNQ7F32` = BenQ). There is also a **double guard**:

- `strict`: if the screen does not expose DDC/CI, **nothing at all is
  touched**;
- `target_is_lg()`: before writing **any** VCP, the real model of the open
  monitor is checked; if it is not the LG, it refuses.

> This is not theory: at one point `match` pointed at the BenQ and the app
> tried to write the LG's game mode codes to it. Now that is impossible.

- **«Diagnosticar DDC/CI»** lists each screen and its controls.
- **«Calibrar modos…»** sweeps the **256 VCP codes** three times —one per
  mode you pick in the OSD— and deduces by difference which control and
  which values map to Gamer 1 / Gamer 2 / Vivid.
  - It deliberately does not read **brightness / contrast / input / power /
    new value**: writing there would turn the screen off or change the input.
- «Siguiente modo» cycles; the current mode's name is shown next to it.

> The LG ULTRAGEAR **does not expose `0xDC` (Image mode)** like the BenQ:
> that is why you have to calibrate instead of setting a fixed code. If
> DDC/CI is off in the OSD or HDR is active in Windows, Windows returns a
> null handle and the panel says so clearly.

### GitHub — PR pending review

Uses the **`gh`** CLI already installed and authenticated
(`gh auth status`), with `gh search prs` that searches **across all your
repos at once**:

- `--review-requested @me` → the ones you have to review (default)
- `--author @me` → the ones you opened yourself

If there is a PR, the LED blinks magenta; it turns off when you press the
key. «Abrir en el navegador» takes you to the filtered search on github.com.

### VS Code — open everything at once

1. `code --new-window <carpeta>` per project: it uses the **folders from
   the card** if there are any; otherwise the **OpenCode slots**; otherwise
   the **8 projects sorted by last activity** (it ignores roots such as
   `C:\`, `D:\`, `C:\Windows`). Folders that no longer exist are ignored.

2. **Screen layout** (over the monitor's usable area, no taskbar, it never
   leaves the area):

   | no. of windows | layout |
   |---|---|
   | 1 | full screen |
   | 2 | top half + bottom half |
   | 3–4 | 2×2 grid |
   | **5–8** | **max 4 on screen (2×2) and the rest overlapping on top** |

3. In each window: focus → **command palette** (`Ctrl+Shift+P`) →
   `Terminal: Kill All Terminals` → `Terminal: Create New Terminal` →
   the configured command. **Result: ONE terminal per window.**

   The kill step is there to get rid of the terminals VS Code
   **restores from the previous session**: without it, each window ended up
   with two (the empty restored one + the new one) and the empty one got in
   the way when expanding the terminals panel.

The palette is used instead of a shortcut with `` ` `` because the keyboard
layout may not have that key (e.g. Spanish), and this way it does not
depend on the language of VS Code.

> **VS Code is never opened on the keyboard's drive** (`D:\`, the
> CIRCUITPY): any file written there makes CircuitPython reload the
> firmware (**BOOT**), which turns off all the LEDs — including the
> «TERMINADO» blinks. It is skipped with a warning in the log: *«D:\ es la
> unidad del teclado (CIRCUITPY): no se abre VS Code ahí»*.

**`opencode --continue`** = «the latest session»: it does the same as
`/sessions` + picking the first one, but without fragile navigation. You
can change it in the field next to it.

**A project's key** (P1…P8) brings that project's window to the front
(VS Code, Windows Terminal… they search by the folder name) and, if it is
not open, opens it with `opencode --continue`. Along the way it turns off
the «TERMINADO» blink.

**«Recargar proyectos»** re-reads the server, refreshes the list and then
**opens in VS Code the projects from the list above** (the 8 rows P1..P8)
that have no window, with the same grid and terminal.

> It uses **that** list, not the card's folder list (`vsc.folders`).
> Windows that already exist are not touched: they are not duplicated and
> the terminal macro is not typed into them again. If everything is already
> open, the log says *«VS Code ya está abierto con los N proyectos de la
> lista de arriba»* and nothing is opened.

---

## Rearranging windows between screens

Key **3 (cyan, top left)** toggles the VS Code windows from one screen to
the other, **always in a grid** and with a **stable order** (windows do not
swap places between presses):

| Screen | Layout |
|---|---|
| **LG ULTRAGEAR** (2560×1440) | **3 columns** (2 rows with ≤6 windows; 4 columns with 7–8) |
| **BenQ ZOWIE** (1920×1080) | **always 2×2**; the extra windows go **on top of** the first ones (they overlap) instead of creating more rows |

Each window is restored before being moved (`SW_SHOWNORMAL`): if it is
maximized, `SetWindowPos` would ignore it.

The screen is identified **by EDID**, not by its position, so it keeps
working even if you move the monitors around.

---

## Automatic start when the keyboard is connected

Scheduled task **`Keybow Desk (auto al conectar)`** (it creates itself or
you can create it by hand):

- **Event trigger**: log `Microsoft-Windows-StorageVolume/Operational`,
  **EventID 1001** (`Volume arrived`) filtered by the `DiskInstancePath`
  of the **Pimoroni Keybow 2040** → it only fires for *that* device.
- 3 s delay (until Windows finishes enumerating).
- It runs `wscript.exe arrancar.vbs` → `pythonw -m keybow_desk
  --if-not-running`: **if an instance is already running, it does not start
  another** (they would fight over COM4).
- No console.

To remove it:

```bat
schtasks /delete /tn "Keybow Desk (auto al conectar)"
```

---

## Configuration files

| File | Content |
|---|---|
| `%APPDATA%\keybow-desk\config.json` | everything the panel changes: brightness, colors, keys, slots, integrations |
| `%APPDATA%\keybow-desk\secrets.json` | Gmail app password |
| `%APPDATA%\keybow-desk\registro.log` | app log (self-limits to ~800 KB) |
| `%APPDATA%\keybow-desk\arranque.log` | startup errors (no console) |
| `D:\keymap.json` | key map **on the keyboard** (the `CIRCUITPY` drive) |

`config.json` and `secrets.json` **are never uploaded to the repo** (they
are in `.gitignore`).

> On closing the app only `brightness` and `log_height` are persisted:
> saving the full config on exit would revert changes made to the file
> while another instance was running.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| It does not start and nothing shows | check `%APPDATA%\keybow-desk\arranque.log` |
| It does not start when you plug in the keyboard | check the task: `Get-ScheduledTaskInfo -TaskName "Keybow Desk (auto al conectar)"` |
| `● ninguno respondió a PING` | the COM port is busy (another instance open?) |
| `● COM4` but nothing responds | the firmware is not in `code.py`; copy it again |
| Teams: «sin permiso» | Settings → Privacy → Notifications |
| Gmail: «falta la cuenta» | type the account and press «Contraseña de aplicación…» |
| Gmail: «acceso rechazado» | wrong password (16 letters, no spaces) |
| LG: «no se ha encontrado ninguna pantalla» | select the screen in the dropdown |
| LG: «el código 0x… no responde» | run «Calibrar modos…» |
| LG: «objetivo … no es la LG» | `match` points at another screen; pick the LG in the dropdown |
| A project button does not appear | press **«Recargar proyectos»** (or open the window in VS Code) |
| The LEDs do not move when you change the panel | press **Guardar** |
| All the LEDs go off at once or a «TERMINADO» disappears | the keyboard did a **BOOT** (in the log: `firmware: BOOT`); the panel repaints the state after the reload |
| Two rows appear with the same project | not anymore: **one folder = one row** (the two OpenCode IDs of `designed`/`vecinos`… are merged and the one with a session wins) |
| Two «trabajando…» for the same project | this happened if you pinned it by hand on a row: now the manual one takes its folder and is not duplicated |
| `keymap.json` out of sync | it is rewritten on every boot; if not, press **Guardar** |

---

## Project structure

```
multitask-keyboard-led/
├─ run.bat                     arranque sin consola (pythonw)
├─ depurar.bat                 arranque CON consola (para ver errores)
├─ arrancar.vbs                lanzador oculto (lo usa la tarea y run.bat)
├─ favicon.ico                 icono de la app (16/32/48/64)
├─ logo.png                    cabecera del README (256)
├─ LICENSE
├─ README.md
├─ requirements.txt
├─ .gitignore
└─ keybow_desk/
   ├─ config.py                config.json + secrets.json + mapa de teclas
   ├─ protocol.py              KeybowLink: hilo serie con reconexión
   ├─ panel.py                 ventana Tk (teclado 4×4 + integraciones + registro)
   ├─ __main__.py              punto de entrada (--replace / --if-not-running)
   └─ integrations/
      ├─ base.py               Integración (hilo arrancable/rearrancable)
      ├─ opencode.py           SSE + sesiones + ventanas de VS Code (8 slots)
      ├─ gmail.py              IMAP
      ├─ teams.py              UserNotificationListener (WinRT)
      ├─ spotify.py            SMTC + teclas de multimedia
      ├─ pr.py                 gh search prs
      ├─ vsc.py                apertura de VS Code, terminales y malla entre pantallas
      └─ lg.py                 DDC/CI (dxva2.dll), estricto por pantalla
```

---

## License

[MIT](LICENSE) © 2026 Jorge Mantinán Montero.
