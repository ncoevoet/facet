# Referencia de comandos

> 🌐 [English](../COMMANDS.md) · [Français](../fr/COMMANDS.md) · [Deutsch](../de/COMMANDS.md) · [Italiano](../it/COMMANDS.md) · **Español** · [Português](../pt/COMMANDS.md) · [简体中文](../zh/COMMANDS.md)

[Códigos de salida](#códigos-de-salida) · [Escaneo](#escaneo) · [Vista previa y exportación](#vista-previa-y-exportación) · [Operaciones de recálculo](#operaciones-de-recálculo) · [Reconocimiento facial](#reconocimiento-facial) · [Gestión de miniaturas](#gestión-de-miniaturas) · [Diagnóstico](#diagnóstico) · [Información de modelos](#información-de-modelos) · [Optimización de pesos](#optimización-de-pesos-comparación-por-pares) · [Configuración](#configuración) · [Etiquetado](#etiquetado) · [Validación de la base de datos](#validación-de-la-base-de-datos) · [Mantenimiento de la base de datos](#mantenimiento-de-la-base-de-datos) · [Galería web](#galería-web) · [Flujos de trabajo habituales](#flujos-de-trabajo-habituales)

> Etiquetas de requisitos usadas a continuación: `[GPU]` · `[8gb/12gb/16gb/24gb]` / `[12gb/16gb/24gb]` / `[24gb]` (perfil de VRAM). Consulta la [matriz de funciones](INSTALLATION.md#requisitos-por-función).

> **¿Ejecutas en Docker?** Cada comando `python facet.py …` y `python database.py …` de más abajo pasa a ser `docker compose exec -u facet facet python facet.py …`. Da las rutas tal como las ve el contenedor (`/data/photos/...`), no la ruta del host. Consulta [Comandos del día a día](INSTALLATION.md#comandos-del-día-a-día).

## Códigos de salida

Los supervisores deben interpretar el estado junto con el comando que se ejecutó.

| Código | Significado |
|------|---------|
| `0` | Éxito, incluido un escaneo sin nada nuevo que procesar. |
| `1` | Un fallo de requisito previo o de ejecución, incluido un archivo de bloqueo inutilizable. |
| `2` | Argumentos no válidos rechazados por el analizador de la línea de comandos, o un plan de reintento no válido. En `validate_db.py --auto-fix`, falló una reparación. |
| `3` | Con `--copy-keepers`, falló una copia o se omitieron todas las fotos conservadas, también en la vista previa. Con `validate_db.py`, quedan problemas. |
| `4` | El escaneo tenía fotos que procesar pero no guardó ninguna: todos los archivos fallaron o un modelo necesario nunca se cargó. Un escaneo cuyo hilo de GPU murió, o un `--pass` que la licencia comercial rechaza, termina en cambio con `1`. |
| `5` | El escaneo no pudo leer ninguna de las raíces indicadas. |
| `75` | Otro trabajo tiene el bloqueo de la biblioteca. Inténtalo de nuevo más tarde. |
| `130` | Se interrumpió un escaneo, una actualización de miniaturas o un intercambio de pilas de Immich. |

## Escaneo

| Comando | Descripción |
|---------|-------------|
| `python facet.py /path` | Escanea un directorio (multipaso, detección automática de VRAM) |
| `python facet.py /path --force` | Vuelve a puntuar todos los archivos, también los que no cambiaron y un RAW escaneado antes de que hubiera a su lado un JPEG o HEIF con el mismo nombre |
| `python facet.py <file> --ai-edit` | Puntúa solo estos archivos nuevos y les añade el pie: una edición con IA importada va a la ráfaga de su original, una foto que un complemento creó a partir de otras queda sola; omite las pasadas sobre toda la biblioteca (lo usan la importación de ediciones con IA y `link_made_from`) |
| `python facet.py /path --single-pass` | Carga todos los modelos a la vez; solo `legacy`/`8gb` (ver [Modos de procesamiento](#modos-de-procesamiento)) |
| `python facet.py /path --pass quality` | Ejecuta solo la puntuación de calidad TOPIQ |
| `python facet.py /path --pass quality-iaa` | Ejecuta solo la puntuación de mérito estético TOPIQ IAA |
| `python facet.py /path --pass quality-face` | Ejecuta solo la puntuación de calidad TOPIQ NR-Face |
| `python facet.py /path --pass quality-liqe` | Ejecuta solo la calidad LIQE + diagnóstico de distorsión |
| `python facet.py /path --pass tags` | Ejecuta solo el etiquetado (el modelo depende del perfil de VRAM) |
| `python facet.py /path --pass composition` | Ejecuta solo la detección de patrones de composición SAMP-Net |
| `python facet.py /path --pass faces` | Ejecuta solo la detección facial InsightFace |
| `python facet.py /path --pass embeddings` | Ejecuta solo la extracción de embeddings CLIP/SigLIP (no escribe etiquetas) |
| `python facet.py /path --pass saliency` | Ejecuta solo la detección de saliencia del sujeto BiRefNet |
| `python facet.py /path --db custom.db` | Usa un archivo de base de datos personalizado |
| `python facet.py /path --config my.json` | Usa una configuración de puntuación personalizada |
| `python facet.py --resume` | Reanuda el último escaneo interrumpido, fallido o bloqueado |
| `python facet.py --retry-failed` | Reprocesa los archivos que fallaron en el último escaneo (`--retry-failed all` para todas las ejecuciones) |
| `python facet.py /path --force-since 2026-01-01` | Como `--force`, solo para las fotos escaneadas por última vez antes de la fecha |
| `python facet.py /path --watch` | Vuelve a escanear cuando aparecen fotos nuevas, tras 30 s de calma (`--watch-debounce N`). Además lista las carpetas cada 600 s para encontrar las fotos escritas desde otro equipo (`--watch-poll N`, `0` = desactivado). `pip install watchdog` para detectar al instante los cambios locales |
| `python facet.py /path --force-low-space` | Omite la comprobación de espacio libre antes del escaneo |
| `python facet.py /path --force-library-lock` | Ejecuta aunque otro trabajo tenga el bloqueo de la biblioteca. Peligroso: dos trabajos que escriben a la vez pueden perder resultados |

Durante una importación continua, una ruta que lleve un intervalo completo sin cambios puede iniciar un escaneo tras cuatro intervalos (120 segundos por defecto). Si falla un escaneo activado por cambios, se reintenta sin nuevos eventos tras uno y luego dos intervalos, hasta el límite de tres fallos. Toda foto que aún espera cuando empieza un escaneo queda fuera de él y se escanea más tarde; esto vale también para el escaneo inicial y sus reintentos. Un escaneo inicial fallido se reintenta del mismo modo y conserva sus opciones iniciales, incluido `--force`.

**Fotos editadas y reemplazadas.** Un escaneo compara el tamaño de cada archivo conocido con el guardado. Si es distinto, Facet abre el archivo y compara la imagen con la miniatura guardada. Si solo cambiaron los metadatos (valoraciones o palabras clave escritas por Lightroom, digiKam o Facet), las puntuaciones se conservan y solo se guarda el nuevo tamaño. Si cambió la imagen, la foto se vuelve a puntuar; se conservan las valoraciones, los favoritos, los álbumes, las etiquetas manuales, las descripciones, los lugares y fechas manuales y las categorías forzadas. Un archivo que no se puede leer, o que cambió en los últimos 10 segundos, espera al siguiente escaneo. Si un programa escribió metadatos en miles de archivos, el siguiente escaneo abre cada uno una vez; puede detenerlo y volver a escanear más tarde. No se detectan otra imagen con exactamente el mismo tamaño en bytes ni las fotos sin tamaño guardado (`--backfill-exif-meta` lo guarda, pero así solo se detectan las ediciones posteriores; para las fotos editadas antes, escanee su carpeta con `--force`). Un archivo RAW solo cuenta como cambiado cuando muestra otra escena o creció más de 32 KB, por ejemplo si un escaneo encontró una copia a medias. Un archivo RAW que perdió más de 8 KB y sigue mostrando la misma escena quedó truncado: conserva sus puntuaciones y cada escaneo lo vuelve a comprobar. Si un programa redujo el archivo completo, escanee su carpeta con `--force`. `--pass`, `--force-since` y `--retry-failed` omiten esta comprobación; `--dry-run` solo cuenta los archivos. En una unidad que responde despacio, como una carpeta de red o una unidad de Windows usada desde Linux o Docker, el escaneo puede omitir esta comprobación para todos los archivos y lo indica; escanee la carpeta con `--force` después de editar.

**`--resume`** también recupera un escaneo interrumpido por un fallo, falta de memoria o corte de corriente: una ejecución aún marcada como `running` cuyo heartbeat es más antiguo que `processing.scan_stale_seconds` (por defecto 120). Reutiliza los directorios de esa ejecución. Con `--force`, omite los archivos ya repuntuados desde que comenzó la ejecución (con `--pass`, solo las fotos que esa ejecución añadió). Se niega a iniciarse si otro escaneo parece activo.

Si no indicas rutas explícitas, `--resume` omite las ejecuciones sin directorios de escaneo reutilizables, incluidos los reintentos desde listas de trabajo. Si no queda ningún escaneo de directorios que se pueda reanudar, indica los directorios explícitamente o usa `--retry-failed` para volver a procesar archivos individuales.

**Suspensión.** Durante un escaneo, u otro comando que tenga el bloqueo de la biblioteca, Facet evita que un PC con Windows o un Mac se suspenda por sí solo; la pantalla puede apagarse igualmente. Solo se aplica si el equipo está conectado a la corriente cuando empieza el comando. Mientras `--watch` espera fotos nuevas, el equipo puede suspenderse. En Linux y en Docker, Facet no cambia nada en la suspensión.

**Códigos de salida para supervisores.** `0` significa que el escaneo se ejecutó (o no encontró nada nuevo); `4` que tenía fotos que procesar y no guardó ninguna; `5` que nunca llegó a ver la biblioteca — todas las raíces de escaneo faltan o no se pueden leer (un montaje de red caído), de modo que un escaneo programado falla de forma visible en lugar de informar «no hay archivos nuevos»; `1` también cubre un fallo del hilo de puntuación a mitad de pasada — las fotos que no alcanzó quedan registradas como fallos de escaneo; `--retry-failed` las completa; `75` que otro trabajo tiene el bloqueo de la biblioteca. `--watch` no trata `4` ni como éxito ni como fallo, y cualquier otro código de salida distinto de cero excepto `75` cuenta para el límite de fallos consecutivos tras el cual se rinde. Un escaneo lanzado por cambios que supere el generoso límite de 6 horas se detiene a la fuerza y cuenta como un fallo, para que un subproceso colgado no impida que la vigilancia se rinda; el escaneo inicial queda exento, ya que una primera vigilancia sobre una biblioteca grande (o un `--force` inicial) dura legítimamente más. `--watch` reenvía `--force-since`, `--single-pass` y `--pass` a cada escaneo que lanza, y `--force` solo a su escaneo inicial (forzar cada escaneo provocado por un cambio volvería a puntuar toda la biblioteca cada vez); las listas de trabajo puntuales `--retry-failed` y `--retry-plan` se rechazan con `--watch`, que además necesita al menos una ruta que vigilar. Los errores de resolución de rutas o permisos solo marcan como no disponible la raíz afectada. Si el escaneo inicial de vigilancia encuentra el bloqueo ocupado, se reintenta tras el intervalo de estabilización, sin esperar un evento de archivo y conservando sus opciones iniciales, incluido `--force`; los escaneos posteriores por eventos siguen siendo incrementales.

El modo de vigilancia detecta las fotos nuevas de dos maneras. Con el paquete opcional `watchdog`, el sistema avisa de cada cambio en cuanto ocurre. Una unidad de red (SMB, NFS o una unidad de Windows en WSL) no avisa de lo que escribe otro equipo, así que el modo de vigilancia también lista las carpetas cada 10 minutos: una foto así se encuentra dentro de ese plazo. Toda foto nueva se escanea cuando su tamaño y su fecha no han cambiado durante el periodo de calma. `--watch-poll SECONDS` cambia el intervalo; `0` desactiva el listado y requiere `watchdog`. Un intervalo corto consulta más a menudo al servidor y puede mantener despierto un disco en reposo. Después de un escaneo completo, cada escaneo siguiente mira solo en las carpetas con fotos nuevas o modificadas; los pasos posteriores siguen abarcando toda la biblioteca. Una foto nueva o modificada vuelve a iniciar un escaneo de todas las carpetas cuando el último escaneo completo tiene más de un día, después de un escaneo que falló o no guardó nada, y después de que no se pudiera leer una carpeta vigilada o una carpeta con fotos ya vistas. Por eso, una foto editada en otro equipo puede esperar hasta ese escaneo si a su carpeta no llega ninguna foto nueva. Con `--watch-poll 0`, cada escaneo mira en todas las carpetas.

Sin `watchdog`, como en la imagen de Docker, el modo de vigilancia funciona solo con el listado y lo indica al arrancar. Si una carpeta no se puede vigilar (por ejemplo, por el límite de inotify del sistema) o su vigilancia se detiene más tarde, se informa de la ruta y el listado toma el relevo; con `--watch-poll 0`, reinicia el modo de vigilancia para volver a vigilar esa carpeta. El listado también retoma una carpeta que desaparece y vuelve, y sus fotos antiguas no cuentan como nuevas; una foto nueva que se haya perdido entretanto la lee el siguiente escaneo que se inicie. Una foto que aún se está copiando al arrancar cuenta como ya presente, así que el primer escaneo puede leerla incompleta. Una unidad de red que se queda colgada detiene todas las carpetas hasta que responde. El modo de vigilancia sale con el código `1` si al arrancar no se puede leer ninguna carpeta; con `--watch-poll 0`, también cuando no queda ninguna carpeta vigilada.

### Registro de escaneos

Facet registra cada escaneo (estado, modo, directorios, contadores) y cada error por archivo. Ctrl+C marca la ejecución como `interrupted`, para que `--resume` pueda continuarla. Un escaneo interrumpido termina con el código de salida 130. Los archivos fallidos se listan y solo se reintentan con `--retry-failed`. Si un escaneo completo posterior guarda una de esas fotos, esta sale de la lista al terminar el escaneo. El visor muestra el progreso del escaneo a partir de las líneas `@FACET_PROGRESS` de la CLI. Un escaneo que no guardó ninguna foto termina con el código 4 (todos los archivos fallaron, por ejemplo porque un modelo necesario no se cargó); un escaneo sin nada que hacer termina con 0 salvo que todas las raíces de escaneo falten o no se puedan leer (código 5, véase arriba), y `--watch` sigue vigilando tras un código 4. Un escaneo omitido porque otro trabajo tiene el bloqueo de la biblioteca termina con el código 75; `--watch` no lo cuenta como fallo y reintenta el lote tras el siguiente periodo de calma. Tras 3 escaneos fallidos consecutivos, incluido el inicial, `--watch` se detiene y termina con el código 1.

**Cuando un escaneo se detiene después de guardar las fotos.** Los pasos sobre toda la biblioteca (ráfagas, bracketings y panorámicas, etiquetas, momentos, basura, vectores) se ejecutan después de la última foto. Si un escaneo se detiene o falla antes de terminarlos, el siguiente los ejecuta, aunque no encuentre fotos nuevas o no pueda guardar ninguna (en ese caso sigue terminando con el código `4`). Esa ejecución aparece como `post-scan` en los escaneos registrados del visor. Si esa misma ejecución falla (código 1) o se cae, los escaneos posteriores que no guardan ninguna foto nueva solo registran una advertencia: corrige la causa y ejecuta una vez `python facet.py <carpetas> --resume`. Un escaneo que guarda fotos nuevas también ejecuta los pasos. `--dry-run`, `--ai-edit` y el reintento de archivos fallidos del visor nunca los ejecutan.

**Durante un escaneo muy largo.** La galería no tiene que esperar a la última foto para mostrar agrupadas las ráfagas y los bracketings: Facet también los agrupa entre dos fragmentos, por primera vez a las 2 horas y después cada 2 horas como máximo. La pausa crece con lo que tardó la última agrupación, que así se queda por debajo de alrededor del 1 % del escaneo, y el registro contiene una línea cada vez. Los pasos del final se ejecutan igualmente y lo dejan todo definitivo; hasta entonces, un grupo puede recibir más fotos y cambiar de mejor foto. Las panorámicas solo se marcan al final: no descartes sus fotos antes. Facet deja toda la agrupación para el final cuando falta memoria, en una biblioteca que ya tiene panorámicas, en un escaneo de un solo paso y en un Mac.

### Modos de procesamiento

**Multipaso (por defecto):** detecta la VRAM y carga los modelos de uno en uno. Cada paso carga su modelo, procesa todas las fotos y luego lo descarga, de modo que los modelos de alta calidad se ejecutan incluso con VRAM limitada. En una GPU CUDA con suficiente memoria libre, los modelos pequeños como InsightFace, o todos los modelos de un escaneo que solo necesita un paso, permanecen cargados entre fragmentos (`keep_loaded`, véase [CONFIGURATION.md](CONFIGURATION.md)).

**Un solo paso (`--single-pass`):** carga todos los modelos a la vez. Es más rápido, pero requiere más VRAM.

- Puntúa la estética con el cabezal CLIP+MLP, así que se aplica a los perfiles `legacy` y `8gb`.
- En `12gb`, `16gb` y `24gb` el modelo de estética es TOPIQ, que solo ejecuta el modo multipaso. Una petición de un solo paso (`--single-pass` o `processing.mode: "single-pass"`) registra una advertencia y se ejecuta en multipaso.
- `--pass NAME` y `--dry-run` omiten esa comprobación.
- El modo comercial mantiene el modo de un solo paso, porque allí el Q-ReAlign nativo puntúa la estética.

**Nota de actualización:** las versiones anteriores guardaban una estética neutra de 5,0 para cada foto de un escaneo de un solo paso en `12gb`/`16gb`/`24gb`. Vuelve a escanear esas carpetas con `--force` en multipaso. Para encontrarlas: `SELECT path FROM photos WHERE scoring_model = 'topiq' AND aesthetic = 5.0 AND topiq_score IS NULL`.

**Paso específico (`--pass NAME`):** ejecuta un único paso, para actualizar algunas métricas sin reprocesar todo.

| Paso | Modelo | Salida | VRAM |
|------|-------|--------|------|
| `quality` | TOPIQ | puntuación `aesthetic` (0-10) | ~3,5 GB |
| `quality-iaa` | TOPIQ IAA | `aesthetic_iaa` (mérito artístico, entrenado con AVA) | ~1,4 GB |
| `quality-face` | TOPIQ NR-Face | `face_quality_iqa` (calidad facial) | ~1 GB |
| `quality-liqe` | LIQE | `liqe_score` + diagnóstico de distorsión (desenfoque, sobreexposición, ruido) | ~1,8 GB |
| `tags` | CLIP / Qwen VLM | Etiquetas semánticas del vocabulario configurado | 0-18 GB |
| `composition` | SAMP-Net | `composition_pattern` (8 patrones) + `comp_score` | ~0,8 GB |
| `faces` | InsightFace buffalo_l | Rostros, puntos de referencia, parpadeos, embeddings de reconocimiento | ~1 GB |
| `embeddings` | CLIP ViT-L-14 o SigLIP 2 NaFlex | `clip_embedding` para similitud y etiquetado | 3,5-4,3 GB |
| `saliency` | BiRefNet_dynamic | `subject_sharpness`, `subject_prominence`, `subject_placement`, `bg_separation` | ~3 GB |

Las mediciones multipaso usan relojes monótonos. El tiempo EXIF del lote son los segundos de ejecución de exiftool, sobre todo en un hilo en segundo plano que lee el EXIF del siguiente fragmento mientras se procesa el actual (el fragmento 0 y las rutas que la lectura anticipada no cubrió se leen de forma síncrona), por lo que no forma parte de la decodificación; la espera EXIF es el tiempo que la decodificación estuvo bloqueada recogiendo EXIF, una parte de la decodificación que también cuenta en los segundos EXIF del lote. Los segundos de trabajo acumulados de las lecturas alternativas están incluidos en la decodificación; las alternativas paralelas pueden solaparse. Agregación y guardado son intervalos separados del hilo de escaneo; guardar incluye preparación y commit. Un escaneo completo genera la miniatura de cada foto donde la decodifica, con una sola apertura del archivo (un RAW se abre una vez), por lo que el tiempo de miniaturas son segundos-trabajador del pool de decodificación (el redimensionado y la codificación JPEG), no un intervalo del hilo de escaneo, y la lectura de la vista previa incrustada, que antes ocurría en el hilo de escaneo, forma ahora parte de la decodificación. Los pasos restringidos omiten agregación y miniaturas de fotos. No cambian los solapamientos de decodificación/modelos ni las reconstrucciones anidadas: no sumar todos los tiempos ni interpretar los segundos de trabajo EXIF como porcentaje del tiempo total. El modo de un paso queda fuera. Para una referencia, analizar una copia fija de 500 RAW/JPEG en una base temporal y conservar resumen, revisión, perfil, workers, tamaño de bloque, almacenamiento y condiciones de caché. Repetir en condiciones idénticas. No se aporta colección de referencia ni benchmark antes/después; no se afirma mejora de velocidad.

El resumen del escaneo también imprime los segundos por modelo (inferencia y carga de modelo para las cargas que no corrieron junto a la decodificación; las solapadas se listan aparte) y un bloque `Stages`: una línea `busy / wait / occupancy` para el hilo de escaneo (`scan`, suma de sus etapas seriales, ya presentes en el desglose de tiempos, más su única espera, sobre la decodificación) y una por etapa del pool de decodificación (`decode` es la carga de la imagen, incluida la lectura de la vista previa incrustada de un RAW, `thumbnail` el redimensionado y la codificación JPEG de la miniatura almacenada, `analyze` el resto del trabajo de una foto, `exif_fallback` y `exif_batch`, las llamadas por lotes a exiftool, que se ejecutan junto al fragmento anterior), seguidas del tiempo que ningún temporizador cubre. Las etapas del pool están en segundos-trabajador, de modo que la ocupación es segundos-trabajador entre tamaño del pool por el tiempo de decodificación, salvo `exif_batch`, cuya ocupación son sus segundos de exiftool entre el tiempo total del escaneo. `facet.py` registra además una línea `Post-scan <step>: N.Ns` por cada paso posterior que termina, aunque después la ejecución se interrumpa o falle, y, una vez terminado todo el posprocesado y antes de cualquier `--auto-cull`, una línea `Process wall:` que reparte el proceso entero en arranque, puntuación, posprocesado y otros. Son solo mediciones; no cambian nada de lo que puntúa un escaneo.

En una GPU CUDA, en cuanto un chunk está decodificado, el mismo worker de decodificación empieza con las primeras fotos del siguiente mientras se ejecutan los modelos del chunk actual, tantas como permitan la memoria libre, el margen de commit de Windows y el umbral de crecimiento del monitor de memoria (ninguna en el primer chunk, con el autoajuste activado tras un chunk más corto que el intervalo del monitor de memoria, o con `keep_in_ram: "never"`; la caché de RAM conserva los modelos que conserva sin la decodificación anticipada). Los límites del chunk no cambian y las fotos restantes se decodifican como antes; el autoajuste recibe los bytes que retiene la decodificación anticipada y los resta de las lecturas con las que decide, por lo que cerca del umbral de crecimiento un paso de crecimiento puede llegar un chunk más tarde. Una foto cuya decodificación anticipada falló (una carga fallida, incluida la falta de memoria) se vuelve a decodificar una vez cuando empieza su chunk y solo se notifica si vuelve a fallar; una foto cuya decodificación anticipada lanzó un error de tiempo de espera se notifica una vez y no se vuelve a decodificar (una decodificación RAW que el cargador abandonó por tiempo de espera cuenta como tal). El EXIF del chunk se lee al empezar este, como sin ella. `Decode-ahead: X photos in Y chunks (Z re-decoded)` en el resumen, que solo se imprime cuando se lanzó una decodificación anticipada, indica cuántas se decodificaron así. Su tiempo de decodificación se solapa con la inferencia del chunk anterior, por lo que `Decode wall` ya no forma parte de la espera del hilo de escaneo (eso es `I/O wait`). Los resultados son idénticos.

## Vista previa y exportación

| Comando | Descripción |
|---------|-------------|
| `python facet.py /path --dry-run` | Puntúa 10 fotos de muestra sin guardar |
| `python facet.py /path --dry-run --dry-run-count 20` | Puntúa 20 fotos de muestra |
| `python facet.py --export-csv` | Exporta todas las puntuaciones a un CSV con marca de tiempo |
| `python facet.py --export-csv output.csv` | Exporta a un archivo CSV específico |
| `python facet.py --export-json` | Exporta todas las métricas almacenadas a un JSON con marca de tiempo |
| `python facet.py --export-json output.json` | Exporta a un archivo JSON específico |
| `python facet.py --export-manifest` | Escribe `facet_manifest.json` para herramientas externas, como el plugin de Lightroom Classic |
| `python facet.py --export-manifest /path` | Limita el manifiesto a las fotos bajo una ruta |
| `python facet.py --export-manifest --user alice` | Modo multiusuario: usa las valoraciones de Alice (las etiquetas y puntuaciones siguen siendo globales) |
| `python facet.py --import-lightroom FILE` | Importa las valoraciones, picks y rechazos del plugin; gana Lightroom |
| `python facet.py --import-lightroom FILE --user alice` | Modo multiusuario: escribe las valoraciones de Alice; **obligatorio** en una instalación multiusuario |
| `python facet.py --import-sidecars` | Importa valoraciones, etiquetas de color, Keep/rechazo, GPS manual y palabras clave desde sidecars XMP |
| `python facet.py --import-sidecars /path` | Importa solo para las fotos bajo una ruta |
| `python facet.py --import-sidecars /path --dry-run` | Muestra un plan JSON de cambios y conflictos; no escribe nada |
| `python facet.py --import-sidecars /path --sidecar-fields keywords,gps` | Importa solo estos grupos: `review` (estrellas, favorito, rechazo, Keep), `gps`, `keywords` (por defecto: todos) |
| `python facet.py --import-sidecars /path --overwrite-sidecar-review` | Aplica los campos de revisión incluso sobre una edición local más reciente (`newer_local_edit`); revisa antes con `--dry-run` |
| `python facet.py --import-sidecars --user alice` | Modo multiusuario: importa valoraciones y Keep/rechazo a la cuenta de Alice, para las fotos que ella ve |
| `python facet.py --import-sidecars --sidecar-naming full` | Lee `<image.ext>.xmp` / `<image.ext>.facet.xmp` (por defecto); gana el archivo más reciente, pero las estrellas, la etiqueta y la decisión se toman de `<image.ext>.xmp` si ese `.facet.xmp` no contiene ninguna valoración |
| `python facet.py --import-sidecars --sidecar-naming basename` | Lee `<image>.xmp` (sin la extensión); rechaza los nombres base compartidos |
| `python facet.py --import-sidecars --sidecar-naming auto` | Acepta cualquiera de los dos nombres; omite la foto que tiene ambos |
| `python facet.py --import-sidecars --overwrite-manual-gps` | Sustituye el GPS manual ya definido en Facet por el del sidecar |
| `python facet.py --export-sidecars` | Escribe o fusiona sidecars `<image>.xmp` para todas las fotos |
| `python facet.py --export-sidecars /path --reconcile-keywords` | Elimina además las palabras clave de Facet que ya no existen (requiere ExifTool) |
| `python facet.py --export-sidecars /path` | Exporta sidecars solo para las fotos bajo una ruta |
| `python facet.py --export-sidecars --user alice` | Modo multiusuario: exporta las valoraciones y Keep/rechazo de Alice, para las fotos que ella ve |
| `python facet.py --export-sidecars --embed-originals` | Escribe además los metadatos **dentro** de los originales JPEG/HEIC/TIFF/PNG/DNG |
| `python facet.py --export-sidecars --score-to-stars` | Define `xmp:Rating` a partir de la puntuación para las fotos que no has valorado y cuyo archivo no tiene una valoración propia, y para las fotos cuya valoración restableciste en Facet |

Si un sidecar XMP seleccionado desaparece o cambia mientras se está leyendo, la importación omite esa foto y continúa. Repite la importación cuando el sidecar esté estable.

**Simulación (dry run).** En `12gb`/`16gb`/`24gb` la columna de estética muestra `n/a`, porque TOPIQ solo se ejecuta en un escaneo real (el modo comercial muestra la puntuación de Q-ReAlign). El agregado la cuenta como un 5,0 neutro.

**CSV y JSON.** La columna `tags` contiene solo los tags de IA; los [tags manuales](VIEWER.md#tags-manuales) no se incluyen. En el JSON, el objeto `scores` de cada foto contiene todas las métricas almacenadas; NULL, los números no finitos y los BLOB pasan a `null`. La exportación JSON se niega a escribir sobre la base de datos o sus archivos `-wal`/`-shm`/`-journal`.

**Manifiesto.**

- El argumento opcional limita *qué fotos* se exportan. El archivo es siempre `facet_manifest.json` en el directorio de trabajo.
- Lleva `star_rating`/`is_favorite`/`is_rejected` (globales, o los del `--user`), `is_burst_lead`, tags de IA más manuales, y un recuento `pending_corrections`. Un recuento distinto de cero imprime un aviso que remite a `--detect-panoramas`.
- _manifiesto versión 2_ añade `burst_group_id`, `sequence_kind`, `sequence_group_id` y `score_stars` (la puntuación convertida mediante `xmp_export.score_to_rating`). Un plugin compilado para esta versión rechaza un manifiesto más antiguo: reexporta. Ver [el plugin de Facet](INTEROP.md#el-plugin-de-facet-valoraciones-marcas-pick-campos-de-metadatos-y-palabras-clave).

**`--import-lightroom`** lee la exportación propia del plugin, `facet_lightroom_state.json` (`{"format":"facet-lightroom-state","version":1,"photos":[...]}`), no el manifiesto. Un archivo con formato incorrecto se rechaza antes de escribir nada. El valor de Lightroom gana para cada campo que lleve el archivo; los campos omitidos conservan el valor de Facet. Imprime `matched=… unmatched=… changed=…`. Ver [Lightroom → Facet](INTEROP.md#lightroom--facet).

**Sincronización bidireccional de metadatos.** Facet escribe valoraciones, etiquetas de color, palabras clave, leyendas y regiones de rostros con nombre en un sidecar `<image>.xmp` estándar que leen Lightroom, darktable, digiKam, immich y otros.

- Los originales nunca se modifican a menos que añadas `--embed-originals` (solo JPEG/HEIC/TIFF/PNG/DNG; los RAW nunca se tocan).
- Un archivo que ya contiene todo lo que la exportación escribiría se deja como está, con su fecha de archivo, y cuenta como `unchanged`, con [una excepción](INTEROP.md#qué-se-transfiere). Con `--embed-originals` esto vale también para los originales.
- Las palabras clave son los tags de IA más tus [tags manuales](VIEWER.md#tags-manuales). Solo se añaden, salvo que `--reconcile-keywords` elimine las que Facet escribió antes; las palabras clave ajenas se conservan. Ver [Tags manuales y palabras clave XMP](INTEROP.md#tags-manuales-y-palabras-clave-xmp).
- La incrustación y la fusión de palabras clave requieren **exiftool**. Sin él, Facet escribe un sidecar XML simple.
- El resumen cuenta los archivos escritos, sin cambios, incrustados, ausentes y fallidos. Cualquier error de escritura termina con código 1, incluida una exportación parcialmente correcta; los archivos completados permanecen escritos. Los originales ausentes se omiten y se cuentan, y por sí solos no hacen fallar el comando. Una selección vacía termina con 0.

**Importación de sidecars.**

- Las palabras clave importadas pasan a ser [tags manuales](INTEROP.md#tags-manuales-y-palabras-clave-xmp); no hace falta `--migrate-tags`.
- Una decisión de Facet (Keep, rechazo o indeciso) sigue la misma comprobación de «gana el más reciente», también sin valoración ni etiqueta de color estándar al lado.
- Con `--user`, las palabras clave y el GPS siguen siendo globales. Con `--export-sidecars --user`, las palabras clave, el GPS y la fecha de captura siguen siendo globales.
- Cómo se compara un sidecar con las ediciones locales: [Vista previa de importación y conflictos](INTEROP.md#vista-previa-de-importación-de-sidecars-y-conflictos-de-revisión).

### Sincronización con Immich

Envía las valoraciones y favoritos de Facet a un servidor [Immich](https://immich.app/) (unidireccional, Facet → Immich, solo API REST). Los recursos se resuelven por `originalPath` mediante las asignaciones de prefijo de ruta del bloque de configuración `immich`.

| Comando | Descripción |
|---------|-------------|
| `python facet.py --immich-test` | Comprueba la conexión y la clave de API (`immich.url` + `immich.api_key`, enviada como `x-api-key`) |
| `python facet.py --immich-sync` | Envía las valoraciones por estrellas (1–5) y los favoritos; respeta `--dry-run` y `--user` |
| `python facet.py --immich-sync --dry-run` | Informa de lo que cambiaría sin escribir |

Solo se envían las valoraciones 1–5 (nunca 0/−1). Un álbum opcional de mejores fotos recopila las fotos por encima de un umbral de valoración. Ver [Configuración — Sincronización con Immich](CONFIGURATION.md#sincronización-con-immich).

### Planes de pilas Immich

Aceptan `--config`, `--db` y `--user`; el modo multiusuario necesita un propietario existente. La vista previa nunca escribe. Aplicar requiere el resumen del plan revisado.

| CLI | |
|---|---|
| `python facet.py --immich-stacks-plan import --stack-plan-out NEW_JSON` | Previsualizar pilas remotas para importarlas |
| `python facet.py --immich-stacks-plan push --stack-id UUID --stack-plan-out NEW_JSON` | Previsualizar pilas locales para crearlas a distancia |
| `python facet.py --immich-stacks-apply PLAN_JSON --ack-stack-plan SHA256` | Aplicar el plan revisado |

- Repite `--stack-id UUID` para elegir los grupos de origen.
- `--stack-plan-out NEW_JSON` escribe un archivo privado nuevo (POSIX `0600`) y nunca sobrescribe uno existente. En Windows, elige una carpeta cuya ACL limite el acceso a tu cuenta.
- Límites: 1000 grupos, 1000 miembros por grupo, 20000 miembros en total, 16 MiB.
- Los mapas incompletos y los solapamientos omiten el grupo entero. Los grupos existentes nunca se actualizan.

Ver [permisos, conflictos y límites de concurrencia remota](IMMICH.md#importar-y-enviar-pilas-manuales).

## Operaciones de recálculo

Estos comandos actualizan métricas o derivan datos nuevos sin volver a ejecutar el pipeline completo de puntuación. La mayoría reutilizan las miniaturas y puntos de referencia almacenados y son ligeros para la CPU; las filas de IA (como `--generate-captions`) necesitan una GPU.

| Comando | Descripción |
|---------|-------------|
| `python facet.py --recompute-average` | Recalcula las puntuaciones agregadas y las categorías a partir de las métricas almacenadas (no se vuelve a leer ninguna imagen) |
| `python facet.py --recompute-category portrait` | Recalcula las puntuaciones de una sola categoría |
| `python facet.py --tag-untagged` | Etiqueta solo las fotos que aún no tienen etiquetas, a partir de los embeddings almacenados. En `12gb`/`16gb`/`24gb` también ordena las etiquetas que un modelo de visión escribió antes de que Facet las ordenara; ejecuta después `--recompute-average` |
| `python facet.py --recompute-tags` | Vuelve a etiquetar todas las fotos con el modelo configurado |
| `python facet.py --recompute-tags-vlm` | Vuelve a etiquetar todas las fotos con el etiquetador VLM |
| `python facet.py --detect-moments` | Etiqueta las fotos nuevas con su momento narrativo (se ejecuta tras cada escaneo) |
| `python facet.py --recompute-moments` | Vuelve a etiquetar los momentos narrativos de toda la biblioteca |
| `python facet.py --discover-moments` | Propone un vocabulario de momentos a partir de tus leyendas en `scoring_config.discovered.json` |
| `python facet.py --detect-junk` | Marca capturas de pantalla, documentos, recibos, memes y diapositivas (se ejecuta tras cada escaneo) |
| `python facet.py --recompute-junk` | Reevalúa `junk_kind` para toda la biblioteca |
| `python facet.py --recompute-saliency [rutas]` | `[GPU]` Recalcula la saliencia del sujeto desde las miniaturas almacenadas; `--force` lo rehace todo. Las rutas (archivos o carpetas) limitan el recálculo a las fotos almacenadas bajo ellas |
| `python facet.py --recompute-composition-cpu` | Recalcula la puntuación de composición, las líneas guía y los puntos de fuerza de cada foto a partir de las miniaturas almacenadas, con reglas (CPU, cualquier perfil). **Reemplaza las puntuaciones de composición de SAMP-Net**; `--recompute-composition-gpu` las restablece |
| `python facet.py --recompute-composition-gpu` | `[GPU]` Recalcula la puntuación y el patrón de composición de cada foto con SAMP-Net a partir de las miniaturas almacenadas; también funciona en la CPU, más lento. Las líneas guía y los puntos de fuerza no cambian |
| `python facet.py --backfill-composition` | Rellena los valores de composición que faltan a partir de las miniaturas almacenadas; nunca reemplaza un valor medido por un escaneo. Se ejecuta en `--upgrade-db` |
| `python facet.py --recompute-iqa` | `[GPU]` Rellena las puntuaciones TOPIQ IAA, NR-Face y LIQE que faltan desde las miniaturas almacenadas. Funciona en todos los perfiles; en CPU (`legacy`) es mucho más lento. Procesa por lotes, así que la memoria se mantiene estable en bibliotecas grandes; se puede interrumpir y volver a ejecutar sin riesgo. También rellena Q-ReAlign cuando [`iqa_extended.qrealign` está activado](CONFIGURATION.md#nivel-iqa-extendido-opcional). |
| `python facet.py --detect-text` | Lee el texto presente en la imagen en `ocr_text` para que la búsqueda lo encuentre (opcional, ver nota) |
| `python facet.py --recompute-text` | Vuelve a ejecutar el OCR sobre toda la biblioteca |
| `python facet.py --recompute-colors` | Extrae el tono dominante y la temperatura cálida/fría a `dominant_hue` / `color_temp` (CPU, rápido) |
| `python facet.py --recompute-form` | Recalcula simetría, equilibrio, entropía de bordes, complejidad fractal y armonía cromática (CPU) |
| `python facet.py --recompute-skin-tone` | Recalcula la naturalidad del tono de piel en retratos (CPU; solo una nota informativa en la crítica) |
| `python facet.py --recompute-distortions` | Etiqueta las distorsiones probables (desenfoque por movimiento, dominante de color, …) y las correlaciona con `liqe_score` / `noise_sigma` (informativo) |
| `python facet.py --upgrade-db` | Migra el esquema y ejecuta la cadena completa de relleno (ver nota) |
| `python facet.py --recompute-blinks` | Recalcula la detección de parpadeo a partir de los puntos de referencia almacenados (CPU, rápido) |
| `python facet.py --recompute-eyes-expression` | Recalcula las puntuaciones de ojos abiertos (rostros principales) y de expresión de cada foto a partir de los rostros almacenados (CPU, rápido; solo escribe las fotos que cambian) |
| `python facet.py --recompute-face-signals` | Rellena las puntuaciones de ojos abiertos + sonrisa por cara a partir de los puntos de referencia almacenados (CPU, rápido) |
| `python facet.py --recompute-burst` | Recalcula los grupos de ráfaga (registra `Burst state: N rows changed`) |
| `python facet.py --detect-sequences` | Detecta bracketings de exposición y panorámicas (se ejecuta tras cada escaneo; ver nota) |
| `python facet.py --detect-panoramas` | Detecta panorámicas desde las miniaturas almacenadas (ejecuta primero la pasada de bracketing; CPU) |
| `python facet.py --detect-duplicates` | Detecta fotos duplicadas mediante pHash (registra `Duplicate state: N rows changed`) |
| `python facet.py --sweep-dedup-thresholds [labels.json]` | Evalúa los umbrales de coseno de casi-duplicados (precisión/exhaustividad con etiquetas) |
| `python facet.py --generate-captions` | `[GPU]` `[12gb/16gb/24gb]` Genera leyendas de IA con el VLM |
| `python facet.py --translate-captions` | Traduce las leyendas en inglés al idioma configurado (CPU, MarianMT) |
| `python facet.py --extract-gps` | Copia el GPS del EXIF a la base de datos; omite las ubicaciones definidas en el visor |
| `python facet.py --rescan-gps` | Vuelve a extraer el GPS del EXIF para todas las fotos (sobrescribe); omite las ubicaciones definidas en el visor |
| `python facet.py --recompute-embeddings` | Recalcula los embeddings CLIP/SigLIP para todas las fotos (necesario tras cambiar de modelo) |
| `python facet.py --score-topiq` | `[GPU]` Vuelve a puntuar `topiq_score` para cada foto con miniatura (sobrescribe) |
| `python facet.py --backfill-exif-meta` | Vuelve a leer con exiftool el tamaño del archivo, la compensación de exposición, el flash, el balance de blancos, el modo de medición, el modo de exposición, el artista y el copyright de las fotos cuyo tamaño de archivo sigue vacío, sin recalcular puntuaciones. Requiere exiftool; reanudable (confirma cada 500 fotos); los archivos que exiftool no puede leer quedan vacíos y se cuentan (véase `python database.py --cleanup-missing-photos`) |
| `python facet.py --backfill-focal-35mm` | Rellena la distancia focal equivalente a 35 mm desde el EXIF donde falta |
| `python facet.py --backfill-clipping` | Deriva los porcentajes de recorte por canal a partir de los histogramas almacenados (reanudable) |
| `python facet.py --backfill-raw-companions [PATH]` | Registra qué fotos JPEG/HEIF tienen al lado un RAW del mismo nombre (el filtro *Con RAW asociado* de la galería). Lista cada carpeta una sola vez y no decodifica ninguna imagen. Con PATH, solo las fotos de esa carpeta o de sus subcarpetas (una ruta relativa funciona). Una biblioteca existente necesita un escaneo o este comando antes de que el filtro encuentre algo |
| `python facet.py --recompute-silhouette` | Vuelve a derivar `is_silhouette` con la regla basada en el rostro (ver nota) |
| `python facet.py --repair-int-columns` | Redondea los valores fraccionarios que una herramienta EXIF externa guardó en columnas enteras (como ISO) |
| `python facet.py --repair-neutral-iqa` | Borra los falsos 5,0 neutros de IQA guardados antes de la 1.20 (ver nota) |
| `python facet.py --compute-recommendations` | Analiza la base de datos y muestra un resumen de puntuación |
| `python facet.py --compute-recommendations --verbose` | Muestra estadísticas detalladas |
| `python facet.py --compute-recommendations --apply-recommendations` | Aplica automáticamente las correcciones de puntuación; lo que es solo informativo, como las medias por categoría, no se aplica |
| `python facet.py --compute-recommendations --simulate` | Previsualiza los cambios proyectados |

**`--dry-run`** muestra una vista previa de los escaneos, `--import-sidecars`, `--detect-moments` / `--recompute-moments`, `--detect-junk` / `--recompute-junk`, `--recompute-silhouette` y `--immich-sync`. Las vistas previas sobre datos guardados abren la base de datos existente en modo de solo lectura, sin migrar su esquema ni cambiar su modo de journal. Los demás comandos que escriben en la base de datos, la configuración, exportaciones o informes rechazan `--dry-run` con el código de salida 2 antes de ejecutarse; esto incluye la extracción y relectura de GPS, el recálculo y entrenamiento con modelos, la agrupación de rostros, las recomendaciones y las exportaciones sidecar. Ejecuta esos comandos sin `--dry-run` solo cuando quieras aplicarlos. `--auto-cull` tiene más abajo su propio flujo, con vista previa por defecto.

**`--recompute-average`** no guarda ninguna instantánea: para revertir, restaura una instantánea de pesos y recalcula. Tras actualizar desde la 1.20 o anterior, ejecuta primero `--recompute-silhouette` y después `--recompute-average` dos veces. La primera pasada guarda los nuevos percentiles, así que la segunda aún cambia algunas filas.

**Momentos.**

- `--detect-moments` codifica cada leyenda nueva una sola vez en `caption_embedding`. Conviene hacer el primer relleno de una biblioteca existente en una GPU; añade `--limit N` para probarlo en una muestra.
- Añade `--dry-run --verbose` a `--recompute-moments` (o `--detect-junk`) para previsualizar sin escribir.
- `narrative_moments.vlm_tiebreak` (12gb/16gb/24gb): cuando `narrative_moments.vlm_tiebreak.enabled` está activado, el VLM del perfil reclasifica los fotogramas de baja confianza.
- `--discover-moments` agrupa los embeddings de leyenda almacenados y nombra cada grupo. Nunca reescribe la configuración activa. Ejecuta primero `--detect-moments`; ajústalo con `--discover-min-cluster-size N`.
- `--generate-captions` omite las fotos sin etiquetar, `other` y de baja confianza cuando `narrative_moments.caption_min_confidence > 0`.

**Basura.** Las fotos limpias se marcan como `not_junk`, así que las ejecuciones posteriores solo comprueban las nuevas.

**`--detect-text`** es opcional: necesita `ocr.enabled` en `scoring_config.json` y `pip install easyocr`. Ver [Configuración — OCR](CONFIGURATION.md#ocr).

**`--detect-sequences`** encuentra bracketings de exposición a partir del EXIF y luego panorámicas a partir de la geometría de las miniaturas, y coloca la principal de cada ráfaga en su exposición base. También se ejecuta en `--upgrade-db`. Las vistas de descarte **Horquillados de exposición** / **Panorámicas** / **Panorámicas HDR** del visor y los interruptores `hide_brackets` / `hide_panoramas` no hacen nada hasta que se ha ejecutado. Cada ejecución vuelve a etiquetar toda la biblioteca, así que repetirla (o `--detect-panoramas`) elige un nuevo fotograma representativo tras descartar el anterior.

**`--upgrade-db`** migra el esquema y ejecuta: extract-gps, recompute-iqa, saliency, backfill-composition, face-signals, blinks, eyes-expression, burst, detect-sequences, average, detect-duplicates. Conserva la puntuación de ojos abiertos que un rostro ya tiene: para las fotos que una versión anterior escaneó sin MediaPipe, ejecuta antes `--recompute-face-signals --force`, que recalcula todos los rostros y sustituye también las puntuaciones de MediaPipe. Es seguro repetirlo, nunca reemplaza un valor de composición medido por un escaneo y omite los pasos pesados como la generación de leyendas. También endereza las miniaturas HEIF que pillow-heif 1.6 dejó giradas, junto con sus rostros, y vuelve a calcular su composición con reglas sencillas (`--recompute-composition-gpu` recupera la de SAMP-Net); nunca se escriben los archivos originales. Los archivos HEIF que no puede leer se reintentan en la siguiente ejecución.

**`--recompute-composition-cpu`** sustituye las puntuaciones de SAMP-Net por reglas sencillas que siguen peor las valoraciones de las personas. En una biblioteca puntuada con SAMP-Net, usa `--recompute-composition-gpu`. Este comando y `--backfill-composition` guardan cada 500 fotos: un guardado en el visor ya no espera a toda la ejecución, y una ejecución interrumpida conserva lo guardado. Para terminar, ejecuta de nuevo el mismo comando; `--backfill-composition` procesa solo las fotos que faltan, `--recompute-composition-cpu` empieza de nuevo.

**`--recompute-silhouette`** lee solo la base de datos, confirma por lotes y respeta `--dry-run`.

- El informe agrupa las fotos según cómo encajan sus cuadros de rostros con la miniatura: `exact`, `scaled`, `count_mismatch` (emparejamiento no validado), `other`.
- Una foto sin rostros, o cuyos cuadros no se pueden ubicar, se escribe como 0.
- Las fotos con `face_count` NULL, o con rostros pero sin miniatura, se dejan como están (`skipped_face_count_null` / `skipped_no_thumbnail`).
- Ejecuta después `--recompute-average`. Ver [SCORING.md](SCORING.md).

**`--repair-int-columns`** lee solo la base de datos. La galería los muestra correctamente sin él, pero los filtros de rango y las ordenaciones usan el valor almacenado, así que una foto mostrada como ISO 63 puede quedar fuera. Los valores que no pueden ser enteros pasan a NULL.

**`--repair-neutral-iqa`** pone a NULL todo valor exactamente igual a 5,0 en `aesthetic_iaa`, `face_quality_iqa` y `liqe_score`, e imprime el recuento por columna.

- No toca `aesthetic`, `topiq_score`, `aesthetic_v25` ni `quality_score`.
- Un valor genuino de exactamente 5,00 también se borra; `--recompute-iqa` lo rellena, posiblemente con una ligera diferencia.
- Ejecuta después `--recompute-iqa` y `--recompute-average`.
- Se rechaza con `--dry-run` (código de salida 2). No forma parte de `--upgrade-db`. Recarga las páginas de la galería abiertas para ver los nuevos rangos de filtro.

### Modelos de calidad suplementarios

Tres modelos PyIQA puntúan más allá de la estética principal de TOPIQ. Comparten VRAM con TOPIQ y se ejecutan en el escaneo multipaso por defecto.

- **TOPIQ IAA** (`--pass quality-iaa`): mérito artístico entrenado con AVA, independiente de la calidad técnica. Se almacena como `aesthetic_iaa`.
- **TOPIQ NR-Face** (`--pass quality-face`): calidad de la región facial. Se almacena como `face_quality_iqa`.
- **LIQE** (`--pass quality-liqe`): puntuación de calidad más un diagnóstico de distorsión (desenfoque por movimiento, sobreexposición, ruido). Se almacena como `liqe_score`.

Cuando un modelo no puede puntuar una foto:

- Guarda NULL, no un 5,0 neutro. Un error de memoria agotada de la GPU se reintenta primero con la mitad del tamaño de lote, hasta una sola imagen.
- LIQE omite las miniaturas cuyo lado corto es inferior a 224 px (tras limitar el lado largo a 1024 px).
- NR-Face omite las fotos con `face_count` 0. Una foto en la que no encuentra ningún rostro se recuerda en `iqa_declined` hasta un reescaneo (`--force`), `--refresh-thumbnails` o `--fix-thumbnail-rotation`. Actualizar pyiqa no la borra.
- Los demás fallos no se guardan; el siguiente `--recompute-iqa` lo vuelve a intentar.
- Con `--pass quality`, `quality-iaa`, `quality-face` y `quality-liqe`, una foto que falla conserva su valor guardado.
- Un escaneo completo registra una foto cuyo modelo TOPIQ falla, para `--retry-failed`; `--pass quality` no lo hace.

`--recompute-iqa` solo rellena las columnas NULL y nunca sustituye un valor guardado, incluido un 5,0 neutro de una versión anterior. Bórralos con `--repair-neutral-iqa` y ejecuta después `--recompute-iqa` y `--recompute-average`, o reescanea con `--force`. Ver [Dimensiones IQA complementarias](SCORING.md#dimensiones-iqa-complementarias).

### Benchmarks y puntuaciones suplementarias

| Comando | Descripción |
|---------|-------------|
| `python scripts/compute_aesthetic_clip.py --db <path>` | Rellena `aesthetic_clip` desde los embeddings en caché (sin inferencia de imagen; no forma parte del `aggregate` por defecto). Ver [SCORING.md](SCORING.md#señales-complementarias-no-en-el-agregado-predeterminado) |
| `python scripts/benchmark_aesthetic.py --db <path> --ava AVA.txt --photo-dir <dir>` | Calcula SRCC + PLCC frente a la verdad de referencia de AVA para cada columna de puntuación |

### Saliencia del sujeto

`--pass saliency` y `--recompute-saliency` usan BiRefNet-dynamic (`ZhengPeng7/BiRefNet_dynamic`, mediante `transformers`, ~3 GB de VRAM) para encontrar el sujeto y luego derivan cuatro métricas:

- **Nitidez del sujeto**: si el sujeto está enfocado (varianza laplaciana, sujeto frente al fondo).
- **Prominencia del sujeto**: área del sujeto / área del encuadre. Alta para un sujeto dominante (p. ej., macro).
- **Ubicación del sujeto**: puntuación de la regla de los tercios para el centroide del sujeto.
- **Separación del fondo**: contraste de bordes entre el sujeto y el fondo (calidad del bokeh).

La saliencia se ejecuta en todos los perfiles; `legacy` la ejecuta en CPU, más lento. `--recompute-saliency` funciona con el volumen de la biblioteca sin conexión y es reanudable. Las tarjetas gráficas (CUDA) y la CPU procesan una foto a la vez: en una tarjeta de 16 GB, con 96 fotos, de una en una tardó 0,21 s por foto con un pico de 2,32 GiB de VRAM reservada, y de cuatro en cuatro 0,20 s con 8,06 GiB. Los equipos Apple procesan como máximo dos; si la memoria no alcanza para un par, sus fotos se repiten de una en una.

**Sin tarjeta gráfica**, en un PC x86-64 con Windows o Linux, AVX2 y Python 3.11 o posterior, el modelo se ejecuta con OpenVINO (`requirements.cpu.txt`, parte de toda instalación para CPU). La primera ejecución lo convierte una sola vez (como máximo unos 20 segundos en el PC indicado abajo; Facet usa entonces hasta 4,7 GiB de memoria en total) y guarda la copia (467 MB por tamaño) en `pretrained_models/openvino`; una nueva revisión del modelo o una nueva versión de OpenVINO o PyTorch lo convierte de nuevo. Allí un escaneo lee la foto a 768 píxeles en lugar de 1024, lo que tarda la mitad y encuentra el sujeto igual de bien (288 fotos públicas, comparadas con máscaras hechas por personas): en un Ryzen 5 7600X de 6 núcleos con Windows, 2,1 s por foto en lugar de 4,3 s (14 fotos, con otros programas en marcha). `--recompute-saliency` solo dispone de las pequeñas miniaturas guardadas, con las que 768 dio un resultado algo peor, así que mantiene 1024 y convierte su propia copia. Un número en `models.saliency.resolution` vale para ambos. Un segundo archivo junto a la copia (593 MB como máximo) guarda el modelo preparado para el procesador, de modo que un inicio posterior lo carga en 2,9 s en lugar de 7,9 s en ese PC (a 1024 píxeles). El archivo se comprueba en cada carga, se crea de nuevo si está dañado o si cambia el procesador, y solo se escribe con al menos 2 GiB libres en el disco. Si OpenVINO falta o devuelve un error, un aviso indica el motivo y PyTorch hace el trabajo: 3,9 s por foto a 768 píxeles en Windows (5 fotos), con los mismos valores. Los Mac usan siempre PyTorch.

- **Una foto que falla** se registra como ERROR y no se escribe nada. Una foto nunca puntuada sigue en NULL y la recoge el siguiente `--recompute-saliency`; una que ya tenía saliencia conserva sus valores, incluso con `--recompute-saliency --force`. Un reescaneo completo (por ejemplo `python facet.py --force`) guarda NULL para ella.
- **Una foto sin sujeto** guarda NULL en nitidez, ubicación y separación, prominencia 0,0 y un `subject_bbox` NULL (y un `power_point_score` NULL desde el paso de composición). Es un resultado final; no se vuelve a medir.
- **Las filas antiguas** guardaban en su lugar un 5,0 neutro. `--recompute-saliency` las reescribe, y `--backfill-composition` borra el de los puntos de fuerza, salvo en una foto que una ejecución con `--pass` haya actualizado desde entonces: lo conserva hasta un reescaneo completo. `--recompute-saliency` también recoge las fotos puntuadas antes de que existiera `subject_bbox`.
- Una métrica opcional NULL se excluye del agregado y su peso se redistribuye entre las métricas presentes; solo si faltan todas, el agregado usa el valor neutro 5.0. Ver [Sistema de puntuación](SCORING.md).

### Modelos de etiquetado

El modelo de etiquetado depende del perfil de VRAM:

| Perfil | Modelo | Cómo funciona |
|---------|-------|-------------|
| `legacy` | Similitud CLIP | Similitud de coseno entre los embeddings de la imagen y del texto de las etiquetas. Sin modelo adicional. |
| `8gb` | Similitud CLIP | Igual que legacy, sobre los embeddings CLIP ViT-L-14 almacenados. |
| `12gb` | Qwen3.5-2B | Modelo multimodal para el etiquetado de escenas. |
| `16gb` | Qwen3.5-2B | Modelo multimodal para el etiquetado de escenas. |
| `24gb` | Qwen3.5-4B | Modelo multimodal más grande. |

Todos los etiquetadores asignan su salida al vocabulario de etiquetas configurado. Una palabra del VLM ajena a él solo se convierte en etiqueta si es esa misma etiqueta escrita de otra forma (separadores, singular/plural); si no, se conserva tal cual, o se descarta si es el encabezado del prompt «weather» u «other». Usa `--recompute-tags` para volver a etiquetar con el modelo del perfil, o `--recompute-tags-vlm` para el VLM.

**Cuándo se escriben las etiquetas.** En los perfiles de similitud CLIP (`legacy`/`8gb`, y `12gb`/`16gb`/`24gb` cuando no está programada la pasada VLM), un escaneo multipaso etiqueta durante la pasada de embeddings, así que la categoría y el agregado del escaneo ya las usan. En `12gb`, `16gb` y `24gb`, cuando un modelo de visión escribe las etiquetas, SigLIP 2 las ordena según lo bien que encajan con la foto y las dos primeras deciden la categoría (consulta [Puntuación](SCORING.md#la-trampa-de-la-etiqueta-faltante)); `--pass tags`, `--recompute-tags` y `--recompute-tags-vlm` también las ordenan. Una ejecución con cualquier otro `--pass` solo (por ejemplo `--pass embeddings`) no escribe etiquetas. `--pass tags` en un perfil CLIP se detiene y remite a `--recompute-tags`. Las filas existentes conservan su categoría hasta `--recompute-average`.

### Modelos de embeddings

Dos modelos de embeddings, seleccionados según el perfil de VRAM mediante `clip_config`:

| Configuración | Modelo | Dimensiones | Usado por |
|--------|-------|-----------|---------|
| `clip` | SigLIP 2 NaFlex SO400M | 1152 | perfiles 12gb, 16gb, 24gb |
| `clip_legacy` | CLIP ViT-L-14 | 768 | perfiles legacy, 8gb |

Los embeddings impulsan el etiquetado, la detección de duplicados, la búsqueda de fotos similares y la estética CLIP+MLP (legacy/8gb). Cambiar de modelo requiere volver a generar los embeddings de todas las fotos (`--force`, `--pass embeddings` o `--recompute-embeddings`).

## Reconocimiento facial

| Comando | Descripción |
|---------|-------------|
| `python facet.py --extract-faces-gpu-incremental` | Extrae rostros de las fotos nuevas (GPU, en paralelo) |
| `python facet.py --extract-faces-gpu-force` | Vuelve a extraer los rostros de todas las fotos; los de cada foto solo se sustituyen cuando su nueva detección ha tenido éxito (GPU; las personas con nombre se conservan; extractor permisivo en modo comercial) |
| `python facet.py --cluster-faces-incremental` | Agrupación HDBSCAN, conserva las personas existentes (CPU) |
| `python facet.py --cluster-faces-incremental-named` | Agrupación, conserva solo las personas con nombre y las que tienen un rostro añadido manualmente (CPU) |
| `python facet.py --cluster-faces-force` | Reagrupación completa, elimina todas las personas salvo las que tienen un rostro añadido manualmente (CPU) |
| `python facet.py --suggest-person-merges` | Sugiere posibles fusiones de personas |
| `python facet.py --suggest-person-merges --merge-threshold 0.7` | Usa un umbral más estricto |
| `python facet.py --refill-face-thumbnails-incremental` | Genera las miniaturas de rostro que faltan (CPU, en paralelo) |
| `python facet.py --refill-face-thumbnails-force` | Regenera TODAS las miniaturas de rostro (CPU, en paralelo); un rostro cuya foto no se puede leer conserva la actual |

## Gestión de miniaturas

| Comando | Descripción |
|---------|-------------|
| `python facet.py --fix-thumbnail-rotation` | Rota las miniaturas almacenadas para que coincidan con la orientación EXIF |
| `python facet.py --refresh-thumbnails` | Reconstruye las miniaturas RAW a partir de la vista previa incorporada de la cámara |
| `python facet.py --refresh-thumbnails --refresh-thumbnails-workers 16` | Lo mismo, con más lecturas en paralelo |

**`--fix-thumbnail-rotation`** es para fotos procesadas antes de que se tuviera en cuenta la orientación EXIF. Solo lee la cabecera EXIF y la miniatura almacenada.

**`--refresh-thumbnails`** vuelve a renderizar la miniatura almacenada de cada foto RAW a través del perfil de visualización (primero la vista previa de la cámara, con el demosaicado como respaldo; ver [CONFIGURATION.md](CONFIGURATION.md#decodificación-raw)). Úsalo en una biblioteca escaneada antes de que existiera ese perfil: las miniaturas antiguas aplanan las diferencias de exposición entre los fotogramas de un bracketing. No carga ningún modelo y no cambia ninguna puntuación.

- **La velocidad** depende del rendimiento del disco o de la red, no de la CPU. `--refresh-thumbnails-workers` (8 por defecto) define cuántos archivos se leen a la vez: auméntalo en un montaje de red rápido y redúcelo en un disco local lento. Valores muy altos cuestan memoria.
- **Es reanudable.** Detenlo con Ctrl-C y la siguiente ejecución continúa donde se quedó. Una ejecución completada empieza de nuevo la próxima vez.
- **Los renderizados negros** (por ejemplo, de un RAW truncado) se descartan: la foto conserva su miniatura anterior, se registra por su nombre y se reintenta en la siguiente ejecución.
- **Los fotogramas de un bracketing** se renderizan sin la vista previa de la cámara ni ganancia de exposición, de modo que cada miniatura muestra lo que registró el sensor (ver [CONFIGURATION.md](CONFIGURATION.md#las-tomas-de-un-horquillado-se-representan-sin-corrección)). Ejecútalo después de `--detect-sequences`.

### Qué actualiza una miniatura almacenada

Las miniaturas se generan en el momento del escaneo, así que una biblioteca escaneada antes de que existiera el perfil de visualización conserva el renderizado antiguo en la cuadrícula de la galería. Dos caminos las actualizan:

| Camino | Cubre | Coste |
|------|--------|------|
| Un nuevo escaneo (`python facet.py <directorio>`) | Todo lo que escanea, miniatura e histograma | Escaneo completo |
| `--refresh-thumbnails` | La miniatura de cada fila RAW | Limitado por el almacenamiento, horas en una biblioteca grande |

**Nada ocurre por sí solo.** La vista de detalle siempre se renderiza de nuevo, pero la cuadrícula de la galería muestra la miniatura almacenada. Un banner descartable cuenta las filas que aún esperan. Su recuento puede ir hasta una hora por detrás tras un reescaneo; `--refresh-thumbnails` y `python database.py --refresh-stats` lo actualizan.

## Diagnóstico

| Comando | Descripción |
|---------|-------------|
| `python facet.py --doctor` | Ejecuta comprobaciones de diagnóstico (Python, SQLite, GPU, ONNX Runtime, dependencias, configuración, base de datos) |
| `python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16` | Simula hardware de GPU para el diagnóstico |

`--doctor` informa de las versiones de Python y SQLite, la compilación de PyTorch/CUDA, la GPU y el controlador, la compilación y los proveedores de ONNX Runtime, el perfil de VRAM recomendado, las dependencias opcionales y el estado de la configuración y la base de datos. En CUDA también prueba la carga de ONNX Runtime en la GPU. Cuando PyTorch u ONNX Runtime son la compilación equivocada, imprime el comando `pip install` que lo corrige (ver [ONNX Runtime para la detección de rostros](INSTALLATION.md#onnx-runtime-para-la-detección-de-rostros)).

SQLite 3.7.0 a 3.51.2 tiene un [fallo poco frecuente](https://www.sqlite.org/wal.html#walresetbug) que puede dañar una base de datos cuando dos programas escriben en ella en el mismo instante. Está corregido en 3.51.3, 3.50.7 y 3.44.6. Con una versión anterior, `--doctor` muestra un aviso con la forma de obtener una más nueva: conda, el Python 3.12 de uv o las actualizaciones de tu distribución de Linux, que puede corregirlo sin cambiar el número. Con Homebrew, ejecuta `brew upgrade`. En Docker, SQLite viene con la imagen.

`--simulate-gpu NAME` y `--simulate-vram GB` requieren `--doctor`; `--simulate-vram` requiere además `--simulate-gpu`.

| Comando | Descripción |
|---------|-------------|
| `python facet.py --check-raw-rendering` | Renderiza 20 fotos RAW muestreadas con los ajustes de decodificación antiguos y actuales |
| `python facet.py --check-raw-rendering 50` | Muestrea 50 fotos en su lugar |

Solo lectura. Imprime el brillo medio de cada renderizado: el brillo automático de LibRaw, el demosaicado de ganancia fija y la vista previa de la cámara. Úsalo para comprobar `raw_decode.bright` en tus archivos antes de un escaneo o de `--refresh-thumbnails`. Las columnas fija y vista previa conservan los pasos de exposición de un bracketing; el brillo automático los aplana.

## Información de modelos

| Comando | Descripción |
|---------|-------------|
| `python facet.py --list-models` | Muestra los modelos disponibles y los requisitos de VRAM |

## Optimización de pesos (comparación por pares)

| Comando | Descripción |
|---------|-------------|
| `python facet.py --comparison-stats` | Muestra las estadísticas de comparación por pares |
| `python facet.py --optimize-weights` | Optimiza los pesos a partir de tus comparaciones; solo se aplican si superan una prueba con datos reservados (ver nota) |
| `python facet.py --optimize-weights --optimize-force` | Aplica los pesos optimizados aunque no superen la prueba |
| `python facet.py --optimize-weights --optimize-sources vote,culling` | Entrena solo con estas fuentes de comparación |
| `python facet.py --optimize-weights --optimize-category portrait` | Entrena una categoría y escribe su bloque `categories[].weights` v4 |
| `python facet.py --auto-tune-categories` | **Solo superadministrador** (`--user` en modo multiusuario): informa la disponibilidad de etiquetas por categoría (solo informe) |
| `python facet.py --sync-label-comparisons` | Reconstruye los pares derivados de valoraciones (source=rating) a partir de estrellas, favoritos y rechazos |
| `python facet.py --train-ranker` | Entrena el clasificador personal y escribe learned_scores si supera al agregado |
| `python facet.py --train-ranker --ranker-category portrait` | Entrena el clasificador en una sola categoría |
| `python facet.py --train-ranker --train-ranker-force` | Escribe learned_scores aunque no se cumpla el umbral de precisión |
| `python facet.py --train-ranker --user alice` | Entrena con las comparaciones de ese usuario y escribe sus learned_scores (modo multiusuario) |
| `python facet.py --train-keeper` | Entrena la **cabeza de clasificación de conservación** (keeper-ranking) a partir de tus decisiones de descarte (ver nota) |
| `python facet.py --train-keeper --train-keeper-force` | Conserva la cabeza aunque no pase su umbral (también respeta `--ranker-category` y `--user`) |
| `python facet.py --report-unreviewed-bursts` | Cuenta los grupos de ráfaga aún sin revisar (solo lectura) |
| `python facet.py --eval-iqa-srcc` | Informa de cuánto coincide cada métrica IQA/estética con tus valoraciones por estrellas (SRCC; solo lectura) |
| `python facet.py --evaluate-models SLOT` | Clasifica los modelos candidatos de un slot según su coincidencia con tus elecciones (solo lectura; ver nota) |
| `python facet.py --mine-insights` | Informe sobre etiquetas, correlaciones de métricas, categorías, deriva de percentiles y comparaciones |
| `python facet.py --mine-insights report.json` | Lo mismo, y escribe el informe completo en JSON |
| `python calibrate.py --db <path> --ava-annotations AVA.txt` | Calibra los pesos de categoría frente al [conjunto de datos AVA](https://github.com/imfing/ava_downloader) (solo lectura; imprime propuestas) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --categories landscape,portrait --apply` | Limita a estas categorías y escribe los pesos en `scoring_config.json` |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --method nelder-mead` | Elige el optimizador (`de` = evolución diferencial, por defecto; `nelder-mead` = símplex local) |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --ava-tags` | Usa también las etiquetas de AVA (`--ava-tags-only` solo para etiquetas; `--apply-filters` para ajustar los umbrales de los filtros) |

**`--optimize-weights`** entrena con todas las fuentes de comparación, ponderadas por fiabilidad. Los pesos nuevos solo se aplican si superan a los actuales en comparaciones reservadas (validación cruzada de 5 particiones, prueba de McNemar unilateral, p < 0.05, ganancia de al menos 2 puntos porcentuales). Al aplicar también se recentra el `modifiers.bonus` de la categoría, de modo que sus fotos se reordenan en lugar de subir o bajar todas. Ver [SCORING.md](SCORING.md).

**`--train-keeper`** aprende de los pares `source='culling'` y solo se conserva si supera a la heurística del descarte automático con datos reservados. Mejora las selecciones del descarte automático y alimenta la insignia "existe una foto mejor en este grupo". Hasta que haya suficientes pares de descarte, se usa la heurística. Se reentrena con el mismo disparador que `--train-ranker`. Tanto `--train-ranker` como `--train-keeper` se prueban solo con fotos y ráfagas que quedaron fuera del entrenamiento. Se detienen con «not enough choices yet» si tus elecciones abarcan menos de cinco grupos de fotos separados o dejan menos de 30 pares para la prueba; las puntuaciones y la cabeza guardadas antes se conservan. A partir de 150 pares, si abarcan suficientes fotos separadas para comprobarlo, cada ejecución de `--train-ranker` elige además con qué fidelidad sigue tus elecciones y cuánto cuenta el aspecto de una foto junto a sus puntuaciones.

**`--evaluate-models SLOT`** slots: `aesthetic`, `quality`, `faces-detect`, `faces-recognize`, `faces-centroid`, `blink`, `face-quality`, `end-to-end`, `weights`.

- `--candidates a,b` elige los candidatos (`stored:<columna>` o un nombre registrado).
- `--eval-out PATH` define la salida (por defecto `.facet_cache/eval/<slot>-<marca de tiempo>.json`).
- Los slots de rostros comparan con los rostros InsightFace almacenados en lugar de con tus elecciones, así que solo sirven para bibliotecas en modo predeterminado: `faces-detect` (por defecto `yunet`, `yunet@<conf>`, `blazeface`; con `--face-labels` también `insightface@640`, `insightface@1024`, `insightface@1280`, `insightface-tiled`, `insightface-tiled-cond`, `yunet-tiled`; `insightface-tiled-cond` solo divide en teselas cuando la pasada a fotograma completo encuentra un rostro de menos de 80 px, y `insightface-tiled-cond@<px>` también divide las imágenes cuyo lado largo supera `<px>`), `faces-recognize` (`sface`, `sface@<umbral>`), `faces-centroid` (ajusta el `merge_threshold` de SFace / la fusión automática), `blink` (barre el umbral de parpadeo permisivo).
- `--face-labels PATH` (solo `faces-detect`) puntúa contra cajas etiquetadas a mano con `python -m optimization.face_labels import` en lugar de los rostros almacenados, por lo que sirve con cualquier biblioteca. El informe añade recall por tamaño de rostro (cubos por área `<0.1% / 0.1-0.5% / 0.5-1% / 1-5% / >5%`, cubos por lado corto `<20 / 20-40 / >40 px`) con intervalos bootstrap, falsos positivos por foto sin rostro, segundos por foto (media y mediana, tras una llamada de calentamiento sin medir por candidato; `detector_time_ratio` usa la mediana), VRAM máxima (a nivel de dispositivo) y una sección de comprobación cannot-link posterior. Sin `--candidates` se ejecuta el conjunto de referencia completo indicado arriba; los deltas `vs_baseline` y las comprobaciones de la regla de adopción solo aparecen si `insightface@640` está entre los candidatos. `--limit` se ignora. Con el `min_face_size` por defecto de 20 el cubo `<20 px` se sigue informando, pero su recall es aproximadamente 0, porque toda detección así se filtra; pasa una `--config` con `face_detection.min_face_size` en 0 para medir el detector sin filtrar. Solo lectura; la base de datos no cambia. Flujo de etiquetado: [testdb/README.md](../../testdb/README.md).
- `weights` vuelve a puntuar cada foto con la base (`--config`) y con cada candidato, un archivo JSON de override de configuración que debe llevar la lista `categories` completa (las listas se reemplazan enteras, así que los pesos de una sola categoría no pueden viajar solos; solo pueden diferir los `weights` y `modifiers` de cada categoría): `python facet.py --evaluate-models weights --candidates a.json,b.json`. `--candidates` es obligatorio y `--limit` se ignora. Siempre se informan los dos modos de licencia, cada uno con sus métricas no disponibles (en `commercial`, el peso de una métrica no disponible se descarta y se redistribuye entre las demás). Por categoría y en total, el informe da la concordancia con tus elecciones decisivas (IC, `n_pairs`, `coverage`; se agrupan los votos de todos los usuarios y un voto repetido sobre el mismo par cuenta cada vez para el mínimo de 30 pares y el bootstrap; un voto entre dos categorías va a `mixed`), el IC bootstrap pareado de la diferencia candidato menos base, el desplazamiento de la distribución de puntuaciones sobre todas las fotos y un `ship_check` solo informativo. Un grupo con menos de 30 pares decisivos se marca como `insufficient_pairs`. Si la propia configuración base es commercial, el bloque `default` se marca `meaningful: false` y `ship_check` lo ignora. Solo lectura: no se aplica nada y no cambia ningún peso por defecto.
- `--limit N` limita las fotos (por defecto 600) o los rostros de referencia (por defecto 1200).

## Configuración

`scoring_config.json` es una **anulación**: contiene solo los ajustes que has cambiado, sobre `config/scoring_config.default.json`. Sin archivo de configuración, Facet funciona con los valores predeterminados. Ver [Configuración](CONFIGURATION.md#valores-predeterminados-y-tu-anulación).

Qué archivo se lee:

1. `--config` siempre manda.
2. Si no, `FACET_CONFIG`, si está definida. Se aplica a `facet.py`, `database.py`, `tag_existing.py`, `diagnostics.py`, `calibrate.py` y `viewer.py`. `viewer.py` no tiene `--config`, así que es su única anulación.
3. Si no, para las herramientas CLI (no `viewer.py`), un `scoring_config.json` en el **directorio de trabajo**, de modo que una biblioteca puede llevar su propia configuración.
4. Si no, el archivo junto a la instalación. Si no existe, se aplican los valores predeterminados distribuidos.

Una ruta indicada con `--config` o `FACET_CONFIG` que no existe es un error, no "usar los valores predeterminados". El visor registra la ruta que falta y se niega a iniciarse en modo abierto.

Variables de entorno relacionadas:

- `FACET_MODELS_DIR`: dónde se guardan los pesos de modelos descargados automáticamente. Por defecto `<install>/pretrained_models`; defínela cuando la carpeta de instalación es de solo lectura.
- `FACET_PLUGINS_DIR`: la carpeta donde se buscan módulos de plugins. Por defecto `<install>/plugins`.
- `FACET_HOME`: el lanzador de la app de macOS guarda datos, configuración, cachés y registros en esta única carpeta en lugar de `~/Library/Application Support/Facet`, `~/Library/Caches/Facet`, `~/Library/Logs/Facet` (para pruebas y CI).
- `FACET_ACCESS_KEY`: lo define el lanzador de la app de macOS. El visor rechaza entonces toda petición, salvo `/mcp`, que no lleve la cookie `facet_access` ni la cabecera `X-Facet-Access-Key` con esta clave; abrir `/api/access?access_key=<key>` una vez fija la cookie.

> **Advertencia:** `viewer.py` nunca lee un `scoring_config.json` del directorio desde el que lo inicias. Si lo inicias desde una biblioteca y la raíz de la instalación no tiene configuración, funciona con los valores predeterminados: un `viewer.edition_password` vacío y ninguna contraseña del visor, de modo que cualquiera puede navegar.

```bash
# 1. --config manda sobre todo lo demás. Un archivo que falte es un error.
python facet.py --config /srv/facet/wedding.json /photos/wedding

# 2. $FACET_CONFIG aporta el valor predeterminado si se omite --config (Docker lo define).
export FACET_CONFIG=/config/scoring_config.json
python facet.py /photos            # lee /config/scoring_config.json
python facet.py --config other.json /photos   # --config sigue anulándola

# 3. Ninguna de las dos: gana una configuración del DIRECTORIO DE TRABAJO para las herramientas CLI.
cd /photos/client-shoot          # contiene su propio scoring_config.json
python /opt/facet/facet.py .     # puntuado con /photos/client-shoot/scoring_config.json

# 4. Ninguna de las dos y aquí no hay nada: recurre a la configuración junto a la instalación.
cd /tmp
python /opt/facet/facet.py /photos   # lee /opt/facet/scoring_config.json
                                     # si falta allí = funciona con los valores predeterminados distribuidos

# 5. viewer.py nunca da el paso del directorio de trabajo.
cd /photos/client-shoot          # contiene su propio scoring_config.json -- irrelevante aquí
python /opt/facet/viewer.py      # sigue leyendo /opt/facet/scoring_config.json (o $FACET_CONFIG)
```

| Comando | Descripción |
|---------|-------------|
| `python facet.py --validate-categories` | Valida las configuraciones de categorías |

## Etiquetado

| Comando | Descripción |
|---------|-------------|
| `python tag_existing.py` | Etiqueta las fotos sin etiquetar a partir de los embeddings CLIP almacenados |
| `python tag_existing.py --dry-run` | Previsualiza las etiquetas sin guardar |
| `python tag_existing.py --threshold 0.25` | Umbral de similitud personalizado (por defecto: el `tag_threshold_percent` del perfil, distribuido como 8, es decir, 0.08) |
| `python tag_existing.py --max-tags 3` | Limita las etiquetas por foto (por defecto: 5) |
| `python tag_existing.py --force` | Vuelve a etiquetar todas las fotos |
| `python tag_existing.py --db custom.db` | Usa una base de datos personalizada |
| `python tag_existing.py --config my.json` | Usa una configuración personalizada |

En CUDA, los perfiles SigLIP (`12gb`, `16gb`, `24gb`) ahora codifican el vocabulario de etiquetas en fp16, lo que cambia las etiquetas de unas pocas fotos. Ejecuta `python tag_existing.py --force` para volver a etiquetar las fotos etiquetadas antes. La CPU y los perfiles `legacy`/`8gb` no cambian.

El paso de etiquetado al final de un escaneo se omite cuando `tagging.enabled` es `false` o ninguna foto está esperando etiquetas.

Este paso, `python facet.py --tag-untagged` y `python tag_existing.py` leen los embeddings guardados y guardan las etiquetas por lotes. Si se interrumpen, los lotes completados quedan guardados. Ejecuta `python facet.py --tag-untagged` para procesar las fotos que aún no tienen etiquetas. Si estabas reemplazando las etiquetas existentes con `python tag_existing.py --force`, repite ese comando para volver a etiquetar todas las fotos con embeddings.

## Validación de la base de datos

| Comando | Descripción |
|---------|-------------|
| `python validate_db.py` | Valida la coherencia de la base de datos (interactivo) |
| `python validate_db.py --auto-fix` | Corrige automáticamente todos los problemas |
| `python validate_db.py --report-only` | Informa sin pedir confirmación |
| `python validate_db.py --db custom.db` | Valida una base de datos personalizada |

Comprueba: rangos de puntuación, métricas faciales, corrupción de BLOB, tamaños de embeddings, rostros huérfanos, filas cuya clave foránea apunta a una fila inexistente, valores atípicos estadísticos. La exportación de la base del visor rechaza una base con esas filas. Esta comprobación enumera cada una de esas filas y no borra ninguna; solo los rostros huérfanos, que también cubre la comprobación de rostros huérfanos, se eliminan con `--auto-fix`. La mayoría de esas tablas guardan valoraciones, comparaciones o álbumes, que una corrección de ruta puede volver a vincular y que un borrado perdería.

Tanto las reparaciones interactivas como `--auto-fix` toman el bloqueo de la biblioteca y vuelven a comprobar los problemas antes de escribir. El modo interactivo espera tu confirmación inicial antes de tomar el bloqueo. Una biblioteca ocupada termina con 75; un bloqueo inutilizable, con 1. `--report-only` y rechazar las reparaciones no necesitan el bloqueo de reparación. Por lo demás, `validate_db.py` termina con 0 solo cuando no se encontró nada accionable o se corrigió cada problema, con 3 cuando quedan problemas para una persona (solo informe, reparaciones rechazadas u omitidas, problemas sin solución), y con 2 cuando falló una reparación de `--auto-fix`. El código 1 sigue reservado para errores de ejecución. Tras un lote de reparaciones exitoso, se valida de nuevo manteniendo el bloqueo. Los nuevos resultados determinan el código 0 o 3, incluidos los problemas revelados por una reparación y los que otra reparación haya resuelto.

## Mantenimiento de la base de datos

| Comando | Descripción |
|---------|-------------|
| `python database.py` | Inicializa o actualiza el esquema y construye los índices que falten (ver nota) |
| `python database.py --info` | Muestra información del esquema |
| `python database.py --migrate-tags` | Configuración única de la tabla de búsqueda de etiquetas (filtros de etiquetas 10-50x más rápidos) |
| `python database.py --rebuild-fts` | Reconstruye el índice de búsqueda de texto completo a partir de leyendas y etiquetas |
| `python database.py --populate-vec` | Rellena la tabla de búsqueda vectorial sqlite-vec a partir de los embeddings |
| `python database.py --refresh-stats` | Actualiza la caché de estadísticas |
| `python database.py --compact-config` | Elimina de `scoring_config.json` todo valor igual al predeterminado distribuido (toma antes una copia de seguridad en `0600`) |
| `python database.py --stats-info` | Muestra el estado y la antigüedad de la caché |
| `python database.py --vacuum` | Recupera espacio y desfragmenta. Necesita espacio libre en la unidad de la base de datos: unas 2,2 veces el tamaño de los datos |
| `python database.py --analyze` | Actualiza las estadísticas del planificador de consultas |
| `python database.py --optimize` | Ejecuta VACUUM y ANALYZE (mismo espacio libre que `--vacuum`) |
| `python database.py --backup` | Escribe una instantánea con marca de tiempo y segura para WAL (conserva `--keep N`, 3 por defecto) |
| `python database.py --export-viewer-db` | Exporta una base de datos ligera para el visor (sin BLOB, miniaturas más pequeñas; incremental) |
| `python database.py --export-viewer-db --force-export` | Fuerza una reexportación completa |
| `python database.py --shrink-face-thumbnails` | Reduce los recortes de rostro que los escaneos antiguos ampliaron (`--dry-run` los cuenta antes) |
| `python database.py --cleanup-orphaned-persons` | Elimina las personas sin rostros |
| `python database.py --cleanup-missing-photos` | Marca como desaparecidas las fotos que ya no están en disco: salen de la galería y de los recuentos, pero sus filas y decisiones se conservan para My Taste |
| `python database.py --cleanup-missing-photos --purge` | Elimina esas fotos en su lugar, con sus etiquetas, rostros, decisiones y entradas de álbum |
| `python database.py --cleanup-missing-photos --dry-run` | Lista los archivos ausentes sin cambiar nada |
| `python database.py --cleanup-missing-photos --force` | Continúa aunque todas las fotos parezcan ausentes (ver advertencia) |
| `python database.py --relink-photos` | Actualiza las rutas de las fotos que has movido tú mismo (vista previa por defecto). Ver [Volver a vincular fotos movidas](#volver-a-vincular-fotos-movidas) |
| `python database.py --migrate-storage-fs` | Mueve las miniaturas y los embeddings de la base de datos al sistema de archivos |
| `python database.py --migrate-storage-db` | Mueve las miniaturas y los embeddings del sistema de archivos de vuelta a la base de datos |
| `python database.py --add-user alice --role admin` | Añade un usuario (solicita la contraseña) |
| `python database.py --add-user alice --role user --display-name "Alice"` | Añade un usuario con nombre para mostrar |
| `python database.py --migrate-user-preferences --user alice` | Copia las valoraciones de photos a user_preferences (termina con 1 cuando falta la tabla `user_preferences`) |

Elige un solo comando principal de `database.py` por invocación; los comandos en conflicto y los modificadores huérfanos salen con código 2 antes de la inicialización o de las comprobaciones de bloqueo. `--dry-run` pertenece a `--cleanup-missing-photos` y `--shrink-face-thumbnails`, `--force` y `--purge` a `--cleanup-missing-photos`, `--force-export` a `--export-viewer-db`, `--role` / `--display-name` a `--add-user`, `--user` a `--migrate-user-preferences` y `--keep` a `--backup`. Escribe completos los nombres de las opciones. Sin comando principal, se sigue ejecutando la inicialización normal del esquema.

Las copias de seguridad tratan `--db` como una ruta literal del sistema de archivos, incluidos los espacios, Unicode y los caracteres reservados en las URI como `#`, `?` y `%`, cuando el sistema operativo los admite. La actualización de la antigua tabla de comparaciones es transaccional: una reconstrucción fallida o interrumpida conserva los votos originales. Si la inicialización informa de una tabla de recuperación `comparisons_new` ya existente, detén el visor, haz una copia de seguridad y revisa las dos tablas de comparaciones antes de la recuperación; la inicialización las conserva a propósito en lugar de borrar votos quizá recuperables.

**`python database.py`** también construye los índices de la galería que falten (ver [VIEWER.md](VIEWER.md#índices-de-la-galería-y-caché-de-recuentos)). En una biblioteca grande, ejecútalo una vez antes de iniciar el visor; puede tardar cerca de un minuto. De lo contrario, el visor los construye en segundo plano y rechaza los guardados mientras tanto.

**`--backup`** publica una instantánea completada con un nombre único con marca de tiempo antes de rotar las instantáneas antiguas. Las ejecuciones en el mismo segundo conservan instantáneas separadas; una copia fallida deja intactas las copias anteriores. El sistema de archivos de destino debe admitir enlaces duros. La instantánea nueva siempre cuenta como una de las copias conservadas. Las escrituras simultáneas pueden dejar copias adicionales temporalmente, hasta la siguiente copia de seguridad. Los archivos `-wal` y `-shm` de una copia que ya no existe se eliminan. Una copia con un nombre elegido por ti nunca se elimina. Una copia de seguridad cuyo proceso se cerró a la fuerza deja una carpeta oculta `.<database>.backup-<time>.pending-<id>`, que puede ocupar tanto como la biblioteca; la siguiente copia la elimina, y nunca la carpeta de una copia que sigue en marcha en el mismo sistema. No hagas a la vez una copia de la misma biblioteca desde Windows y desde WSL2, ni desde dos ordenadores: una de las dos puede fallar. Una carpeta dejada por una versión anterior de Facet solo se nombra en la salida: bórrala cuando no haya ninguna copia en marcha. Si no hay espacio libre suficiente, el comando indica cuánto se necesita y cuánto hay libre, y no copia nada. Después de una copia muestra cuánto ocupan todas juntas; `--keep N` fija cuántas se conservan.

**`--export-viewer-db`** conserva durante la sincronización incremental estas ediciones hechas en el visor: valoraciones, favoritos, decisiones de conservar o rechazar, álbumes, pilas, tags manuales, marcas de caras y objetos dibujadas a mano, ubicaciones y fechas puestas a mano y lugares privados. Sobrescribe lo siguiente con la base de datos de puntuación, así que cámbialo allí: personas (nombres, personas ocultas, fusiones, de quién es una cara detectada), leyendas que la base de datos de puntuación también tiene, categorías puestas a mano, fotos conservadas en **Limpieza de basura** y qué grupos de selección están revisados. Una exportación incremental suele olvidar las fusiones rechazadas en el visor y no copia las rechazadas en la base de datos de puntuación. Los enlaces entre una foto y las fotos con las que se creó solo se añaden: uno quitado en la base de datos de puntuación sigue en el visor. Una foto marcada como en la papelera, movida o desaparecida en cualquiera de los dos lados sigue oculta en el visor. Las exportaciones completas omiten los lugares guardados/recientes del origen. Consulta [finalización de la exportación y reintento](DEPLOYMENT.md#exportar-una-base-de-datos-ligera) para la publicación, las actualizaciones de esquema y la recuperación tras un error. La exportación copia el estado del archivo y su fecha. El destino del traslado y quien lo realizó se conservan en el origen. Las exportaciones incrementales mantienen las marcas del visor. Una marca del origen sigue el estado de la base de escaneo. Si un escaneo o una revinculación recupera el archivo allí, la siguiente exportación incremental elimina su marca en el visor. Las marcas realizadas en el visor se conservan.

**`--shrink-face-thumbnails`** convierte los recortes de rostro ya guardados, sin las fotos originales. Un recorte ampliado recupera su tamaño de origen, calculado a partir del recuadro guardado; se vuelve a codificar con `face_thumbnail_quality`, igual que las miniaturas de persona. Un rostro manual, o un recorte cuya forma no coincide con su recuadro, conserva su tamaño en píxeles. Un recorte nunca se sustituye por uno mayor, y los recuadros, puntos de referencia y datos de reconocimiento no se tocan. El recorte no guarda su margen, así que se toma 0.3, o `crop_padding` si es mayor: si hay recortes creados con un `crop_padding` mayor que el actual (por ejemplo 0.5), vuelva a poner ese valor antes de ejecutar esto, o quedarán más pequeños que su origen (el 80 % con 0.5 frente a 0.3). `--dry-run` indica cuántos recortes cambiarían y el espacio ahorrado. El trabajo se guarda por lotes: se puede interrumpir y relanzar, y una segunda ejecución no cambia nada. El visor puede seguir abierto. Ejecute después `--vacuum` para devolver el espacio al disco; necesita libre, en la unidad de la base de datos, unas 2,2 veces el tamaño de los datos. Antes de empezar, el registro nombra la copia más reciente hecha con `--backup` junto a la base de datos, o dice que no hay ninguna.

**`--migrate-tags`** hace falta una sola vez. Después, los escaneos, `--recompute-tags`, `--recompute-tags-vlm` y `tag_existing.py` mantienen la tabla al día. Mientras no esté rellena, los filtros de etiquetas usan una búsqueda `LIKE` más lenta.

**`--cleanup-missing-photos`** omite las fotos ya registradas como en la papelera, movidas o desaparecidas; un escaneo o una revinculación que vuelva a encontrar el archivo quita la marca. Con `--purge` también borra el índice vectorial y reinicia los contadores de comparaciones del reentrenamiento automático. El estado de la biblioteca, como los modelos entrenados, el estado de sincronización con Immich y la instantánea de percentiles, se conserva.

> **Advertencia:** sin `--force`, `--cleanup-missing-photos` se detiene cuando todas las fotos parecen ausentes, lo que suele significar que un volumen está desmontado. Comprueba el montaje antes de añadir `--force`.

**Consejo de rendimiento:** para bases de datos grandes (50k+ fotos), ejecuta `--migrate-tags`, `--rebuild-fts` y `--populate-vec` una vez, y luego `--optimize` de vez en cuando.

## Galería web

| Comando | Descripción |
|---------|-------------|
| `python viewer.py` | Inicia el servidor en http://localhost:5000 (API + SPA de Angular) |
| `python viewer.py --port 5001` | Vincula a un puerto diferente (o define la variable de entorno `PORT`; por defecto 5000) |
| `python viewer.py --host 127.0.0.1` | Vincula a una interfaz específica (por defecto `0.0.0.0`) |
| `python viewer.py --workers 4` | Sirve desde N procesos (por defecto 1) |
| `python viewer.py --reload` | Para desarrolladores: reinicia el servidor cuando cambia un archivo `.py`. Comprueba sin parar todos los archivos `.py` de la carpeta de Facet, lo que puede ocupar un núcleo del procesador. No se combina con `--workers` |
| `python viewer.py --production` | Lo mismo que `python viewer.py`; se acepta para los archivos de servicio existentes |

## Descarte desde la terminal

Descarte automático sin interfaz: la versión de terminal del [descarte automático](VIEWER.md#descarte-automático) de la galería. Los rechazos se escriben en la base de datos. Los originales nunca se mueven ni se eliminan; `--copy-keepers` copia las fotos conservadas a una carpeta.

| Comando | Descripción |
|---------|-------------|
| `python facet.py --auto-cull [PATH]` | Descarta las fotos que ya están en la base de datos bajo `PATH` (carpeta o archivo; sin argumento o `all` = toda la biblioteca). **Simulación por defecto** |
| `python facet.py /path --auto-cull` | Escanea `/path` y luego descarta las fotos que contiene |
| `--apply` | Escribe el descarte: rechazos, marcas de grupos revisados y pares de comparación `source='culling'` |
| `--copy-keepers DIR` | Copia en `DIR` cada foto no rechazada del ámbito, con sus acompañantes RAW / `.xmp` / `.acr` / `.dtdata` del mismo nombre |
| `--cull-strictness N` | Presupuesto de fotos conservadas de 0 a 100; más alto conserva menos por grupo (por defecto: `auto_cull.default_strictness`) |
| `--cull-min-keep N` | Mínimo de fotos conservadas por grupo (por defecto `1`) |
| `--cull-reconsider-existing` | Vuelve a evaluar fotos ya puntuadas, favoritas, conservadas o rechazadas (se preservan por defecto). |
| `--cull-group-by {all,burst,similar,scene}` | Qué grupos descartar (por defecto `all`) |
| `--cull-min-score X` | Rechaza también las fotos sueltas cuya puntuación agregada sea inferior a `X` |
| `--cull-trim-brackets` | Rechaza también los fotogramas redundantes de los bracketings de exposición (el `trim_brackets` del visor) |
| `--user NAME` | De quién se usan las valoraciones y los rechazos; **obligatorio** en una instalación multiusuario |

- **Simulación por defecto.** Sin `--apply` no se escribe nada y la carpeta de `--copy-keepers` no se crea. El resumen lista `groups`, `kept`, `rejected_by_groups`, `rejected_by_score`, `spanning_skipped` y, con `--copy-keepers`, `keepers`, `copied`, `already_present`, `skipped`, `errors` (`would_reject_*` / `would_copy` en simulación). `--dry-run` se rechaza. Si un modelo de conservación entrenado necesita corregir sus pesos, cargarlo aún puede reescribir `scoring_config.json`.
- **Escanear y luego descartar** siempre escanea de verdad; el descarte solo se ejecuta si el escaneo terminó. No se puede combinar con `--auto-cull PATH`, `--resume`, `--retry-failed` ni `--watch`.
- **Reglas.** Las mismas que el [descarte automático del visor](VIEWER.md#descarte-automático): cada grupo conserva su mejor foto más todas las que caigan dentro del margen de rigor, con un mínimo de `--cull-min-keep`. Los bracketings, panorámicas y panorámicas HDR se conservan enteros. `--apply` marca las fotos conservadas como **Conservar** y registra pares de comparación como lo hace `POST /api/culling/auto`; no se rellena ningún álbum de Destacadas.
- **Configuración.** Los ajustes [`auto_cull`](CONFIGURATION.md#descarte-automático), `burst_scoring` y `similarity_groups` proceden de la configuración del **servidor** (`FACET_CONFIG` o la ruta por defecto), no de `--config`. Si ambas discrepan sobre el modo multiusuario, termina con código 1.
- **Ámbito.** Compara rutas reales locales, así que las filas guardadas antes de definir un `path_mapping` no se pueden limitar por carpeta: usa `all` o vuelve a escanear. Una ráfaga, un bracketing o una panorámica parcialmente fuera del ámbito se omite entera (`spanning_skipped`). Los grupos de similares y de escenas se calculan dentro del ámbito.
- **`--cull-min-score`** (solo CLI) nunca rechaza fotogramas de bracketing o panorámica, fotos sin puntuación, favoritas, con valoración o marcadas como **Conservar**, ni fotos que un descarte anterior ya juzgó, así que una segunda ejecución no rechaza nada nuevo. Siempre salva a los miembros de una ráfaga. Salva a los miembros de un grupo de similares cuando el agrupamiento los encontró (lee las `similarity_groups.max_photos` fotos más recientes del ámbito, `10000` por defecto, y divide un grupo mayor que `similarity_groups.max_group_size`, `50` por defecto, en partes con un umbral más estricto, cada una descartada como un grupo propio, así que una escena larga ya no escapa al descarte). Salva a los miembros de un grupo de escena solo con `--cull-group-by scene`.
- **Copia.** Las fotos rechazadas y sus acompañantes nunca se copian. Los archivos con el mismo nombre de carpetas distintas reciben el sufijo `_1`; una nueva ejecución omite una foto si ella y todos sus acompañantes ya están allí sin cambios (`already_present`); si alguno ha cambiado, se copian todos de nuevo con otro número. `DIR` no puede ser, contener ni estar dentro del ámbito, de la biblioteca ni de ninguna carpeta que Facet haya escaneado (código 1, también se comprueba en simulación). Los archivos deben estar dentro de la lista de carpetas de escaneo permitidas (`users.*.directories` / `viewer.scan_directories`); si por ello se omite toda foto, el comando termina con código 3.
- **Usuarios.** En una instalación multiusuario `--user` es obligatorio (código 1 sin él o con un usuario desconocido). En una instalación de un solo usuario `--user` se ignora con una advertencia, y el comando ve todas las fotos aunque haya una contraseña del visor. `--apply` toma el bloqueo de la biblioteca; una simulación no.
- **Errores de uso (código 2).** `--apply`, `--copy-keepers` o cualquier `--cull-*` sin `--auto-cull`; `--dry-run`, `--resume`, `--retry-failed` o `--watch` con `--auto-cull`; `--auto-cull PATH` con carpetas posicionales; rigor fuera de 0–100; `--cull-min-keep` menor que 1. `--apply` debe escribirse completo (ya no abrevia `--apply-recommendations`).
- **Códigos de salida.** `0` éxito (incluida una simulación o cero grupos); `1` fallo de requisito previo, configuración o base de datos; `2` error de uso; `75` el bloqueo de la biblioteca lo tiene otro trabajo; `3` el descarte funcionó pero la copia tuvo errores o no copió nada (una simulación en la que se omitiría toda foto conservada también termina con `3`).
- **Reentrenamiento.** No se ejecuta dentro de la CLI. El contador de comparaciones persiste, y el reentrenamiento se ejecuta en la siguiente acción del visor o con un comando `--train-*`. La primera ejecución puede crear `.facet_secret`.

## Flujos de trabajo habituales

### Configuración inicial
```bash
python facet.py /path/to/photos     # Puntúa todas las fotos (multipaso automático)
python facet.py --cluster-faces-incremental # Agrupa rostros
python database.py --migrate-tags    # Habilita consultas rápidas de etiquetas
python viewer.py                    # Ver resultados
```

### Tras cambios de configuración
```bash
python facet.py --recompute-average                # Actualiza todas las puntuaciones con los nuevos pesos
python facet.py --recompute-category portrait      # Actualiza solo una categoría (más rápido)
```

### Configuración del reconocimiento facial
```bash
python facet.py /path               # Extrae rostros durante el escaneo
python facet.py --cluster-faces-incremental     # Agrupa en personas
python facet.py --suggest-person-merges         # Encuentra duplicados
# Usa /persons en el visor para fusionar/renombrar
```

### Descartar una sesión desde la terminal
```bash
python facet.py --auto-cull /photos/wedding                     # Vista previa del plan, no se escribe nada
python facet.py --auto-cull /photos/wedding --apply \
    --copy-keepers ~/wedding-keepers                             # Rechaza y luego copia las fotos conservadas
python facet.py /photos/new-shoot --auto-cull --apply --cull-min-score 5   # Escanea y luego descarta
```

### Configuración multiusuario
```bash
# Añade usuarios (solicita la contraseña)
python database.py --add-user alice --role superadmin --display-name "Alice"
python database.py --add-user bob --role user --display-name "Bob"
# Edita scoring_config.json para definir directories y shared_directories
# Migra las valoraciones existentes a un usuario
python database.py --migrate-user-preferences --user alice
```

### Cambiar el modelo de etiquetado
```bash
# Edita scoring_config.json: "tagging": {"model": "clip"}
python facet.py --recompute-tags     # Vuelve a etiquetar con el nuevo modelo
```

### Cambiar el perfil de VRAM
```bash
# Edita scoring_config.json: "vram_profile": "auto"
# O usa uno específico: "vram_profile": "8gb"
python facet.py --compute-recommendations  # Comprueba las distribuciones
python facet.py --recompute-average        # Aplica los nuevos pesos
```

## Volver a vincular fotos movidas

Tras mover los archivos tú mismo, `python database.py --relink-photos` previsualiza las asignaciones de ruta antigua → nueva y conserva los datos de cada foto en la base. La vista previa es el modo predeterminado.

- **Aplicar** requiere el ID del plan guardado y `--acknowledge-unverified-identity`, porque Facet no puede demostrar que el archivo nuevo sea el original. Detén los visores y escáneres y revisa antes el plan.
- **Se rechazan:** rutas fuera de tus raíces configuradas o de la visibilidad de usuarios, copias, nombres ambiguos, planes obsoletos y asignaciones de rutas.
- **Los acompañantes** deben indicarse explícitamente; los tipos incluyen `sidecar_facet` para `photo.ext.facet.xmp`. Los rectángulos manuales requieren revisión en el editor. El estado de Immich no cambia.
- **Los planes** se guardan de forma privada (0600 en POSIX).
- **Montajes:** una carpeta legible no demuestra que el volumen esté montado, así que `source_mount_status` sigue en `not_verified`. Confirma que el original se movió y no está sin conexión.
- **Códigos de salida:** 75 significa que otro trabajo tiene el bloqueo de la biblioteca; 1 significa que el bloqueo es inutilizable. La vista previa no toma el bloqueo.

Consulta [Volver a vincular una foto ausente](RELINK.md) para el contrato completo y ejemplos.
