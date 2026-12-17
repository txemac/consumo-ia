# About Consumo IA

App para macOS que enseña en la barra de menús cuánto llevas gastado de los límites de tus planes de IA (Claude y
ChatGPT/Codex) y cuánto te queda. Nació el 2026-12-17 porque el widget de ChatGPT para macOS no siempre muestra el
consumo y Claude no tiene ninguno.

## Qué hace

- **Icono en la barra de menús** (`ConsumoIA.swift`, AppKit compilado con `swiftc`, sin Xcode): dos barras
  verticales, Claude y Codex. Cada una se llena con el % usado del límite más gastado de esa herramienta.
- **Clic**: popover con un WKWebView que carga `panel.html`. La app le llama a `render(data)` con el JSON de
  `ai_usage.py`. **Clic derecho**: Actualizar, Abrir al iniciar sesión (SMAppService) y Salir.
- **Actualización**: al abrir el panel y cada 5 minutos.
- Se compila con `make app` y se instala con `make install` (`~/Applications/Consumo IA.app`, firma ad hoc). Bundle
  id `com.txemac.consumo-ia`; la caché está en `~/.cache/ai-usage`.

## De dónde salen los datos

Todo sale de lo que las herramientas dejan en el Mac de quien la instala: no hay claves ni configuración propia en
el repositorio.

- `ai_usage.py` (solo librería estándar, con caché en `~/.cache/ai-usage/cache.json`):
  - Tokens por día y modelo de `~/.claude/projects/**/*.jsonl` (sin duplicados, por message id + request id) y
    de `~/.codex/sessions` y `archived_sessions` (eventos `token_usage_record`).
  - % del límite de **Codex**: viene de `rate_limits` en sus logs. Hay grupos sin ventanas (`premium`), que se
    ignoran. Las ventanas cambian según el plan (por ejemplo, el plan "go" tiene una de 30 días,
    `window_minutes` 43200).
  - % del límite de **Claude**: solo se lo da Claude Code a su línea de estado (`rate_limits.five_hour` y
    `seven_day`), y solo a los planes Pro, Max y Ultra, tras la primera respuesta de cada sesión
    (https://code.claude.com/docs/en/statusline). En planes Team y Enterprise no llega, y el panel enseña solo los
    tokens. `claude_statusline.py` lo guarda en `~/.cache/ai-usage/claude_limits.json`.
- Los chats web (claude.ai, chatgpt.com) no dejan rastro y no hay API de consumo de los planes de suscripción.

## Diseño del panel (decidido el 2026-12-17)

- Se eligió, entre tres muestras, la "compacta + gráfico": una tarjeta oscura por herramienta, con una insignia de
  letra, el modelo más usado, una barra horizontal por límite con el % grande a la derecha, "quedan X%" y la fecha de
  renovación, y debajo los tokens por día (14 días) en barras verticales en escala de azul (más claras los días con
  más uso).
- **Colores por % usado**, iguales en el panel (`levelColor`) y en el icono (`barColor` en `ConsumoIA.swift`):
  menos del 70 % azul, del 70 % al 90 % amarillo y más del 90 % rojo.
- **Indicador de actualización**: la app llama a `setUpdating(true)` al empezar `refresh()` y `render()` lo quita;
  se ve un círculo girando junto a la hora.
- Idea descartada por ahora, que puede volver: un gauge circular por herramienta con una barra semanal segmentada
  y la "cuota a esta hora" (cuánto tocaría haber gastado a ritmo constante y el margen que queda).

## Ideas pendientes

- `make setup-claude`: añadir la línea de estado a `~/.claude/settings.json` de quien la instala, sin borrar lo que
  ya tenga.
- Traducir la interfaz (hoy solo en español).

## Convenciones

El código, los comentarios y los commits en inglés; la interfaz de la app en español. Docstrings estilo Google; la
excepción capturada se llama `exception`. Lo mínimo: solo librería estándar en Python y ninguna dependencia en Swift.
Repositorio público en GitHub (`txemac/consumo-ia`), rama `main`.
