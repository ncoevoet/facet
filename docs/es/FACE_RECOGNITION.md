# Reconocimiento facial

> 🌐 [English](../FACE_RECOGNITION.md) · [Français](../fr/FACE_RECOGNITION.md) · [Deutsch](../de/FACE_RECOGNITION.md) · [Italiano](../it/FACE_RECOGNITION.md) · **Español** · [Português](../pt/FACE_RECOGNITION.md) · [简体中文](../zh/FACE_RECOGNITION.md)

Facet usa InsightFace para la detección de rostros y HDBSCAN para agrupar los rostros en personas.

## Visión general

1. **Detección** - El modelo buffalo_l de InsightFace detecta rostros y extrae embeddings de 512 dimensiones
2. **Agrupamiento** - HDBSCAN agrupa los embeddings similares en clústeres de personas
3. **Gestión** - Visor web para fusionar, renombrar y organizar personas

## Flujo de trabajo completo

### Paso 1: Extraer rostros

Durante el escaneo de fotos, los rostros se extraen automáticamente:

```bash
python facet.py /path/to/photos
```

Para fotos existentes sin rostros:

```bash
python facet.py --extract-faces-gpu-incremental  # Solo fotos nuevas
python facet.py --extract-faces-gpu-force        # Todas las fotos (sustituye los rostros foto a foto)
```

### Paso 2: Agrupar rostros

Agrupa rostros similares en personas:

```bash
python facet.py --cluster-faces-incremental  # Conserva las personas existentes
```

**Modos de agrupamiento:**

| Comando | Comportamiento |
|---------|----------|
| `--cluster-faces-incremental` | Conserva las personas existentes, reagrupa todos los rostros y asocia los grupos a esas personas |
| `--cluster-faces-incremental-named` | Conserva solo las personas con nombre y las que tienen un rostro añadido manualmente |
| `--cluster-faces-force` | Elimina todas las personas salvo las que tienen un rostro añadido manualmente, reagrupa por completo |

### Paso 3: Revisar y fusionar

Encuentra clústeres de personas duplicados:

```bash
python facet.py --suggest-person-merges
python facet.py --suggest-person-merges --merge-threshold 0.7  # Más estricto
```

Esto abre en el navegador la página de sugerencias de fusión.

### Paso 4: Gestión en el visor

El trabajo restante ocurre en el visor web, siguiendo el flujo **Extraer → Agrupar → Fusionar → Gestionar**:

- **Fusiona** los clústeres duplicados en la página de sugerencias de fusión.
- **Gestiona** las personas (fusionar, fusión por lotes, dividir, ocultar, renombrar, eliminar) en la página de gestión de personas.

Consulta [Integración con la galería](#integración-con-la-galería) para la referencia completa de la interfaz.

## Configuración

### Detección de rostros

```json
{
  "face_detection": {
    "min_confidence_percent": 65,
    "min_face_size": 20,
    "blink_ear_threshold": 0.28
  }
}
```

| Ajuste | Por defecto | Descripción |
|---------|---------|-------------|
| `min_confidence_percent` | `65` | Confianza mínima de detección |
| `min_face_size` | `20` | Tamaño mínimo del rostro en píxeles (solo InsightFace, ver nota) |
| `blink_ear_threshold` | `0.28` | Relación de aspecto del ojo (EAR) para la detección de parpadeos |

En modo comercial, el detector YuNet usa valores fijos (0.7 de confianza, 30 px) e ignora `min_confidence_percent` y `min_face_size`.

**Rostros que llenan el encuadre.** La búsqueda normal no ve un rostro más largo que unos dos tercios del lado largo de la foto. Cuando deja una foto sin rostro, Facet busca otra vez en una copia pequeña de la foto, con los mismos límites, también en modo comercial. Una foto que ya tiene un rostro conserva el resultado de la primera búsqueda. Los nuevos escaneos lo hacen solos. Para las fotos escaneadas con la versión 1.34.0 o anterior, primero escanea la carpeta como siempre: de una foto que nunca se escaneó, el primer comando de abajo solo guarda los rostros, y los escaneos posteriores la omiten. Después ejecuta:

```bash
python facet.py /path/to/photos --pass faces --force
python facet.py --recompute-average
python facet.py --cluster-faces-incremental
```

El primer comando vuelve a leer todas las fotos de la carpeta y busca rostros en todas; un rostro que se vuelve a encontrar conserva su nombre. También actualiza el indicador de silueta. El segundo actualiza las categorías y las puntuaciones, y el tercero agrupa los rostros nuevos. `--extract-faces-gpu-incremental` también encuentra estos rostros, pero no cambia el número de rostros de la foto, su categoría ni su puntuación.

### Agrupamiento de rostros

```json
{
  "face_clustering": {
    "enabled": true,
    "min_faces_per_person": 2,
    "min_samples": 2,
    "clustering_algorithm": "best",
    "leaf_size": 40,
    "use_gpu": "auto",
    "thresholds_by_model": {
      "arcface_buffalo_l": { "auto_merge_distance_percent": 15, "merge_threshold": 0.6 },
      "sface": { "auto_merge_distance_percent": 27.5, "merge_threshold": 0.65 }
    }
  }
}
```

| Ajuste | Por defecto | Descripción |
|---------|---------|-------------|
| `min_faces_per_person` | `2` | Mínimo de fotos para crear una persona |
| `min_samples` | `2` | Parámetro min_samples de HDBSCAN |
| `thresholds_by_model` | ver JSON | Por modelo: `auto_merge_distance_percent` y `merge_threshold` (ArcFace `15` / `0.6`, SFace `27.5` / `0.65`) |
| `use_gpu` | `"auto"` | Modo de GPU: `auto`, `always`, `never` |

### Procesamiento de rostros

```json
{
  "face_processing": {
    "crop_padding": 0.3,
    "use_db_thumbnails": true,
    "face_thumbnail_size": 640,
    "face_thumbnail_quality": 80,
    "extract_workers": 2,
    "extract_batch_size": 16,
    "refill_workers": 4,
    "refill_batch_size": 100
  }
}
```

## Algoritmos de agrupamiento

`clustering_algorithm` define cómo agrupa la CPU los rostros. Conserva el valor predeterminado, `best`:

| Algoritmo | Personas | Cómo funciona |
|---|---|---|
| `best` | Exactas | Compara muchos rostros a la vez, en todos los núcleos de la CPU |
| `prims_kdtree`, `prims_balltree` | Las mismas que `best` | Un par de rostros cada vez, en un solo núcleo: mucho más lento |
| `boruvka_balltree`, `boruvka_kdtree` | Pueden diferir de `best` | Una búsqueda aproximada |

**Cuánto tarda:** en un procesador de escritorio de 6 núcleos (Ryzen 5 7600X), `best` agrupó los 145 791 rostros de una biblioteca real en unos 8 minutos y 20 000 de ellos en unos 15 segundos. El doble de rostros tarda hasta cuatro veces más. `prims_kdtree` tardó unos 3,5 minutos con esos mismos 20 000 y necesitaría horas para 145 791. Si `best` falla, por ejemplo por falta de memoria, se registra una advertencia y continúa el método más lento de `prims_kdtree`.

## Agrupamiento por GPU (cuML)

Facet agrupa los rostros en el procesador, también en sus imágenes Docker, que no contienen cuML. Si instalas RAPIDS cuML por tu cuenta (GPU NVIDIA, conda), Facet lo usa para este paso. No se ha medido si es más rápido que el procesador.

### Instalación

```bash
# Conda
conda install -c rapidsai -c conda-forge -c nvidia cuml cuda-version=12.0

# Pip
pip install --extra-index-url https://pypi.nvidia.com/ "cuml-cu12"
```

### Configuración

```json
{
  "face_clustering": {
    "use_gpu": "auto"
  }
}
```

| Modo | Comportamiento |
|------|----------|
| `"auto"` | Usa la GPU si cuML está disponible, recurre a la CPU si no |
| `"always"` | Intenta la GPU, avisa y recurre a la CPU si no está disponible |
| `"never"` | Usa siempre la CPU |

**Nota:** cuML usa su propia implementación de HDBSCAN. Los parámetros `algorithm` y `leaf_size` solo se aplican al agrupamiento en CPU.

### La GPU y la CPU no producen clústeres idénticos

Con los mismos rostros y parámetros, cuML genera algo más de clústeres, y más pequeños, que el agrupamiento en CPU (aproximadamente 1.1–1.2 veces más). Quién se agrupa con quién se mantiene más o menos igual, pero el *número* de clústeres difiere entre una ejecución en GPU y otra en CPU. Por eso, la primera ejecución en el procesador cambia algunos de los grupos que hizo cuML. Para conservar las personas que ya tienes, usa `--cluster-faces-incremental`; `--cluster-faces-incremental-named` elimina las que no tienen nombre y `--cluster-faces-force` las elimina todas. Ambos conservan a una persona que tenga un rostro añadido manualmente.

**cuML tampoco es determinista.** Dos ejecuciones en GPU con los mismos rostros dan recuentos de clústeres casi idénticos pero etiquetas distintas.

- **Los ID de persona no son reproducibles entre ejecuciones.** Pon nombre a las personas que te importan; las personas con nombre permanecen estables.
- **No compares dos ejecuciones de agrupamiento por etiqueta.** Compara en su lugar la pertenencia de los rostros.

El agrupamiento en CPU con un `algorithm` fijo es determinista para la misma entrada.

### Reagrupar y las personas ya nombradas

`--cluster-faces-incremental` conserva los registros de personas existentes, salvo uno sin nombre que se quede sin rostros; `--cluster-faces-incremental-named` conserva solo los que tienen nombre; `--cluster-faces-force` no conserva ninguno. Todos los modos conservan a una persona que tenga un rostro añadido manualmente. Los tres recalculan la persona de cada rostro, salvo los añadidos manualmente.

- **Sin novedades, nada que hacer.** `--cluster-faces-incremental` y `--cluster-faces-incremental-named` terminan de inmediato si la última ejecución completa usó el mismo comando y desde entonces no ha cambiado ningún rostro, persona, corrección o ajuste de agrupación. En ese caso solo crean las imágenes de personas que aún faltan. `--cluster-faces-force` siempre vuelve a agrupar todos los rostros.
- **Las interrupciones son seguras.** Los cambios se escriben de una sola vez al final; una ejecución detenida antes no cambia nada.
- **Ediciones en el visor durante una ejecución.** Un rostro que reasignas mientras la ejecución escribe sus resultados (los últimos segundos) conserva tu elección, y la ejecución registra cuántos omitió. Un guardado enviado en ese momento espera a la ejecución; si espera más de 5 s se rechaza con «library busy» y hay que repetirlo. Una edición hecha antes, mientras los rostros aún se están agrupando, se sobrescribe.

Un clúster reconstruido vuelve a una persona existente cuando se cumple una de estas condiciones:

1. su embedding medio está a menos de `merge_threshold` (por defecto 0.6 en coseno para ArcFace, 0.65 para SFace) del centroide almacenado de esa persona, **o**
2. al menos la mitad de sus rostros pertenecían a esa persona antes de la ejecución.

La regla 2 importa para las personas fotografiadas durante muchos años: sus rostros se dividen en subclústeres compactos que quedan lejos del único centroide promedio. Sin ella, la mayoría de los rostros de las personas con nombre no se les devolverían.

Como la regla 2 sigue la asignación anterior, un error previo se arrastra. Usa `--cluster-faces-force` para empezar desde cero. Cuando los rostros de un clúster se reparten a partes iguales entre dos personas, gana la persona que posee el rostro con el número más bajo de los asignados previamente.

## Detección de parpadeos

Usa la relación de aspecto del ojo (EAR) a partir de los 106 puntos de referencia de InsightFace.

### Cómo funciona

La EAR mide la relación entre la altura y la anchura del ojo. Cuando los ojos se cierran, la EAR cae por debajo del umbral.

### Configuración

```json
{
  "face_detection": {
    "blink_ear_threshold": 0.28
  }
}
```

Umbral más bajo = detección más estricta (más fotos marcadas como parpadeos).

### Recalcular tras cambiar el umbral

```bash
python facet.py --recompute-blinks
```

Solo procesa las fotos con rostros, no necesita GPU.

## Calidad facial OFIQ opcional (modo comercial)

En modo comercial, el modelo restringido de calidad facial no está disponible. Como reemplazo opcional, instala `python-ofiq` (los bindings de UNICEF sobre OFIQ del BSI, ISO/IEC 29794-5; MIT):

```bash
pip install python-ofiq
```

- Existen wheels solo para Linux x86-64 y macOS arm64 (en Windows, usa WSL2 o Docker). Funciona con numpy 2 y OpenCV 4.8+.
- En el primer uso, Facet descarga los modelos OFIQ (unos 400 MB, MIT/Apache-2.0, con SHA-256 fijado) en `pretrained_models/ofiq/`.
- La puntuación de OFIQ (0-100) se divide entre 10 y se almacena en `face_quality_iqa`. El valor de una foto es 0.7 x su peor rostro + 0.3 x la media.
- Sin `python-ofiq`, la columna permanece en NULL y su peso se reparte entre las demás métricas.

## Señales de expresión por rostro (ojos abiertos + sonrisa)

Cada rostro almacena dos puntuaciones 0-10, usadas por el panel de rostros de la selección y por las puntuaciones a nivel de foto: `eyes_open_score` (10 = muy abiertos, 0 = totalmente cerrados) y `smile_score` (5 = neutro, 10 = sonrisa amplia, 0 = ceño fruncido).

La puntuación de ojos abiertos de una foto es la más baja de sus rostros principales, los que miden al menos el 80 % de la altura del rostro más alto. Un escaneo la guarda y se usa para elegir la mejor foto de una ráfaga. Para fotos escaneadas antes, ejecuta `python facet.py --recompute-eyes-expression` y luego `python facet.py --recompute-burst`. Si ya has ejecutado la detección de duplicados, ejecuta también de nuevo `python facet.py --detect-duplicates`, que elige su mejor foto de la misma forma entre las copias a resolución completa. Si se escanearon sin MediaPipe, ejecuta primero `python facet.py --recompute-face-signals --force`: recalcula las puntuaciones de cada rostro a partir de los puntos de referencia almacenados y también sustituye las de MediaPipe.

Dos backends las producen en la misma escala:

1. **Geometría (siempre disponible).** Se calcula a partir de los 106 puntos de referencia
   de InsightFace almacenados: relación de aspecto del ojo para los ojos, elevación de las
   comisuras de la boca para la sonrisa.
   `--recompute-face-signals` puede rellenarlas sin GPU y sin leer imágenes.
2. **Blendshapes de MediaPipe (opcional).** Durante el escaneo y la extracción de rostros,
   cada recorte de rostro pasa por el MediaPipe Face Landmarker, cuyos blendshapes
   (`eyeBlink*`, `mouthSmile*`, `mouthFrown*`) se asignan a las mismas escalas.
   Lee mejor los ojos cerrados, las sonrisas sutiles y las cabezas giradas, así que su valor
   **reemplaza** al geométrico. Si falta MediaPipe o su modelo, o el recorte es demasiado
   pequeño, se conserva el valor geométrico. El registro del escaneo lo indica una vez: una línea de información cuando MediaPipe
   no está instalado, un aviso cuando está instalado pero no se carga.

### Instalar MediaPipe

MediaPipe es opcional, y la app para macOS no lo incluye.

Facet fija la versión 0.10.33 porque las wheels más nuevas (Windows, macOS y Linux) envían estadísticas de uso a Google y no se puede desactivar ([incidencia 6291 de MediaPipe](https://github.com/google-ai-edge/mediapipe/issues/6291)), así que no la actualices.

**Docker.** Toda imagen x86_64 publicada después de v1.33.1 incluye MediaPipe 0.10.33 con las bibliotecas GLES/EGL que necesita. No hay nada que instalar.

**Instalación nativa.** Instálalo **sin** su `opencv-contrib-python` incluido,
que chocaría con el `opencv-python` de Facet (ambos proporcionan `cv2`):

```bash
pip install mediapipe==0.10.33 --no-deps
pip install absl-py flatbuffers matplotlib
```

No ejecutes nunca un simple `pip install mediapipe`.

Donde 0.10.33 no tiene wheel (Windows o Linux en ARM, Mac con Intel), ejecuta en su lugar `pip uninstall mediapipe` y no instales matplotlib para él.

En Linux, MediaPipe necesita además las bibliotecas del sistema GLES y EGL. En Debian o Ubuntu:

```bash
sudo apt-get install libgles2 libegl1
```

Sin ellas la importación funciona pero el face landmarker falla con `libGLESv2.so.2: cannot open shared object file`, y Facet recurre a la geometría.

**Compruébalo.** Ejecuta `python facet.py --doctor` (Docker: `docker compose exec -u facet facet python facet.py --doctor`) y lee la línea `MediaPipe runtime`:

- `[OK]`: el face landmarker se carga. Si el paquete de modelo aún no se ha descargado, la línea dice que la biblioteca nativa se carga y que el paquete llega en la primera pasada de rostros.
- `[!!]`: MediaPipe está instalado pero no puede ejecutarse, o es más nuevo que la versión fijada 0.10.33 y por tanto no consta que esté libre del envío de estadísticas de uso. La línea dice cuál de los dos casos es y da la solución.
- info: MediaPipe no está instalado, o `face_detection.blendshapes.enabled` es `false` (una versión más nueva recibe `[!!]` de todos modos).

La línea `MediaPipe face_landmarker` junto a las licencias de los modelos solo comprueba la licencia. No carga nada.

### Paquete de modelo

El paquete `face_landmarker.task` (~3.6 MiB, Apache-2.0) se descarga en el primer uso
a `pretrained_models/face_landmarker.task`. Sin conexión, descárgalo desde
`https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task`
y colócalo allí. Si la descarga falla, Facet avisa una vez y usa la geometría.

### Configuración

```json
{
  "face_detection": {
    "blendshapes": {
      "enabled": true,
      "min_crop_size": 192,
      "blink_pose_gate_deg": null
    }
  }
}
```

- `enabled` (por defecto `true`): usa los blendshapes cuando MediaPipe y el modelo están
  disponibles. Pon `false` para forzar solo la geometría.
- `min_crop_size` (por defecto `192`): los rostros cuyo recorte con margen es menor que esto
  (px, lado más corto) usan la geometría en lugar de un recorte ampliado.
- `blink_pose_gate_deg` (por defecto `null` = desactivado): solo para el analizador del modo comercial (MediaPipe). Un rostro girado más de estos grados (|yaw| o |pitch|) no recibe veredicto de parpadeo ni puntuación de ojos abiertos / sonrisa, ya que una cabeza girada parece tener los ojos cerrados. Las pruebas no encontraron ningún umbral entre 20° y 45° que ayudara, así que se entrega desactivado; actívalo solo si tu biblioteca tiene muchos rostros muy girados. Debe ser un número positivo. Se aplica a las fotos recién escaneadas; los valores `is_blink` existentes cambian solo al reescanear.

### Recálculo

`--recompute-face-signals` usa solo los puntos de referencia almacenados: es **solo
geometría** y no ejecuta MediaPipe. Para refrescar las puntuaciones de MediaPipe,
vuelve a extraer los rostros con `--extract-faces-gpu-force`. Ambos cambian solo los rostros:
ejecuta después `--recompute-eyes-expression` para la puntuación de ojos abiertos de las propias fotos.

## Miniaturas de rostros

Las miniaturas se almacenan en la base de datos para mostrarlas rápidamente.

### Almacenamiento

- Se generan durante el escaneo a partir de las imágenes a resolución completa
- Se guardan en la columna `faces.face_thumbnail` como BLOB JPEG (~5-10KB cada una)
- El agrupamiento y el visor las usan en lugar de regenerarlas

### Regeneración

```bash
# Generar las miniaturas que faltan
python facet.py --refill-face-thumbnails-incremental

# Regenerar TODAS las miniaturas
python facet.py --refill-face-thumbnails-force
```

Ambos comandos usan procesamiento en paralelo para mayor velocidad. La extracción de rostros y la regeneración de miniaturas guardan sus resultados por lotes. Un error de escritura en la base de datos detiene el trabajo y revierte el lote que falló, mientras que los lotes ya confirmados permanecen en la biblioteca. Para reanudar, vuelve a ejecutar el mismo comando si era una extracción, o `--refill-face-thumbnails-incremental` si faltan miniaturas. `--refill-face-thumbnails-force` vuelve a empezar desde el principio; un rostro cuya foto no se puede leer conserva su miniatura actual. Un archivo RAW claramente más pequeño que al escanearlo, por ejemplo una copia a medias, cuenta como ilegible.

`--extract-faces-gpu-force` sustituye los rostros de una foto, en una sola transacción, únicamente después de que su nueva detección haya tenido éxito, también cuando no encuentra ningún rostro. Por eso una ejecución detenida deja cada foto con sus rostros antiguos o con los nuevos; al ejecutarlo de nuevo empieza por la primera foto. Una foto que no se puede leer o analizar (unidad desconectada, archivo dañado, un RAW cortado como se indica arriba, una decodificación totalmente negra) conserva sus rostros y se cuenta y se nombra al final de la ejecución. Las fotos que Facet ha enviado a la papelera o ha movido, o que están marcadas como desaparecidas, se omiten y conservan sus rostros.

## Esquema de la base de datos

### Tabla faces

| Columna | Tipo | Descripción |
|--------|------|-------------|
| `id` | INTEGER | Clave primaria |
| `photo_path` | TEXT | Clave externa a photos |
| `face_index` | INTEGER | Índice dentro de la foto |
| `embedding` | BLOB | Embedding facial de 512 dimensiones |
| `bbox_x1`, `bbox_y1`, `bbox_x2`, `bbox_y2` | INTEGER | Esquinas del cuadro delimitador |
| `confidence` | REAL | Confianza de la detección |
| `person_id` | INTEGER | Clave externa a persons |
| `face_thumbnail` | BLOB | Miniatura JPEG |
| `landmark_2d_106` | BLOB | 106 puntos de referencia (detección de parpadeos) |
| `embedding_model` | TEXT | Etiqueta del modelo de reconocimiento (por defecto `arcface_buffalo_l`) |

### Tabla persons

| Columna | Tipo | Descripción |
|--------|------|-------------|
| `id` | INTEGER | Clave primaria |
| `name` | TEXT | Nombre de la persona (NULL = agrupada automáticamente) |
| `representative_face_id` | INTEGER | Mejor rostro para el avatar |
| `face_count` | INTEGER | Número de rostros |
| `centroid` | BLOB | Embedding del centroide del clúster |
| `auto_clustered` | INTEGER | 1 si se generó automáticamente |
| `face_thumbnail` | BLOB | Miniatura del avatar de la persona |
| `is_hidden` | INTEGER | 1 = excluida de los filtros/sugerencias |

## Modos incremental vs. forzado

### Agrupamiento incremental

- Conserva las personas existentes, salvo las que no tienen nombre y se quedan sin rostros
- Agrupa de nuevo todos los rostros, salvo los añadidos a mano
- Asocia los clústeres nuevos con personas existentes por similitud de centroide
- Actualiza los centroides tras la fusión

**Úsalo cuando:** añades fotos nuevas a una colección existente

### Agrupamiento forzado

- Elimina todas las personas, también las que tienen nombre, salvo las que tienen un rostro añadido a mano
- Reagrupa por completo desde cero

**Úsalo cuando:** empiezas de nuevo o hay cambios importantes de algoritmo

### Agrupamiento incremental con nombre

- Conserva solo las personas con nombre o con un rostro añadido a mano
- Elimina las demás personas
- Agrupa de nuevo todos los rostros, salvo los añadidos a mano

**Úsalo cuando:** mantienes los nombres curados mientras refrescas los clústeres detectados automáticamente

## Integración con la galería

### Filtro de personas

- El desplegable muestra las personas con miniaturas de rostros
- Filtra la galería por persona

### Galería de persona

- Haz clic en una persona del desplegable para ver todas sus fotos
- Al hacer clic en una persona se aplica un filtro `person_id` en la galería (no hay una ruta dedicada por persona)

### Página de gestión de personas

Accede mediante el botón de la cabecera o `/persons`:

- **Vista de cuadrícula** - Todas las personas reconocidas
- **Fusionar** - Selecciona el origen, haz clic en el destino, confirma
- **Fusión por lotes** - Selecciona varias personas y fusiónalas en un único destino
- **Dividir** - Mueve los rostros seleccionados a una persona nueva
- **Ocultar** - Excluye un clúster de la lista, los filtros y las sugerencias de fusión
- **Eliminar** - Elimina el clúster de la persona
- **Renombrar** - Haz clic en el nombre para editarlo en línea

### Crear una persona

Puedes nombrar un rostro que el agrupador pasó por alto directamente desde la galería:

1. En una tarjeta de foto, abre las acciones de persona y elige un rostro sin asignar.
2. En el selector de persona, elige **Crear nueva persona** y escribe un nombre.
3. El rostro se vincula a la nueva persona (`auto_clustered = 0`).

Un rostro que ya pertenece a otra persona se mueve, y una persona que se queda sin
rostros se elimina. En modo multiusuario solo puedes vincular rostros de fotos de tus
propios directorios o de los compartidos. API: `POST /api/persons` (consulta [API.md](../API.md)).

### Por nombrar

La página de gestión de personas muestra los clústeres grandes sin nombre en una pestaña
**Por nombrar**, cada uno con un campo de nombre. Un clúster aparece allí cuando tiene al menos
`viewer.persons.needs_naming_min_faces` rostros (por defecto `5`).

Sin nombre significa sin nombre o con uno en blanco, venga el clúster del agrupamiento o de una división; las personas ocultas (ignoradas) quedan fuera. La pestaña solo aparece en modo edición, junto a **Con nombre**, que lista solo las personas con nombre, así cada persona aparece una vez; la página se abre en **Con nombre**.

### Página de sugerencias de fusión

Accede mediante `/merge-suggestions` o el botón "Merge Suggestions" en la página de gestión de personas:

- Muestra pares de personas cuyos rostros se parecen
- **Control deslizante de umbral** — límite de similitud (más bajo = más sugerencias)
- **Fusión con un clic** — fusiona un par sugerido
- **Fusión por lotes** — fusiona varias sugerencias a la vez. Se conserva la persona con nombre antes que la que no lo tiene; si no, la que tiene más rostros. Tras una fusión individual, los demás pares muestran la persona conservada. La fusión por lotes omite un par con una persona que ya no existe y muestra cuántos se omitieron

### Tarjetas de foto

- Se muestran pequeñas miniaturas de rostros (avatares) para las personas reconocidas
- Configurable mediante `viewer.face_thumbnails.output_size_px`

## Marcador del espacio de embeddings (seguridad del modelo de reconocimiento)

Cada rostro almacena en `embedding_model` el modelo de reconocimiento que lo produjo (por defecto `arcface_buffalo_l`, el modelo `buffalo_l` de InsightFace / ArcFace `w600k_r50`). Los embeddings de modelos distintos no se pueden comparar, así que el agrupamiento usa solo los rostros del modelo **activo**. Una etiqueta `NULL` cuenta como ArcFace. Si hay rostros de otro modelo, Facet los excluye y registra una advertencia.

### Cambiar el modelo de reconocimiento (p. ej. AdaFace) — plan diferido

AdaFace (mejor agrupamiento de rostros borrosos o espontáneos) **aún no está implementado**. Adoptarlo exigiría una reextracción y un reagrupamiento completos (`--extract-faces-gpu-force` y luego `--cluster-faces-force`), porque los embeddings de ArcFace y de AdaFace no son comparables.

### Bibliotecas mixtas, reextracción y valores desconocidos

- **Bibliotecas mixtas.** Una biblioteca puede contener a la vez rostros de ArcFace (512-d) y de SFace (128-d). El agrupamiento, las sugerencias de fusión, la búsqueda de personas similares y los centroides usan cada uno un solo modelo a la vez (`persons.centroid_model` lo registra).
  - Los modos incremental y solo-con-nombre dejan intactos los rostros y personas del otro modelo.
  - `--cluster-faces-force` borra todas las asignaciones de rostros y elimina todas las personas, también las que tienen nombre, sea cual sea el modelo. Solo se quedan los rostros añadidos a mano y sus personas.
  - Para llevar una biblioteca al modelo activo, ejecuta `--extract-faces-gpu-force` (extractor permisivo en modo comercial; las personas con nombre se conservan) y luego `--cluster-faces-incremental`.
- **Advertencias.** Un escaneo avisa cuando los rostros almacenados usan un modelo distinto del activo, y `--doctor` también lo informa. En modo comercial, `--doctor` enumera lo que un escaneo realmente carga (YuNet, SFace, Q-ReAlign, más OFIQ cuando `python-ofiq` está instalado). En CUDA, un escaneo avisa una vez cuando InsightFace se ejecuta en la CPU; consulta la sección ONNX Runtime de `--doctor` e [Instalación › ONNX Runtime para la detección de rostros](INSTALLATION.md#onnx-runtime-para-la-detección-de-rostros).
- **Las personas con nombre sobreviven a la reextracción.** `--extract-faces-gpu-force` devuelve cada rostro redetectado a la persona con nombre cuyo cuadro de rostro antiguo se solapa con él (IoU >= 0.5, uno a uno). Los rostros sin correspondencia esperan a la siguiente ejecución de agrupamiento. La asignación se traslada en la misma transacción que los rostros, así que una ejecución detenida no pierde ninguna. Reescanear una foto conserva sus personas con nombre del mismo modo. Si la imagen de una foto se editó o se reemplazó (el archivo tiene otro tamaño que el guardado y muestra otra cosa), ambos comparan los propios rostros en lugar de su posición, y un rostro sin una coincidencia clara espera a la siguiente ejecución de agrupamiento. Las sugerencias que rechazaste en **Revisar coincidencias** (**No es** *nombre*) y la foto que elegiste para una persona pasan al nuevo rostro con las mismas reglas; sin coincidencia, se descartan. Tras un cambio del modelo de rostros, un grupo sin nombre no conserva su foto, aunque se vuelva a encontrar su rostro.
- **Desconocido no es cero.** Sin MediaPipe, el analizador permisivo no puede medir los ojos, la sonrisa ni los parpadeos, así que se almacenan como NULL; los filtros y penalizaciones de parpadeo tratan NULL como «no es un parpadeo». Si falla el paso de rostros de una foto, `face_count`, `face_ratio` e `is_group_portrait` quedan en NULL y se conservan sus rostros almacenados, sin su posición en la imagen si esta se editó o se reemplazó; puntúa como si no tuviera rostro hasta que se reescanee.

## Resolución de problemas

| Problema | Solución |
|-------|----------|
| El agrupamiento tarda horas | Pon `clustering_algorithm` en `best` (el valor predeterminado) |
| Demasiados clústeres pequeños | Aumenta `min_faces_per_person` |
| Los rostros no se agrupan | Reduce `merge_threshold` |
| El agrupamiento por GPU falla | Comprueba la instalación de cuML, usa `"never"` para forzar la CPU |
| Faltan miniaturas | Ejecuta `--refill-face-thumbnails-incremental` |
| Detección de parpadeos incorrecta | Ajusta `blink_ear_threshold`, ejecuta `--recompute-blinks` |
| Advertencia "Excluded N faces from non-active embedding space" | Un cambio del modelo de reconocimiento dejó embeddings mezclados — ejecuta `--extract-faces-gpu-force` y luego `--cluster-faces-incremental` |
