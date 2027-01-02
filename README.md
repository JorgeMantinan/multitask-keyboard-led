[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

<p align="center">
  <img src="logo.png" alt="multitask keyboard led" width="160">
</p>

# multitask keyboard led

> 🇬🇧 [English](README.en.md) · 🇪🇸 Español

**Macropad 4×4 con un LED por tecla + panel de escritorio** para el
**Pimoroni Keybow 2040 «Venus Dust»** (RP2040, switches MX, USB-C,
CircuitPython).

Una app de Windows es el **cerebro** (qué significa cada LED y cuándo se
enciende) y el firmware del teclado es el **músculo** (LEDs, teclas HID y
comunicación por USB). Todo va a **brillo máximo**: las teclas tapan los
LED, así que el estado se distingue por el *parpadeo*, nunca bajando el
brillo.

Con una sola pulsación puedes: ver qué proyectos de **OpenCode** están
ejecutando, descartar avisos de **Gmail** / **Teams** / **PRs de GitHub**,
controlar **Spotify**, cambiar de modo tu **pantalla LG**, abrir todos los
proyectos en **VS Code** con su terminal, y reorganizar las ventanas entre
monitores.

---

## Índice

- [Requisitos](#requisitos)
- [Arranque](#arranque)
- [Mapa de teclas](#mapa-de-teclas)
- [Estados de los LED](#estados-de-los-led)
- [Protocolo PC ↔ Keybow](#protocolo-pc--keybow)
- [Integraciones](#integraciones)
- [Reorganizar ventanas entre pantallas](#reorganizar-ventanas-entre-pantallas)
- [Arranque automático al conectar el teclado](#arranque-automático-al-conectar-el-teclado)
- [Ficheros de configuración](#ficheros-de-configuración)
- [Solución de problemas](#solución-de-problemas)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Seguridad (DevSecOps)](#seguridad-devsecops)
- [Licencia](#licencia)

---

## Requisitos

- **Windows 10/11** con **Python 3.14** en el PATH.
- El Keybow conectado por USB-C (aparece como la unidad `CIRCUITPY`).
- El firmware `code.py` copiado en el teclado (**no incluido en el repo**: hay
  que copiarlo/obtenerlo aparte; aún no está en el repositorio).
- `gh` (CLI de GitHub) solo si quieres la integración de PRs.
- `opencode` solo si quieres los LED de proyectos.

```bat
python -m pip install -r requirements.txt     <- una sola vez
```

---

## Arranque

| Acción | Cómo |
|---|---|
| **Normal (sin consola)** | doble clic en **`run.bat`** o en el acceso directo **«Keybow Desk»** del escritorio |
| **Con consola** (para depurar) | `depurar.bat` |
| **Automático** | la tarea programada *Keybow Desk (auto al conectar)* lo lanza al enchufar el teclado |

`run.bat` usa **`pythonw`** y `CREATE_NO_WINDOW`: no aparece ninguna
ventana negra. Si algo falla al arrancar (y no hay consola que lo muestre),
el error se vuelca en
`%APPDATA%\keybow-desk\arranque.log`.

`python -m keybow_desk --replace` cierra la instancia anterior (libera el
puerto COM) y arranca con el último código.

---

## Mapa de teclas

Disposición **v2** (empezando de cero, la primera fila es la del cable USB):

```
  3        7       11      15      Mover · VS Code · LG · apagar   cian/violeta/naranja/rojo
  2        6       10      14      Gmail · Teams · Spotify · PR     amarillo/azul/verde/magenta
  1        5        9      13      P5 · P6 · P7 · P8                BLANCO
  0        4        8      12      P1 · P2 · P3 · P4                BLANCO
```

| Tecla | Dueño | Color | Qué hace al pulsarla |
|---|---|---|---|
| 3 | **Mover ventanas** | `#00FFFF` cian | alterna las ventanas de VS Code a la otra pantalla, en malla |
| 7 | Abrir en VS Code | `#B14BFF` violeta | abre todos los proyectos + terminal `opencode` |
| 11 | Pantalla LG | `#FF7A00` naranja | cicla Gamer 1 → Gamer 2 → Vivid |
| 2 | Gmail | `#FFFF00` amarillo | apaga el aviso de correo |
| 6 | Teams | `#3B82FF` azul | apaga el aviso |
| 10 | Spotify | `#00FF00` verde puro | play / pause |
| 14 | PR de GitHub | `#FF3DC8` magenta | reconoce el aviso |
| 1, 5, 9, 13 | Proyectos 5-8 | `#FFFFFF` blanco (máx. luz) | trae al frente ese proyecto y limpia «TERMINADO» |
| 0, 4, 8, 12 | Proyectos 1-4 | `#FFFFFF` blanco (máx. luz) | ídem |
| 15 | **Apagar todo** | `#FF3B30` rojo | **apaga TODO el teclado** (para dejar de trabajar); si ya está apagado, lo reenciende con el estado real |

> **Al cerrar la app el teclado se queda a oscuras** (se manda
> `LED ALL OFF` antes de salir) y **al volver a abrirla se repinta solo**
> con el estado real: los indicadores sin aviso, apagados; los
> «TERMINADO», parpadeando.

Cada tecla es **editable** (clic en el dibujo del teclado): acción, valor,
propietario y color de reposo. **Guardar** escribe la configuración **y**
`keymap.json` en la unidad del teclado, para que el Keybow arranque igual
aunque la app no esté abierta.

> **Nota:** el firmware no puede escribir en su propio FS (`Errno 30
> Read-only filesystem` mientras la unidad está montada en Windows), así que
> `keymap.json` lo escribe la **app desde Windows** y el firmware solo lo
> **lee** al arrancar. Por eso no hay botón «Guardar» en el teclado.

---

## Estados de los LED

| Estado | LED | Rótulo en el panel |
|---|---|---|
| nada pendiente o **aún ejecutándose** | **apagado** | `sin actividad` / `trabajando…` |
| sesión abierta, en reposo | apagado | `sesión abierta` |
| **acaba de terminar** | **parpadeo** (color del slot) | `TERMINADO` |
| **la IA te espera** (permiso o formulario) | **parpadeo** blanco | `¡la IA te pregunta!` |
| actividad (correo, PR, sonando…) | **sólido** | aviso de esa integración |

El nombre del proyecto **siempre** aparece junto al rótulo
(`sin actividad · MantiJudicial`), también después de pulsar la tecla.

**Autoreparación**: cada 6 s la app pregunta al teclado qué LED tiene y
corrige los que no coinciden (en el registro: `DESAJUSTE` → `CORREGIDO`).
Hay dos botones para ello: **«Comprobar LED»** y **«Probar LED
(verde/azul/rojo/blanco)»**.

---

## Protocolo PC ↔ Keybow

### Comandos (PC → Keybow)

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

### Eventos (Keybow → PC)

```
BOOT fw=1 keys=16
EVT DOWN <n>   EVT UP <n>
```

### Acciones por tecla

| Acción | Ejemplo |
|---|---|
| `none` | nada, solo LED |
| `panel` | solo avisa al PC (sin tecla HID) |
| `key:` | `key:F13`, `key:SPACE`, `key:ESC` |
| `combo:` | `combo:CTRL+S`, `combo:CTRL+SHIFT+T` |
| `media:` | `media:PLAY_PAUSE`, `media:VOLUME_UP`, `media:MUTE` |

---

## Integraciones

### OpenCode — 8 LED, uno por proyecto

1. **Descubrimiento**: URL del panel → `%USERPROFILE%\.local\state\opencode\service.json`
   → `opencode api get /api/info` → última URL del log.
2. **API autenticada**: HTTP Basic con usuario `opencode` y el `password`
   de ese fichero. Si OpenCode se reinicia y cambia la contraseña, se vuelve
   a leer automáticamente ante un 401.
3. **Eventos SSE** (`GET /api/event`) + un **hilo vigilante** que refresca
   `GET /api/session/active` cada 3 s por si el SSE se queda mudo.
4. **Qué cuenta como «proyecto abierto»** (importante):
   - las sesiones de `/api/session/active` → `{"type":"running"}`, es decir
     **solo las que están ejecutando**;
   - **más** las carpetas con una **ventana de VS Code abierta**, para que
     los proyectos en reposo también tengan botón.
5. Las carpetas de **sistema** no ocupan botón: `ignore` en la config
   (`%USERPROFILE%`, `%SystemDrive%\`, `%WINDIR%`…). Así, por ejemplo,
   `C:\Users\Jorge` nunca se cuela.
6. **«Recargar proyectos»** vuelve a leer el servidor, descarta el reparto
   automático y **suelta los proyectos ya cerrados**: si cierras uno, su
   botón desaparece. Además **abre en VS Code los proyectos de la lista
   de arriba** (las 8 filas P1..P8) que no tuvieran ventana, por el mismo
   camino que el botón de VS Code. «Descubrir» solo refresca el servidor.

**Estados** (ver tabla anterior). Asigna cada slot a un proyecto con el
desplegable o déjalo en «(automático)».

> **Matar una sesión de verdad**: cerrar la ventana de VS Code (o pulsar
> «Una sola terminal») solo desengancha el **TUI** — la sesión sigue viva
> en el servicio. Para borrarla:
>
> ```bat
> opencode session list                 :: ver los IDs
> opencode session delete <ID>          :: borrar esa sesión (y sus hijas)
> opencode service stop                 :: parar el servicio entero
> ```
>
> Lo mismo está escrito **en pequeño** dentro de la tarjeta de OpenCode
> del panel.

### Gmail — botón amarillo

IMAP con la librería estándar (sondeo cada 60 s).

1. **myaccount.google.com/apppasswords** (requiere 2 verificación) →
   contraseña de aplicación de 16 letras.
2. Escribe la cuenta arriba y pulsa **«Contraseña de aplicación…»**.

El botón toma la cuenta **del campo en ese momento** y valida que la
contraseña tenga 16 letras (ignora espacios y guiones, que Google los pone
en bloques de 4). Se guarda en `%APPDATA%\keybow-desk\secrets.json`.

### Microsoft Teams — botón azul

Escucha los **avisos (toasts)** que Teams publica en Windows
(`UserNotificationListener`). Todo local, sin nube ni licencias.

⚠️ **Hay que dar permiso una vez**: «Abrir ajustes de notificaciones» →
*Ajustes → Privacidad y seguridad → Notificaciones → permitir a **python.exe***.

### Spotify — botón verde

1. **SMTC** (`winrt-Windows.Media.Control`): play/pause real *a Spotify*,
   aunque no esté en primer plano, y sabe si está sonando.
2. Si Spotify nunca se ha reproducido, no hay sesión SMTC: la app abre
   `spotify:` y envía `VK_MEDIA_PLAY_PAUSE`.

Verde puro `#00FF00` (cero azul: con azul, ese LED se leía cian).

### Pantalla LG — un botón cicla Gamer 1 → Gamer 2 → Vivid

**Solo se escribe en la pantalla seleccionada** (por EDID: `GSM7766` =
LG ULTRAGEAR, `BNQ7F32` = BenQ). Además hay una **guardia doble**:

- `strict`: si la pantalla no expone DDC/CI, **no se toca absolutamente nada**;
- `target_is_lg()`: antes de escribir **cualquier** VCP se comprueba el
  modelo real del monitor abierto; si no es la LG, se niega.

> Esto no es teoría: una vez `match` apuntó a la BenQ y la app intentó
> escribirle los códigos de modo de juego de la LG. Ahora es imposible.

- **«Diagnosticar DDC/CI»** lista cada pantalla y sus controles.
- **«Calibrar modos…»** barre los **256 códigos VCP** tres veces —una por
  modo que elijas en el OSD— y deduce por diferencias qué control y qué
  valores corresponden a Gamer 1 / Gamer 2 / Vivid.
  - No leen **brillo / contraste / entrada / energía / nuevo valor** a
    propósito: escribir ahí apagaría la pantalla o cambiaría de entrada.
- «Siguiente modo» cicla; el nombre del modo actual se muestra al lado.

> La LG ULTRAGEAR **no expone `0xDC` (Modo de imagen)** como la BenQ: por
> eso hace falta calibrar en vez de poner un código fijo. Si DDC/CI está
> apagado en el OSD o HDR está activo en Windows, Windows devuelve handle
> nulo y el panel lo dice claramente.

### GitHub — PR pendiente de revisión

Usa el CLI **`gh`** ya instalado y autenticado (`gh auth status`), con
`gh search prs` que busca **en todos tus repos a la vez**:

- `--review-requested @me` → los que tienes que revisar (por defecto)
- `--author @me` → los que has abierto tú

Si hay PR, el LED parpadea en magenta; se apaga al pulsar la tecla.
«Abrir en el navegador» lleva a la búsqueda filtrada en github.com.

### VS Code — abrir todo de golpe

1. `code --new-window <carpeta>` por cada proyecto: usa las **carpetas de
   la tarjeta** si hay; si no, los **slots de OpenCode**; si tampoco, los
   **8 proyectos ordenados por última actividad** (ignora raíces como
   `C:\`, `D:\`, `C:\Windows`). Se ignoran las carpetas que ya no existan.

2. **Reparto en pantalla** (sobre el área útil del monitor, sin barra de
   tareas, nunca se sale del área):

   | nº de ventanas | reparto |
   |---|---|
   | 1 | pantalla completa |
   | 2 | **en vertical**: una al lado de otra (antes iban apiladas, en horizontal) |
   | 3–4 | cuadrícula 2×2 |
   | **5–8** | **máximo 4 en pantalla (2×2) y el resto solapándose encima** |

3. En cada ventana: foco → **paleta de comandos** (`Ctrl+Shift+P`) →
   `Terminal: Kill All Terminals` → `Terminal: Create New Terminal` →
   el comando configurado. **Resultado: UNA sola terminal por ventana.**

   El paso de matar sirve para llevarse la terminal que VS Code
   **restaura al poner el foco en la ventana**: por eso antes de matar
   se enfoca todo primero y se espera 1,5 s — si se mataba nada más
   enfocar, la restauración llegaba después y quedaban DOS (el
   PowerShell suelto + la de `opencode`), que es justo lo que estorbaba
   al ampliar el panel de terminales.

Se usa la paleta y no un atajo con `` ` `` porque la distribución del
teclado puede no tener esa tecla (p. ej. en español) y así no depende del
idioma de VS Code.

> **Nunca se abre VS Code en la unidad del teclado** (`D:\`, la
> CIRCUITPY): cualquier fichero escrito ahí hace que CircuitPython
> recargue el firmware (**BOOT**), y con él se apagan todos los LED —
> incluidos los parpadeos de «TERMINADO». Se omite con aviso en el
> registro: *«D:\ es la unidad del teclado (CIRCUITPY): no se abre VS
> Code ahí»*.

### Dos ajustes de VS Code que usa esta app

Se escriben en `%APPDATA%\Code\User\settings.json` (hay copia en
`settings.json.bak`):

| Ajuste | Valor | Por qué |
|---|---|---|
| `terminal.integrated.enablePersistentSessions` | `false` | VS Code **restauraba** la terminal de la sesión anterior en cada ventana: quedaban dos (la PowerShell vacía + la de `opencode`). Sin persistencia, cada ventana empieza con cero y la app crea **una**. |
| `workbench.secondarySideBar.defaultVisibility` | `maximized` | la **Maximize Secondary Side Bar** activada desde que se abre la ventana. |

Y un fichero propio, `%APPDATA%\Code\User\keybindings.json`, con **tres
atajos** que usa la app en vez de pasar por la paleta de comandos:

| Atajo | Comando | Para qué |
|---|---|---|
| `Ctrl+Shift+I` | `workbench.action.terminal.killAll` | cerrar las terminales restauradas |
| `Ctrl+Shift+U` | `workbench.action.terminal.new` | crear la terminal nueva |
| `Ctrl+Shift+Y` | `workbench.action.maximizeAuxiliaryBar` | maximizar la barra secundaria |
| `Ctrl+Shift+Q` | `workbench.action.terminal.focus` | poner el foco **en la terminal** antes de teclear el comando |

> ⚠️ **Nunca `Ctrl+Alt+…`**: en este teclado **Ctrl+Alt es AltGr**, así
> que `Ctrl+Alt+T` llegaba a VS Code como el carácter **«þ»** *sin*
> modificadores y el atajo no casaba — de ahí que en la consola
> apareciera **`þopencode`**. Lo decía el propio log de VS Code:
> `Received keydown … code: KeyT, key: þ`.
>
> También hace falta el **scancode** de cada tecla: sin él `event.code`
> llega vacío y VS Code resolvía los atajos a medias. Arreglado en
> `_key`, que ahora usa `MapVirtualKeyW(vk, 0)`.
>
> Verificado con `Developer: Toggle Keyboard Shortcuts Troubleshooting`:
> `modifiers: [ctrl,shift], code: KeyU → matched workbench.action.terminal.new, source: user`.

> Por paleta costaba **3,9 s por ventana** (con 7 ventanas, 27 s) y
> había que **teclear la consulta**: si el foco estaba en otra parte, la
> consulta se escribía como texto plano en la consola de opencode o en
> Chrome. Además, si el comando exacto estaba deshabilitado, la paleta
> podía casar con «Toggle…» y **desmaximizar** una ventana ya
> maximizada. Con el atajo va al comando exacto, no se teclea nada
> (**0,78 s por ventana**) y, si ya está maximizada, no hace nada.
>
> Si borras `keybindings.json`, la app lo detecta, avisa en el registro
> y vuelve a usar la paleta (más lenta pero funcional).

La barra se vuelve a pedir también **después de mover** las ventanas
(con la tecla *Mover*): al mover, `ShowWindow` + `SetWindowPos` rehacen
el layout y VS Code se olvida del maximize (lo guarda en
`workbench.auxiliaryBar.wasLastMaximized`).

**`opencode --continue`** = «la última sesión»: hace lo mismo que
`/sessions` + elegir la primera, pero sin navegación frágil. Puedes
cambiarlo en el campo de al lado.

**La tecla de un proyecto** (P1…P8) trae al primer plano la ventana de ese
proyecto (VS Code, Windows Terminal… buscan por el nombre de la carpeta) y,
si no está abierta, la abre con `opencode --continue`. De paso se apaga el
parpadeo de «TERMINADO».

**«Recargar proyectos»** vuelve a leer el servidor, refresca la lista y
después **abre en VS Code los proyectos de la lista de arriba** (las 8
filas P1..P8) que no tengan ventana, con la misma malla y terminal.

> Usa **esa** lista y no la de carpetas de esta tarjeta (`vsc.folders`).
> Las ventanas que ya existen no se tocan: no se duplican y no se les
> vuelve a teclear la macro del terminal. Si todo está ya abierto, el
> registro pone *«VS Code ya está abierto con los N proyectos de la lista
> de arriba»* y no se abre nada.

---

## Reorganizar ventanas entre pantallas

La tecla **3 (cian, arriba a la izquierda)** alterna las ventanas de
VS Code de una pantalla a la otra, **siempre en malla** y con **orden
estable** (las ventanas no intercambian sitio entre pulsadas):

| Pantalla | Reparto |
|---|---|
| **LG ULTRAGEAR** (2560×1440) | **3 columnas** (2 filas con ≤6 ventanas; 4 columnas con 7–8) |
| **BenQ ZOWIE** (1920×1080) | **2×2 siempre**; las ventanas de más van **encima** de las primeras (se solapan) en vez de crear más filas |

Cada ventana se restaura antes de moverse (`SW_SHOWNORMAL`): si está
maximizada, `SetWindowPos` la ignoraría.

La pantalla se identifica **por EDID**, no por su posición, así que sigue
funcionando aunque cambies los monitores de sitio.

---

## Arranque automático al conectar el teclado

Tarea programada **`Keybow Desk (auto al conectar)`** (se crea sola o
puedes crearla a mano):

- **Disparador por evento**: registro `Microsoft-Windows-StorageVolume/Operational`,
  **EventID 1001** (`Volume arrived`) filtrado por el `DiskInstancePath`
  del **Pimoroni Keybow 2040** → solo salta con *ese* dispositivo.
- Retraso de 3 s (a que Windows termine de enumerar).
- Ejecuta `wscript.exe arrancar.vbs` → `pythonw -m keybow_desk
  --if-not-running`: **si ya hay una instancia, no arranca otra**
  (pelearían por el COM4).
- Sin consola.

Para quitarla:

```bat
schtasks /delete /tn "Keybow Desk (auto al conectar)"
```

---

## Ficheros de configuración

| Ficha | Contenido |
|---|---|
| `%APPDATA%\keybow-desk\config.json` | todo lo que cambia el panel: brillo, colores, teclas, slots, integraciones |
| `%APPDATA%\keybow-desk\secrets.json` | contraseña de aplicación de Gmail |
| `%APPDATA%\keybow-desk\registro.log` | registro de la app (se autolimita a ~800 KB) |
| `%APPDATA%\keybow-desk\arranque.log` | errores de arranque (sin consola) |
| `D:\keymap.json` | mapa de teclas **en el teclado** (unidad `CIRCUITPY`) |

`config.json` y `secrets.json` **nunca se suben al repo** (están en
`.gitignore`).

> Al cerrar la app solo se persisten `brightness` y `log_height`: guardar
> el config completo al cerrar revierte cambios hechos en el fichero mientras
> corría otra instancia.

---

## Solución de problemas

| Síntoma | Causa / solución |
|---|---|
| No arranca y no se ve nada | mira `%APPDATA%\keybow-desk\arranque.log` |
| No arranca al enchufar el teclado | revisa la tarea: `Get-ScheduledTaskInfo -TaskName "Keybow Desk (auto al conectar)"` |
| `● ninguno respondió a PING` | el puerto COM está ocupado (¿otra instancia abierta?) |
| `● COM4` pero nada responde | el firmware no está en `code.py`; recópialo |
| Teams: «sin permiso» | Ajustes → Privacidad → Notificaciones |
| Gmail: «falta la cuenta» | escribe la cuenta y pulsa «Contraseña de aplicación…» |
| Gmail: «acceso rechazado» | contraseña incorrecta (16 letras, sin espacios) |
| LG: «no se ha encontrado ninguna pantalla» | selecciona la pantalla en el desplegable |
| LG: «el código 0x… no responde» | ejecuta «Calibrar modos…» |
| LG: «objetivo … no es la LG» | `match` apunta a otra pantalla; elige la LG en el desplegable |
| Un botón de proyecto no aparece | pulsa **«Recargar proyectos»** (o abre la ventana en VS Code) |
| Los LED no se mueven al cambiar el panel | pulsa **Guardar** |
| Se apagan todos los LED de golpe o desaparece un «TERMINADO» | el teclado hizo un **BOOT** (en el registro: `firmware: BOOT`); el panel ya repinta el estado después del vuelco |
| Salen dos filas con el mismo proyecto | ya no: **una carpeta = una fila** (los dos IDs de OpenCode de `designed`/`vecinos`… se fusionan y manda el que tiene sesión) |
| Dos «trabajando…» del mismo proyecto | pasaba si lo fijabas a mano en una fila: ahora lo manual ocupa su carpeta y no se duplica |
| `keymap.json` desfasado | se reescribe solo en cada arranque; si no, pulsa **Guardar** |

---

## Estructura del proyecto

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

## Seguridad (DevSecOps)

Toda la cadena está en el repo y corre **en cada push y en cada PR**:

| Eslabón | Dónde queda |
|---|---|
| Secret scanning (**Gitleaks**) | pestaña **Security** + artefacto `gitleaks-results.sarif` |
| **SAST** (CodeQL · `python` + `actions`) | pestaña **Security** |
| **SCA** (`pip-audit` + Trivy) + **SBOM** CycloneDX | el run se pone en rojo si hay HIGH/CRITICAL; el SBOM queda como artefacto |
| **Dependency Review** | en cada PR (`fail-on-severity: high`) |
| **OpenSSF Scorecard** | pestaña **Security** (en push y cada semana) |
| **Dependabot** (`pip` + `github-actions`) | PRs semanales agrupados + security updates automáticos |
| Secret scanning nativo + **push protection** | activos en el repo |

**La rama `main` está protegida**: los 4 jobs de `security.yml` son
**obligatorios** para fusionar cualquier PR (`enforce_admins: false`,
es decir, con *bypass* para el propietario, para seguir pudiendo
empujar directo).

Las acciones van **fijadas por SHA** (nada de `@v4` movible) y las
dependencias del CI por **versión exacta** (`pnpm@11.29.2`,
`pip-audit==2.10.1`).

Para reportar una vulnerabilidad, ver [`SECURITY.md`](SECURITY.md).

---

## Licencia

[MIT](LICENSE) © 2026 Jorge Mantinán Montero.
