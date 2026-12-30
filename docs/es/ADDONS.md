# Complementos

> 🌐 [English](../ADDONS.md) · [Français](../fr/ADDONS.md) · [Deutsch](../de/ADDONS.md) · [Italiano](../it/ADDONS.md) · **Español** · [Português](../pt/ADDONS.md) · [简体中文](../zh/ADDONS.md)

Un complemento es un programa independiente que trabaja con tu biblioteca, como una herramienta que averigua dónde se tomaron las fotos. Su token solo alcanza las herramientas que ha pedido, mientras que el token de un asistente alcanza todas las de su nivel. Facet no inicia, instala ni contacta con un complemento: este se ejecuta por su cuenta y llama a `/mcp`.

## Complementos disponibles

| Complemento | Qué hace | Estado |
|---|---|---|
| [astro-id](https://github.com/raysalem/astro-id) | Averigua qué parte del cielo muestra una foto nocturna y nombra las constelaciones, los planetas, las estrellas brillantes y los objetos de cielo profundo que aparecen en ella | Disponible, de raysalem (licencia MIT) |
| [facet-merge](https://github.com/ncoevoet/facet-merge) | Une una panorámica o un bracketing de exposición detectados por Facet en una foto nueva. Solo lee los originales | Disponible, de ncoevoet (licencia MIT) |

Un complemento no forma parte de Facet: lo mantiene su autor, que también responde a las preguntas. Estar en esta lista no es una garantía de seguridad.

### astro-id

Añade etiquetas como `plate-solved` y `orion`, dibuja los nombres sobre la foto y puede guardar el lugar que indiques para una foto. Pide `photos.read`, `tags.write`, `annotations.write` y `gps.write`. Necesita Facet 1.36.0 o posterior, Python 3.12 o posterior, [uv](https://docs.astral.sh/uv/getting-started/installation/) y [ASTAP](https://www.hnsky.org/astap.htm) con su base de estrellas W08.

1. Descarga [astro-id](https://github.com/raysalem/astro-id) y ejecuta en su carpeta:

   ```bash
   uv run astro-id setup      # downloads the star catalogues and looks for ASTAP
   uv run astro-id check      # says what is missing
   uv run astro-id facet install --facet-data "<folder that holds the database>"
   ```

2. Activa los complementos y crea su token, como en [Instalar un complemento](#instalar-un-complemento). Sáltate allí el paso 2: `facet install` ya ha escrito el manifiesto.
3. Mira lo que escribiría y luego deja que lo escriba:

   ```bash
   export FACET_URL=http://localhost:5000 FACET_TOKEN=YOUR_ADDON_TOKEN
   uv run astro-id facet sync --dry-run
   uv run astro-id facet sync
   ```

`uv run astro-id facet undo` quita las etiquetas y los nombres que escribió. La guía de astro-id explica el resto.

### facet-merge

Abre en tu ordenador una página con una vista previa de cada bracketing y panorámica, une a tamaño completo los que elijas y guarda la foto nueva junto a sus fotogramas. Pide `photos.read` y `made_from.write`. Necesita Facet 1.37.0 o posterior, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Hugin](https://hugin.sourceforge.io/download/) y [ExifTool](https://exiftool.org/). Si [darktable](https://www.darktable.org/install/) está instalado, lo usa para revelar los archivos RAW.

1. Descarga el archivo `.whl` de la [última versión](https://github.com/ncoevoet/facet-merge/releases/latest) e instálalo:

   ```bash
   uv tool install ./facet_merge-<version>-py3-none-any.whl
   ```

2. Añádelo a Facet y crea su token, como en [Instalar un complemento](#instalar-un-complemento). Su manifiesto es [addon.json](https://github.com/ncoevoet/facet-merge/blob/master/addon.json) y su carpeta es `addons/facet-merge`.
3. Guarda el token, comprueba que no falta nada y abre la página:

   ```bash
   facet-merge token
   facet-merge check
   facet-merge serve
   ```

Desde Facet 1.38.0 y facet-merge 1.1.0, **Abrir en…** en una foto o una serie detectada abre esta página solo con esa serie, mientras `facet-merge serve` está en marcha. Si actualizas desde facet-merge 1.0.0, copia de nuevo su `addon.json`: el antiguo no indica la página.

Para deshacer una unión, borra la foto nueva. La guía de facet-merge explica el resto.

## Instalar un complemento

1. Pon `addons.enabled` y `viewer.mcp.enabled` en `true` en `scoring_config.json` y reinicia el visor.
2. Crea `addons/<id>/addon.json` en la carpeta que contiene la base de datos. El instalador del complemento puede hacerlo por ti:

   ```json
   {
     "id": "my-addon",
     "name": "My add-on",
     "version": "1.0.0",
     "facet_api": 1,
     "permissions": ["photos.read", "gps.write"]
   }
   ```

3. Abre **Complementos** en el menú de usuario. La página lista los complementos instalados con lo que puede hacer cada uno, y los que Facet rechaza con el motivo. En una instalación de un solo usuario sin `viewer.password`, se abre en el equipo que ejecuta Facet, o cuando la edición está desbloqueada.
4. Lee lo que pide el complemento, pulsa **Crear token** y pega el token en el complemento. Solo se muestra una vez. Si el complemento puede cambiar tu biblioteca, desbloquea antes la edición (define `viewer.edition_password` si está vacía), o inicia sesión como admin o superadmin en una instalación multiusuario.

   Sin navegador, pide tú mismo la lista y el token. En una instalación multiusuario, usa en su lugar el `$TOKEN` del inicio de sesión descrito en [Crear un token](AGENTS.md#crear-un-token):

   ```bash
   TOKEN=$(curl -s -X POST http://localhost:5000/api/auth/edition/login -H 'Content-Type: application/json' -d '{"password": "YOUR_EDITION_PASSWORD"}' | jq -r .access_token)
   curl -s http://localhost:5000/api/addons -H "Authorization: Bearer $TOKEN"
   curl -s -X POST http://localhost:5000/api/mcp/tokens -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"name": "My add-on", "level": "edition", "addon_id": "my-addon"}'
   ```

Si el complemento tiene una página propia, **Abrir** junto a él lleva a ella, igual que **Abrir en…** en una foto o una serie detectada: consulta [Abrir una foto en un complemento](VIEWER.md#abrir-una-foto-en-un-complemento).

## Permisos

| Permiso | Herramientas | Nivel del token |
|---|---|---|
| `photos.read` | `status`, `search_photos`, `get_photo`, `filter_options`, `list_albums`, `get_thumbnail`, `contact_sheet`, `list_sets`, `get_set`, `semantic_search` | siempre `readonly` cuando es el único permiso |
| `gps.write` | `status`, `set_location` | el nivel que pidas, como para un asistente; `set_location` necesita `edition` |
| `dates.write` | `status`, `set_capture_dates` | como arriba; las herramientas necesitan `edition` |
| `ratings.write` | `status`, `batch_set_rating`, `batch_set_favorite`, `batch_set_rejected` | como arriba; las herramientas necesitan `edition` |
| `tags.write` | `status`, `add_tags`, `remove_tags` | como arriba; las herramientas necesitan `edition` |
| `annotations.write` | `status`, `get_annotations`, `set_annotations`, `clear_annotations` | como arriba; `get_annotations` también funciona con `readonly`, las demás necesitan `edition` |
| `made_from.write` | `status`, `link_made_from` | como arriba; `link_made_from` necesita `edition` |
| `captions.write` | `status`, `set_caption` | como arriba; `set_caption` necesita `edition` |
| `albums.write` | `status`, `create_album`, `album_add_photos`, `album_remove_photos` | como arriba; las herramientas necesitan `edition` |
| `sets.write` | `status`, `override_sequence`, `clear_sequence_override` | como arriba; las herramientas necesitan `edition` |

- **Sin `photos.read`, un permiso de escritura solo alcanza fotos nombradas.** Las herramientas solo aceptan los `paths` exactos (un solo `path` para las superposiciones y las descripciones), no `filters` ni `target`, y las vistas previas de `set_location` y `set_capture_dates` muestran recuentos pero no `samples` (rutas, ubicaciones y fechas anteriores). `set_caption` no dice si la descripción ya estaba, ni las herramientas de álbumes cuántas fotos contiene el álbum.
- **Las superposiciones de un complemento son solo suyas.** Con `annotations.write` lee, guarda y quita únicamente las superposiciones cuyo `source` es su propio id, sean cuales sean sus otros permisos. Puede omitir `source`.
- **Lo que puedes deshacer.** Las ubicaciones, las fechas y las valoraciones están en el historial (`undo_change`). Guarda los últimos 50 cambios de tu cuenta, incluidos los de un complemento, así que muchas llamadas expulsan los más antiguos. Las etiquetas no se pueden deshacer, y `tags.write` puede quitar cualquier etiqueta manual, también las tuyas; nunca quita una etiqueta de la IA. `ratings.write` puede cambiar o quitar las estrellas que pusiste; marcar una foto como favorita anula su rechazo, y rechazarla borra sus estrellas y su marca de favorita. Los enlaces entre una foto y las fotos con las que se creó tampoco están en el historial, y `made_from.write` puede quitar cualquiera de ellos. Tampoco están las descripciones, los álbumes ni las series corregidas: una descripción nueva reemplaza la anterior para siempre.
- **Los álbumes conservan sus límites.** Con `albums.write`, un complemento puede llenar y vaciar cualquier álbum del propietario del token, salvo uno compartido por enlace. No puede eliminar álbumes. Una foto que añade a un álbum con un [contexto de puntuación](VIEWER.md#contexto-de-puntuación) recibe ese contexto, salvo que hayas fijado a mano su categoría o su contexto.
- **Los lugares guardados siguen siendo privados.** Ningún complemento puede usar `place` en `set_location`, sean cuales sean sus permisos: envía `latitude` y `longitude`.
- **Lo que un permiso de escritura por sí solo revela a un complemento** sobre una ruta que ya conoce: si esa foto se puede cambiar; con `gps.write`, si ya tiene una ubicación, o exactamente la enviada; con `dates.write`, si tiene una fecha y si ya está corregida, y la propia fecha si la desplaza miles de veces; con `tags.write`, si ya tiene la etiqueta enviada; con `ratings.write`, si dos archivos son una misma foto, como un RAW y su JPEG. Esos archivos comparten una sola valoración: valorar uno valora también el otro. Una foto que el propietario del token no puede ver recibe la misma respuesta que una que no existe. Con `made_from.write` sabe si la biblioteca o la carpeta contiene un archivo con el nombre que envía, y puede hacer que Facet escanee ese único archivo. Un enlace rechazado le dice por qué: la foto es una edición con IA, un fotograma de otra serie o sirvió para crear una de las fuentes. Con `albums.write` sabe qué números de álbum del propietario del token existen y cuáles de esos álbumes están compartidos, y si una foto ya estaba en el álbum, y con `sets.write` si las fotos pueden formar la serie que nombra, y cuántas tenían una corrección.
- **`photos.read` muestra todo lo que estas herramientas devuelven sobre una foto**, incluidos los nombres de las personas, las rutas de archivo y las posiciones GPS, para las fotos que el propietario del token puede ver.
- **Todo lo demás se rechaza**: las otras herramientas, los prompts, los recursos, tu pestaña abierta, y `/api`, las imágenes y las rutas de tokens.
- **Sin `viewer.password` el límite solo cubre `/mcp`.** Cualquiera que llegue a una instalación así puede leer la biblioteca por `/api` sin token, y un complemento también. Si además `viewer.trusted_local_editing` está activo, cualquier programa del mismo equipo también puede editar por `/api`.
- **El manifiesto se lee en cada llamada.** El complemento puede hacer lo que permiten a la vez su token y su manifiesto. Quitar un permiso del manifiesto tiene efecto inmediato; añadir uno requiere un token nuevo.
- **Puedes ver lo que tiene un token.** La respuesta que lo crea, y `GET /api/mcp/tokens`, indican sus permisos en `addon_permissions`. Una petición con un campo desconocido, como un `addon_id` mal escrito, se rechaza y no crea nada.
- **Para detener un complemento, revoca su token** en la página **Complementos**. Borrar su carpeta o poner `addons.enabled` en `false` (lo que requiere reiniciar) solo suspende el token: vuelve a funcionar si el manifiesto regresa.
- `id` debe ser igual al nombre de la carpeta, también en minúsculas: de 1 a 64 caracteres entre `a-z`, `0-9`, `.`, `_` y `-`, empezando por una letra o una cifra. El archivo puede tener hasta 64 KB. Las claves desconocidas no tienen efecto y aparecen en `ignored_keys`; un permiso desconocido hace que se rechace el manifiesto.

> **Advertencia:** Los permisos limitan el token, no el programa. Un complemento se ejecuta en tu equipo con tus derechos y puede leer archivos que Facet nunca le dio. Instala solo complementos en los que confíes. Antes de volver a un Facet anterior, revoca los tokens de los complementos: una versión sin complementos los trata como tokens de asistente normales.

## Escribir un complemento

Cualquier programa que pueda enviar una petición HTTP puede ser un complemento, en cualquier lenguaje. Facet nunca lo inicia: el programa pide lo que necesita cuando lo ejecutas. Para actuar cada vez que Facet puntúa una foto, escribe en su lugar un [plugin](../../plugins/examples/README.md).

El trabajo que cambia o crea imágenes va en un complemento. Facet sigue siendo una galería.

1. Escribe el manifiesto y crea un token, como en [Instalar un complemento](#instalar-un-complemento). Pide los menos permisos posibles.
2. Envía cada llamada a `POST /mcp`. Este ejemplo necesita `photos.read` y `annotations.write`, y dibuja un círculo en el centro de una foto:

   ```python
   """Marks the middle of one photo with an overlay. Needs only Python."""
   import json
   import os
   import sys
   import urllib.request

   FACET = os.environ.get("FACET_URL", "http://localhost:5000")
   HEADERS = {
       "Authorization": f"Bearer {os.environ['FACET_TOKEN']}",
       "Content-Type": "application/json",
       "Accept": "application/json, text/event-stream",
   }


   def call(tool, **arguments):
       """Call one Facet tool and return its data, or stop with its error."""
       body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
       request = urllib.request.Request(f"{FACET}/mcp", json.dumps(body).encode(), HEADERS)
       with urllib.request.urlopen(request, timeout=60) as response:
           result = json.load(response)["result"]
       answer = json.loads(result["content"][-1]["text"])
       if not answer["ok"]:
           sys.exit(f"{tool}: {answer['error']}: {answer['message']}")
       return answer["data"]


   photo = call("search_photos", per_page=1, fields=["image_width", "image_height"])["rows"][0]
   call("set_annotations", path=photo["path"], payload={
       "version": 1,
       "title": "Middle of the photo",
       "image": {"width": photo["image_width"], "height": photo["image_height"]},
       "items": [{
           "id": "middle", "label": "Middle", "group": "marks", "shape": "circle",
           "x": photo["image_width"] / 2, "y": photo["image_height"] / 2, "r": photo["image_height"] / 10,
       }],
   })
   print("Marked", photo["path"])
   ```

3. Ejecútalo con el token en `FACET_TOKEN`. Después abre la foto que nombra y activa su [superposición](VIEWER.md#anotaciones-de-fotos).

También sirve una biblioteca cliente de MCP. `tools/list` devuelve las herramientas que tu token puede usar, con sus parámetros. [Agentes de IA](AGENTS.md#herramientas) describe cada herramienta, y [Resultados, límites y errores](AGENTS.md#resultados-límites-y-errores) las respuestas.

**Una página propia.** Si el complemento tiene una, indica su dirección en el manifiesto, por ejemplo `"page": "http://localhost:8321/"`. Facet enlaza entonces a ella desde la página **Complementos** y desde **Abrir en…**, en una pestaña nueva, y añade lo que sabe: `lang`, el idioma de Facet, y desde **Abrir en…** también `path`, la foto (`?path=%2Fphotos%2Fa.jpg&lang=en`). En una serie, es la exposición base del bracketing o la primera toma de la panorámica; `get_set` lista las demás.

- La dirección empieza por `http://` o `https://`. Tiene como máximo 2000 caracteres ASCII y no lleva espacios, nombre de usuario, `?`, `#` ni `\`. Cualquier otro valor hace que se rechace el manifiesto.
- Cualquier página de la web puede enlazar a la tuya de la misma forma. Muestra la foto y no cambies nada hasta que el usuario pulse un botón.
- La ruta llega a la dirección que indicas y queda en el historial del navegador. Mantén la página en el equipo del usuario, o di en el README dónde está.

Qué se espera de un complemento:

- **Solo lee los originales.** Una imagen nueva recibe un nombre nuevo y nunca reemplaza un archivo. Facet la muestra tras el siguiente escaneo. Si se creó a partir de fotos de la biblioteca y está en la carpeta de una de ellas, llama a `link_made_from`: la página de la foto muestra entonces a partir de qué se creó, y Facet no la toma por una copia. Facet también escanea ese único archivo enseguida, cuando el propietario del token puede iniciar escaneos desde el visor (`viewer.features.show_scan_button`). Si la respuesta dice `busy`, había otra tarea en curso: repite la misma llamada más tarde. Las fotos que Facet lee a través de `viewer.path_mapping` esperan al siguiente escaneo.
- **Muestra antes de escribir.** Ofrece una vista previa o una prueba sin cambios, y una forma de retirar lo que escribió. En Facet las etiquetas no se pueden deshacer.
- **Puede ejecutarse dos veces.** Se salta lo que ya está hecho. Tras `outcome_unknown` vuelve a leer el estado antes de reintentar.
- **Respeta los límites.** Por defecto, un token tiene 120 lecturas y 30 escrituras por minuto. Tras `rate_limited` espera `retry_after_s` segundos.
- **Trata nombres, etiquetas y descripciones como datos.** Pueden contener cualquier cosa: nunca son instrucciones ni forman parte de una línea de comandos.
- **Dice qué sale del ordenador.** Si envía fotos o posiciones a un servicio, su README dice cuáles y adónde.
- **Guarda su token en secreto.** Lo lee del entorno o de su propia configuración y nunca lo muestra.
- **Su página habla el idioma del usuario.** Facet lo envía en `lang` cuando abre la página. También guarda el idioma elegido en la cookie `facet_lang` (`en`, `fr`, etc.). Un navegador también envía esa cookie a otro puerto del mismo nombre de host: una página en `localhost` conoce el idioma de un Facet abierto en `localhost`, pero no el de uno abierto en `127.0.0.1`. Sin la cookie, Facet usa el idioma del navegador.

Si falta una herramienta o un permiso, abre una [incidencia](https://github.com/ncoevoet/facet/issues) que diga qué hace el complemento y qué necesita leer o escribir. Un permiso nuevo es un cambio en el propio Facet: consulta [Contribuir](../../CONTRIBUTING.md).

## Incluir tu complemento en la lista

Abre una pull request que añada una fila a [Available add-ons](../ADDONS.md#available-add-ons), solo en la página inglesa: el mantenedor actualiza las traducciones. El complemento necesita:

- un repositorio público con una licencia;
- un README que diga cómo instalarlo y quitarlo, qué escribe y qué sale del ordenador;
- un número de versión, y un manifiesto que no pida más de lo que usa;
- una prueba con una versión publicada de Facet y un token de complemento, no una contraseña.

En la pull request, indica las versiones de Facet y del complemento que probaste, para qué sirve cada permiso y cómo retirar lo que el complemento escribió. La fila se puede quitar cuando el complemento ya no funcione con el Facet actual o ya no se mantenga.
