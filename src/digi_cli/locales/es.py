"""Spanish catalog. Keys are the English text exactly as written in the code; values keep the same ``{placeholders}``
and Rich markup tags (``tests/test_i18n.py`` checks both, and that every text the code marks has a translation).

Wording follows Mi DIGI's own Spanish where it has one (tarifa, GB acumulados, bono, recargas, Servicios Premium) and
speaks to the person as «tú», like DIGI does.
"""

MESSAGES: dict[str, str] = {
    # -- sign-in screen -------------------------------------------------------------------------------------------
    "Manual sign-in": "Acceso manual",
    "This app never sees your password.": "Tu contraseña nunca pasa por esta aplicación.",
    "Paste the Cookie header here (hidden)": "Pega aquí la cabecera Cookie (oculta)",
    "[bold]1.[/] Sign in to Mi DIGI in your browser.\n"
    "[bold]2.[/] Press [digi.accent]F12[/], open [bold]Network[/] and reload the page.\n"
    "[bold]3.[/] Select a [bold]GET[/] request to [digi.accent]midigi-backend-es[/]. "
    "Under Request Headers, copy the full [bold]cookie[/] value.\n"
    "[bold]4.[/] Paste it below and press [digi.accent]Enter[/]. "
    "It stays hidden and is only saved on this computer.": (
        "[bold]1.[/] Inicia sesión en Mi DIGI en tu navegador.\n"
        "[bold]2.[/] Pulsa [digi.accent]F12[/], abre [bold]Red (Network)[/] y recarga la página.\n"
        "[bold]3.[/] Selecciona una petición [bold]GET[/] a [digi.accent]midigi-backend-es[/]. "
        "En Request Headers, copia el valor completo de [bold]cookie[/].\n"
        "[bold]4.[/] Pégalo abajo y pulsa [digi.accent]Enter[/]. "
        "Queda oculto y solo se guarda en este ordenador."
    ),
    # -- api/client.py --------------------------------------------------------------------------------------------
    "The contract does not exist or is not valid.": "El contrato no existe o no es válido.",
    "DIGI cannot find the user of this session.": "DIGI no encuentra el usuario de esta sesión.",
    "That contract does not belong to your account.": "Ese contrato no pertenece a tu cuenta.",
    "That contract is not postpaid.": "Ese contrato no es de pospago.",
    "That contract is not active.": "Ese contrato no está activo.",
    "Company accounts are not supported by the customer area.": "El área de cliente no admite cuentas de empresa.",
    "The prepaid SIM is suspended.": "La SIM de prepago está suspendida.",
    "DIGI asked for a captcha for this request.": "DIGI ha pedido un captcha para esta petición.",
    "digimobil-cli 0.1 is read-only.": "digimobil-cli 0.1 es de solo lectura.",
    "Host not allowed: {url}": "Host no permitido: {url}",
    "DIGI did not respond in time.": "DIGI no ha respondido a tiempo.",
    "Try again in a moment.": "Vuelve a intentarlo en un momento.",
    "Could not connect to DIGI.": "No se ha podido conectar con DIGI.",
    "Do you have an internet connection?": "¿Tienes conexión a internet?",
    "DIGI returned a response that is not JSON.": "DIGI ha devuelto una respuesta que no es JSON.",
    "DIGI returned error {name}.": "DIGI ha devuelto el error {name}.",
    "DIGI rate-limited the requests.": "DIGI ha limitado las peticiones.",
    "DIGI rejected the request (403).": "DIGI ha rechazado la petición (403).",
    "DIGI cannot find that resource (404).": "DIGI no encuentra ese recurso (404).",
    "DIGI returned an error ({status}).": "DIGI ha devuelto un error ({status}).",
    "The PDF URL is not on digimobil.es; it is not downloaded for security.": (
        "La URL del PDF no está en digimobil.es; por seguridad no se descarga."
    ),
    "Could not download the PDF.": "No se ha podido descargar el PDF.",
    "DIGI did not accept the session when downloading the PDF.": "DIGI no ha aceptado la sesión al descargar el PDF.",
    "Import the full Cookie header (option B of `digi auth login`).": (
        "Importa la cabecera Cookie completa (opción B de `digi auth login`)."
    ),
    "The download is not a PDF.": "La descarga no es un PDF.",
    "{message} and asked to wait {wait}.": "{message} y ha pedido esperar {wait}.",
    # -- browser.py -----------------------------------------------------------------------------------------------
    "Install Chrome, Chromium or Brave, set DIGI_BROWSER to a supported executable, or import the session by hand: "
    "digi auth login --paste": (
        "Instala Chrome, Chromium o Brave, apunta DIGI_BROWSER a un ejecutable compatible o importa la sesión a mano: "
        "digi auth login --paste"
    ),
    "No supported browser was found.": "No se ha encontrado ningún navegador compatible.",
    "DIGI_BROWSER does not point to an executable: {path}": "DIGI_BROWSER no apunta a un ejecutable: {path}",
    "tries to delete the temporary profile. On Windows, Edge may leave a profile containing your live session that "
    "you cannot delete. Cancel and paste instead to avoid this risk.": (
        "intenta borrar el perfil temporal. En Windows, Edge puede dejar un perfil con tu sesión activa que no podrás "
        "borrar. Cancela y pega la sesión para evitar ese riesgo."
    ),
    "clears its cookies and tries to delete the temporary profile.": (
        "borra sus cookies e intenta borrar el perfil temporal."
    ),
    "Only Mi DIGI (https://*.digimobil.es) can be opened in the sign-in window.": (
        "En la ventana de inicio de sesión solo se puede abrir Mi DIGI (https://*.digimobil.es)."
    ),
    "Could not start {browser}.": "No se ha podido iniciar {browser}.",
    "{browser} started but its sign-in window could not be followed.": (
        "{browser} se ha iniciado, pero no se ha podido seguir su ventana de inicio de sesión."
    ),
    "Close any window it left open and try again, or import the session by hand: digi auth login --paste": (
        "Cierra cualquier ventana que haya quedado abierta y vuelve a intentarlo, o importa la sesión a mano: "
        "digi auth login --paste"
    ),
    # -- cli.py ---------------------------------------------------------------------------------------------------
    "The interactive app needs a terminal.": "La app interactiva necesita una terminal.",
    "For scripts use the commands: digi -h": "Para scripts usa los comandos: digi -h",
    "  [muted]App:[/] [digi.accent]digi tui[/]   [muted]Commands:[/] [digi.accent]digi auth login[/] [muted]→[/] "
    "[digi.accent]digi home[/]   [muted]Help:[/] [digi.accent]digi -h[/]": (
        "  [muted]App:[/] [digi.accent]digi tui[/]   [muted]Comandos:[/] [digi.accent]digi auth login[/] "
        "[muted]→[/] [digi.accent]digi home[/]   [muted]Ayuda:[/] [digi.accent]digi -h[/]"
    ),
    # -- commands/auth.py -----------------------------------------------------------------------------------------
    "[bold]1.[/] Sign in to Mi DIGI in your browser: https://midigi.digimobil.es/login.\n"
    "[bold]2.[/] Open DevTools with [digi.accent]F12[/].\n"
    "[bold]3.[/] Copy the session (recommended: the full Cookie header):\n"
    "   [digi.accent]B[/]  Network → reload → a GET request to midigi-backend-es → Request Headers → "
    "[bold]cookie[/]\n"
    "      [muted](copy the whole value; not the OPTIONS request)[/]\n"
    "   [digi.accent]A[/]  Storage/Application → Cookies → midigi.digimobil.es → [bold]midigi[/] → Value\n"
    "      [muted](often not enough: DIGI may reject it with a 401)[/]\n"
    "[bold]4.[/] Paste it below. The input is [bold]hidden[/] and is not saved in your history.\n\n"
    "[muted]The CLI never asks for your password or tries to get around DIGI's captcha.[/]": (
        "[bold]1.[/] Inicia sesión en Mi DIGI en tu navegador: https://midigi.digimobil.es/login.\n"
        "[bold]2.[/] Abre las DevTools con [digi.accent]F12[/].\n"
        "[bold]3.[/] Copia la sesión (recomendado: la cabecera Cookie completa):\n"
        "   [digi.accent]B[/]  Red (Network) → recarga → una petición GET a midigi-backend-es → Request Headers → "
        "[bold]cookie[/]\n"
        "      [muted](copia el valor entero; no la petición OPTIONS)[/]\n"
        "   [digi.accent]A[/]  Almacenamiento/Aplicación → Cookies → midigi.digimobil.es → [bold]midigi[/] → Valor\n"
        "      [muted](a menudo no basta: DIGI puede rechazarla con un 401)[/]\n"
        "[bold]4.[/] Pégala abajo. Lo que escribes queda [bold]oculto[/] y no se guarda en tu historial.\n\n"
        "[muted]La CLI nunca te pide la contraseña ni intenta saltarse el captcha de DIGI.[/]"
    ),
    "digi will open Mi DIGI in a [bold]separate {browser} window[/] with a new, empty profile:\n\n"
    "• It does [bold]not[/] use your usual browser profile, its cookies or saved passwords.\n"
    "• You sign in yourself on DIGI's website (2FA and captcha included). digi never sees your password or codes\n"
    "  and does not touch the page.\n"
    "• Once DIGI accepts the session, digi keeps only the [bold]*.digimobil.es[/] cookies of that window, saves them\n"
    "  like `digi auth import` does, closes the window and {cleanup}\n"
    "• While the window is open, its DevTools endpoint listens on 127.0.0.1: other programs running on this "
    "computer\n"
    "  could reach it.\n\n"
    "It waits up to {minutes} min. [bold]Ctrl+C[/] cancels; your current session stays until the new one is "
    "verified.\n"
    "[muted]No browser? Answer no to paste the Cookie header instead (or use --paste).[/]": (
        "digi abrirá Mi DIGI en una [bold]ventana aparte de {browser}[/] con un perfil nuevo y vacío:\n\n"
        "• [bold]No[/] usa tu perfil habitual del navegador, ni sus cookies ni sus contraseñas guardadas.\n"
        "• Inicias sesión tú en la web de DIGI (2FA y captcha incluidos). digi nunca ve tu contraseña ni tus códigos\n"
        "  y no toca la página.\n"
        "• Cuando DIGI acepta la sesión, digi se queda solo con las cookies [bold]*.digimobil.es[/] de esa ventana, "
        "las guarda\n"
        "  como hace `digi auth import`, cierra la ventana y {cleanup}\n"
        "• Mientras la ventana está abierta, su punto de DevTools escucha en 127.0.0.1: otros programas de este "
        "ordenador\n"
        "  podrían acceder a él.\n\n"
        "Espera hasta {minutes} min. [bold]Ctrl+C[/] cancela; tu sesión actual sigue hasta que se verifique la "
        "nueva.\n"
        "[muted]¿Sin navegador? Responde que no para pegar la cabecera Cookie (o usa --paste).[/]"
    ),
    "No graphical display here (DISPLAY and WAYLAND_DISPLAY are not set), so no browser window can open. Sign in "
    "to Mi DIGI on another device and paste the session.": (
        "Aquí no hay pantalla gráfica (DISPLAY y WAYLAND_DISPLAY no están definidas), así que no se puede abrir "
        "ninguna ventana del navegador. Inicia sesión en Mi DIGI en otro dispositivo y pega la sesión."
    ),
    "Checking the session with DIGI…": "Comprobando la sesión con DIGI…",
    "Renewing the session with DIGI…": "Renovando la sesión con DIGI…",
    "DIGI did not renew the session.": "DIGI no ha renovado la sesión.",
    "DIGI renewed the session, but the renewal could not be saved.": (
        "DIGI ha renovado la sesión, pero no se ha podido guardar la renovación."
    ),
    "It ends at {time}.": "Termina a las {time}.",
    "Session imported": "Sesión importada",
    "hello, {name}": "hola, {name}",
    "Expires in {time}": "Caduca en {time}",
    "Try:": "Prueba:",
    "Paste the session instead.": "Pega la sesión en su lugar.",
    "No browser selected automatically. Paste the session, or set DIGI_BROWSER to choose a browser.": (
        "No se ha elegido ningún navegador automáticamente. Pega la sesión o define DIGI_BROWSER para elegir uno."
    ),
    "Sign in with a browser window": "Iniciar sesión con una ventana del navegador",
    "[Y/n]": "[S/n]",
    "[y/N]": "[s/N]",
    "Your session has expired. Sign in again?": "Tu sesión ha caducado. ¿Quieres iniciar sesión de nuevo?",
    "Open the sign-in window?": "¿Abrir la ventana de inicio de sesión?",
    "Starting…": "Iniciando…",
    "No window opened. Paste the session instead (Ctrl+C to quit).": (
        "No se ha abierto ninguna ventana. Pega la sesión (Ctrl+C para salir)."
    ),
    "Sign in to Mi DIGI": "Inicia sesión en Mi DIGI",
    "Open it yourself, on this or another device: {url}": "Ábrelo tú, en este u otro dispositivo: {url}",
    "Paste the `midigi` cookie or the Cookie header (hidden): ": (
        "Pega la cookie `midigi` o la cabecera Cookie (oculto): "
    ),
    "Warning: --cookie leaves the token in your shell history. Prefer `digi auth import`.": (
        "Aviso: --cookie deja el token en el historial de tu shell. Mejor usa `digi auth import`."
    ),
    "getUserInfo did not return account information.": "getUserInfo no ha devuelto los datos de la cuenta.",
    "The session comes from DIGI_TOKEN; delete the environment variable.": (
        "La sesión viene de DIGI_TOKEN; borra esa variable de entorno."
    ),
    "There was no saved session.": "No había ninguna sesión guardada.",
    "Local session deleted.": "Sesión local borrada.",
    "To invalidate the token on the server, also sign out from the website.": (
        "Para invalidar el token en el servidor, cierra sesión también en la web."
    ),
    # -- commands/common.py ---------------------------------------------------------------------------------------
    "System error: {reason}.": "Error del sistema: {reason}.",
    "Check that the path exists and that you can write to it.": (
        "Comprueba que la ruta existe y que puedes escribir en ella."
    ),
    "Could not use «{file}»: {reason}.": "No se ha podido usar «{file}»: {reason}.",
    "Unexpected error ({error}).": "Error inesperado ({error}).",
    "Run it again with --verbose to see the traceback, and report it without personal data.": (
        "Vuelve a ejecutarlo con --verbose para ver la traza y repórtalo sin datos personales."
    ),
    "! The saved {key} «{value}» {problem}; using {used}.\n"
    "  Change it with `digi config set {key} …` or remove it with `digi config unset {key}`.": (
        "! El ajuste {key} guardado «{value}» {problem}; se usa {used}.\n"
        "  Cámbialo con `digi config set {key} …` o quítalo con `digi config unset {key}`."
    ),
    "is not in this account": "no está en esta cuenta",
    "matches several lines": "coincide con varias líneas",
    "any": "cualquiera",
    "There are no {kind} lines in your account.": "No hay líneas de tipo {kind} en tu cuenta.",
    "«{query}» is the {kind} line «{title}»; this command needs a {needed} line.": (
        "«{query}» es la línea de tipo {kind} «{title}»; este comando necesita una línea de tipo {needed}."
    ),
    "See your products with: digi lines": "Mira tus productos con: digi lines",
    "«{query}» matches several lines: {names}.": "«{query}» coincide con varias líneas: {names}.",
    "Use the number or the # from `digi lines`.": "Usa el número o el # de `digi lines`.",
    "List your lines with: digi lines": "Lista tus líneas con: digi lines",
    "No line «{query}» found.": "No se encuentra la línea «{query}».",
    "No contract «{query}» found.": "No se encuentra el contrato «{query}».",
    "Prepaid contracts have no invoices.": "Los contratos de prepago no tienen facturas.",
    "See your top-ups with: digi recharges": "Mira tus recargas con: digi recharges",
    "There are no contracts in your account.": "No hay contratos en tu cuenta.",
    "is a prepaid contract (no invoices)": "es un contrato de prepago (sin facturas)",
    "List your contracts with: digi contracts": "Lista tus contratos con: digi contracts",
    # -- commands/home.py -----------------------------------------------------------------------------------------
    "Preparing your summary…": "Preparando tu resumen…",
    "account: {error}": "cuenta: {error}",
    "usage of {line}: {error}": "consumo de {line}: {error}",
    "latest invoice of {contract}: {error}": "última factura de {contract}: {error}",
    # -- commands/invoices.py -------------------------------------------------------------------------------------
    "Unknown format «{format}».": "Formato desconocido «{format}».",
    "Use --format csv, or leave it out (JSON is --json).": "Usa --format csv, o no lo pongas (JSON es --json).",
    "This contract has no invoices yet.": "Este contrato aún no tiene facturas.",
    "«{path}» is a file, not a folder.": "«{path}» es un archivo, no una carpeta.",
    "Pass a folder with --out (created if missing).": "Indica una carpeta con --out (se crea si no existe).",
    "Downloading from DIGI…": "Descargando de DIGI…",
    "This contract has no invoices.": "Este contrato no tiene facturas.",
    "Invoice «{id}» not found.": "No se encuentra la factura «{id}».",
    "List the invoices: digi invoices list": "Lista las facturas: digi invoices list",
    "DIGI offers no PDF for that invoice.": "DIGI no ofrece PDF de esa factura.",
    "(already existed)": "(ya existía)",
    # -- commands/lines_extra.py ----------------------------------------------------------------------------------
    "Latest top-up": "Última recarga",
    "Top-ups · last {days} days": "Recargas · últimos {days} días",
    "That line has no associated number.": "Esa línea no tiene número asociado.",
    "DIGI returned no PUK for this line.": "DIGI no ha devuelto el PUK de esta línea.",
    # -- commands/misc.py -----------------------------------------------------------------------------------------
    "Pass only the relative path, without a host or '..'.": "Indica solo la ruta relativa, sin host ni '..'.",
    "«{path}» is blocked in digi raw (login, payments, impersonation or side effects).": (
        "«{path}» está bloqueado en digi raw (login, pagos, suplantación o efectos secundarios)."
    ),
    "See docs/API.md → «Endpoints the CLI deliberately does not use».": (
        "Mira docs/API.md → «Endpoints the CLI deliberately does not use»."
    ),
    "Parameter without '=': {param}": "Parámetro sin '=': {param}",
    "Configuration": "Configuración",
    "Session": "Sesión",
    "no session · digi auth login": "sin sesión · digi auth login",
    "saved, expiry unknown ({source})": "guardada, caducidad desconocida ({source})",
    "expired · digi auth login": "caducada · digi auth login",
    "expires in {time} ({source})": "caduca en {time} ({source})",
    "session.json permissions": "Permisos de session.json",
    "readable by other users · chmod 600": "legible por otros usuarios · chmod 600",
    "not applicable on Windows": "no aplica en Windows",
    "Talking to DIGI…": "Hablando con DIGI…",
    "Connection": "Conexión",
    "{contracts} contract(s), {products} product(s)": "{contracts} contrato(s), {products} producto(s)",
    "API shape": "Formato de la API",
    "recognized": "reconocido",
    "no contracts": "sin contratos",
    "no valid session": "sin sesión válida",
    "Unknown setting: {key}": "Ajuste desconocido: {key}",
    "DIGI_API_BASE is not an HTTPS host of {domain}: {base}": "DIGI_API_BASE no es un host HTTPS de {domain}: {base}",
    "For security, your session is only sent to *.digimobil.es.": (
        "Por seguridad, tu sesión solo se envía a *.digimobil.es."
    ),
    "Available: {keys}": "Disponibles: {keys}",
    "Unknown language: {value}": "Idioma desconocido: {value}",
    "keep_alive_minutes must be a whole number of minutes from 0 to {max}.": (
        "keep_alive_minutes tiene que ser un número entero de minutos entre 0 y {max}."
    ),
    "0 turns it off. Without it, the app uses {default}.": "0 lo desactiva. Si no lo pones, la app usa {default}.",
    # -- errors.py ------------------------------------------------------------------------------------------------
    "No Mi DIGI session has been imported.": "No se ha importado ninguna sesión de Mi DIGI.",
    "Run: digi auth login": "Ejecuta: digi auth login",
    "The Mi DIGI session has expired.": "La sesión de Mi DIGI ha caducado.",
    "Sign in again on the website and run: digi auth login": (
        "Vuelve a iniciar sesión en la web y ejecuta: digi auth login"
    ),
    "DIGI may have changed its API. Inspect the response with `digi raw` and open an issue (without personal data).": (
        "Puede que DIGI haya cambiado su API. Revisa la respuesta con `digi raw` y abre una incidencia (sin datos "
        "personales)."
    ),
    "digi does not retry or try to get around the block; if you need it now, use the website.": (
        "digi no reintenta ni intenta saltarse el bloqueo; si lo necesitas ya, usa la web."
    ),
    "digi does not retry or try to get around the block. "
    "Wait before trying again, or use the website if you need it now.": (
        "digi no reintenta ni intenta saltarse el bloqueo. Espera antes de volver a intentarlo o, "
        "si lo necesitas ya, usa la web."
    ),
    # -- login.py -------------------------------------------------------------------------------------------------
    "Paste the full Cookie header instead: Network → a GET request to midigi-backend-es → Request Headers → cookie.": (
        "Pega mejor la cabecera Cookie completa: Red (Network) → una petición GET a midigi-backend-es → "
        "Request Headers → cookie."
    ),
    "Sign-in cancelled. The saved session was not changed.": (
        "Inicio de sesión cancelado. La sesión guardada no ha cambiado."
    ),
    "Only the `midigi` cookie was imported.": "Solo se ha importado la cookie `midigi`.",
    "No cookies were imported.": "No se ha importado ninguna cookie.",
    "DIGI did not accept the session (401).": "DIGI no ha aceptado la sesión (401).",
    "Browser sign-in can only verify the session with an HTTPS DIGI API.": (
        "El inicio de sesión con navegador solo puede verificar la sesión con una API de DIGI por HTTPS."
    ),
    "Opening Mi DIGI in a new {browser} window…": "Abriendo Mi DIGI en una ventana nueva de {browser}…",
    "Session verified. Closing the sign-in window…": "Sesión verificada. Cerrando la ventana de inicio de sesión…",
    "could not delete the temporary browser profile, delete it yourself: {path}": (
        "no se ha podido borrar el perfil temporal del navegador, bórralo tú: {path}"
    ),
    "could not delete the temporary browser profile (an antivirus may be protecting it); its cookies were cleared "
    "first, delete it yourself: {path}": (
        "no se ha podido borrar el perfil temporal del navegador (puede que un antivirus lo esté protegiendo); antes "
        "se han borrado sus cookies, bórralo tú: {path}"
    ),
    "Sign in to Mi DIGI in the {browser} window (2FA and captcha included). This screen continues by itself when "
    "DIGI accepts the session.": (
        "Inicia sesión en Mi DIGI en la ventana de {browser} (2FA y captcha incluidos). Esta pantalla sigue sola "
        "cuando DIGI acepta la sesión."
    ),
    "The browser window was closed before the sign-in finished.": (
        "La ventana del navegador se ha cerrado antes de terminar el inicio de sesión."
    ),
    "Time is up: DIGI did not accept the session from the browser window.": (
        "Se acabó el tiempo: DIGI no ha aceptado la sesión de la ventana del navegador."
    ),
    "Run `digi auth login` again, or import the session by hand: digi auth login --paste": (
        "Vuelve a ejecutar `digi auth login` o importa la sesión a mano: digi auth login --paste"
    ),
    "Time is up: no signed-in Mi DIGI session appeared in the browser window.": (
        "Se acabó el tiempo: no ha aparecido ninguna sesión iniciada de Mi DIGI en la ventana del navegador."
    ),
    "Run `digi auth login` again (use --timeout for more time) and finish signing in.": (
        "Vuelve a ejecutar `digi auth login` (usa --timeout para tener más tiempo) y termina de iniciar sesión."
    ),
    "DIGI has not accepted the session yet. Finish signing in in the browser window…": (
        "DIGI aún no ha aceptado la sesión. Termina de iniciar sesión en la ventana del navegador…"
    ),
    "Could not reach DIGI to check the session; trying again…": (
        "No se ha podido contactar con DIGI para comprobar la sesión; reintentando…"
    ),
    "Time is up: the session check did not finish before the sign-in timeout.": (
        "Se acabó el tiempo: la comprobación de la sesión no terminó antes del límite."
    ),
    "DIGI did not accept the session from the browser window.": (
        "DIGI no ha aceptado la sesión de la ventana del navegador."
    ),
    "Sign out on the website, run `digi auth login` again, or import by hand: digi auth login --paste": (
        "Cierra sesión en la web, vuelve a ejecutar `digi auth login` o impórtala a mano: digi auth login --paste"
    ),
    # -- models.py: kinds, invoice states, buckets, allowances and services ----------------------------------------
    "Mobile": "Móvil",
    "Fiber": "Fibra",
    "Landline": "Fijo",
    "TV": "TV",
    "Storage": "Almacenamiento",
    "Other": "Otro",
    "Paid": "Pagada",
    "Pending": "Pendiente",
    "Partially paid": "Pagada en parte",
    "Upcoming": "Próxima",
    "Plan": "Tarifa",
    "Rollover": "Acumulados",
    "Extra": "Extra",
    "National data": "Datos nacionales",
    "Roaming data": "Datos en roaming",
    "Low-speed data": "Datos a velocidad reducida",
    "Calls to DIGI": "Llamadas a DIGI",
    "Calls to other networks": "Llamadas a otras redes",
    "International calls": "Llamadas internacionales",
    "National and international calls": "Llamadas nacionales e internacionales",
    "SMS to DIGI": "SMS a DIGI",
    "Voicemail": "Buzón de voz",
    "Call waiting": "Llamada en espera",
    "Missed-call notification": "Aviso de llamadas perdidas",
    "Roaming": "Roaming",
    "Premium services": "Servicios Premium",
    "Premium SMS": "SMS Premium",
    "Commercial call blocking": "Bloqueo de llamadas comerciales",
    "Calls to 118xx": "Llamadas a 118xx",
    "Call on hold": "Llamada retenida",
    "Unconditional call forwarding": "Desvío incondicional de llamadas",
    "Calls to 118xx: low cost (under €0.50/min)": "Llamadas a 118xx: coste bajo (menos de 0,50 €/min)",
    "Calls to 118xx: medium cost (€0.50–1.25/min)": "Llamadas a 118xx: coste medio (0,50–1,25 €/min)",
    "Calls to 118xx: high cost (over €1.25/min)": "Llamadas a 118xx: coste alto (más de 1,25 €/min)",
    # -- output.py ------------------------------------------------------------------------------------------------
    "Querying DIGI…": "Consultando a DIGI…",
    # -- session.py -----------------------------------------------------------------------------------------------
    "Nothing was pasted.": "No se ha pegado nada.",
    "Copy the `midigi` cookie from DevTools.": "Copia la cookie `midigi` desde las DevTools.",
    "You pasted a bare token: the uuid is missing.": "Has pegado solo un token: falta el uuid.",
    "Also pass --uuid, or paste the full `midigi` cookie (it includes both).": (
        "Pasa también --uuid, o pega la cookie `midigi` completa (incluye ambos)."
    ),
    "The Cookie header does not contain a valid `midigi` cookie.": (
        "La cabecera Cookie no contiene una cookie `midigi` válida."
    ),
    "Make sure to copy it while signed in at midigi.digimobil.es.": (
        "Asegúrate de copiarla con la sesión iniciada en midigi.digimobil.es."
    ),
    "Unrecognized pasted format.": "No se reconoce el formato pegado.",
    "Paste the full Cookie header (recommended), the value of the `midigi` cookie or a token with --uuid.": (
        "Pega la cabecera Cookie completa (recomendado), el valor de la cookie `midigi` o un token con --uuid."
    ),
    "The session token is not a valid Bearer value.": "El token de la sesión no es un valor Bearer válido.",
    "The session does not include a `uuid`.": "La sesión no incluye un `uuid`.",
    "Copy the cookie again while signed in.": "Vuelve a copiar la cookie con la sesión iniciada.",
    "The session does not include a token.": "La sesión no incluye un token.",
    "If you sign in with a fingerprint/biometrics, copy the full Cookie header (option B in the guide).": (
        "Si inicias sesión con huella o biometría, copia la cabecera Cookie completa (opción B de la guía)."
    ),
    "The session you pasted has already expired.": "La sesión que has pegado ya ha caducado.",
    "The session is locked by another digi process.": "Otro proceso de digi tiene bloqueada la sesión.",
    "DIGI_TOKEN is set but DIGI_UUID is missing.": "DIGI_TOKEN está definida pero falta DIGI_UUID.",
    "Could not read the saved session ({file}).": "No se ha podido leer la sesión guardada ({file}).",
    # -- tui/app.py -----------------------------------------------------------------------------------------------
    "Refresh": "Actualizar",
    "Help": "Ayuda",
    "Quit": "Salir",
    "Your Mi DIGI session has expired. Sign in again.": "Tu sesión de Mi DIGI ha caducado. Vuelve a iniciar sesión.",
    "not signed in": "sin sesión",
    "session saved": "sesión guardada",
    "expires at {time}": "caduca a las {time}",
    "expires in {days} days": "caduca en {days} días",
    "unofficial, read-only": "no oficial, solo lectura",
    "Still loading…": "Todavía cargando…",
    "DIGI asked to wait: try again at {time}.": "DIGI ha pedido esperar: vuelve a intentarlo a las {time}.",
    "DIGI asked to wait before retrying.": "DIGI ha pedido esperar antes de reintentar.",
    "The session comes from DIGI_TOKEN: remove that environment variable.": (
        "La sesión viene de DIGI_TOKEN: quita esa variable de entorno."
    ),
    "Local session deleted. To end it on DIGI's side, also sign out on the website.": (
        "Sesión local borrada. Para cerrarla también en DIGI, cierra sesión en la web."
    ),
    "Sign out": "Cerrar sesión",
    "Delete the Mi DIGI session saved on this computer?": "¿Borrar la sesión de Mi DIGI guardada en este ordenador?",
    "Go to {section}": "Ir a {section}",
    "Open the {section} section (key {key})": "Abre la sección {section} (tecla {key})",
    "Ask DIGI again for the data on screen (key r)": "Vuelve a pedir a DIGI los datos de la pantalla (tecla r)",
    "Sign in again": "Volver a iniciar sesión",
    "Sign in with a browser window or paste a Cookie header": (
        "Inicia sesión con una ventana del navegador o pega una cabecera Cookie"
    ),
    "Delete the session saved on this computer": "Borra la sesión guardada en este ordenador",
    "Keyboard shortcuts (key ?)": "Atajos de teclado (tecla ?)",
    "Hello, {name}! Session imported.": "¡Hola, {name}! Sesión importada.",
    "Hello! Session imported.": "¡Hola! Sesión importada.",
    # -- tui/screens.py -------------------------------------------------------------------------------------------
    "A separate {browser} window opens on Mi DIGI with a new, empty profile: your usual browser profile, its cookies "
    "and saved passwords are not used.\n\n"
    "You sign in yourself on DIGI's website (2FA and captcha included). The app never sees your password or codes "
    "and does not touch the page. Once DIGI accepts the session, the app keeps only the *.digimobil.es cookies, "
    "closes the window and {cleanup}\n\n"
    "While the window is open, its DevTools endpoint listens on 127.0.0.1: other programs running on this computer "
    "could reach it.\n\n"
    "It waits up to {minutes} min. Esc cancels and keeps your current session.": (
        "Se abre una ventana aparte de {browser} en Mi DIGI con un perfil nuevo y vacío: no se usan tu perfil "
        "habitual del navegador, sus cookies ni sus contraseñas guardadas.\n\n"
        "Inicias sesión tú en la web de DIGI (2FA y captcha incluidos). La app nunca ve tu contraseña ni tus códigos "
        "y no toca la página. Cuando DIGI acepta la sesión, la app se queda solo con las cookies *.digimobil.es, "
        "cierra la ventana y {cleanup}\n\n"
        "Mientras la ventana está abierta, su punto de DevTools escucha en 127.0.0.1: otros programas de este "
        "ordenador podrían acceder a él.\n\n"
        "Espera hasta {minutes} min. Esc cancela y mantiene tu sesión actual."
    ),
    "Back": "Volver",
    "Sign in with browser": "Acceder con navegador",
    "Open Mi DIGI": "Abrir Mi DIGI",
    "Open Mi DIGI ↗": "Abrir Mi DIGI ↗",
    "DIGI_TOKEN is set in your environment: it takes precedence over the session you import.": (
        "DIGI_TOKEN está definida en tu entorno: tiene prioridad sobre la sesión que importes."
    ),
    "Import session": "Importar sesión",
    "Cancel browser sign-in": "Cancelar acceso con navegador",
    "Sign in with browser ↗": "Iniciar sesión con navegador ↗",
    "Browser sign-in cancelled. The saved session was not changed.": (
        "Inicio de sesión con navegador cancelado. La sesión guardada no ha cambiado."
    ),
    "Mi DIGI opened in your browser.": "Mi DIGI se ha abierto en tu navegador.",
    "No graphical display here, so no browser window can open. Sign in to Mi DIGI on another device and paste the "
    "Cookie header below.": (
        "Aquí no hay pantalla gráfica, así que no se puede abrir ninguna ventana del navegador. Inicia sesión en Mi "
        "DIGI en otro dispositivo y pega abajo la cabecera Cookie."
    ),
    "Paste the Cookie header below instead.": "Pega abajo la cabecera Cookie en su lugar.",
    "No browser selected automatically (DIGI_BROWSER can point to one). Paste the Cookie header below instead.": (
        "No se ha elegido ningún navegador automáticamente (DIGI_BROWSER puede apuntar a uno). Pega abajo la "
        "cabecera Cookie."
    ),
    "Open window": "Abrir ventana",
    "Opening the sign-in window…": "Abriendo la ventana de inicio de sesión…",
    "Unexpected error during the browser sign-in ({error}).": (
        "Error inesperado durante el inicio de sesión con navegador ({error})."
    ),
    "Paste the Cookie header first.": "Pega primero la cabecera Cookie.",
    "Unexpected error: {error}": "Error inesperado: {error}",
    "Could not save the session: {error}": "No se ha podido guardar la sesión: {error}",
    "Go to a section (the numbers are in the menu)": "Ir a una sección (los números están en el menú)",
    "Move and open in the menu, the tables and the lists": "Moverse y abrir en el menú, las tablas y las listas",
    "Move between the menu and the content": "Pasar del menú al contenido y al revés",
    "Back to the menu": "Volver al menú",
    "Refresh (the data never updates by itself)": "Actualizar (los datos nunca se actualizan solos)",
    "The session comes from DIGI_TOKEN: a renewal would not be saved anywhere.": (
        "La sesión viene de DIGI_TOKEN: una renovación no se guardaría en ningún sitio."
    ),
    "Renew it where DIGI_TOKEN comes from, or sign in with digi auth login.": (
        "Renuévala donde se genera DIGI_TOKEN, o inicia sesión con digi auth login."
    ),
    "Invoices: download the PDF / open the last one": "Facturas: descargar el PDF / abrir el último",
    "Services & PUK: show or hide the PUK": "Servicios y PUK: mostrar u ocultar el PUK",
    "Settings: language, default line and contract": "Ajustes: idioma, línea y contrato por defecto",
    "Command palette: every action, searchable": "Paleta de comandos: todas las acciones, con búsqueda",
    "Close": "Cerrar",
    "Read-only: the app never changes anything in your DIGI account.": (
        "Solo lectura: la app nunca cambia nada en tu cuenta de DIGI."
    ),
    "Every section is also a command: digi usage --json": "Cada sección es también un comando: digi usage --json",
    "Keyboard": "Teclado",
    "Cancel": "Cancelar",
    "Confirm": "Confirmar",
    # -- tui/sections.py ------------------------------------------------------------------------------------------
    "{n} product": "{n} producto",
    "{n} products": "{n} productos",
    "{n} contract": "{n} contrato",
    "{n} contracts": "{n} contratos",
    "DIGI can be asked again at {time}; [digi.accent]r[/] does nothing until then.": (
        "Se puede volver a preguntar a DIGI a las {time}; [digi.accent]r[/] no hace nada hasta entonces."
    ),
    "When you have waited, press [digi.accent]r[/] to try again.": (
        "Cuando hayas esperado, pulsa [digi.accent]r[/] para reintentar."
    ),
    "Press [digi.accent]r[/] to try again.": "Pulsa [digi.accent]r[/] para reintentar.",
    "Unlimited data": "Datos ilimitados",
    "available": "disponibles",
    "of {total}": "de {total}",
    "{n} day left": "queda {n} día",
    "{n} days left": "quedan {n} días",
    "Line blocked": "Línea bloqueada",
    "Menu": "Menú",
    "updated {time}": "actualizado {time}",
    "File operation failed: {error}": "Ha fallado la operación con el archivo: {error}",
    "Home": "Inicio",
    "Loading…": "Cargando…",
    "Show or hide the menu": "Mostrar u ocultar el menú",
    "top-ups": "recargas",
    "Hello, {name}": "Hola, {name}",
    "Hello": "Hola",
    "Other products": "Otros productos",
    "Latest invoice": "Última factura",
    "Billing": "Facturación",
    "usage": "consumo",
    "invoices": "facturas",
    "refresh": "actualizar",
    "all actions": "todas las acciones",
    "Usage": "Consumo",
    "Usage · {n} lines": "Consumo · {n} líneas",
    "Show remaining data, days and prepaid balance on one line.": (
        "Muestra los datos, los días restantes y el saldo de prepago en una sola línea."
    ),
    "One-line summary, like digi quick.": "Resumen en una línea, como digi quick.",
    "Choose either --short or --all.": "Elige entre --short y --all.",
    "{amount} balance": "{amount} de saldo",
    "Daily budget": "Presupuesto diario",
    "{amount}/day": "{amount}/día",
    "Less than 1 GB left.": "Queda menos de 1 GB.",
    "{used}% of data used in {elapsed}% of the period.": (
        "Has consumido el {used} % de tus datos en el {elapsed} % del periodo."
    ),
    "Your bundle ends tomorrow.": "Tu bono vence mañana.",
    "Period ends": "Fin del periodo",
    "{n} mobile line": "{n} línea móvil",
    "{n} mobile lines": "{n} líneas móviles",
    "There are no mobile lines in this account.": "No hay líneas móviles en esta cuenta.",
    "Invoices": "Facturas",
    "Download PDF": "Descargar PDF",
    "Open last PDF": "Abrir último PDF",
    "Date": "Fecha",
    "Invoice": "Factura",
    "Amount": "Importe",
    "Status": "Estado",
    "prepaid only": "solo prepago",
    "Your top-ups are in the Top-ups section (press 4).": "Tus recargas están en la sección Recargas (pulsa 4).",
    "{n} invoice": "{n} factura",
    "{n} invoices": "{n} facturas",
    "Next invoice (estimate)": "Próxima factura (estimación)",
    "avg {avg} · max {max}": "media {avg} · máx. {max}",
    "Trend · last {n}": "Tendencia · últimas {n}",
    "{n} pending payment(s)": "{n} pago(s) pendiente(s)",
    "{n} invoice pending payment": "{n} factura pendiente de pago",
    "{n} invoices pending payment": "{n} facturas pendientes de pago",
    "There are no invoices for this contract yet.": "Este contrato aún no tiene facturas.",
    "choose": "elegir",
    "download PDF": "descargar PDF",
    "open it": "abrirlo",
    "PDFs are saved to {folder}": "Los PDF se guardan en {folder}",
    "Choose an invoice first.": "Elige primero una factura.",
    "Downloading invoice {id}…": "Descargando la factura {id}…",
    "Already downloaded (not overwritten):\n{path}\nPress o to open it.": (
        "Ya estaba descargada (no se sobrescribe):\n{path}\nPulsa o para abrirla."
    ),
    "Saved:\n{path}\nPress o to open it.": "Guardada:\n{path}\nPulsa o para abrirla.",
    "PDF downloaded": "PDF descargado",
    "Download an invoice first (d).": "Descarga primero una factura (d).",
    "Could not open it: {error}": "No se ha podido abrir: {error}",
    "Last 30 days": "Últimos 30 días",
    "Last 90 days": "Últimos 90 días",
    "Last 6 months": "Últimos 6 meses",
    "Last year": "Último año",
    "Top-ups": "Recargas",
    "Line": "Línea",
    "Method": "Método",
    "Postpaid lines are billed in Invoices (press 3).": "Las líneas de pospago se cobran en Facturas (pulsa 3).",
    "No top-ups in the last {days} days.": "No hay recargas en los últimos {days} días.",
    "Total topped up": "Total recargado",
    "{n} top-up": "{n} recarga",
    "{n} top-ups": "{n} recargas",
    "Latest · {date}": "Última · {date}",
    "Lines": "Líneas",
    "Type": "Tipo",
    "Number / ID": "Número / ID",
    "Name": "Nombre",
    "Product": "Producto",
    "Contract": "Contrato",
    "prepaid": "prepago",
    "Default line: {line}": "Línea por defecto: {line}",
    "it {problem}, so the first line of each kind is used": "{problem}, así que se usa la primera línea de cada tipo",
    "Change it in Settings (press 0).": "Cámbiala en Ajustes (pulsa 0).",
    "There are no lines in this account.": "No hay líneas en esta cuenta.",
    "open the line (services, PUK or fiber)": "abrir la línea (servicios, PUK o fibra)",
    "There is nothing else to show for {kind} products yet.": (
        "Todavía no hay nada más que mostrar de productos de tipo {kind}."
    ),
    "Services & PUK": "Servicios y PUK",
    "Show/hide PUK": "Mostrar/ocultar PUK",
    "Service": "Servicio",
    "DIGI returned no services for this line.": "DIGI no ha devuelto servicios para esta línea.",
    "p to hide": "p para ocultarlo",
    "p to show it": "p para mostrarlo",
    "Only for unlocking your SIM. Never share it.": "Solo sirve para desbloquear tu SIM. No lo compartas nunca.",
    "PUK code": "Código PUK",
    "Line services": "Servicios de la línea",
    "Hide PUK": "Ocultar PUK",
    "Show PUK": "Mostrar PUK",
    "There is no fiber in this account.": "No hay fibra en esta cuenta.",
    "contracted speed": "velocidad contratada",
    "Address": "Dirección",
    "Serial number": "Número de serie",
    "Fiber and router": "Fibra y router",
    "Notifications": "Notificaciones",
    "{n} unread": "{n} sin leer",
    "You have no notifications.": "No tienes notificaciones.",
    "(untitled)": "(sin título)",
    "Account": "Cuenta",
    "Username": "Usuario",
    "Email": "Correo",
    "Contact phone": "Teléfono de contacto",
    "Document": "Documento",
    "Customer ID": "N.º de cliente",
    "My account": "Mi cuenta",
    "the document is masked": "el documento está enmascarado",
    "already expired": "ya ha caducado",
    "unknown (DIGI's token does not say)": "desconocida (el token de DIGI no lo indica)",
    "expired": "caducada",
    "active": "activo",
    "session|active": "activa",
    "saved": "guardada",
    "not confirmed by DIGI": "sin confirmar con DIGI",
    "DIGI_TOKEN environment variable": "variable de entorno DIGI_TOKEN",
    "saved on this computer": "guardada en este ordenador",
    "Expires": "Caduca",
    "Source": "Origen",
    "Imported": "Importada",
    "Mi DIGI session": "Sesión de Mi DIGI",
    "the token is never shown in full": "el token nunca se muestra entero",
    "Language, default line and contract: Settings (press 0).": (
        "Idioma, línea y contrato por defecto: Ajustes (pulsa 0)."
    ),
    "Settings": "Ajustes",
    "Language": "Idioma",
    "Default line": "Línea por defecto",
    "Automatic": "Automática",
    "contract|Automatic": "Automático",
    "Language · Idioma": "Idioma · Language",
    "Default contract": "Contrato por defecto",
    "Keep the session alive while you use the app": "Mantener la sesión abierta mientras uses la app",
    "Off: it can expire even while you use the app": "Desactivado: puede caducar aunque estés usando la app",
    "Up to {time} without activity": "Hasta {time} sin actividad",
    "default": "por defecto",
    "The open app renews your session about every 10 minutes, until this long passes with no key "
    "press, click or scroll. Then the session ends within 15 minutes.": (
        "La app abierta renueva tu sesión cada 10 minutos, más o menos, hasta que pasa este tiempo sin pulsar una "
        "tecla, hacer clic ni desplazarte. Después, la sesión termina en un máximo de 15 minutos."
    ),
    "Automatic: the first line of each kind": "Automática: la primera línea de cada tipo",
    "Automatic: the first contract": "Automático: el primer contrato",
    "The app and the digi commands speak this language. JSON output is always in English.": (
        "La app y los comandos digi hablan este idioma. La salida JSON siempre va en inglés."
    ),
    "{var}={value} is set in your environment: it wins over this setting.": (
        "{var}={value} está definida en tu entorno: manda sobre este ajuste."
    ),
    "Your lines could not be loaded: {error}": "No se han podido cargar tus líneas: {error}",
    "Loading your lines and contracts…": "Cargando tus líneas y contratos…",
    "Saved on this computer, in {folder}": "Se guarda en este ordenador, en {folder}",
    "Also from the terminal: digi config set language es": "También desde la terminal: digi config set language es",
    "Saved. The digi commands use it too.": "Guardado. Los comandos digi también lo usan.",
    "Saved.": "Guardado.",
    # -- tui/service.py -------------------------------------------------------------------------------------------
    "Account: {error}": "Cuenta: {error}",
    "Usage of {line}: {error}": "Consumo de {line}: {error}",
    "Latest invoice of {contract}: {error}": "Última factura de {contract}: {error}",
    # -- ui.py ----------------------------------------------------------------------------------------------------
    "Jan": "ene",
    "Feb": "feb",
    "Mar": "mar",
    "Apr": "abr",
    "May": "may",
    "Jun": "jun",
    "Jul": "jul",
    "Aug": "ago",
    "Sep": "sept",
    "Oct": "oct",
    "Nov": "nov",
    "Dec": "dic",
    "less than a minute": "menos de un minuto",
    "{n} min": "{n} min",
    "{n} hour": "{n} hora",
    "{n} hours": "{n} horas",
    "{n} day": "{n} día",
    "{n} days": "{n} días",
    "{month} {day}, {year}": "{day} {month} {year}",
    "{month} {day}": "{day} {month}",
    "MOBILE": "MÓVIL",
    "FIBER": "FIBRA",
    "LANDLINE": "FIJO",
    "STORAGE": "ALMACENAMIENTO",
    "OTHER": "OTRO",
    "PREPAID": "PREPAGO",
    "Contract {number}": "Contrato {number}",
    "unknown": "desconocido",
    "inactive": "inactivo",
    "Mi DIGI in the terminal": "Mi DIGI en la terminal",
    "usage · invoices · lines · top-ups": "consumo · facturas · líneas · recargas",
    "unofficial client": "cliente no oficial",
    "exit {code}": "salida {code}",
    "Account holder": "Titular",
    "yes": "sí",
    "no": "no",
    "Marketing communications": "Comunicaciones comerciales",
    "accepted": "aceptadas",
    "declined": "rechazadas",
    "customer": "cliente",
    "queried {time}": "consultado a las {time}",
    "Your lines · {n}": "Tus líneas · {n}",
    "use the number, the alias or the # as LINE": "usa el número, el alias o el # como LINE",
    "Your DIGI account": "Tu cuenta de DIGI",
    "no products": "sin productos",
    "Contracts · {n}": "Contratos · {n}",
    "until {date}": "hasta el {date}",
    "Bundle": "Bono",
    "Unlimited": "Sin límite",
    "{amount} used": "{amount} usados",
    "DIGI returned no data buckets for this line.": "DIGI no ha devuelto bolsas de datos para esta línea.",
    "Period": "Periodo",
    "Bundle ends": "Fin del bono",
    "Balance": "Saldo",
    "none": "nada",
    "Outside plan": "Fuera de tarifa",
    "DIGI data · queried {time}": "datos de DIGI · consultado a las {time}",
    "Trend": "Tendencia",
    "Invoices · {contract}": "Facturas · {contract}",
    "available · digi invoices download -c {contract}": "disponible · digi invoices download -c {contract}",
    "Usage breakdown": "Desglose de consumo",
    "Latest invoice · {contract}": "Última factura · {contract}",
    "estimated": "estimado",
    "Expected issue date": "Fecha prevista de emisión",
    "This is a DIGI estimate and may change.": "Es una estimación de DIGI y puede cambiar.",
    "Next invoice · {contract}": "Próxima factura · {contract}",
    "There are no top-ups in the period.": "No hay recargas en el periodo.",
    "Total {amount}": "Total {amount}",
    "(--reveal to show it)": "(--reveal para mostrarlo)",
    "Speed": "Velocidad",
    "Notifications · {n} unread": "Notificaciones · {n} sin leer",
    "{products} products · {contracts} contract(s)": "{products} productos · {contracts} contrato(s)",
    "digi --help to see all commands": "digi --help para ver todos los comandos",
    "DIGI did not accept the session": "DIGI no ha aceptado la sesión",
    "No valid session": "No hay sesión válida",
    "set a new DIGI_TOKEN": "define un DIGI_TOKEN nuevo",
    "session from DIGI_TOKEN": "sesión de DIGI_TOKEN",
    "saved session": "sesión guardada",
    "DIGI accepts it": "DIGI la acepta",
    "not checked with DIGI": "sin comprobar con DIGI",
    "asks DIGI if it still works": "pregunta a DIGI si sigue funcionando",
    "Check": "Comprobar",
    "all good": "todo bien",
    "check the warnings": "revisa los avisos",
    "directory": "carpeta",
    "Palette": "Paleta",
    "Components": "Componentes",
    # -- CLI help: commands, options and panels (Typer builds them from the docstrings) ---------------------------
    "[bold]digi[/] · your [bold #369BFF]Mi DIGI[/] in the terminal: usage, invoices, lines and top-ups.\n\n"
    "Run [bold]digi[/] alone for the interactive app. Every section is also one of the commands below.\n"
    "Pretty output in the terminal and [bold]JSON[/] when you redirect it or use --json.\n"
    "[dim]Unofficial client, not affiliated with DIGI Spain Telecom. For your own account only.[/]": (
        "[bold]digi[/] · tu [bold #369BFF]Mi DIGI[/] en la terminal: consumo, facturas, líneas y recargas.\n\n"
        "Ejecuta [bold]digi[/] solo para abrir la app interactiva. Cada sección es también uno de los comandos de "
        "abajo.\n"
        "Salida bonita en la terminal y [bold]JSON[/] cuando la rediriges o usas --json.\n"
        "[dim]Cliente no oficial, sin relación con DIGI Spain Telecom. Solo para tu propia cuenta.[/]"
    ),
    "Interactive app": "App interactiva",
    "Account and lines": "Cuenta y líneas",
    "Usage and invoices": "Consumo y facturas",
    "Tools": "Herramientas",
    "Interactive app: usage, invoices, lines and more, with the keyboard or the mouse.": (
        "App interactiva: consumo, facturas, líneas y más, con el teclado o el ratón."
    ),
    "JSON output (the default when stdout is not a terminal).": (
        "Salida JSON (la opción por defecto cuando stdout no es una terminal)."
    ),
    "Force pretty output even when redirected.": "Fuerza la salida bonita aunque se redirija.",
    "No colors or special characters (also NO_COLOR=1).": "Sin colores ni caracteres especiales (también NO_COLOR=1).",
    "Include the original DIGI response in the JSON.": "Incluye la respuesta original de DIGI en el JSON.",
    "Log requests to stderr (without secrets).": "Registra las peticiones en stderr (sin secretos).",
    "Version.": "Versión.",
    "Install completion for the current shell.": "Instala el autocompletado para la shell actual.",
    "Show completion for the current shell, to copy it or customize the installation.": (
        "Muestra el autocompletado de la shell actual, para copiarlo o personalizar la instalación."
    ),
    "Show this message and exit.": "Muestra esta ayuda y sale.",
    "Summary: greeting, usage of your mobiles, other products and the latest invoice.": (
        "Resumen: saludo, consumo de tus móviles, otros productos y la última factura."
    ),
    "Maximum number of mobile lines with usage.": "Número máximo de líneas móviles con consumo.",
    "Your account details. The DNI is masked unless you pass --reveal.": (
        "Los datos de tu cuenta. El DNI sale enmascarado salvo que pases --reveal."
    ),
    "Show the document (DNI/NIE) unmasked.": "Muestra el documento (DNI/NIE) sin enmascarar.",
    "Contracts and the products of each one.": "Los contratos y los productos de cada uno.",
    "All your lines and products (mobile, fiber, landline, TV). The # works as LINE in other commands.": (
        "Todas tus líneas y productos (móvil, fibra, fijo, TV). El # sirve como LINE en otros comandos."
    ),
    "Filter: mobile, fiber, landline, tv, storage.": "Filtro: mobile, fiber, landline, tv, storage.",
    "Mi DIGI session: browser sign-in, import, status and logout.": (
        "Sesión de Mi DIGI: inicio con navegador, importación, estado y cierre."
    ),
    "Sign in on Mi DIGI in a separate browser window and save the verified session.\n\n"
    "Asks for your consent first. With --paste, --no-browser, --uuid, --no-verify, when standard input is not a\n"
    "terminal or without a graphical display (a server, SSH), it asks you to paste the session instead (as\n"
    "`digi auth import`).": (
        "Inicia sesión en Mi DIGI en una ventana aparte del navegador y guarda la sesión verificada.\n\n"
        "Primero pide tu consentimiento. Con --paste, --no-browser, --uuid, --no-verify, cuando la entrada estándar "
        "no es\n"
        "una terminal o sin pantalla gráfica (un servidor, SSH), te pide pegar la sesión en su lugar (como\n"
        "`digi auth import`)."
    ),
    "Paste the Cookie header from DevTools instead.": "Pega la cabecera Cookie de las DevTools en su lugar.",
    "Paste the session without opening any browser.": "Pega la sesión sin abrir ningún navegador.",
    "uuid, if you are going to paste a bare token.": "uuid, si vas a pegar solo un token.",
    "Check the session against DIGI.": "Comprueba la sesión con DIGI.",
    "Seconds to wait in the browser window.": "Segundos de espera en la ventana del navegador.",
    "Import the browser session (full Cookie header recommended; or the `midigi` cookie, or a token + --uuid).": (
        "Importa la sesión del navegador (recomendada la cabecera Cookie completa; o la cookie `midigi`, o un token "
        "+ --uuid)."
    ),
    "Read the session from standard input.": "Lee la sesión de la entrada estándar.",
    "Inline session (discouraged: it stays in your history).": (
        "Sesión en línea (desaconsejado: queda en tu historial)."
    ),
    "uuid, if you pass a bare token.": "uuid, si pasas solo un token.",
    "Session status, offline unless --check (expiry read from the saved session). Exits with 3 if not valid.\n\n"
    "With --check, a session DIGI rejects is reported like an expired one; if DIGI cannot be asked (network,\n"
    "block, outage) it fails with that error instead.": (
        "Estado de la sesión, sin conexión salvo con --check (la caducidad se lee de la sesión guardada). Sale con 3 "
        "si no es válida.\n\n"
        "Con --check, una sesión que DIGI rechaza se trata como caducada; si no se puede preguntar a DIGI (red,\n"
        "bloqueo, caída) falla con ese error."
    ),
    "Also ask DIGI whether it accepts the session (one request).": (
        "Pregunta también a DIGI si acepta la sesión (una petición)."
    ),
    "Make the session last 15 more minutes: asks DIGI for a mobile line's details, which renews it.\n\n"
    "Two to four requests. A session that has already expired cannot be renewed (exit 3: sign in again). If DIGI\n"
    "answers but does not renew it, it fails with exit 1 and the session keeps its expiry.": (
        "Alarga la sesión 15 minutos más: pide a DIGI el detalle de una línea móvil, lo que la renueva.\n\n"
        "De dos a cuatro peticiones. Una sesión que ya ha caducado no se puede renovar (sale con 3: vuelve a\n"
        "iniciar sesión). Si DIGI responde pero no la renueva, falla con 1 y la sesión mantiene su caducidad."
    ),
    "Mobile line to ask about (number, alias, ID or #).": "Línea móvil por la que preguntar (número, alias, ID o #).",
    "Delete the session saved on this machine.": "Borra la sesión guardada en este equipo.",
    "Data you have left: plan, rollover and extra, billing period and out-of-plan spending.": (
        "Los datos que te quedan: tarifa, acumulados y extra, periodo de facturación y gasto fuera de tarifa."
    ),
    "Number, alias, ID or # (see `digi lines`).": "Número, alias, ID o # (mira `digi lines`).",
    "All mobile lines.": "Todas las líneas móviles.",
    "Invoices: list, latest, next (estimated) and download the PDF. Not checked with a real postpaid account yet.": (
        "Facturas: lista, última, próxima (estimada) y descarga del PDF. Aún sin comprobar con una cuenta de "
        "contrato real."
    ),
    "Invoice history of the contract.": "Historial de facturas del contrato.",
    "Contract ID, number, alias or #.": "ID, número, alias o # del contrato.",
    "How many invoices to show.": "Cuántas facturas mostrar.",
    "Filter: paid, unpaid, partiallyPayed.": "Filtro: paid, unpaid, partiallyPayed.",
    "auto (pretty in a terminal, JSON otherwise) or csv (beats --json/--pretty).": (
        "auto (bonito en una terminal, JSON si no) o csv (gana a --json/--pretty)."
    ),
    "The latest issued invoice.": "La última factura emitida.",
    "Not checked with a real postpaid account yet: if something looks wrong, open an issue.": (
        "Aún sin comprobar con una cuenta de contrato real: si ves algo raro, abre un issue."
    ),
    "Estimate of the next invoice.": "Estimación de la próxima factura.",
    "Download the PDF of an invoice (the latest one if you give no ID).": (
        "Descarga el PDF de una factura (la última si no das ningún ID)."
    ),
    "Invoice ID (defaults to the latest).": "ID de la factura (por defecto, la última).",
    "Destination folder.": "Carpeta de destino.",
    "Also download the usage breakdown.": "Descarga también el desglose de consumo.",
    "Overwrite if it already exists.": "Sobrescribe si ya existe.",
    "Prepaid top-ups: the latest one or the history.": "Recargas de prepago: la última o el historial.",
    "Days of history.": "Días de historial.",
    "Only the latest top-up.": "Solo la última recarga.",
    "Line services: voicemail, call waiting, commercial call blocking, 118xx…": (
        "Servicios de la línea: buzón de voz, llamada en espera, bloqueo de llamadas comerciales, 118xx…"
    ),
    "PUK code of the SIM (masked unless you pass --reveal).": "Código PUK de la SIM (enmascarado salvo con --reveal).",
    "Show the full PUK.": "Muestra el PUK completo.",
    "Fiber and router details.": "Datos de la fibra y el router.",
    "Fiber ID, alias or #.": "ID, alias o # de la fibra.",
    "Mi DIGI notifications.": "Notificaciones de Mi DIGI.",
    "Diagnostics: environment, session, permissions and API connection.": (
        "Diagnóstico: entorno, sesión, permisos y conexión con la API."
    ),
    "Read-only GET to the API (for debugging), with secrets redacted. Blocks login, payments and side effects.": (
        "GET de solo lectura a la API (para depurar), con los secretos ocultos. Bloquea login, pagos y efectos "
        "secundarios."
    ),
    "Path under /v2, e.g. getUserContracts or postpaid-mobiles/123.": (
        "Ruta bajo /v2, p. ej. getUserContracts o postpaid-mobiles/123."
    ),
    "Query parameter key=value (repeatable).": "Parámetro de consulta clave=valor (repetible).",
    "Add the session uuid as a parameter.": "Añade el uuid de la sesión como parámetro.",
    "Local settings: default line and contract, and the language.": (
        "Ajustes locales: línea y contrato por defecto, y el idioma."
    ),
    "Show the settings.": "Muestra los ajustes.",
    "Set a setting, e.g.: digi config set default_line 612345678 · digi config set language es": (
        "Cambia un ajuste, p. ej.: digi config set default_line 612345678 · digi config set language es"
    ),
    "default_line | default_contract | language | keep_alive_minutes": (
        "default_line | default_contract | language | keep_alive_minutes"
    ),
    "Remove a setting.": "Quita un ajuste.",
    "Show the palette and the visual components.": "Muestra la paleta y los componentes visuales.",
    "CLI version.": "Versión de la CLI.",
    # -- Typer's own texts ----------------------------------------------------------------------------------------
    "Usage: ": "Uso: ",
    "Options": "Opciones",
    "Commands": "Comandos",
    "Arguments": "Argumentos",
    "Error": "Error",
    "Aborted.": "Cancelado.",
    "[default: {}]": "[por defecto: {}]",
    "[required]": "[obligatorio]",
    "[env var: {}]": "[variable de entorno: {}]",
    "(deprecated) ": "(obsoleto) ",
    "Try [blue]'{command_path} {help_option}'[/] for help.": (
        "Prueba [blue]'{command_path} {help_option}'[/] para ver la ayuda."
    ),
    # -- Textual's own texts (footer and command palette) ---------------------------------------------------------
    "palette": "paleta",
    "Open the command palette": "Abre la paleta de comandos",
    "Keys": "Teclas",
    "Show help for the focused widget and a summary of available keys": (
        "Muestra la ayuda del elemento con el foco y un resumen de las teclas"
    ),
    "Hide the keys and widget help panel": "Oculta el panel de teclas y ayuda",
    "Maximize": "Maximizar",
    "Maximize the focused widget": "Maximiza el elemento con el foco",
    "Minimize": "Minimizar",
    "Minimize the widget and restore to normal size": "Minimiza el elemento y vuelve al tamaño normal",
    "Quit the application as soon as possible": "Sale de la aplicación cuanto antes",
    "Screenshot": "Captura",
    "Save an SVG 'screenshot' of the current screen": "Guarda una «captura» SVG de la pantalla actual",
    "DEMO": "DEMO",
    "Explore the interactive app offline with sample data. No sign-in needed.": (
        "Explora la aplicación sin conexión y con datos de ejemplo. No necesitas iniciar sesión."
    ),
    "Offline demo\nSample data": "Demo sin conexión\nDatos de ejemplo",
    "Reload the sample data (key r)": "Vuelve a cargar los datos de ejemplo (tecla r)",
    "Sign-in is unavailable in the demo.": "El inicio de sesión no está disponible en la demo.",
    "PDFs are unavailable in the demo.": "Los PDF no están disponibles en la demo.",
    "Changes last only for this demo.": "Los cambios se descartan al salir de la demo.",
    "Theme": "Tema",
    "Change the current theme": "Cambia el tema actual",
}
