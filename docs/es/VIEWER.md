# Visor web

> 🌐 [English](../VIEWER.md) · [Français](../fr/VIEWER.md) · [Deutsch](../de/VIEWER.md) · [Italiano](../it/VIEWER.md) · **Español** · [Português](../pt/VIEWER.md) · [简体中文](../zh/VIEWER.md)

El visor es una aplicación web FastAPI + Angular para explorar, filtrar, descartar y gestionar tus fotos.

En escritorio (desde 1024 px), los destinos habilitados aparecen directamente en la barra superior según el espacio disponible. **Más** aparece solo cuando algunos destinos no caben y contiene los restantes. Se tienen en cuenta el tamaño de la ventana, las etiquetas traducidas y los controles de cuenta. Las acciones contextuales de la página aparecen debajo. La galería tiene su propia cabecera de colección con origen, consulta, recuento, orden y filtros activos que se pueden quitar. En pantallas más estrechas, el botón de menú ofrece los mismos destinos disponibles. En teléfonos la cabecera lo muestra siempre, y el título nombra la página actual.

La cabecera de colección permanece visible al desplazarse, con búsqueda, selección y ordenación. Desde 1024 px de ancho, la fila de criterios activos permanece con ella; en pantallas más estrechas esa fila se desplaza con las fotos. **Filtros** abre Buscar, Origen, Calidad, Técnica y Sujeto; su insignia numérica cuenta filtros activos y el fondo indica si está abierto. **Revisión** contiene decisiones, visibilidad, estrellas y favoritos. **Visualización** contiene diseño, tamaño de miniatura, información y presentación. Cada ajuste tiene un único acceso. En colecciones estrechas, ordenar pasa a Visualización. Las ayudas se abren en ventanas ancladas sin desplazar la galería.

**Controles de la cabecera.** La búsqueda solo contiene la consulta de texto. El tipo de foto está en **Filtros**. **Revisión** contiene las pilas sugeridas y la conservación del mejor porcentaje; **Visualización** permite expandir o contraer pilas. En modo de selección, el botón indica cuántas fotos hay seleccionadas y muestra un icono para salir. En teléfonos estrechos se usan dos filas compactas para mantener legibles el nombre de la colección y los controles.

**Restablecer vista.** Abre Visualización y elige Restablecer vista para recuperar el diseño, el tamaño de las miniaturas y el modo de inspección configurados, y el lado y el ancho de los dos paneles laterales. La consulta, el orden, el álbum, la selección y la página cargada no cambian.

**Criterios de la colección.** Los criterios de metadatos y búsqueda visual permanecen bajo la consulta al cerrar el panel. Quitar tiene un nombre accesible; borrar un rango quita ambos límites a la vez. La búsqueda visual explica cómo combina similitud, filtros y orden. Favoritos mantiene los demás criterios. Los filtros de decisión salen de la búsqueda visual; Sin decidir ordena por fecha de captura, de más antigua a más reciente, como se explica antes de elegir. Las reglas de visibilidad muestran los ajustes efectivos de ocultación y agrupación, incluidos el mejor representante de una ráfaga y los representantes de bracket y panorámica; las reglas anuladas por un filtro Solo no aparecen activas. Las listas fijas indican que hay que volver a la vista habitual para cambiar criterios.

Escape vuelve desde una foto abierta en la galería mediante el historial, conservando el contexto. Una foto abierta directamente vuelve a la consulta guardada en vez de salir de la aplicación. Un diálogo o editor abierto recibe Escape primero.

## Contenido

- [Iniciar el visor](#iniciar-el-visor) · [Autenticación](#autenticación) · [Opciones de filtrado](#opciones-de-filtrado) · [Ordenación](#ordenación) · [Decisiones de revisión](#decisiones-de-revisión) · [Funciones de la galería](#funciones-de-la-galería)
- [Panorámicas y bracketing de exposición](#panorámicas-y-bracketing-de-exposición)
- [Gestión de personas](#gestión-de-personas) · [Anotaciones de fotos](#anotaciones-de-fotos) · [Activador de escaneo](#activador-de-escaneo) · [Búsqueda semántica](#búsqueda-semántica) · [Álbumes](#álbumes)
- [Crítica con IA](#crítica-con-ia) · [Subtitulado con IA](#subtitulado-con-ia-gpu-12gb16gb24gb-edition) · [Recuerdos ("En este día")](#recuerdos-en-este-día) · [Vista de línea de tiempo](#vista-de-línea-de-tiempo) · [Vista de mapa](#vista-de-mapa) · [Cápsulas](#cápsulas)
- [Vista de carpetas](#vista-de-carpetas) · [Diálogo de filtro GPS](#diálogo-de-filtro-gps) · [Sugerencias de fusión](#sugerencias-de-fusión) · [Exportación al editor](#exportación-al-editor) · [Descarga](#descarga) · [Descarte](#descarte) · [Limpieza de basura](#limpieza-de-basura) · [Modo de comparación por pares](#modo-de-comparación-por-pares)
- [Estadísticas EXIF](#estadísticas-exif) · [Atajos de teclado](#atajos-de-teclado-galería) · [Deshacer](#deshacer) · [Aplicación web progresiva](#aplicación-web-progresiva) · [Móvil](#móvil) · [Marco de fotos / Quiosco](#marco-de-fotos--quiosco) · [Subida automática desde el teléfono](#subida-automática-desde-el-teléfono)
- [Configuración](#configuración-2) · [Rendimiento](#rendimiento) · [Endpoints de la API](#endpoints-de-la-api) · [Fotos JPEG XL](#fotos-jpeg-xl) · [Solución de problemas](#solución-de-problemas)

> **Los requisitos de cada función** se indican en línea: `[GPU]` · `[12gb/16gb/24gb]` (perfil de VRAM) · `[Edition]` (contraseña de edición) · `[Superadmin]`. Consulta la [matriz de funciones](INSTALLATION.md#requisitos-por-función).

> **Asistentes de IA**: Facet puede ofrecer sus herramientas a los asistentes compatibles con MCP. Con el nivel de token adecuado, pueden buscar, modificar y descartar fotos de la biblioteca. Ver [Agentes de IA (MCP)](AGENTS.md).

## Iniciar el visor

### Producción

```bash
python viewer.py
# Open http://localhost:5000
```

Esto sirve la API y la aplicación Angular precompilada en un solo puerto.

Para un mayor rendimiento, añade `--workers N` (por defecto 1):

```bash
python viewer.py --workers 4
```

### Desarrollo

Ejecuta por separado el servidor de la API y el servidor de desarrollo de Angular:

```bash
# Terminal 1: servidor de la API, se reinicia tras cada cambio en un archivo .py
python viewer.py --reload
# API available at http://localhost:5000

# Terminal 2: Angular dev server with hot reload
cd client && npx ng serve
# Open http://localhost:4200 (proxies API calls to :5000)
```

## Autenticación

### Modo de un solo usuario (predeterminado)

Protege el visor con una contraseña opcional:

```json
{
  "viewer": {
    "password": "your-password-here"
  }
}
```

Dos contraseñas controlan el acceso:

- **`viewer.password`** decide quién puede *explorar*. Vacía, cualquiera puede explorar toda la biblioteca. Definida, los usuarios deben iniciar sesión primero.
- **`viewer.edition_password`** es necesaria para cualquier edición: valoraciones, favoritos y rechazos, descarte, álbumes, gestión de personas y rostros, comparaciones por pares para entrenamiento, cambios de pesos y prioridades, y exportaciones. Vacía (el valor predeterminado distribuido), la instalación queda en **solo lectura**: las ediciones se rechazan con `403` ("Set viewer.edition_password to enable editing"). El espacio de comparación de fotos seleccionadas es de solo lectura y no requiere acceso de edición.

La generación de IA bajo demanda (leyendas, críticas VLM) también necesita la contraseña de edición. Sin ella solo obtienes lo que ya está en caché (`source: "none"` o `vlm_available: false`). Sin contraseña de edición, la galería también oculta las insignias de estrellas, favoritos y rechazos existentes, igual que para los visores sin edición en una instalación protegida con contraseña.

Reinicia el visor tras definir `viewer.edition_password`: la configuración no se recarga en caliente.

> **Advertencia:** con un `viewer.password` vacío (el valor predeterminado distribuido), cualquiera que alcance el puerto del visor puede explorar la biblioteca y descargar los originales. `viewer.py` escucha en todas las interfaces por defecto (`--host 0.0.0.0`, de lo que depende la imagen de Docker). Define `viewer.password` antes de exponerlo más allá de tu propio equipo, o vincúlalo al bucle local con `--host 127.0.0.1`. En Docker, publica el puerto como `127.0.0.1:5000:5000`. El visor registra una advertencia al iniciarse mientras `viewer.password` está vacío (salvo que se le indique vincularse al bucle local).

El inicio de sesión también guarda el token de sesión en una cookie `HttpOnly` `SameSite=Lax`, de modo que las miniaturas y el flujo de progreso del escaneo se cargan en instalaciones protegidas con contraseña. La cookie solo se acepta en peticiones de solo lectura (GET/HEAD); las ediciones siguen necesitando el token Bearer. Cerrar sesión (`POST /api/auth/logout`) la borra.

Las miniaturas de la biblioteca, las imágenes completas y los recortes de caras/personas se sirven con cabeceras de caché HTTP privadas que exigen revalidación. Evitan el service worker, que ya no guarda una caché sin conexión de miniaturas. Las URL de imagen llevan un parámetro de consulta `session`, que no es una credencial y cambia cuando cambia la cuenta con la sesión iniciada; así el visor no reutiliza las imágenes decodificadas de una cuenta anterior. Las instantáneas del historial de fotos privadas solo se pueden usar en su sesión original; Atrás tras cerrar e iniciar sesión, o al recargar la página, vuelve a comprobar el acceso antes de mostrar metadatos. Esto no borra los bytes de imagen ni el historial ya entregados al navegador. Los álbumes compartidos públicos y los quioscos de marcos de fotos mantienen sus propias políticas de acceso. Si el servidor rechaza expresamente **Bloquear edición**, los privilegios actuales siguen visibles y se muestra un error; una respuesta interrumpida debe reconciliar antes su cookie, como se describe más abajo.

### Modo multiusuario

Para un NAS familiar donde cada miembro tiene carpetas de fotos privadas. Añade una sección `users` a `scoring_config.json`:

```json
{
  "users": {
    "alice": {
      "password_hash": "salt_hex:dk_hex",
      "display_name": "Alice",
      "role": "superadmin",
      "directories": ["/volume1/Photos/Alice"]
    },
    "bob": {
      "password_hash": "salt_hex:dk_hex",
      "display_name": "Bob",
      "role": "user",
      "directories": ["/volume1/Photos/Bob"]
    },
    "shared_directories": [
      "/volume1/Photos/Family",
      "/volume1/Photos/Vacations"
    ]
  }
}
```

Escribe cada entrada de `directories` y `shared_directories` exactamente como el escáner guardó la ruta. La coincidencia ignora las mayúsculas ASCII en Windows, macOS y en las entradas UNC o con letra de unidad. En el resto de casos (Linux, por ejemplo) distingue mayúsculas. Las diferencias de mayúsculas no ASCII y las unidades asignadas que el equipo no puede resolver no coinciden.

Crea los usuarios desde la CLI (no hay página de registro):

```bash
python database.py --add-user alice --role superadmin --display-name "Alice"
```

Consulta [Configuración](CONFIGURATION.md#usuarios) para la referencia completa.

Cambiar el hash de contraseña almacenado o el rol de una cuenta, o eliminarla, invalida sus sesiones existentes en cuanto el servidor carga la nueva configuración. Esto incluye las cookies de imagen, los tokens del flujo de escaneo y el asistente de la página. Vuelve a iniciar sesión tras cambiar una cuenta; las sesiones multiusuario existentes también necesitan un inicio de sesión nuevo tras esta actualización. Eliminar a todos los usuarios no conserva un token de administrador antiguo. Rotar `viewer.password` sigue invalidando todas las sesiones; rotar `viewer.edition_password` retira los derechos de edición en modo de un solo usuario. El inicio/cierre de sesión de edición solo se aplica al modo de un solo usuario; las cuentas con roles cierran sesión o cambian de rol. El cierre de sesión normal borra las credenciales de este navegador sin revocar un token copiado.

El inicio de sesión, los cambios de edición y el cierre de sesión se ejecutan en orden dentro de una pestaña, para que sus cookies de imagen y credenciales Bearer no se adelanten entre sí; una petición de autenticación bloqueada se aborta a los 15 segundos. Los navegadores con Web Locks también coordinan estas operaciones entre pestañas (HTTPS y localhost). En orígenes HTTP sin Web Locks, los inicios de sesión simultáneos en pestañas distintas siguen el orden de finalización; el último completado pasa a ser la cuenta compartida del navegador. Si una respuesta falla después de actualizar su cookie de imagen, Facet reconcilia esa cookie con la sesión Bearer confirmada antes de volver a mostrar la cuenta. Si la reconciliación y la limpieza fallan, la cuenta queda sin confirmar tras recargar hasta que un reintento posterior tenga éxito.

### Roles

| Rol | Ver propias + compartidas | Valorar/favorito | Gestionar personas/rostros | Lanzar escaneos |
|------|:-:|:-:|:-:|:-:|
| `user` | sí | sí | no | no |
| `admin` | sí | sí | sí | no |
| `superadmin` | sí | sí | sí | sí |

### Visibilidad de las fotos

Cada usuario ve las fotos de sus propios directorios más las de los directorios compartidos. Esto se aplica en todas partes: galería, miniaturas, descargas, estadísticas, opciones de filtro y páginas de personas.

### Valoraciones por usuario

En modo multiusuario, las valoraciones por estrellas, los favoritos y los rechazos se guardan por usuario en la tabla `user_preferences`. Los favoritos de Alice no afectan a la vista de Bob.

Para migrar las valoraciones existentes de un solo usuario:

```bash
python database.py --migrate-user-preferences --user alice
```

## Opciones de filtrado

La búsqueda de texto de la galería conserva las palabras Unicode y trata la puntuación de los nombres de archivo como separadores de palabras. `IMG_0042.JPG` busca a la vez los prefijos `IMG`, `0042` y `JPG`. Los términos en cirílico y CJK funcionan. Los operadores FTS como `OR` se tratan como palabras literales.

### Pestañas de la barra lateral

El panel de filtros tiene cinco pestañas: Buscar, Origen, Calidad, Técnica y Sujeto. Revisión y Visualización son ventanas separadas de la barra. La última pestaña se recuerda (`facet_sidebar_tab`); una antigua selección Revisión, Visualización o Explorar abre Buscar. Cada sección recuerda si está desplegada. La disponibilidad de mediciones queda debajo de las métricas Calidad, con icono, flecha y número de reglas activas.

| Pestaña | Secciones |
|---------|-----------|
| **Buscar** | Búsqueda semántica, Contenido, Reglas de etiquetas, Personas, Momentos (qué buscar) |
| **Origen** | Rango de fechas, Ubicación, Carpeta, Álbumes, Equipo (dónde, cuándo y con qué) |
| **Calidad** | Calidad, Calidad extendida, Disponibilidad de mediciones (qué tan buena es la imagen) |
| **Técnica** | Técnica, Exposición & Rango, Color y calidad (nitidez, exposición, color y ruido) |
| **Sujeto** | Métricas faciales, Composición (puntuaciones y patrón de composición), Saliencia del sujeto (qué hay en el encuadre) |

La cabecera, **Buscar un filtro**, el aviso de álbum inteligente y la búsqueda por nombre de archivo permanecen sobre las pestañas en todas ellas, así que `/` funciona desde cualquiera. Escribir en **Buscar un filtro** oculta las pestañas y lista los controles coincidentes de todas. El icono **Filtros activos**, a su lado, muestra solo las secciones con un filtro activo, de todas las pestañas, desplegadas y en el orden de las pestañas; su insignia cuenta esos filtros, y elegir una pestaña sale de esa vista. Una sección cuyo filtro borras ahí se mantiene hasta que sales de la vista. Sin filtros indica *Ningún filtro aplicado*; si los únicos filtros en uso están fuera de las pestañas, por ejemplo en Revisión, indica que ningún filtro de estas pestañas está en uso.

**Reglas de etiquetas** tiene una fila de chips para *Cualquiera de estas*, *Todas estas* y *Ninguna de estas*; las filas se combinan con Y, hasta 50 nombres. Escribe una etiqueta y pulsa Intro, o elige una de las etiquetas de la biblioteca entre las sugerencias; una coma forma parte del nombre. El selector **Etiqueta** de Contenido sigue eligiendo una sola etiqueta. Búsqueda semántica, Reglas de etiquetas, los controles fijados y los recuentos tienen cada uno un icono ? en su fila de encabezado que abre su ayuda en una ventana emergente.

El número junto a **Filtros** incluye todos los criterios activos, incluso métricas no disponibles. Un intervalo cuenta una vez. **Restablecer filtros** aparece junto a los criterios de colección desde el primer criterio activo; el panel no lo duplica. **X** cierra los filtros. Donde comparten un solo panel con los detalles de la foto (en una ventana de menos de 1280 px o en un dispositivo táctil), también los cierran **Esc** con el foco en los filtros y, por debajo de 768 px, un toque fuera del panel.

En la pestaña Revisión, la decisión y cada grupo (por ejemplo Duplicados) es una fila que muestra su valor actual (como Ocultos, Mostrados o Solo estos) y abre un menú de opciones, cada una con una explicación de una línea. Una fila que se deja en su valor por defecto no cuenta en la insignia de la pestaña ni de la cabecera. *Solo* y *Ocultos* se excluyen entre sí. Mientras hay una decisión elegida, Rechazadas queda bloqueada, y su información emergente explica por qué. Una fila **Valoración por estrellas** abre un menú (Todas, de 1★ o más a 5★ o más, 0 estrellas). Debajo, las casillas con etiqueta **Solo favoritas** y **Solo monocromo** tienen información emergente. En las pestañas Calidad, Técnica y Sujeto, pasar el cursor sobre el nombre de un ajuste explica qué se puntúa y con qué modelo, y los controles de Revisión también tienen información emergente. **Archivos** muestra las fotos que siguen en el disco (lo predeterminado), solo las fotos cuyo archivo Facet envió a la papelera o movió, o que marcaste como desaparecidas, o todas.

### Filtros principales

| Filtro | Opciones |
|--------|---------|
| **Tipo de foto** | Mejores selecciones, Retratos, Personas en escena, Paisajes, Arquitectura, Naturaleza, Animales, Arte y estatuas, Blanco y negro, Poca luz, Siluetas, Macro, Astrofotografía, Calle, Larga exposición, Aérea y dron, Conciertos |
| **Nivel de calidad** | Bueno (6+), Genial (7+), Excelente (8+), Mejor (9+) |
| **Cámara y objetivo** | Filtrado según el equipo |
| **Tipo de archivo** | JPEG, RAW, HEIF u otro, según la extensión del archivo; elige varios para mostrar cualquiera de ellos (en el panel Equipo) |
| **Con RAW asociado** | Sí / No: fotos JPEG y HEIF con un RAW del mismo nombre en la misma carpeta. El escaneo solo puntúa el JPEG/HEIF y omite ese RAW, así que esta es la forma de encontrar las tomas que también tienes en RAW. La pestaña EXIF del panel de detalle muestra el nombre del archivo RAW; con varias cuentas de usuario solo dice Sí. Un enlace compartido no recibe ninguna de las dos cosas, y un enlace para compartir no puede filtrar por RAW asociado. Igual que el emparejamiento del propio escaneo, el nombre se compara sin distinguir mayúsculas de minúsculas (`img_1.jpg` e `IMG_1.ARW`). En un sistema de archivos que sí las distingue, como en Linux, la descarga del RAW desde la página de la foto exige las mismas mayúsculas y minúsculas en el nombre, por lo que puede no encontrar una pareja así. Una foto aún no comprobada no coincide con ninguna de las dos respuestas. En una biblioteca que ya tienes, el filtro no encuentra nada hasta que vuelvas a escanear tus carpetas o ejecutes una vez `python facet.py --backfill-raw-companions` |
| **Persona** | Filtrar por persona reconocida |
| **Categoría** | Filtrar por categoría de foto |

### Filtros avanzados

| Categoría | Filtros |
|----------|---------|
| **Fecha** | Fecha de inicio y de fin |
| **Puntuaciones** | Agregada, estética, puntuación TOPIQ, puntuación de calidad |
| **Calidad extendida** | IAA estética (mérito artístico), Calidad facial IQA, puntuación LIQE |
| **Métricas faciales** | Calidad facial, nitidez de ojos, nitidez facial, proporción de cara, confianza facial, número de caras |
| **Composición** | Puntuación de composición, puntos de poder, líneas guía, aislamiento, patrón de composición |
| **Prominencia del sujeto** | Nitidez del sujeto, prominencia del sujeto, ubicación del sujeto, separación del fondo |
| **Técnica** | Nitidez, contraste, rango dinámico, nivel de ruido |
| **Color** | Puntuación de color, saturación, luminancia, dispersión del histograma; temperatura de color y grupo de tono (requieren `--recompute-colors`) |
| **Exposición** | Puntuación de exposición |
| **Valoraciones del usuario** | Valoración por estrellas |
| **Ajustes de cámara** | ISO, apertura (control deslizante de rango de diafragma), distancia focal (control deslizante de rango) |
| **Contenido** | Etiquetas, interruptor monocromático |
| **Momentos** | Confianza del momento narrativo (control deslizante 0–1: `min_moment_confidence` / `max_moment_confidence`) |

Algunos filtros de rango solo incluyen las fotos que tienen un valor, así que incluso un filtro que empieza en 0 excluye las fotos sin puntuar:

- **Estética IAA, Calidad facial IQA, LIQE, Aesthetic V2.5, Q-ReAlign, DeQA**: una foto que el modelo no pudo puntuar no tiene valor. Una ordenación ascendente por estos criterios la coloca al final, en la galería y en los álbumes. Ver [Dimensiones IQA complementarias](SCORING.md#dimensiones-iqa-complementarias).
- **Nitidez del sujeto, Ubicación del sujeto, Separación del fondo, Puntos de poder**: una foto sin sujeto detectable no tiene valor, y el panel de detalle omite la fila. La prominencia del sujeto es 0,0 para una foto así. Ver [SCORING.md](SCORING.md).

### Patrones de composición

Filtra por los 8 patrones que detecta SAMP-Net (de `models/composition_patterns.py`):
- top_bottom, left_right, diagonal_down, diagonal_up
- surround, quarter, cross, rule_of_thirds

## Ordenación

El botón de ordenación de la cabecera (y de la barra de herramientas móvil) muestra el icono de la ordenación actual; su información emergente dice `Ordenar por: <ordenación actual>`. Abre un menú agrupado con todas las ordenaciones. El conmutador ascendente/descendente está a su lado. Los modelos de puntuación alternativos usan etiquetas breves (IAA, 2.5, Q-R, DeQA, LIQE e IQA).

**Ordenación recordada.** La galería se abre con la última ordenación elegida, que prevalece sobre `viewer.defaults.sort`. La elección se guarda en `localStorage` por navegador, no por cuenta.

- Solo se recuerda una elección hecha en el menú de ordenación. Una ordenación que llega por un enlace compartido o por un asistente no se recuerda, y el `sort` propio de un enlace prevalece.
- Elegir de nuevo la ordenación predeterminada configurada, o restablecer los filtros, olvida la elección.
- **Relevancia** nunca se recuerda, porque necesita una consulta de búsqueda.

Las velocidades de obturación se ordenan por duración, así que `1/250` y `0.004` son iguales. Los valores ausentes o no válidos van al final en cualquier dirección.

**Fecha de incorporación** ordena según cuándo Facet escaneó una foto por primera vez, así que una importación nueva aparece primero en orden descendente sea cual sea su fecha de captura. Un reescaneo, incluso con `--force`, la conserva. Una foto que moviste por tu cuenta vuelve como una foto nueva, salvo que ejecutes [`--relink-photos`](RELINK.md). Las fotos que ya estaban en la biblioteca al actualizar no tienen fecha hasta que un escaneo las reescribe (entonces toman la hora de su escaneo anterior), y van al final en cualquier dirección. Mientras ninguna foto tenga fecha, la opción no aparece en el menú de orden. Dentro de un álbum se llama **Fecha de incorporación a la biblioteca**, porque no es el momento en que la foto entró en el álbum. Los enlaces de álbumes compartidos no muestran esta fecha ni permiten ordenar por ella.

Columnas ordenables por grupo (de `viewer.sort_options`):

| Grupo | Columnas |
|-------|---------|
| **General** | Puntuación agregada, Estética, Puntuación de calidad, Fecha de captura, Fecha de incorporación, Valoración por estrellas, Estética (IAA), Puntuación LIQE, Q-ReAlign (Estética), DeQA, Aesthetic v2.5 (las tres últimas aparecen cuando una foto tiene esa puntuación) |
| **Métricas faciales** | Calidad facial, Calidad facial (IQA), Nitidez de ojos, Nitidez facial, Proporción de cara, Número de caras |
| **Técnica** | Nitidez técnica, Contraste, Nivel de ruido |
| **Color** | Puntuación de color, Saturación |
| **Exposición** | Puntuación de exposición, Luminancia media, Dispersión del histograma, Rango dinámico |
| **Composición** | Puntuación de composición, Puntuación de puntos de poder, Líneas guía, Bonificación de aislamiento, Patrón de composición |
| **Prominencia del sujeto** | Nitidez del sujeto, Prominencia del sujeto, Ubicación del sujeto, Separación del fondo |
| **Contenido** | Confianza del momento (los NULL van al final) |

### My Taste

Ordena por el `learned_score` del clasificador personal: lo que ha aprendido de tus comparaciones A/B, valoraciones y decisiones de descarte. Una insignia junto a la ordenación muestra la cobertura (% de fotos con una puntuación aprendida) y la precisión del clasificador con datos reservados, para que juzgues cuánto fiarte de él. Entrena o actualiza el clasificador con `python facet.py --train-ranker`. La precisión se mide solo con elecciones cuyas fotos quedaron fuera del entrenamiento, junto con las demás tomas de sus ráfagas. La insignia aparece cuando ya hay puntuaciones de «Mis gustos» e indica si aún hay muy pocas elecciones de este tipo para medirla. Si un reentrenamiento no supera a la puntuación actual en al menos 2 puntos porcentuales, solo cambia esta precisión: las puntuaciones de «Mis gustos» que ya tienes se conservan hasta que un entrenamiento posterior las sustituya.

Se controla con `viewer.features.show_my_taste` (por defecto: `true`). Estado del clasificador: `GET /api/ranker/status`.

### Métricas ocultas en modo comercial

Con `licensing.mode` definido como `commercial`, el visor oculta las métricas cuyos modelos no pueden usarse comercialmente: LIQE, IAA estética, Calidad facial IQA (salvo que OFIQ esté instalado), DeQA (salvo que `licensing.allow_unclear` esté definido) y Aesthetic V2.5. Sus filtros, chips y opciones de ordenación desaparecen; `/api/config` las lista en `unavailable_metrics`. En la página de ajuste de pesos sus controles siguen visibles pero deshabilitados, y la puntuación descarta y renormaliza esos pesos. Reinicia el visor tras cambiar el modo de licencia.

## Decisiones de revisión

Usa **Estado de revisión → Por revisar** en la galería para recorrer las fotos sin decidir. Esta vista ordena por **Fecha de captura, la más antigua primero**; puedes invertirla o acotarla por fecha, carpeta o álbum. Elegir un estado de revisión sale de las búsquedas semánticas y de Fotos similares.

- **Conserva** una foto que quieras; **Rechaza** la que no. Ambas acciones la sacan de Por revisar. Encuentra las fotos conservadas con el filtro de estado **Conservada**.
- Conservar es independiente de los favoritos y de las valoraciones por estrellas.
- Conservar y **Restablecer decisión** están en el detalle de la foto, el menú contextual y las acciones masivas. Pulsa **K** (reasignable, ver [Atajos de teclado](#atajos-de-teclado-galería)) para conservar la foto actual. En el detalle de la foto, Conservar alterna.
- **Restablecer decisión** borra Conservar y Rechazar sin tocar las estrellas ni el favorito.
- Las decisiones sobreviven a recargas, reinicios y reescaneos. En instalaciones multiusuario pertenecen al usuario actual.
- Confirmar un grupo de descarte marca sus fotos conservadas como Conservada. Las valoraciones y favoritos existentes no se convierten en decisiones de Conservar.

**Recuentos de progreso.** La galería muestra los recuentos de **sin decidir**, **conservadas** y **rechazadas** para toda la carpeta, álbum o ámbito filtrado visible, no solo la página cargada. El porcentaje es `(conservadas + rechazadas) / total`. El estado de revisión y los interruptores de Ocultar rechazadas no reducen el total; los demás filtros sí.

**Reanudar una cola.** **Revisar sin decidir** inicia una cola. **Continuar revisión** reabre en este navegador tu cola de Por revisar más reciente en su primera foto sin decidir restante.

- El marcador es por navegador y por identidad con sesión iniciada (hasta 20 identidades). No se sincroniza entre dispositivos.
- Cambiar los filtros no lo sustituye, salvo que abras otra cola de Por revisar.
- Las colas de álbum usan los criterios guardados actuales del álbum.
- Los grupos temporales de ráfaga/secuencia no se marcan, porque un reescaneo puede renumerarlos.
- Cerrar sesión borra todos los marcadores de colas de revisión de este navegador.

**Avisos flotantes.** El progreso de revisión, **Continuar revisión**, el aviso de fotos ocultas y el aviso de migración de miniaturas se apilan abajo a la derecha. Por debajo de 1024 px de ancho se pliegan en una sola barra compacta abajo a la derecha, tan ancha como su texto, con el recuento de avisos y **Descartar todos**: toca el recuento para desplegarlos y el botón de plegar para volver a plegarlos. La barra nunca se pliega sola y se queda como la dejaste hasta que no quede ningún aviso.

- La × de cada tarjeta la oculta durante la pestaña actual del navegador. Vuelve en una pestaña nueva, o cuando el aviso cambia (otro ámbito o un recuento de ocultas distinto).
- Para ocultar el progreso de revisión de forma permanente, desmarca **Mostrar el progreso de la revisión** en el popover **Revisión** de la galería. Se guarda por navegador y también oculta el botón **Revisar sin decidir**. Volver a marcarla también recupera un aviso cerrado con su ×.
- Desde 1024 px de ancho, tras unos segundos de inactividad, la pila se pliega en una pequeña píldora con un recuento. Pasa el cursor o haz clic para desplegarla.

**Descartar todos** oculta los avisos actuales en esta pestaña sin cambiar filtros, decisiones ni la cola guardada. La animación breve se desactiva al reducir el movimiento. Una casilla cuadrada y un contorno indican la selección; una fina línea verde en el borde inferior indica las fotos conservadas. **Conservada** permanece en la ayuda emergente y para lectores de pantalla.

## Funciones de la galería

Si un cuadro de diálogo o la hoja de Acciones móvil no se carga, vuelve a intentar la acción. Si el visor se actualizó mientras la pestaña estaba abierta, guarda las ediciones pendientes y recarga la página para obtener la versión actual.

### Pilas de fotos manuales

Selecciona **2–1000 fotos explícitas** y elige **Apilar fotos** en la barra o pulsa **S** para abrir el editor de página completa en `/stacks/edit`. Una selección de toda la vista no crea pilas. S abre una vista previa; nunca guarda directamente. Menú de usuario → **Personalizar atajos** cambia la tecla de la galería; la ayuda emergente, Ayuda y la referencia `?` muestran la tecla actual. Si una configuración anterior ya usa S, se conserva y Apilar queda **Sin asignar** hasta elegir una tecla libre. Se requieren permisos de edición. Cada foto pertenece a una pila por propietario. La página centra una vista previa con zoom sobre una tira de miniaturas permanente. Pulsa una miniatura o usa `←`/`→` para enfocar una foto y sus controles de portada, orden o eliminación de la pila. El botón de zoom, la rueda o un doble clic permiten examinar los detalles.

En el editor de pilas, la ayuda y los detalles de origen empiezan contraídos; Reintentar restaura el foco. La selección muestra letras distintas en pantallas estrechas. En Junk Sweep, una decisión fallida devuelve la tarjeta a su posición.

El editor usa un solo desplazamiento; los errores y Reintentar están junto a las acciones inferiores. Rechazar devuelve el foco a una foto restante.

En el editor de página completa, Tab llega al lienzo: +/− cambia la ampliación, las flechas desplazan la imagen ampliada e Inicio o F restaura el ajuste. La tira de miniaturas tiene una sola parada de Tab; Izquierda/Derecha e Inicio/Fin mueven el foco y abren la imagen alcanzada. El estado de la imagen ofrece Reintentar si falla la carga, sin guardar ni cambiar la pila. Si Rechazar quita la miniatura enfocada, el foco pasa a un miembro restante.

Usa **Cmd+Mayús+S** o **Ctrl+Mayús+S** para apilar fotos explícitas sin pila en orden de selección; la primera será la portada. Los miembros de pilas existentes abren el editor. El éxito borra la selección guardada y Deshacer la restaura; cancelar o fallar la conserva. Escape en el editor vuelve a la galería de origen sin guardar.

**Rechazar al apilar.** Enfoca una foto en el editor de página completa o su diálogo y usa **Rechazar** o **R**. La foto activa en el cuarto oscuro de pilas sugeridas tiene la misma acción; ábrelo primero para elegirla. Rechazar guarda de inmediato la decisión habitual, borra Conservar, favorito y estrellas, y excluye solo esa foto de la pila propuesta. No elimina ni modifica archivos originales. El contador y las miniaturas atenuadas muestran las exclusiones. Deshacer restaura los valores anteriores y la pertenencia al borrador vigente sin reemplazar cambios posteriores de orden o portada; una revisión posterior puede impedir Deshacer. Las fotos ya rechazadas permanecen hasta excluirlas explícitamente, sin otra decisión. La agrupación espera a Guardar; salir sin guardar no deshace Rechazar.

Si las fotos seleccionadas ya pertenecen a pilas, **Combinar pilas** es la opción inicial: la vista previa incluye sus demás miembros. **Solo fotos seleccionadas** mueve únicamente la selección explícita. El editor muestra los recuentos seleccionado y final, miembros adicionales y un resumen de efectos; despliega los detalles para revisar cada pila de origen. Dos o más miembros restantes conservan su pila; uno solo queda sin apilar y un origen vacío desaparece. Excluir una foto de la nueva pila la deja en su origen según las mismas reglas. La pila final y el total de fotos afectadas tienen un límite de 1000 cada uno; se rechazan orígenes no disponibles o parcialmente visibles. Cambiar de modo conserva el orden, la portada y las exclusiones que sigan siendo aplicables.

Revisa la vista previa actualizada por el servidor y pulsa **Apilar fotos** para guardar. La página sigue abierta para examinar el resultado; la notificación ofrece **Deshacer** mientras esté disponible y coincidan las revisiones. **Seguir editando** obtiene una vista previa nueva antes de volver a guardar. **Volver a la galería** regresa a la galería o al álbum de origen con su URL exacta y caduca el Deshacer anterior. Salir sin guardar descarta la agrupación; un rechazo explícito persiste. Recargar el navegador restaura la selección solo para la misma cuenta, tras una autorización nueva; abrir la URL sin una selección válida ofrece una forma de volver.

La insignia o una foto apilada abre el visor con miniaturas, botones anterior/siguiente y contador en el orden guardado. `←`/`→` continúan por la colección en los extremos de la pila, mientras que `↑`/`↓` se mueven directamente por la colección. **Gestionar pila** abre un diálogo secundario: pulsa una miniatura o usa Izquierda/Derecha para ver su vista previa grande, elige **Portada**, reordena con los botones de flecha o quita miembros. Abrirlo por sí solo conserva la edición habitual: los miembros retirados quedan sin apilar, quitar la portada elige el primer miembro restante y menos de dos miembros o **Desapilar** disuelve la pila. **Añadir fotos seleccionadas** de otra pila activa explícitamente la vista previa de reagrupación y sus dos modos. Los cambios de agrupación conservan archivos y valores de revisión; Rechazar explícitamente cambia los valores de revisión de inmediato.

- Las acciones de valoración, Conservar/Rechazar, metadatos, descarga, álbum y eliminación nunca expanden una pila de forma implícita.

**En la galería.** Una pila se pliega en una sola miniatura; **Expandir todas las pilas** es una preferencia recordada. Los filtros y la pertenencia a álbumes se aplican a las fotos individuales: la portada se muestra si coincide; si no, el primer miembro que coincide. La exploración de pilas omite el ocultado automático de ráfagas/duplicados. La línea de tiempo y el mapa muestran fotos individuales.

**Selección.** Seleccionar una miniatura plegada selecciona solo la foto mostrada. Abre la pila y usa **Seleccionar los N miembros** para todos. **Seleccionar todo en la vista**, la selección por percentil y `target:view` del asistente incluyen todas las fotos coincidentes, también los miembros plegados, y las acciones sobre toda la vista muestran antes el número real de fotos. En los resúmenes de la API y del asistente, `total` cuenta las miniaturas mostradas y `photo_total` cuenta las fotos.

**Privacidad y persistencia.**

- Las pilas son privadas de su propietario (la instalación, en modo de un solo usuario). Editarlas requiere acceso de edición.
- No aparecen en los enlaces públicos compartidos ni en las exportaciones del visor. Una pila parcialmente visible es de solo lectura.
- Los reescaneos conservan la portada, el orden y los miembros. Las copias de seguridad normales de la base de datos conservan las pilas.
- Las exportaciones completas de la base de datos del visor omiten las pilas y los álbumes inteligentes cuyos filtros nombran una pila privada, además de los álbumes inteligentes con filtros ilegibles (JSON no válido, anidamiento excesivo o más de 1 MiB). Las actualizaciones incrementales conservan los álbumes y pilas propios del destino.
- La [importación/envío de pilas de Immich](IMMICH.md#importar-y-enviar-pilas-manuales) es una operación de CLI independiente.

**Pilas sugeridas** abre la revisión de página completa en `/culling?mode=stacks`, con los filtros actuales y la vuelta a la galería o al álbum de origen. Requiere permisos de edición. Revisa grupos de duplicados y ráfagas existentes sin ocultar sus miembros.

- En la cuadrícula, `↑`/`↓` seleccionan un grupo, **Intro** abre su cuarto oscuro y **S** lo apila con la portada propuesta. En el cuarto oscuro, `←`/`→` enfocan una foto y **S** o **Intro** apilan con esa portada. **X** omite el grupo; apilar y omitir ofrecen Deshacer.
- **Rechazar** o **R** en el cuarto oscuro excluye la foto activa. Apilar guarda las fotos restantes y requiere al menos dos. Omitir descarta la propuesta original. Si quedan pocas, puedes examinar las excluidas, cambiar de grupo, deshacer, omitir o volver. El rechazo sigue guardado al terminar una propuesta. Deshacer Apilar u Omitir restaura sus exclusiones; una sugerencia posterior inicia un borrador nuevo.
- El cuarto oscuro conserva la vista previa grande con zoom, la lupa, la comparación y la tira de miniaturas. **Z** alterna el zoom, **P** el resaltado de enfoque, **F** la pantalla completa; **G** recorre las cuadrículas de composición; **Escape** vuelve a la cuadrícula de grupos. **Editar miembros** abre un diálogo secundario; reducir la sugerencia a una foto ofrece **Omitir esta pila**.
- Las omisiones se guardan por cuenta hasta que cambien los miembros del grupo. Se excluyen grupos con fotos ya apiladas o de horquillado/panorama; los grupos solapados se excluyen enteros, priorizando duplicados.
- La cabecera cuenta sugerencias cargadas, no el total de la biblioteca. Cada lote contiene hasta 20 propuestas y 2000 fotos (1000 por grupo). El siguiente se carga automáticamente solo cuando todas las sugerencias cargadas se hayan apilado u omitido. **Recargar sugerencias** recarga el mismo ámbito; **Volver a la galería** regresa al origen.
- No se ofrece en listas fijadas, Fotos similares ni búsqueda semántica. Apilar y Omitir no cambian decisiones de revisión ni originales. Solo Rechazar explícitamente cambia los valores de revisión.

### Tarjetas de foto

- Miniatura con insignia de puntuación. Pasa el cursor para ver dónde se sitúa la puntuación en tu biblioteca ("Top 18 % de la biblioteca").
- Etiquetas en las que se puede hacer clic para filtrar rápidamente
- Avatares de persona para los rostros reconocidos
- Insignia de categoría
- Clic derecho (o Shift+F10) abre el [menú contextual](#selección-múltiple-y-acciones-masivas)

Las métricas del detalle de foto usan pestañas EXIF, Calidad, Composición, Técnica e Histograma; se recuerda la última. El botón de gráfico junto a cada valor finito carga su distribución a petición, marca la foto actual y alterna entre tu biblioteca visible y su categoría. No se aplican filtros de galería y se excluyen fotos sin acceso. Los errores ofrecen Reintentar. Los álbumes compartidos no muestran distribuciones de biblioteca. La pestaña EXIF muestra además la distancia focal equivalente a 35 mm, la compensación de exposición, el flash (disparado o no), el balance de blancos, el modo de medición, las dimensiones de la imagen con megapíxeles, el tamaño del archivo, la carpeta, el artista y el copyright; aparece cuando la foto tiene EXIF de cámara o un tamaño de archivo registrado. La línea de resumen de la página de detalle incluye el objetivo, y su barra lateral lista los álbumes que contienen la foto (manuales e inteligentes, solo los que puedes abrir; oculta cuando los álbumes están desactivados). Al hacer clic en la carpeta se copia su ruta. En una biblioteca existente los campos nuevos quedan vacíos hasta que se ejecuta `python facet.py --backfill-exif-meta` (o un nuevo escaneo forzado con `--force`). Los enlaces de álbumes compartidos omiten el artista y el copyright.

**Panel de colección.** En pantallas anchas (desde 1280 px), una foto presente en la colección cargada de la galería (fuera de la navegación de Línea de tiempo) muestra a su izquierda esas fotos, con los mismos filtros y orden. Haz clic en una miniatura para abrirla; con el foco en una miniatura, `↑`/`↓` abren la foto anterior o siguiente (una foto por pulsación, en una o dos columnas) e Inicio/Fin abren la primera/última foto de la sección visible. `←`/`→` se comportan ahí como en el resto de la página. **Cargar más** trae la página siguiente. Arrastra el divisor, o enfócalo y usa Izquierda/Derecha, Inicio y Fin, para cambiar su ancho: una foto por fila si es estrecho y dos si es ancho. Un doble clic en él devuelve el ancho predeterminado. El chevrón lo pliega. El panel nunca cambia los filtros, la selección ni el destino de Atrás. En colecciones cargadas grandes, usa los botones de fotos anteriores y siguientes para recorrer las secciones.

Los conjuntos del detalle de foto muestran y cuentan cada archivo, incluidos ambos archivos de un par RAW/JPEG agrupado. La galería cuenta ese par como una sola foto.

### Selección múltiple y acciones masivas

Selecciona fotos con los controles de selección o con Espacio; Mayús+clic selecciona un rango en escritorio, en modo de selección. En un teléfono, toca Seleccionar antes de tocar las fotos y Cancelar para salir del modo de selección. La barra contextual identifica sus destinos y ofrece Limpiar y Comparar; el acceso de edición añade Conservar/Rechazar y otras acciones de escritura. En escritorio, **Acciones** abre un menú de dos niveles como máximo: Seleccionar todo e Invertir; luego **Revisión** (favorito, restablecer decisión, de 1 a 5 estrellas, Borrar valoración), **Añadir al álbum**, **Marcar como serie**, **Editar metadatos** (fecha de captura, ubicación, etiquetas) y **Descargar**, un submenú con los tipos de descarga cuando existen perfiles de darktable; luego Apilar fotos, Copiar nombres, Exportar al editor, Descartar a carpeta y la actualización; por último, Quitar de Facet y Eliminar. Sin acceso de edición solo contiene la selección, la descarga y Copiar nombres. Un comando que la selección no puede ejecutar, como Eliminar en una selección de toda la vista, sigue en la lista pero desactivado, y su información emergente explica por qué. En teléfonos, Acciones abre la hoja de acciones. Los comandos de solo lectura conservan sus controles de acceso habituales.

La tira de miniaturas identifica la referencia y permite elegir una candidata directamente. El panel activo se destaca por separado. Quitar de la comparación solo cambia esta vista, nunca Conservar/Rechazar ni la selección de galería; Restaurar devuelve las fotos quitadas. Una foto restante sigue disponible para inspección. La cuadrícula con detalles encaja la foto completa en un marco uniforme 4:3; Mosaico mantiene filas justificadas.

- **Favorito**: marca todas como favoritas (borra el rechazo)
- **Rechazar**: marca todas como rechazadas (borra el favorito y la valoración)
- **Calificar**: define o borra una valoración de 1–5 estrellas
- **Añadir al álbum**: añade a un álbum existente o nuevo
- **Editar etiquetas**: previsualiza Añadir/Quitar una [etiqueta manual](#tags-manuales), Reemplazar con una etiqueta por línea o Borrar todas las etiquetas manuales. Se conservan las etiquetas de IA.
- **Seleccionar todo**: con una selección vacía, selecciona todas las fotos que coinciden con los filtros, no solo las páginas cargadas. Con fotos ya seleccionadas, añade las cargadas y ofrece ampliar a toda la vista. Las acciones sobre toda la vista confirman antes el número exacto de fotos.
- **Invertir**: cambia la selección por su complemento. Desde una selección vacía es toda la vista. Desde una selección no vacía se queda dentro de las fotos cargadas: elige las que conservas, invierte, rechaza.

La barra cuenta las fotos seleccionadas fuera de los elementos cargados; las acciones afectan a toda la selección explícita. La línea de estado nombra las exclusiones de toda la vista: «Todas las fotos coincidentes, excepto N». Comparar requiere entre 2 y 100 fotos seleccionadas explícitamente y cargadas; nunca abre solo una parte sin avisar.

- **Comparar** — abre entre 2 y 100 fotos seleccionadas explícitamente y cargadas, con un máximo de cuatro paneles visibles, en el espacio dedicado `/photo-compare`. Haz clic en un panel y después en una miniatura de la tira para mostrar esa foto en él; la indicación bajo los paneles nombra el panel que se reemplaza. La chincheta convierte una candidata en referencia y coloca la referencia anterior en su lugar. Dos vistas mantiene esa referencia mientras Anterior/Siguiente recorre las candidatas; al desactivarlo vuelven todos los paneles restantes. Quitar solo cambia esta vista; Restaurar recupera los paneles quitados. La inspección empieza vinculada. Desvincula para encuadrar las fotos por separado; volver a vincular conserva esos recortes y aplica el zoom y desplazamiento relativos posteriores a todo el conjunto. Restablecer ajusta todas las fotos. Amplía con la rueda, el doble clic o el teclado y, en pantallas táctiles, pellizcando, arrastrando o con los botones −/Ajustar/+ de cada panel; con un ratón esos botones se ocultan y la línea de estado del panel muestra el nivel de zoom; Z alterna la lupa de píxeles mostrados. Inspeccionar abre las opciones de recortes guardados de rostros/sujetos y los detalles de evaluación. El movimiento vinculado no alinea sujetos. Volver o Escape regresa a la consulta y selección capturadas de la colección; Escape cierra primero Inspeccionar. La composición se conserva solo en la memoria de esta pestaña, por lo que recargar o abrir la URL directamente sin una sesión válida devuelve a la galería. Este espacio nunca cambia valoraciones, Conservar/Rechazar ni la pertenencia de fotos a la galería.
- **Copiar nombres**: copia los nombres de archivo al portapapeles. Una copia de toda la vista pide confirmación antes; más de 10 000 fotos se rechaza.
- **Exportar**: escribe sidecars XMP junto a los archivos (ver [Exportación al editor](#exportación-al-editor))
- **Descartar a carpeta**: copia las conservadas, o mueve/envía a la papelera las rechazadas, a una carpeta (ver [Descartar a carpeta](#descartar-a-carpeta))
- **Eliminar**: envía las fotos a la papelera del sistema (ver [Eliminar](#eliminar)). Solo se muestra cuando `viewer.cull.allow_trash` está activado. Deshabilitado para una selección de "seleccionar todo en la vista": selecciona las fotos de forma explícita.
- **Descargar**: descarga las fotos seleccionadas
- Borra la selección con Escape o con el botón Borrar. Cambiar los filtros, la búsqueda o el álbum también la borra, con un aviso, para que ninguna selección oculta siga siendo el destino de una acción. Cambiar solo el orden la conserva.

Haz clic en una foto para abrirla. Para seleccionar, pulsa **Seleccionar** en la barra de herramientas (o pulsa Espacio en una foto enfocada): en el modo de selección, un clic alterna una foto y Mayús+clic selecciona un rango. El modo de selección termina cuando lo cancelas, cuando una acción por lotes (Conservar, Rechazar, valoración, álbum, descarte…) finaliza y vacía la selección, o cuando cambian los filtros, la búsqueda o el álbum. Un modo iniciado seleccionando directamente también termina cuando se deselecciona la última foto.

**Menú contextual.** Haz clic derecho en una foto, o enfócala y pulsa Shift+F10 / la tecla Menú.

- En una foto dentro de una selección de varias, actúa sobre toda la selección con las acciones de la barra (salvo Invertir y Seleccionar todo), incluida **Editar etiquetas**.
- En cualquier otra foto, actúa solo sobre esa foto y añade Abrir foto, Abrir en… (cuando un [complemento](#abrir-una-foto-en-un-complemento) tiene una página), Buscar similares, ¿Por qué esta puntuación?, Escribir metadatos en el archivo y Asignar rostro a persona (cuando la foto tiene rostros sin asignar), según sus condiciones.
- Descartar una foto desde el menú quita de la selección solo esa foto.
- No se ofrece en dispositivos táctiles (`hover: none` y `pointer: coarse`); usa allí la hoja de Acciones.

La comparación de fotos seleccionadas muestra los paneles y la indicación de sustitución también en teléfonos. Los nombres largos conservan un sufijo distintivo. La tira tiene una parada de Tab; izquierda/derecha, Inicio y Fin mueven el foco y Enter asigna la foto. Inspeccionar tiene título y botón Cerrar; el foco entra en el panel y vuelve al cerrar. Los controles estrechos o con puntero grueso tienen áreas de al menos 44 píxeles. Listo permanece para lectores de pantalla; el origen y los fallos siguen visibles. El desplazamiento se limita a cada imagen ajustada, incluso con paneles vinculados o redimensionados. Ajustar, cambiar de foto o perder la captura del puntero termina el arrastre. Estas restricciones conservan el flujo de selección de descarte. Quitar y Restaurar solo cambian este espacio de solo lectura, no valoraciones, decisiones, colección ni destino de Volver. Los paneles enlazados se detienen en sus propios bordes y pueden perder la alineación relativa. Ajustar los centra y vuelve a alinearlos. En paneles estrechos, la fuente de imagen y la recuperación tienen su propia fila para que Reintentar no se superponga a los controles de zoom. La referencia se puede reemplazar desde la tira de miniaturas cuando no cabe el botón de fijar en el pie del panel.

### Ediciones capturadas e inspección

Las vistas previas por lotes fijan las rutas de destino antes de Aplicar, incluidos los miembros coincidentes contraídos o fuera de pantalla y excluidas las fotos deseleccionadas en una selección de toda la vista. Distinguen las observaciones cargadas de los valores desconocidos; si el ámbito es demasiado grande, se rechaza en lugar de truncarse. Una selección posterior no cambia los destinos de una edición aceptada. Las solicitudes se confirman en bloques acotados, no en una sola transacción para toda la selección.

La valoración ofrece Asignar o Borrar. Las etiquetas manuales ofrecen Añadir, Quitar, Reemplazar y Borrar; los campos ajenos y las etiquetas de IA no cambian. No se puede reintentar Reemplazar/Borrar a ciegas tras una respuesta incierta: primero recarga e inspecciona el resultado. Los cambios de acceso o de cuenta detienen los bloques nuevos. Al iniciar una navegación también se detienen los bloques nuevos de etiquetas manuales. Una solicitud ya enviada puede terminar.

La inspección pertenece a la foto mostrada, con independencia del lote seleccionado. Las evaluaciones de IA, las estrellas personales, Conservar/Rechazar y la mejor foto sugerida de un grupo son conceptos separados. Las mediciones ausentes indican No disponible; cero es una medición válida. Las etiquetas de versión informan de la imagen decodificada y sus dimensiones, con estados de carga, fallo y Reintentar. La ampliación y la lupa inspeccionan píxeles mostrados, no datos del sensor RAW. El origen del histograma distingue las imágenes renderizadas almacenadas de las estimaciones de miniaturas. Los recortes guardados de rostros/sujetos pueden ayudar en la inspección manual; si la correspondencia no está disponible o es ambigua, sigue siendo posible encuadrar manualmente. Vincular movimientos no alinea sujetos.

En **Menú de usuario → Visualización**, desactiva **Mostrar información del origen de la imagen** para ocultar el nombre del origen y las dimensiones en píxeles en la página de la foto. El zoom y el ajuste siguen disponibles como controles flotantes abajo a la derecha, sin una fila separada bajo la imagen. Los estados de carga, los errores y la opción de reintentar permanecen visibles. Esta preferencia está activada por defecto y se guarda en este navegador.

En la página de una foto abierta, el panel de inspección empieza con los controles de revisión, sin título ni línea encima: Conservar/Sin decidir/Rechazar y después las estrellas de valoración con el botón de favorito en la misma fila. Los tres segmentos de decisión tienen etiquetas visibles e indican el estado actual. Bajo la imagen están **−**, **Ajustar** y **+**; Ajustar también termina un desplazamiento activo. Las flechas Anterior/Siguiente recorren la colección actual de la galería y cargan otra página si hace falta, incluso desde la portada de una pila. En teléfonos, el nombre del archivo puede ocupar varias líneas y los ajustes de cuadros de rostros están en **Más**.

Las flechas y la posición de la colección siguen disponibles en cada miembro de la pila y usan la posición de su portada cargada. `←`/`→` recorren la pila y continúan por la colección en sus extremos. Cuando la galería muestra un solo fotograma de una ráfaga, un bracketing, un panorama o un grupo de duplicados, las mismas teclas recorren los fotogramas del grupo en el orden de su tira y luego continúan por la colección; un fotograma que la galería oculta conserva la posición en la colección del que muestra. Cuando la galería lista varios fotogramas del grupo, o la foto está en una pila, se usa en su lugar el orden de la colección. En pantallas anchas (desde 1024 px), `↑`/`↓` saltan el conjunto y pasan a la foto anterior o siguiente de la colección o de la Línea de tiempo. El panel Detalles de la foto se organiza como el de la galería: los controles de revisión, la línea de fecha y los campos descriptivos, y después las pestañas EXIF, Calidad, Composición, Técnico e Histograma; el estado Listo sigue disponible para lectores de pantalla sin texto visual adicional.

El indicador de posición de la imagen identifica la colección. Los paneles desplegables muestran flechas que giran al abrirse. Los controles de revisión siguen primero y, en pantallas anchas, quedan fijos arriba mientras el panel se desplaza. La fecha de captura y la categoría comparten una línea; la línea siguiente muestra siempre los ajustes de captura: cámara, distancia focal, apertura, velocidad de obturación e ISO. Después vienen Descripción, Etiquetas, Ubicación y Personas, luego las pestañas de métricas y el conjunto, cuya tira muestra cinco miniaturas por fila al ancho del panel. En modo edición, una descripción, etiqueta o ubicación que falta aparece como una acción compacta **Descripción**, **Etiqueta** o **Ubicación** en lugar de un campo vacío; **Etiqueta** abre el campo de etiquetas, que Escape cierra. Las vistas de solo lectura omiten los campos vacíos. **Fuentes de metadatos** y **Archivos relacionados** cierran el panel como un acordeón que abre una sección cada vez. Fuentes de metadatos muestra Campo, Valor y Origen en una tabla; un origen común a todos los campos se indica una sola vez debajo. Archivos relacionados muestra los archivos RAW, JPEG y sidecar que están junto a la foto; la propia foto solo figura cuando su archivo falta, es un enlace o no se puede leer. La sección solo aparece cuando hay un archivo que mostrar, un grupo RAW/JPEG, un aviso o una lectura fallida; incluye directamente la agrupación Foto RAW/JPEG, sin una sección anidada. La ayuda es un icono ? junto a lo que explica: el origen de las imágenes y la ampliación junto a la barra bajo la imagen, la ayuda de metadatos y archivos relacionados junto a su contenido y la ayuda de las mediciones en la línea de la puntuación IA. Los controles de edición y etiquetas tienen áreas táctiles de al menos 44 píxeles en pantallas estrechas y con punteros gruesos, y siguen compactos en escritorio.

En teléfonos, el nombre tiene una fila de ancho completo y hasta dos líneas. Los nombres muy largos conservan el inicio y el sufijo distintivo. La lectura estrecha mantiene visible el tipo de imagen; las dimensiones que no caben siguen disponibles para lectores de pantalla. Los textos de carga y error permanecen visibles. Favoritos, zoom e iconos de cabecera tienen áreas de al menos 44 píxeles con punteros gruesos. Por debajo de 1024 px de ancho, el botón **Pantalla completa** arriba a la izquierda de la foto la muestra en toda la ventana: pellizca para ampliar, arrastra para moverte y toca dos veces para ver los píxeles reales, sin que la página se desplace. El mismo botón o **Escape** la cierra.

Al ampliar una imagen en la comparación, una miniatura muestra la foto completa y un marco rojo señala la región visible. El marco sigue el desplazamiento y el zoom, también en paneles vinculados, y desaparece al ajustar la imagen.

La página de una foto amplía hasta el 400 % de los píxeles reales de la foto (al menos 5× el tamaño ajustado). El botón **1:1** junto a **Ajustar**, un doble clic o `Z` muestra los píxeles reales, un píxel de la imagen por cada píxel de la pantalla, y el botón permanece iluminado mientras se muestran, salvo en Ajustar; un doble clic amplía donde apunta, y un segundo doble clic o `Z` vuelve a Ajustar. La rueda y el pellizco amplían alrededor del cursor o de los dedos. En una dirección en la que la foto es más pequeña que el panel, se mantiene centrada hasta que es lo bastante grande para llegar a ese punto. Una foto que Ajustar ya muestra a tamaño completo pasa en cambio a 2×. Puedes cambiar la tecla en **Personalizar atajos**.

Enfoca la imagen para usar +/−, desplazarla ampliada con las flechas y ajustarla con Inicio. Ajustada, la página muestra un renderizado de hasta 1920 px; la imagen a tamaño completo se carga al ampliar, o de inmediato en una pantalla que puede mostrar más píxeles y con un GIF, WebP o AVIF, que puede estar animado. En una pantalla HDR, la imagen a tamaño completo de un JPEG sustituye al renderizado en cuanto se carga. Una vez ajustada, las flechas vuelven a navegar; Tab sale de la imagen. Solo se anuncia un nombre de imagen al cambiar la representación. Las miniaturas de pila marcan el miembro activo y usan nombres de archivo, no rutas del servidor. La colección tiene una sola parada de Tab; `↑`/`↓`, Inicio y Fin abren la foto a la que llegan. En móviles se conservan el inicio y el sufijo distintivo de nombres largos. Los controles de revisión van primero; la fecha de captura y la categoría los siguen, con una indicación explícita de fecha ausente. **Análisis** en la cabecera y **¿Por qué esta puntuación?** en la línea de la puntuación IA abren la explicación de la puntuación. Las etiquetas largas se ajustan al panel. La lectura pequeña conserva el tipo de imagen; las dimensiones que no caben siguen disponibles para lectores de pantalla.

Cuando junto a una foto de otro formato (JPEG, HEIF, TIFF, PNG, etc.) hay un RAW con el mismo nombre, un selector en la esquina superior derecha de la imagen (**JPG | RAW**, con el formato propio de la foto primero) muestra uno u otro archivo. El RAW se ve como Facet muestra cualquier RAW: la vista previa a tamaño completo de la cámara si el archivo la contiene, o si no una conversión, según lo configurado en [Decodificación RAW](CONFIGURATION.md#decodificación-raw). Cada foto se abre con su propio archivo. Con la foto ampliada, el selector mantiene a la vista la misma parte de la imagen (una foto recortada después en un editor puede desplazarse), y el límite de zoom y **1:1** siguen los píxeles del archivo mostrado. Los recuadros de caras y objetos y las anotaciones de un plugin se ocultan sobre un RAW encuadrado de forma distinta a la foto, por ejemplo tras un recorte en la cámara. El menú **Descargar** de la página de la foto también ofrece el archivo RAW. Con varias cuentas, el RAW solo se ofrece cuando es en sí una foto de la biblioteca que la cuenta puede ver.

La imagen ampliada reserva los arrastres táctiles para desplazarla; Ajustar restaura el desplazamiento de la página. Los límites siguen la imagen ajustada en cada dirección para alcanzar todos los bordes con gran aumento y mantenerla dentro de los límites al reducir. Las descripciones y nombres largos se ajustan al panel.

### Conservar el N% superior

El control **Conservar el % superior** de la barra de herramientas (modo de edición) descarta toda la vista filtrada de una vez. Define un porcentaje. Facet clasifica la vista por la **ordenación actual** (agregada, My Taste, Mejores selecciones, nitidez…), conserva la parte superior y **selecciona el resto**. Recházalas desde la barra de acciones, tras deseleccionar las que quieras salvar.

- No se mueve ni se elimina nada; solo rellena la selección. Los rechazos siguen entrenando My Taste.
- La selección está limitada a 5000 fotos. En una vista mayor, acota el filtro (álbum, fecha, persona…).
- Con los valores por defecto de `hide_brackets` / `hide_panoramas`, un conjunto de bracketing o panorámica cuenta como **una** foto.

### Ediciones con IA

Una herramienta de IA puede traer a la biblioteca una copia editada de una foto con la herramienta del asistente `import_ai_edit` (ver [Agentes de IA](AGENTS.md)). El asistente envía la imagen misma, y Facet escribe su propia copia junto al original como `{name}_{suffix}_{revision}{ext}`, por ejemplo `IMG_3533_agy_1.JPG`, y la escanea por separado. Durante una importación Facet nunca borra ni sobrescribe un archivo.

- La galería marca una edición con ✨ **IA** en la parte superior de su miniatura. ✨ se reserva para lo que una IA hizo o eligió.
- Una edición siempre se une a la ráfaga de su original: la importación la coloca ahí y cada escaneo posterior la mantiene, sea cual sea su hora de captura. «Mejor de la ráfaga» muestra la de mayor puntuación, la edición o el original, salvo que la detección de duplicados la oculte, que hayas conservado o rechazado una de las dos, o que ya hayas revisado la ráfaga en el descarte.
- En la página de la foto, la tira de la ráfaga muestra primero los fotogramas que la galería conserva, luego las ediciones con IA, marcadas ✨ **IA**, y al final los parpadeos que oculta, marcados **PARPADEO**.

### Fotos creadas a partir de otras

Un complemento que une fotos, como [facet-merge](ADDONS.md#facet-merge), indica a Facet qué fotos usó. La página de la foto nueva muestra entonces **Creada a partir de N fotos**, y la página de cada una de ellas **Usada para crear N fotos**. Haz clic en una imagen para abrirla.

- Una foto así queda sola: Facet no la oculta como duplicado de las fotos con las que se creó ni la pone en su ráfaga, bracketing o panorámica, y **Selección** nunca la ofrece como alternativa a ellas. Si ya estaba en uno de sus grupos cuando el complemento la enlaza, sale de él enseguida, salvo de un bracketing o una panorámica donde la hayas puesto tú.
- Facet escanea la foto nueva enseguida si puedes iniciar escaneos desde el visor (`viewer.features.show_scan_button`); si no, con el siguiente escaneo.
- Facet en sí no une nada.

### Abrir una foto en un complemento

**Abrir en…** entrega una foto a un [complemento](ADDONS.md) que tiene una página propia, por ejemplo para unirla. Está en la página de la foto, en el menú contextual de una foto de la galería, y en los bracketings y panorámicas de **Selección**. La página se abre en una pestaña nueva con la ruta de la foto (en una serie, la de una de sus fotos) y el idioma de Facet.

- Aparece cuando un complemento instalado indica una página, y solo donde la página **Complementos** del menú de usuario también se abre para ti.
- Un complemento cuya página está en `localhost` solo se abre en un navegador del equipo que lo ejecuta.
- Facet no inicia ningún complemento: si la página no carga, inicia antes el complemento.

### Lista fijada por el asistente

Cuando un asistente conectado mediante [Agentes de IA (MCP)](AGENTS.md) te muestra una lista exacta de fotos, la galería la muestra en el orden del asistente. Una línea de estado indica cuántas fotos se eligieron; **Volver a la vista habitual** restaura tus filtros.

- Mientras se muestra la lista, la barra de filtros, los chips de etiquetas, los avatares de personas, **Buscar similares** y las acciones con ámbito de filtro (como **Conservar el N% superior**) están ocultos. Cambiar de álbum sigue sustituyendo la lista.
- Mostrar una lista borra tu selección y el panel lateral.
- Las escrituras del asistente aparecen sin recargar: las tarjetas modificadas se actualizan y las fotos eliminadas salen de la lista. Una foto que `cull_apply` movió o envió a la papelera permanece. Aparece un solo aviso "El asistente cambió N fotos" por cada ráfaga de cambios. Ver [Actualizaciones en vivo](AGENTS.md#actualizaciones-en-vivo).

**Chip Asistente activo.** Mientras un asistente trabaja en tu pestaña, un chip **Asistente activo** aparece en la cabecera durante unos segundos tras cada escritura o comando. Haz clic para ver **Actividad del asistente**: las últimas 50 acciones de esta sesión (se pierden al recargar), con la herramienta, el número de fotos y la hora. Las acciones que nombraron fotos tienen **Mostrar las fotos**. Cuando el asistente lo pide, la pestaña le indica sobre qué foto está tu cursor (`focused`) y qué hiciste desde su última consulta (`user_activity`). No se envía nada sin que se pida. Ver [Controla tu pestaña abierta](AGENTS.md#controlar-tu-pestaña-abierta).

**Botón de los asistentes.** El botón del robot en la cabecera (en un teléfono, una línea del menú de usuario) permite que los asistentes usen tu cuenta o los detiene a todos con una sola pulsación. Cerrar sesión también los detiene. Ver [Activar y desactivar el acceso](AGENTS.md#activar-y-desactivar-el-acceso).

### Descartar a carpeta

**Descartar a carpeta…** en la barra de acciones masivas (modo de edición) copia las conservadas, o mueve/envía a la papelera las rechazadas, a una carpeta de destino. Papelera significa la papelera del sistema, nunca un borrado permanente, y requiere `viewer.cull.allow_trash`.

- **Toda ejecución empieza como simulación.** Ves una vista previa antes de que se escriba nada; mover/enviar a la papelera solo se ejecuta con un `dry_run=false` explícito.
- La vista previa muestra una tarjeta por foto, la captura más reciente primero, 24 por página: miniatura, nombre de archivo, fecha de captura, puntuación de IA, categoría, tamaño y cuántos archivos asociados la acompañan. Encima de las tarjetas aparecen el número de fotos, el número de archivos y su tamaño total. Pulsa una foto para ampliarla junto a sus datos y todos los archivos que toca la acción; los botones de flecha o las teclas ←/→ recorren las fotos. Al mover o enviar a la papelera, **Deshacer rechazo**, en una tarjeta o en la vista ampliada, devuelve esa foto a Sin decidir y actualiza la vista previa sin ella; **Rechazar de nuevo** en el mensaje que aparece lo revierte. Cambiar una opción requiere una nueva vista previa. La confirmación de la papelera indica el número de archivos, incluidos los asociados activados.
- **Las fotos que ya no están en el disco** se cuentan en un recuadro propio. **Marcar como desaparecidas** las oculta de la galería y de las vistas previas siguientes; sus decisiones siguen entrenando My Taste. Una foto se marca cuando la carpeta de la biblioteca a la que pertenece (su directorio de escaneo) está presente y no vacía, aunque hayas vaciado o borrado su propia subcarpeta; una foto en un disco desconectado no se toca.
- **Las fotos enviadas a la papelera o movidas siguen en la biblioteca.** Sus filas y decisiones se conservan para My Taste, y cada tarjeta muestra **En la papelera**, **Movida** o **Desaparecida**. La galería, los álbumes inteligentes y el cuarto oscuro las dejan fuera; la fila **Archivos** de la pestaña Revisión las vuelve a mostrar (En el disco, Fuera del disco, Todas; «Fuera del disco» y «Todas» incluyen las fotos rechazadas). Un escaneo que vuelve a encontrar el archivo, o [revincular](RELINK.md) un archivo movido, quita la marca. Los recuentos de la barra lateral, las carpetas, la línea de tiempo, el mapa, los recuerdos, la búsqueda y las estadísticas también las dejan fuera, para que sus cifras coincidan con la galería. En una foto lógica RAW/JPEG, las vistas En disco y Ya no está en disco muestran un archivo que coincida, si lo hay. El archivo principal elegido se conserva.
- **El servidor elige los archivos según el estado de cada foto.** Copiar actúa solo sobre las conservadas, mover/papelera solo sobre las rechazadas. Todo lo demás se informa como `excluded_by_state`. El cliente no puede entregar una lista de archivos que eliminar.
- **Los acompañantes son opcionales.** Rechazar un JPEG no se lleva su RAW salvo que marques **Incluir el RAW y los archivos sidecar asociados** (`include_companions`).
- **La protección de acompañantes también se aplica a Eliminar.** Si están activados, la vista previa y la ejecución rechazan toda la solicitud antes de cambiar nada cuando un acompañante pertenece a una foto indexada oculta o el inventario no está disponible, contiene enlaces o es ambiguo. Revisa los archivos o desactiva los acompañantes para actuar solo sobre las fotos seleccionadas.
- En macOS y Windows, los RAW acompañantes conservan sus nombres en disco, incluidas las extensiones en mayúsculas; en Windows, los sidecars `.xmp` también.

**Disponibilidad de enviar rechazadas a la papelera.** La opción "Enviar rechazadas a la papelera" solo aparece cuando `viewer.cull.allow_trash` está activado *y* el paquete `send2trash` está instalado (`/api/config` informa `cull.trash_available: true`). Si no, el diálogo explica por qué: "el paquete `send2trash` no está instalado" o "un administrador deshabilitó el envío a la papelera".

**Conjuntos de varios fotogramas.** Con los valores por defecto de `hide_brackets` / `hide_panoramas`, la selección contiene solo la exposición base de un bracketing o el fotograma central de una panorámica. Así, por defecto, descartar un conjunto actúa sobre **un** solo archivo. Dos casillas opcionales lo amplían:

- **Incluir el RAW y los archivos sidecar asociados** (`include_companions`) añade el RAW del mismo fotograma y sus archivos sidecar: `.xmp`, `.acr` de Adobe (Camera Raw y Lightroom: máscaras y ediciones con IA) y `.dtdata` de darktable (máscaras ráster), también los que llevan el nombre del RAW (`shot.raf.xmp`), y el `shot.jpg.facet.xmp` propio de Facet.
- **Incluir fotogramas hermanos de la secuencia** (`include_sequence_siblings`) añade los demás fotogramas del conjunto, pero solo aquellos cuyo propio estado de conservar/rechazar coincide con la acción. Los fotogramas conservados nunca se envían a la papelera porque un hermano fue rechazado. Un fotograma que deseleccionaste nunca vuelve a incluirse.
- La vista previa siempre informa de cuántos fotogramas hermanos existen (`sequence_siblings`). `matched` distingue "nada cumplía" de un resultado vacío.
- Mover o enviar a la papelera la principal de un conjunto promueve a un hermano superviviente, de modo que el conjunto sigue visible. Lo mismo vale para la principal de una ráfaga (por ejemplo, una edición con IA que encabezaba su ráfaga): la mejor foto restante pasa a ser la principal.
- Para elegir un subconjunto exacto de un conjunto, ábrelo antes con la acción "abrir este conjunto en la galería" del detalle de la foto. Esa vista muestra todos los fotogramas que dejan los interruptores de ocultar (los parpadeos y los fotogramas rechazados se ocultan por defecto); su barra indica cuántos se ocultan y por qué, y «Mostrar todo» los recupera hasta que cierras el conjunto, solo en esta vista (las preferencias de visualización guardadas no cambian). La cabecera del conjunto en el detalle de la foto cuenta los parpadeos y marca cada uno.

Un descarte con ámbito de filtro sigue las mismas reglas de filtro que la galería, incluido el Tipo de foto. Una vista de más de 10 000 fotos se rechaza en lugar de truncarse, incluso en simulación: acótala (álbum, fecha, persona…) y reinténtalo. Detalles: [API.md](../API.md).

**Dónde puedes escribir.** Sin `viewer.export.allowed_target_dirs`, Facet escribe solo dentro de tus directorios de escaneo. Una subcarpeta del árbol de fotos (p. ej. `_rejected`) funciona sin configuración. Para una carpeta en otro lugar, añádela a `viewer.export.allowed_target_dirs`. Ver [Configuración — Destinos de exportación y descarte](CONFIGURATION.md#destinos-de-exportación-y-descarte). En Docker/Podman, las rutas se resuelven **dentro del contenedor**: ver [Despliegue — Semántica de rutas en contenedores](DEPLOYMENT.md#semántica-de-rutas-en-contenedores).

**"Acceso denegado" en cada acción.** Es un rechazo deliberado: la carpeta de destino no está permitida, o tu sesión de edición caducó. Revisa el campo `detail` de la petición fallida en la pestaña Red del navegador. Un problema real del sistema de archivos se ve distinto: éxito parcial con un recuento de `errors` distinto de cero, y el error del sistema operativo en el registro del servidor.

### Eliminar

**Eliminar** en el detalle de la foto y en la barra de selección envía los archivos directamente a la papelera del sistema (recuperable, mediante `send2trash`). Es independiente de Descartar a carpeta y del cuarto oscuro `/culling`. Usa el mismo indicador `viewer.cull.allow_trash`.

- **La entrada de la biblioteca desaparece al instante.** A diferencia de Descartar a carpeta, la fila de la foto se elimina en cuanto su archivo va a la papelera; no hace falta `--cleanup-missing-photos`. Un RAW acompañante incluido que se había escaneado como foto propia también se va.
- **Solo selección explícita.** Hasta 10000 rutas; "seleccionar todo en la vista" está deshabilitado.
- **Alcance.** Por defecto, solo el archivo nombrado. **Incluir el RAW y los archivos sidecar asociados** (`include_companions`) e **Incluir fotogramas hermanos de la secuencia** (`include_sequence_siblings`) lo amplían, como en Descartar a carpeta. Ambos están desactivados por defecto.
- **Las exposiciones base de un bracketing están protegidas.** El fotograma base de un bracketing (`sequence_ev_offset = 0`) se rechaza (`refused_bracket_lead`) salvo que incluyas los hermanos; entonces todo el bracketing se va junto. Una principal de panorámica eliminada promueve a un hermano superviviente.
- **Resultados parciales.** Cada ruta se informa por separado. Una principal de bracketing rechazada no detiene el resto. Un archivo cuyo envío a la papelera falló (`errors`) conserva su fila.
- **Archivos que ya faltan en disco.** **Eliminar también las entradas de la biblioteca cuyo archivo ya falta en disco** (activado por defecto) elimina también esas filas, informadas como `removed_missing`. Sin marcar, vuelven en `skipped` con sus filas conservadas. Una ruta fuera de los directorios de escaneo, o en una carpeta ausente o vacía (un volumen sin conexión), permanece siempre en `skipped`. Usa `--cleanup-missing-photos` para ocultar todas las fotos ausentes de la biblioteca, o añade `--purge` para eliminar sus filas.

Campos de respuesta y códigos de estado: [API.md](../API.md).

### Opciones de visualización

- **Modo de diseño**: **Cuadrícula** (tarjetas uniformes), **Mosaico** (filas que conservan las proporciones) o **Lista** (filas de metadatos), en cualquier ancho de pantalla.
- **Tamaño de miniatura**: control deslizante de altura de tarjeta/fila (120–400 px, guardado en localStorage); las miniaturas cambian de tamaño mientras lo mueves
- **Ocultar detalles**: oculta los metadatos de las tarjetas (solo en modo cuadrícula)
- **Forma de las miniaturas**: recorte cuadrado (por defecto) o la proporción original de la foto para las miniaturas sin detalles; se muestra deshabilitada mientras el modo mosaico está activo, que ya conserva la proporción, o mientras se muestran los detalles.
- **Información emergente**: cómo aparecen los detalles de la foto: **Panel lateral** (por defecto), **Al pasar el cursor**, **Clic** o **Desactivada**.
  - El panel lateral muestra los detalles completos junto a las fotos, con la misma disposición que el detalle de la foto. En **Activación del panel**, elige **Hover**, **Clic** o **Hover o clic** (por defecto). Elige una opción con clic para las pantallas táctiles; el clic solo se aplica en el modo de selección, fuera de él un toque abre la foto. El panel se abre con la primera foto sobre la que pasas el cursor, haces clic o llevas el cursor del teclado, así que hasta entonces la cuadrícula conserva todo el ancho. Conserva la última foto cuando el cursor sale de la cuadrícula.
  - En el modo de selección, hacer clic en una foto mantiene el panel en ella hasta que pulsas **Deseleccionar** (que también deselecciona la foto y cierra el panel). **Escape** hace lo mismo y borra la selección. Cuando su foto sale de los resultados (una nueva ordenación o un filtro), el panel sigue abierto, vacío hasta la siguiente foto. Fuera del modo de selección, un clic abre la foto y no mueve el panel.
  - Un botón de icono **¿Por qué esta puntuación?** al final de la línea de la puntuación de IA del panel abre el explicador de puntuación (el diálogo de crítica) para la foto que el panel mantiene.
  - El panel necesita una ventana de al menos 1280 px de ancho. Ahí, con un ratón o un panel táctil, los detalles y los filtros son dos paneles: abrir o cerrar uno no cambia el otro. Arrastra el borde interior de un panel, o enfócalo y usa Izquierda/Derecha, Inicio y Fin, para cambiar su ancho. Un doble clic en él devuelve el ancho predeterminado. El navegador recuerda el ancho; una ventana pequeña estrecha los paneles para que las fotos conserven su espacio. En un dispositivo táctil los dos comparten un solo cajón a la derecha, y abrir los filtros oculta los detalles. Donde el panel no puede acoplarse, un **Panel lateral** guardado muestra los detalles en la burbuja flotante, y **Escape** la cierra.
  - **Al pasar el cursor** y **Clic** muestran una burbuja breve: categoría, agregada y posición, estética, composición, nitidez, exposición y los ajustes de captura. Las listas largas de etiquetas o personas se reparten en varias líneas dentro de la burbuja. La burbuja de **Clic** solo aparece en el modo de selección; en teléfonos, donde la información emergente se desactiva al seleccionar, no está disponible, así que usa Al pasar el cursor o Panel allí.
  - Por debajo de 768px, **Al pasar el cursor** está desactivado salvo que ya esté seleccionado; cambiar el tamaño conserva el activador guardado. En dispositivos táctiles también está desactivado, igual que **Hover** en **Activación del panel**, porque un toque no puede mantener el cursor. En **Activación del panel**, la parte de clic de **Clic** y **Hover o clic** solo se aplica en el modo de selección.
- **Posición de los filtros / Posición de los detalles de la foto**: el lado de la ventana en el que se abre cada panel: **A la derecha** (por defecto) o **A la izquierda**. Con los dos en el mismo lado, los filtros quedan en el borde de la ventana y los detalles junto a las fotos. A la izquierda, los detalles conservan su espacio hasta que `I` los cierra, para que las fotos nunca se muevan bajo el puntero: está vacío antes de la primera foto y sigue mostrando la última después de **Deseleccionar** o **Escape**. Cerrados con `I`, vuelven con `I`, con otra elección de lado o de **Tooltip**, tras recargar la página o tras visitar otra página del menú principal. Disponible donde son dos paneles separados, para los detalles solo cuando **Tooltip** está en **Panel lateral**; se guarda por navegador.
- **Personalizar los botones de la tarjeta**: reordena y muestra/oculta los botones de la fila que aparece al pasar el cursor sobre una tarjeta. Hay nueve acciones: buscar similares, por qué esta puntuación, escribir metadatos, asignar un rostro, abrir el grupo de duplicados, el grupo de ráfaga, el conjunto de bracketing/panorámica o la pila de fotos, y abrir la página de la foto. Los botones de grupo solo aparecen en las fotos de un grupo así. Los botones de grupo de duplicados y de pila de fotos están activados por defecto; los demás son opcionales. Se guarda por navegador.
- **Ocultar parpadeos**: oculta las fotos con parpadeos detectados
- **Solo parpadeos / Solo duplicados**: muestra solo las fotos con parpadeo, o todos los miembros de cada grupo de duplicados. Los interruptores de ocultar se suspenden en esa vista.
- **Mostrar solo rechazadas**: lista solo tus fotos rechazadas. Procésalas con seleccionar todo y **Descartar a carpeta**, o con **Enviar todas las rechazadas a la papelera (del sistema)** en Descarte. Ambos limitan el ámbito del filtro a 10 000 fotos; acota por fecha o álbum para más, y desactiva los filtros que ocultan grupos para incluir todos los fotogramas rechazados. Deshabilitado mientras hay un estado de revisión seleccionado.
- **Mejor de ráfaga**: muestra solo la foto mejor puntuada de cada ráfaga, o las que conservaste al descartar. Si rechazas la foto que se muestra, otra de la ráfaga o de los duplicados ocupa su lugar, salvo que todas estén rechazadas: al momento en el descarte, y si no, en la siguiente detección de ráfagas o de duplicados. Con cuentas de usuario, una foto que alguien conservó mantiene ese lugar aunque tú la rechaces (tu galería puede entonces no mostrar ninguna del grupo), y esa detección no tiene en cuenta los rechazos. Si la foto mejor puntuada es un duplicado oculto, la copia visible ocupa su lugar cuando está en la misma ráfaga. La exposición base de un bracketing y el fotograma central de una panorámica también siguen visibles, igual que con **Ocultar duplicados**.
- **Mejor del horquillado**: muestra solo la exposición base de cada bracketing. **Activado por defecto.** Independiente de Mejor de ráfaga, porque la principal de la ráfaga de un bracketing no siempre es su exposición base.
- **Mejor del panorama**: muestra solo el fotograma central de cada conjunto de panorámica o panorámica HDR. **Activado por defecto.**
- **Desplazamiento infinito**: las fotos se cargan al desplazarte
- **Desplazamiento rápido (virtualizado)**: renderiza solo las filas cercanas a la ventana, de modo que el desplazamiento profundo sigue siendo rápido. Activado por defecto. Desactívalo en la ventana emergente **Visualización** si tienes problemas de diseño. El modo cuadrícula con detalles visibles siempre se renderiza por completo. Se guarda en localStorage (`facet_virtual_scroll`).

### Fotos similares

Haz clic en **Similar** en una foto y elige un modo:

- **Visual** (por defecto): similitud pHash (30 %) + similitud CLIP/SigLIP (70 %). Cuando dos fotos comparten solo una de las dos señales, cuenta con su peso completo; las fotos que no comparten ninguna nunca se listan. Se devuelven todas las coincidencias por encima del umbral, página a página. Si la foto no tiene ninguna señal, reescanéala con `--force` (un simple `python facet.py <dir>` omite los archivos procesados).
- **Color**: intersección de histogramas (70 %) + distancia de saturación (10 %) + distancia de luminancia (10 %) + bonificación monocroma (10 %). Prefiltra por el indicador monocromo y el rango de saturación.
- **Persona**: fotos con la misma(s) persona(s), por `person_id` cuando está disponible; si no, por similitud de embeddings faciales.

El **control deslizante del umbral de similitud** (0–90 %) define lo estricta que es la coincidencia (no en el modo persona). Los resultados se desplazan sin fin.

### Chips de filtro

Los filtros activos aparecen como chips que se pueden quitar, con recuentos, en la parte superior de la galería.

### Tags manuales

Los tags manuales son etiquetas que escribes tú mismo, guardadas junto a las etiquetas de IA. Se almacenan aparte (`photo_manual_tags`, no la columna `tags` de la foto), así que los reescaneos y reetiquetados nunca las borran.

- **Dónde se muestran.** El detalle de la foto distingue las etiquetas manuales de las de IA. Las tarjetas con detalles y las informaciones emergentes incluyen ambas en la navegación por etiquetas, sin nombres duplicados.
- **Quién puede editarlas.** Los usuarios de edición. En una instalación sin `viewer.edition_password` son de solo lectura. Las etiquetas de IA no se pueden quitar.
- **Edición masiva.** Selecciona fotos y usa **Editar etiquetas** (**Acciones → Editar metadatos** en la barra de selección, hoja de Acciones móvil o menú contextual). Añadir/Quitar cambia una etiqueta; Reemplazar acepta una etiqueta por línea; Borrar quita todas las etiquetas manuales. Antes de Aplicar, la vista previa muestra los destinos capturados y los valores mixtos conocidos, incluidas las selecciones de toda la vista. Añadir omite las fotos que ya tienen 50 etiquetas manuales; un Reemplazar inválido se rechaza antes de que esa solicitud escriba nada. El `count` de la API informa de las filas de etiquetas modificadas, no del número de fotos. Se conservan las etiquetas de IA. Cada solicitud es atómica, pero un lote con varias solicitudes no lo es; un resultado incierto de Reemplazar/Borrar requiere inspección antes de otro intento.
- **Formato.** Las etiquetas se recortan, se pasan a minúsculas y se colapsan los espacios (NFC). Máximo 64 caracteres, máximo 50 por foto. Se rechazan las etiquetas vacías, las comas y los caracteres de control. Una etiqueta igual a una de las etiquetas de IA de la foto no se guarda.
- **La búsqueda y los filtros las ven.** El filtro de etiquetas, la búsqueda de texto, la búsqueda semántica (`/api/search`, salvo el ámbito de texto solo de leyendas), el desplegable de etiquetas, las estadísticas y las exportaciones de sidecar/incrustación/Lightroom usan etiquetas de IA + manuales. La búsqueda de texto encuentra un tag manual como frase completa.
- **Excepciones.** Las cápsulas cuentan solo las etiquetas de IA. Los tags manuales nunca afectan a las puntuaciones, categorías ni momentos narrativos.
- **Ocultas en los enlaces compartidos.** Quienes ven un enlace compartido nunca las ven. Un álbum inteligente compartido sigue aplicando el filtro guardado del propietario.
- **Compartidas por todos los usuarios.** En modo multiusuario, cualquier usuario de edición puede quitar un tag que añadió otro.
- **No se pueden deshacer.** [Deshacer](#deshacer) no las cubre. Una etiqueta quitada puede volver desde un sidecar; ver [Reglas de conflicto](INTEROP.md#reglas-de-conflicto).
- **Etiquetas importadas.** `--import-sidecars` guarda las palabras clave desconocidas del sidecar (que no sean etiquetas de IA ni nombres de personas) como tags manuales con origen `xmp`.
- **Ligadas a la ruta del archivo.** Mover o renombrar un archivo hace perder sus tags manuales.

#### Etiquetas de álbum

Una etiqueta manual puede decir **qué muestra la foto** (`barco`, `atardecer`) o **cómo están organizadas tus fotos**: el evento, una parte de él, quién la hizo (`club/feria/inauguración`, `photographer[lee]`). Marca las del segundo tipo como **etiqueta de álbum** y Facet las ofrece donde buscas fotos, en lugar de listarlas con el contenido de la foto.

- **Marcar.** Selecciona fotos, abre **Editar etiquetas**, escribe la etiqueta, activa **Etiqueta de álbum** y elige **Añadir**; la vista previa indica qué va a cambiar. **Cambiar solo la marca** marca o desmarca una etiqueta sin añadirla a las fotos seleccionadas: para deshacer una marca, escribe la etiqueta, desactiva la casilla y elige esa opción. La marca pertenece a la etiqueta, no a la foto: se aplica a toda la biblioteca y a todos los usuarios. Un nombre que también es una etiqueta de IA no se puede marcar. El filtro de etiquetas, la búsqueda, los sidecars y las exportaciones tratan una etiqueta de álbum como cualquier etiqueta manual.
- **Página de la foto.** La lista de etiquetas de la foto, las tarjetas de la galería y las informaciones emergentes omiten las etiquetas de álbum. **Editar etiquetas** las sigue listando y permite quitarlas.
- **Parte y Fotógrafo.** Dentro de un álbum, el panel **Contenido** de la barra lateral ofrece dos listas más, creadas a partir de las etiquetas de álbum que llevan sus fotos. **Parte** contiene el último nivel de cada etiqueta, por ejemplo *inauguración (100)*, *puestos (400)*, *concierto (500)*. **Fotógrafo** contiene los nombres escritos como `photographer[<nombre>]`. Las dos se combinan: *inauguración* y *lee* muestra las fotos que lee hizo de la inauguración. Los recuentos siguen los demás filtros, pero no la elección hecha en la otra de estas dos listas. Una lista con una sola entrada no se muestra, salvo que esté filtrando. Las listas no se muestran durante una búsqueda semántica.
- **No se guardan.** Parte y Fotógrafo son una vista dentro del álbum. No se guardan en las reglas de un álbum inteligente, y al abrir un álbum empiezan sin aplicar.
- **Lista de etiquetas.** El filtro **Etiqueta** muestra las etiquetas de álbum en un grupo propio, para que no quiten sitio a las demás.
- **Nombres.** `/` separa niveles (`grupo/evento/parte`). Una etiqueta que tiene niveles más profundos en el álbum, como el propio evento, no se ofrece como parte, ni tampoco un nivel situado bajo un fotógrafo (`photographer[kim]/móvil`).
- **Renombrar.** Una etiqueta de álbum renombrada en el gestor de palabras clave sigue siendo una etiqueta de álbum. Si se fusiona con un nombre que ya existe, adopta el tipo de ese nombre.

## Panorámicas y bracketing de exposición

Los fotogramas de una panorámica están pensados para coserse y los de un bracketing para fusionarse; no son tomas que compiten. La detección de ráfagas por sí sola los agruparía y ocultaría todos menos uno, así que Facet detecta estos conjuntos por separado.

**En la galería.** `Mejor del horquillado` y `Mejor del panorama` (ambos activados por defecto) muestran un fotograma por conjunto: la exposición base de un bracketing, el fotograma central de una panorámica. Ese fotograma lleva un pequeño icono junto a la estrella y el corazón: barrido simple, barrido HDR o bracketing de exposición. El icono aparece solo mientras el interruptor oculta el resto del conjunto.

**En el descarte.** El menú de granularidad ofrece `Horquillados de exposición`, `Panorámicas` y `Panorámicas HDR` como flujos propios, que nunca se mezclan con `Todas`. Todos los fotogramas empiezan conservados, y confirmar un conjunto no registra pares de comparación, de modo que el clasificador no se entrena con cómo se hizo un conjunto.

**Corregir un conjunto.** La detección falla en cerca del 4 % de los conjuntos. Las correcciones son persistentes: sobreviven a todas las ejecuciones de detección posteriores. Ambas requieren el modo de edición, al menos dos fotogramas, y se pueden deshacer desde la barra de aviso.

- **Falso positivo** (no es una panorámica, o simple frente a HDR): usa el menú de corrección de la barra de acciones del grupo en el descarte.
- **Panorámica no detectada**: selecciona sus fotogramas en la galería y elige *Acciones* → *Marcar como serie* → *Marcar como un panorama*.

**Marcar un bracketing no detectado.** Para una escalera de exposición detectada como una ráfaga normal:

- En el cuarto oscuro, un grupo de ráfaga simple (sin ningún fotograma ya en un bracketing o panorámica) ofrece *Marcar como serie de exposición*.
- En la barra de selección de la galería, abre *Acciones* → *Marcar como serie* → *Marcar como un horquillado*.
- Los fotogramas deben formar una escalera real: al menos 2 fotogramas, cada uno con datos de exposición (diafragma, velocidad de obturación, ISO) y una fecha de captura, y dos nunca con el mismo valor de exposición. Si no, la marca se rechaza con un mensaje y no se guarda nada.
- Marcar fotogramas que se solapan con un bracketing marcado existente lo amplía. El conjunto combinado debe seguir siendo una escalera válida.
- El flujo del cuarto oscuro oculta los fotogramas rechazados, así que una marca desde el cuarto oscuro nunca incluye un peldaño rechazado.
- Un grupo `bracket` ofrece en su lugar *Descartar la corrección*.
- Si un fotograma marcado desaparece o pierde sus datos de exposición o de fecha, todo el conjunto espera hasta que todos los miembros vuelvan a cumplir los requisitos.
- **Marcar prevalece sobre la detección de panorámicas**: una panorámica detectada que contiene fotogramas marcados se descarta en la siguiente ejecución.

**Las correcciones se aplican en la siguiente ejecución de detección.** Una corrección se guarda al instante y se muestra como pendiente: una insignia de reloj en la miniatura de la galería, un chip *Corrección pendiente* en el descarte. La página de descarte muestra un banner con un botón **Volver a ejecutar la detección**. El filtro *Correcciones de panorama* de la barra lateral (solo edición, en la pestaña Revisión) lista las correcciones pendientes de toda la biblioteca. *Descartar la corrección* quita una más tarde.

Si falla una comprobación de estado, la página de descarte la reintenta. Tras tres comprobaciones fallidas seguidas, o si el servidor no puede confirmar el resultado de esta ejecución, el recordatorio sigue visible. Es posible que la detección siga en curso.

**Ajustarla.** La pestaña Panorámicas bajo Comparar contiene los umbrales calibrados: fotogramas mínimos, barrido mínimo, mayor intervalo y dispersión de exposición HDR. Guardarlos no cambia nada hasta que vuelvas a ejecutar la detección (el botón está junto a Guardar). Ver [CONFIGURATION.md](CONFIGURATION.md#detección-de-panorámicas).

## Gestión de personas

> Explorar personas está abierto a todos los visores; renombrar, fusionar, cambiar avatares y asignar rostros requieren `[Edition]`.

### Filtro de persona

El desplegable lista las personas con miniaturas de rostro. Haz clic en una para filtrar la galería.

### Galería de persona

Haz clic en el nombre de una persona para ver todas sus fotos en `/person/<id>`. En la página de gestión de personas, hacer doble clic en una tarjeta (con nombre, sin nombre en «Por nombrar» o ignorada) abre la galería con las fotos de esa persona; los dobles clics en el campo de nombre, la casilla y los botones quedan para ellos.

**Nombrar desde la galería.** Cuando la galería está filtrada por una persona (`?person_id=95`), su etiqueta en la fila de filtros activos muestra su cara y su nombre, o **Sin nombre**, resaltado con un contorno como recordatorio (en teléfonos solo la cara, con el nombre como información emergente); su × (**Quitar del filtro**) quita a la persona del filtro. Para los usuarios de edición hay dos botones antes de la ×. **Renombrar** (el lápiz) renombra a la persona allí mismo: el campo de nombre muestra «¿Quién es? Escribe o elige un nombre» para una persona sin nombre y «Renombrar o fusionar con…» para una con nombre, sus sugerencias muestran la cara, el nombre y el número de fotos de cada persona, y **Guardar** o **Cancelar** lo cierra (Escape también cancela). El nombre siempre se guarda primero (`POST /api/persons/{id}/rename`); si otros grupos ya lo llevan (sin distinguir mayúsculas ni espacios, estén o no entre las sugerencias), la etiqueta ofrece después la misma fusión que la página Gestionar personas (ver **Renombrar** más abajo), y tras una fusión la galería pasa a la persona que se conserva. **Más** (⋮) abre el menú de la persona: **Ver todas las fotos de {name}**, **Buscar más caras de {name}** e **Ignorar** (**Restaurar** para una persona ignorada). Cuando las opciones de ocultación de la galería dejan fuera de la vista algunas fotos de la persona, los avisos de la galería indican cuántas, desglosadas en fotos de ráfaga, de parpadeo, duplicadas, de horquillado y de panorámica, para que las muestres antes de nombrar.

### Página Gestionar personas

En modo edición la página tiene cuatro pestañas: **Con nombre (N)**, **Por nombrar (N)**, **Revisar coincidencias** y **Sin asignar**. Se abre en **Con nombre**, salvo que el enlace indique otra pestaña. **Por nombrar** lista los grupos sin nombre, cada uno con un campo de nombre; **Con nombre** reúne a las personas con nombre, con las ignoradas en una sección plegable **Ignoradas** al final. Los usuarios de solo lectura ven únicamente la cuadrícula de personas con nombre. Las sugerencias de nombre, aquí como en la etiqueta de persona de la galería y en el menú de caras de la foto, muestran la cara, el nombre y el número de fotos de cada persona. En **Por nombrar** el menú de orden ofrece **Cantidad de caras** y **Más recientes**. Cuando no queda nadie por nombrar, la pestaña muestra «Todos tienen nombre. Las caras nuevas que necesiten un nombre aparecerán aquí.»

**Revisar coincidencias** y **Sin asignar** muestran cada cara como una miniatura cuadrada. Las caras se agrupan en un panel por persona sugerida, encabezado con la foto, el nombre y el número de caras de esa persona; en **Revisar coincidencias** las caras sin sugerencia (**Sin persona sugerida**) van al final. Haz clic en una miniatura para seleccionarla; una miniatura sin persona abre en su lugar el selector de persona. Una miniatura muestra su similitud con la persona sugerida, y un icono de aviso cuando su cara no se puede comparar. El menú ⋮ de cada miniatura ofrece **Abrir foto en una pestaña nueva**, las demás personas sugeridas cuando hay varias, **Elegir persona**, **No es** *nombre* y **Omitir por ahora**. **Seleccionar todo** en la cabecera de un grupo selecciona todas las caras de ese grupo. Mientras haya caras seleccionadas, una barra al pie de la pantalla muestra cuántas, **Limpiar** y **Revisar N asignaciones**, que abre la confirmación. Al desplazarse hasta el final de la lista se carga la página siguiente; tras un error de lectura, **Reintentar** continúa desde esa página.

Ábrela desde el botón de la cabecera o `/persons`:

| Acción | Cómo |
|--------|------|
| **Fusionar** | Selecciona la persona de origen, haz clic en el destino, confirma |
| **Eliminar** | **Eliminar** en el menú ⋮ de la tarjeta de la persona |
| **Renombrar** | **Renombrar** en el menú ⋮ de la tarjeta de la persona edita el nombre en línea. Si otros grupos ya llevan ese nombre (sin distinguir mayúsculas ni espacios alrededor), una confirmación muestra una ficha por persona (cara, nombre, número de caras), todas seleccionadas, con la persona que se conservará marcada: la más grande de las seleccionadas, que conserva su grafía. Deselecciona a un homónimo, o cancela, para mantenerlo aparte. Una fusión no se puede deshacer |
| **Dividir** | **Separar** en el menú ⋮ de la tarjeta de la persona: selecciona un subconjunto de los rostros de la persona y sepáralos en una persona nueva |
| **Buscar más caras** | **Buscar más caras** en el menú ⋮ de la tarjeta de una persona, o **Buscar más caras de {name}** en un menú de persona, lista las caras que se le parecen, las más parecidas primero, comparadas con el centroide de la persona (`GET /api/person/{id}/possible_faces`). En **Qué caras incluir**, tres chips muestran cada uno su número: **Sin grupo** y **Grupos sin nombre**, activados por defecto, y **Personas con nombre**, desactivado. Una cara que pertenece a una persona con nombre lleva una etiqueta **de {name}**, y al marcar una aparece un aviso de que añadirla la pasa a esta persona. Sobre las caras, **Grupos parecidos** lista otros grupos cuyo centroide se parece al de esta persona (los sin nombre, más los con nombre mientras **Personas con nombre** está activado); cada uno muestra su foto, su nombre o **Grupo sin nombre**, su número de caras y **{percent} % parecido**, con **Fusionar todo** para incorporar el grupo entero a esta persona. Fusionar un grupo con nombre pide confirmación, y una fusión no se puede deshacer. Cada cara lleva **Fuerte** (50 % de parecido o más) o **Posible**, con su porcentaje, y **Cuánto parecido** fija el umbral: un botón de barras de señal que muestra `≥NN%` y abre el menú de niveles, con cinco niveles, **Muy estricto** 60 %, **Estricto** 50 %, **Normal** 35 % (por defecto), **Amplio** 25 % y **Muy amplio** 20 %. Si ninguna cara alcanza el umbral, el diálogo muestra «Ninguna cara se parece a {name} (la más cercana: N %).» y ofrece **Probar Amplio** o **Incluir personas con nombre**. Si una búsqueda tuviera que comparar demasiadas caras, busca solo entre las caras sin grupo; si siguen siendo demasiadas, pide un **Año** en el que buscar. **Seleccionar las fuertes**, Mayús+clic para un rango y Espacio sobre la cara enfocada agilizan la selección, y el botón Añadir muestra cuántas hay marcadas. Añadir recalcula el centroide, así que la siguiente ronda se ordena según lo que acabas de confirmar; las caras que dejas sin marcar no se vuelven a ofrecer mientras el diálogo esté abierto |
| **Ignorar** | Ignorar un grupo (personal, desconocidos): **Ignorar** en el menú ⋮ de una tarjeta, también en las tarjetas «Por nombrar». Las personas ignoradas salen de la lista, «Por nombrar», los filtros, las sugerencias de fusión y la búsqueda de caras, y aparecen en la sección plegable **Ignoradas** al final de la pestaña **Con nombre**, con **Restaurar** (`GET /api/persons?hidden_only=true`). Usa el mismo indicador `is_hidden` que antes. Ignorar se aplica al instante y muestra durante 10 segundos un aviso con **Deshacer**, aquí y en cada menú de persona. |

### Caras en la foto

En la vista de foto aparece un recuadro alrededor de cada cara detectada mientras el puntero está sobre la foto, y al pasar por una cara se muestra su nombre (recuadro rojo: aún sin nombre). Los recuadros siguen el zoom y el desplazamiento, y arrastrar o hacer doble clic sobre una cara sigue desplazando o ampliando. El recuadro de una cara sin nombre además es discontinuo, para no depender solo del color, y cada recuadro tiene un contorno oscuro para verse sobre cualquier fondo. Salvo que los recuadros estén en **Desactivado**, con el teclado Tab pasa de una cara a otra, cada una anunciada por su nombre (o como cara desconocida), e Intro o Espacio abre su menú. En una pantalla táctil, un toque abre el menú de una cara solo mientras se muestran los recuadros (los recuadros están en **Siempre**, o, salvo en **Desactivado**, la cara es de la persona por la que se filtró la galería); si no, tocar la foto no hace nada con la cara. En modo edición, hacer clic en una cara abre un menú: **Cambiar de persona…** (o **Nombrar esta cara…**) para elegir una persona existente o escribir un nombre nuevo, **Buscar más caras de …** para esa persona y **No es …** para quitar solo esa cara a esa persona (`POST /api/face/{id}/unassign`); sus otras caras en la foto siguen asignadas a ella. No se dibujan las caras cuyas dimensiones guardadas no son fiables. Los recuadros vienen de `GET /api/photo/faces`, que devuelve el `box` de cada cara normalizado al encuadre. Toda cara que pertenece a una persona, con o sin nombre, ofrece también **Ver todas las fotos de …** (o **Ver todas las fotos de este grupo**), que abre la galería filtrada por esa persona; esto funciona también en modo de solo lectura. Un botón de la barra alterna los recuadros entre tres estados, que se recuerdan por navegador: **Desactivado** (sin recuadros, y las caras no se pueden pulsar ni enfocar), **Al pasar el puntero** (el predeterminado, como se describe arriba) y **Siempre** (todos los recuadros y nombres quedan visibles). Si la galería está filtrada por una persona, sus caras quedan enmarcadas con un trazo más grueso, salvo que los recuadros estén en **Desactivado**. **Usar como foto de …** convierte la cara pulsada en la foto de la tarjeta; una persona que recibe caras sin tener foto obtiene automáticamente la más fiable. En la galería cada persona seleccionada tiene un borde de chip de color y contornos de cara correspondientes en las miniaturas. **Visualización → Mostrar contornos de caras** oculta o restaura estos contornos sin cambiar filtros; el navegador recuerda la elección. En la lista **Personas** del panel derecho, hacer clic en el avatar de una persona abre el mismo menú que hacer clic en el recuadro de esa cara, incluso con los recuadros en **Desactivado**; **Ver todas las fotos de …** en ese menú abre la galería.

Para un anuncio o una detección falsa, abre el menú del recuadro del rostro y elige **Ignorar esta detección**. Solo esa detección se elimina de los recuadros, las personas y el reconocimiento; la foto y sus puntuaciones no cambian. **Deshacer** está disponible durante 10 segundos. La corrección persiste al extraer rostros si coinciden la imagen original y el modelo de reconocimiento. Una imagen sustituida o una ruta reasignada sin verificar no se oculta. Ignorar un grupo de personas sigue siendo una acción distinta.

Para actualizar una base del visor con correcciones de detección activas, las fotos originales deben estar montadas; se respetan las rutas configuradas. Si los originales están desconectados, se rechaza la actualización antes de modificar la base de destino.

### Marcar una cara no detectada

En modo de edición, abre una foto y elige **Marcar un rostro ausente**, incluso cuando no se detectó ningún rostro. Dibuja un rectángulo (o escribe sus coordenadas), elige una persona existente o escribe un nombre nuevo, y pulsa **Guardar**. Cancelar no guarda nada.

Al guardar, editar o eliminar un rostro manual, los recuadros y las personas de la foto se actualizan sin volver a abrirla.

- Usa el mismo editor para ajustar, reasignar o quitar una marca manual.
- Las marcas manuales siguen ligadas a su persona a través de los reescaneos y la sincronización del visor. No entrenan el reconocimiento ni cambian las puntuaciones de calidad facial.
- El editor trabaja desde la imagen original, de modo que las fotos RAW y giradas encajan. Sin el original puedes listar y quitar marcas, pero no dibujar.
- Una marca que no se puede verificar se muestra como **Requiere revisión**. Las marcas de compilaciones de vista previa anteriores necesitan una revisión: abre el original, edita y guarda la marca.
- Una imagen sustituida marca sus marcas. Un retoque sutil o un pequeño recorte del mismo tamaño puede pasar desapercibido. Las escrituras de metadatos, los remontajes y otros equipos mantienen las marcas al día.
- El editor reutiliza un fotograma decodificado de hasta 128 MiB; los fotogramas mayores pueden necesitar otra decodificación. El límite es fijo.
- Las marcas eliminadas siguen eliminadas durante la sincronización posterior.
- Los cambios viven en la base de datos de la biblioteca; los originales y los sidecars no se tocan.

> **Advertencia:** una reconstrucción forzada de la base de datos del visor sustituye las ediciones exclusivas del visor, incluidas las marcas manuales, por las de la base de datos de origen. Expórtalas o haz una copia de seguridad antes. La sincronización incremental conserva las marcas manuales y la mayoría de las demás ediciones, pero toma del origen las personas (nombres, fusiones, personas ocultas) y las leyendas ([detalles](COMMANDS.md#mantenimiento-de-la-base-de-datos)).

El ajuste heredado `viewer.performance.face_cache_size` se ignora y se puede quitar.

**Objetos.** El mismo editor puede marcar un objeto en su lugar: elija **Objeto**, dibuje el rectángulo, escriba una etiqueta (por ejemplo «tarta de cumpleaños») y guarde. Los objetos se muestran como rectángulos azules con etiqueta sobre la foto, la búsqueda de la galería los encuentra por su etiqueta y los asistentes pueden leerlos (`GET /api/photo/objects`, o el campo `objects` de la herramienta `get_photo`) para saber a qué zona se refiere. Las marcas siempre las dibuja usted, nunca se detectan automáticamente: indican a un asistente dónde actuar, por ejemplo un rectángulo con la etiqueta «quitar» sobre una de tres botellas de una foto. Un objeto nunca es una cara: no afecta a la detección, al agrupamiento, a las personas ni a las puntuaciones de cara. Si las capas de caras y objetos no se cargan, cada una tiene su propio botón de reintento etiquetado sobre la foto. Reintentar una no vuelve a cargar la otra. El botón de caras se oculta cuando los recuadros de cara están desactivados.

## Anotaciones de fotos

Un plugin puede guardar etiquetas de lo que hay en una foto, por ejemplo las estrellas y los planetas que ha encontrado un plate solver. Cuando la foto abierta las tiene, la página de la foto puede dibujarlas sobre la imagen.

- **Activarlas.** Un botón con forma de etiqueta aparece en la barra de herramientas de la página de la foto (en el menú **Más** en un teléfono). Muestra u oculta las anotaciones. Este navegador recuerda la elección para todas las fotos anotadas. Al principio las anotaciones están ocultas.
- **Lo que se ve.** Los puntos reciben un pequeño anillo, las regiones un círculo y las figuras sus líneas. Cada grupo tiene su propio color de etiqueta. El dibujo sigue el zoom y el desplazamiento. Señale un marcador, o tóquelo en una pantalla táctil, para leer su grupo, su puntuación y sus valores. Con el teclado, Tab va a un marcador; desde ahí Izquierda y Derecha recorren todos los marcadores a lo ancho de la imagen, Arriba y Abajo de arriba abajo, e Inicio y Fin van al primero y al último. Las flechas vuelven a pasar las fotos cuando sale de los marcadores. Cuando dos etiquetas se solaparían, solo se escribe la de mayor puntuación; la otra aparece al señalar su marcador o al llegar a él con las flechas. Las anotaciones creadas para una imagen de otra proporción no se dibujan, y el panel de detalles lo indica.
- **Filtros.** Mientras las anotaciones están visibles, el panel de detalles tiene un bloque por plugin: una casilla por grupo, un control deslizante para la puntuación mínima que se muestra y otro para cada valor que ofrece el plugin (por ejemplo la magnitud más débil). Un elemento sin ese valor sigue visible. **Mostrar puntuaciones** añade la puntuación a cada etiqueta. **Mostrar miembros** muestra también las partes de una figura, como las estrellas de una constelación, que están ocultas mientras se muestra la figura.
- **Valores predeterminados.** Cada plugin fija los valores iniciales. Sus cambios se aplican al momento y este navegador los recuerda por plugin. El botón de restablecer borra también lo que este navegador ha guardado y vuelve a los valores del plugin.

Cómo guarda un plugin las anotaciones: [plugins/examples/README.md](../../plugins/examples/README.md#photo-annotations).

## Activador de escaneo

Inicia un escaneo desde el navegador. El botón Escanear aparece cuando se cumplen **ambas** condiciones:

- `viewer.features.show_scan_button` es `true` (se distribuye como **`false`**).
- Tienes acceso de escaneo: el rol `superadmin` en modo multiusuario, o una sesión de edición en una instalación de un solo usuario con un `viewer.edition_password` no vacío.

En una instalación abierta de un solo usuario (`viewer.edition_password` vacío, el valor predeterminado), nadie puede escanear desde el navegador. Excepción: con `viewer.trusted_local_editing`, una sesión de navegador local de confianza, o un asistente local con un token de edición completa, puede escanear sin `show_scan_button` ni contraseña de edición.

La galería vacía ofrece **Escanea fotos para empezar**. Cuando esta página no puede iniciar un escaneo, una instalación de un solo usuario muestra en su lugar el comando que hay que ejecutar, para Docker y para una instalación sin él, y un botón para desbloquear la edición si eso es lo único que falta. **Buscar fotos nuevas** también está en el área de navegación global a cualquier anchura. Ambos abren el lanzador de escaneo. Una galería vacía abierta mientras se ejecuta un escaneo iniciado por el visor (desde otra pestaña, o desde la barra de menús de la app para macOS) lo abre sola y muestra ese escaneo (uno ejecutado con `facet.py` en un terminal no se muestra):

- Elige una carpeta de la lista (primero su nombre, debajo su ruta completa) e inicia el escaneo. Si solo hay una carpeta configurada, ya aparece seleccionada.
- Durante el escaneo, el diálogo muestra sus tres etapas (**Buscar**, **Analizar**, **Organizar**), qué hace el paso actual en palabras sencillas («Buscando el sujeto principal»), cuántas fotos abarca el escaneo y cuántas están listas, y cuánto falta aproximadamente para terminar el análisis (la etapa Organizar no tiene estimación). Encima de los pasos, las fotos que el escaneo ha añadido a la biblioteca van llenando un pequeño panel a medida que llegan, las más recientes primero, así que un primer escaneo largo muestra cómo va tomando forma tu biblioteca (volver a escanear fotos que ya están en la biblioteca lo deja vacío); el panel se aparta mientras el registro técnico está abierto y se queda quieto cuando el sistema pide reducir el movimiento. Las líneas de salida sin procesar quedan plegadas bajo **Registro técnico**, que mantiene a la vista la línea más reciente y se abre solo cuando un escaneo falla.
- **Seguir en segundo plano** cierra el diálogo sin detener el escaneo; **Detener escaneo** lo detiene.
- La galería se actualiza cuando termina el escaneo, y un mensaje indica cuántas fotos nuevas se añadieron.
- El escaneo ejecuta `facet.py` en segundo plano; un escaneo a la vez.
- La lista de directorios combina los `directories` de cada usuario, los directorios compartidos, los destinos de `path_mapping` y `viewer.scan_directories`. Define `viewer.scan_directories` (p. ej. `/data/photos`) para que las instalaciones de un solo usuario y Docker tengan un destino.

No se necesita GPU: ver [¿Qué perfil se ajusta a mi hardware?](INSTALLATION.md#qué-perfil-se-ajusta-a-mi-hardware) y [Sin tarjeta gráfica](INSTALLATION.md#sin-tarjeta-gráfica). El escaneo se ejecuta en el equipo del visor, así que es más rápido cuando ese equipo tiene GPU.

Para repuntuar fotos existentes sin escanear archivos nuevos, usa `POST /api/scan/recompute` (solo edición): ver [Prioridad de categorías y contextos de puntuación](#prioridad-de-categorías-y-contextos-de-puntuación).

## Búsqueda semántica

Escribe una consulta como "atardecer sobre montañas" y obtén las fotos que coinciden. El ranking suma la similitud de embeddings CLIP/SigLIP y la coincidencia de texto FTS5 BM25 (leyendas, etiquetas, nombre de archivo, cámara y objetivo). La mejor coincidencia de texto vale una cantidad fija de similitud, definida para cada modelo, así que una foto que muestra muy claramente el motivo puede aparecer antes que otra que solo tiene la palabra en el nombre de archivo. Si una palabra de la búsqueda parece un nombre de archivo, un modelo de cámara u objetivo o una fecha (`IMG_0412`, `85mm`, `2024`), todas las coincidencias de texto aparecen antes que las de imagen. Una etiqueta manual exacta aparece siempre primero.

- **Requisitos.** Las fotos necesitan datos `clip_embedding` almacenados (calculados durante la puntuación). Ejecuta `database.py --rebuild-fts` para activar la parte de texto de leyendas/etiquetas.
- **Modelo.** Usa el modelo de embeddings del perfil de VRAM activo (SigLIP 2 para 12gb/16gb/24gb, CLIP ViT-L-14 para legacy/8gb), o el de `models.clip`/`clip_legacy` que coincida con los embeddings almacenados (ver [CONFIGURATION.md](CONFIGURATION.md)).
- **Velocidad.** Instalar sqlite-vec acelera la búsqueda; si no, Facet mantiene una matriz en memoria. La primera consulta en una biblioteca grande puede tardar varios segundos.
- **Umbral.** El umbral de coincidencia es por defecto `models.clip.search_threshold_percent` (`5%`) o `models.clip_legacy.search_threshold_percent` (15 %), independiente de `tag_threshold_percent`. El control deslizante de la galería abarca 0–50 %; `search_threshold_default` de `/api/config` define su inicio. Incluso `0%` rechaza la similitud negativa. El 5 % predeterminado de SigLIP favorece la exhaustividad: ver `clip.search_threshold_percent` en [CONFIGURATION.md](CONFIGURATION.md).
- **Solo texto.** `scope=text` restringe la consulta a coincidencias FTS5 literales en el texto de OCR/leyendas.
- **Funciona con todos los filtros de la galería**, incluidos los interruptores de ocultar. Con los valores por defecto, los miembros ocultos de ráfagas, duplicados, bracketings y panorámicas, los parpadeos y los rechazos siguen ocultos.
- **Sin límite de resultados.** La galería pagina los resultados y muestra el total real.
- **Orden por relevancia.** Con una consulta activa, la ordenación es por defecto **Relevancia** (mejor coincidencia primero). Borrar la consulta restaura la ordenación predeterminada.
- **Selección.** Seleccionar todo cubre solo las fotos cargadas; aquí no está disponible el ámbito de toda la vista.
- Se controla con `viewer.features.show_semantic_search` (por defecto: `true`).

Los resultados informan `similarity` (la puntuación de orden: ordena una sola lista de resultados, puede ser mayor que 1 y no es comparable entre búsquedas ni modelos) y `embedding_similarity` (la cercanía de la imagen a la búsqueda, de 0 a 1, es decir, el coseno bruto comparado con el umbral; ausente en los resultados solo de texto). Los parámetros de galería `semantic_q`, `semantic_threshold` y `sort=relevance` están documentados en [API.md](../API.md).

## Álbumes

Organiza las fotos en álbumes con nombre en `/albums`. Se controla con `viewer.features.show_albums` (por defecto: `true`).

Si falla la carga de álbumes o de la selección del cliente, se muestran un error y Reintentar; una lista vacía y un filtro sin resultados se distinguen. Los errores al crear, editar o eliminar se notifican sin descartar lo escrito.

### Álbumes manuales

Crea álbumes y añade fotos desde la galería con la selección múltiple. Los álbumes admiten:
- Nombre y descripción
- Foto de portada personalizada
- Orden personalizado
- Explorar el contenido del álbum en `/album/:albumId`

Los menús de álbumes de Escenas y Selección muestran todos tus álbumes manuales, empezando por el actualizado más recientemente. Los álbumes inteligentes no aparecen en estos menús.

### Álbumes inteligentes

Guarda una combinación de filtros (cámara, etiqueta, persona, fechas, umbrales de puntuación…) como álbum inteligente. Se actualiza a medida que coinciden fotos nuevas. Los filtros se guardan como JSON en `smart_filter_json`.

Filtrar un álbum abierto solo cambia la vista de trabajo. Su desplegable de reglas distingue la pertenencia manual, los criterios inteligentes guardados y los ajustes temporales. Revisar y Guardar actualizan explícitamente las reglas inteligentes compatibles; Restablecer recupera las reglas guardadas sin cambiar la pertenencia al álbum. Los criterios no compatibles se rechazan en lugar de omitirse silenciosamente. Guardar comprueba primero las reglas actuales del servidor, pero no realiza una comparación y sustitución atómica en el servidor. Los usuarios de solo lectura pueden ajustar y restablecer la vista sin guardar reglas.

### Contexto de puntuación

Un álbum puede llevar un contexto de puntuación que decide qué categoría gana para sus fotos, independientemente de la prioridad global: ver [Contextos de puntuación](CONFIGURATION.md#contextos-de-puntuación). Defínelo desde el diálogo del álbum (modo de edición).

- Al definirlo, el contexto se aplica a los miembros **actuales** del álbum. Una foto con su propia anulación manual se deja como está.
- Los miembros de un álbum inteligente proceden de su filtro guardado, ignorando los interruptores de ocultar de la galería, así que el recuento puede superar lo que muestra la vista del álbum.
- Las fotos añadidas más tarde a un álbum manual heredan el contexto. Las nuevas coincidencias de un álbum inteligente no; vuelve a definir el contexto.
- **Borrar contexto** (no es lo mismo que elegir `default`) quita la marca. Una foto que sigue en otro álbum con contexto recibe ese contexto.
- Facet puede sugerir un contexto a partir del momento narrativo dominante del álbum (mediante el `suggest_from_moments` de cada contexto). No escribe nada hasta que confirmes.
- Ejecuta un recálculo (`POST /api/scan/recompute`) para que el nuevo contexto cambie las categorías almacenadas. Cerrar el diálogo detiene sus consultas de progreso, no el recálculo que se está ejecutando en el servidor.

Endpoints y recuentos de respuesta: [API.md](../API.md#albums).

### Exportación de portafolio

Convierte un álbum manual en una galería HTML estática autónoma. Con `viewer.features.show_portfolio_export` activado (por defecto `true`) y la edición desbloqueada, cada tarjeta de álbum manual tiene **Exportar portafolio**. Elige un título, una carpeta de destino y si se incluyen las leyendas.

- La salida contiene `index.html` (una cuadrícula de miniaturas con un visor integrado, sin referencias externas ni a CDN, funciona sin conexión), una carpeta `assets/` con JPEG de nombre secuencial (sin filtrar rutas de la biblioteca) y un `manifest.json`.
- Cada foto usa el original, reducido a `portfolio.max_edge`, o la miniatura almacenada de 640 px si el original no es accesible.
- La carpeta de destino debe estar en la lista de permitidas de exportación (`viewer.export.allowed_target_dirs` más los directorios de escaneo, ver [Configuración — Destinos de exportación y descarte](CONFIGURATION.md#destinos-de-exportación-y-descarte)).
- Los álbumes de más de `portfolio.max_photos` (por defecto 500) se rechazan.
- Reexportar reescribe solo los archivos propios de la exportación.

Ver [configuración de Exportación de portafolio](CONFIGURATION.md#exportación-de-portafolio). Endpoint: `POST /api/albums/{album_id}/export-portfolio`.

### Compartir fotos

Comparte álbumes mediante enlaces con token. Ver un álbum compartido no requiere iniciar sesión. Si el navegador no permite copiar el enlace, el diálogo avisa del fallo y deja el enlace visible para copiarlo a mano.

| Acción | Cómo |
|--------|------|
| **Compartir** | Abre el álbum y haz clic en el botón "Compartir" para generar un enlace |
| **Revocar** | Haz clic en "Dejar de compartir" para invalidar el token |
| **Ver** | Los destinatarios abren el enlace para explorar el álbum compartido en `/shared/album/:id` |

### Revisión del cliente

Deja que un cliente elija favoritas de una entrega. Con `viewer.features.show_proofing` activado (por defecto `false`), un enlace compartido puede funcionar en **modo de revisión**: el cliente lo abre, introduce un PIN si está definido (`viewer.proofing.pin`), y luego marca fotos con un **corazón** y deja **comentarios**.

- Si el navegador bloquea el almacenamiento local, los clientes pueden elegir fotos y dejar comentarios igualmente. Es posible que tengan que volver a introducir su nombre al recargar la página.
- Las elecciones del cliente se guardan aparte (`album_client_picks`) y nunca tocan tus favoritos ni valoraciones, ni entrenan el clasificador.
- Lee las elecciones desde un diálogo `[Edition]` en la tarjeta del álbum.
- Las sesiones duran `viewer.proofing.session_minutes` (por defecto 24 h) y terminan cuando se deja de compartir el álbum o se desactiva la revisión.

Ver [Configuración — Revisión del cliente](CONFIGURATION.md#revisión-del-cliente).

## Crítica con IA

Explica la puntuación de una foto como fortalezas, debilidades y sugerencias. Se controla con `viewer.features.show_critique` (por defecto: `true`).

### Crítica basada en reglas

Disponible en todos los perfiles de VRAM. Facet recalcula la puntuación a partir de las métricas almacenadas de la foto y la configuración actual, y muestra el cálculo.

- La **Categoría** es la que asigna la fórmula actual (respetando una anulación de categoría y un contexto de puntuación). Puede diferir de la categoría almacenada hasta el siguiente `--recompute-average`.
- Las **filas de desglose** muestran cada entrada de 0–10 que pondera el puntuador (más alto es mejor, así que el ruido y el rango dinámico se leen como calidad), con su peso y contribución.
- Los **ajustes netos y el redondeo** (bonificación, multiplicador de parpadeo, recorte, penalizaciones de ruido y sobresaturación, límites) concilian las filas con el total del **Cálculo actual**, mostrado junto a la **Puntuación almacenada**.
- Las **Condiciones detectadas** listan el parpadeo y una dominante en el tono de piel.
- La nitidez, el color y la nitidez de ojos usan la instantánea de percentiles del último `--recompute-average`. Una biblioteca que solo se ha escaneado usa los valores del escaneo.
- Las **filas informativas**, mostradas solo cuando se calculan: forma y armonía de color (simetría, equilibrio, entropía de orientación de bordes, complejidad fractal, armonía de color de Matsuda; `--recompute-form`), chips de distorsión (desenfoque por movimiento, dominante de color, exceso de nitidez…; `--recompute-distortions`) y una nota de tono de piel para retratos (`--recompute-skin-tone`). Explican la foto pero no cambian el agregado.

Si el cálculo no está disponible, solo se muestra la puntuación almacenada, con la solución:

| Motivo | Solución |
|--------|----------|
| Esquema desactualizado | `python database.py` |
| Instantánea de normalización no disponible | Reintenta y luego `python facet.py --recompute-average` |
| Métricas almacenadas no válidas | Vuelve a escanear con `--force` |

El diálogo también distingue una foto *aún sin puntuar* de otra cuya *puntuación almacenada es inutilizable*.

### Crítica con VLM `[GPU]` `[12gb/16gb/24gb]`

Usa el VLM configurado (Qwen3.5-2B o Qwen3.5-4B) para una crítica con contexto. Necesita el perfil 12gb, 16gb o 24gb, `viewer.features.show_vlm_critique` en `true` (el valor por defecto) y una sesión de edición para generarla. Sin edición, solo se muestra una crítica en caché y `vlm_available` es `false`. El diálogo genera mediante `POST /api/critique/vlm` (solo edición; las peticiones simultáneas para una misma foto comparten una sola generación); `GET /api/critique` solo lee la caché y nunca genera, traduce ni escribe.

- El prompt (`critique.vlm`) incluye el desglose de la puntuación, las puntuaciones almacenada y recalculada, las condiciones detectadas y el EXIF.
- La respuesta se lee como **Observación / Valoración / Sugerencias**. Se guarda en caché por foto (`photos.vlm_critique`). Abrir la explicación solo lee el texto en caché; una sesión de edición lo genera con **Generar comentario con IA**, traduce una crítica guardada al idioma de destino con **Traducir comentario de IA guardado** (luego se guarda y se sirve tal cual), y **Regenerar** la recalcula. Sin una sesión de edición ves el texto sin traducir, salvo que ya exista una traducción guardada.
- Se ejecuta sobre la miniatura almacenada, así que los archivos RAW funcionan.

**Superposición visual de "por qué esta puntuación".** Con `viewer.features.show_saliency_overlay` activado (por defecto `true`), el diálogo de crítica tiene **Mostrar superposición**. Dibuja el mapa de saliencia de BiRefNet como mapa de calor (`GET /api/saliency_overlay`), además de los cuadros de rostro y las marcas de ojos a partir de los puntos de referencia almacenados (`GET /api/photo/face_markers`). Los cuadros son verdes con los ojos abiertos y ámbar con un parpadeo. El mapa de calor tiene la resolución de la miniatura, así que es aproximado. El interruptor se oculta en los perfiles que no pueden producir una máscara de saliencia.

## Subtitulado con IA `[GPU]` `[12gb/16gb/24gb]` `[Edition]`

Obtén una leyenda en lenguaje natural para cualquier foto. Una sesión de edición la genera en la primera petición; después se guarda en caché en la columna `caption`. Edita las leyendas en el detalle de la foto (modo de edición). Una instalación abierta de solo lectura nunca genera una. `POST /api/caption` la genera (y la traduce); `GET /api/caption` solo devuelve la leyenda o la traducción guardada y nunca genera, traduce ni escribe.

Generación y traducción masivas desde la CLI:

```bash
python facet.py --generate-captions      # Generate captions for all uncaptioned photos
python facet.py --translate-captions     # Translate captions to configured target language
```

La traducción usa MarianMT en CPU (no hace falta GPU). Define el idioma con `translation.target_language` (por defecto: `"fr"`). Compatibles: francés, alemán, español, italiano.

Se controla con `viewer.features.show_captions` (por defecto: `true`). Sin el perfil 12gb/16gb/24gb o un `vlm_backend` remoto, el botón Generar leyenda está oculto y las críticas siguen basadas en reglas.

## Recuerdos ("En este día")

Mira las fotos tomadas en la fecha de hoy en años anteriores. Recuerdos abre una presentación aleatoria a pantalla completa.

Se controla con `viewer.features.show_memories` (por defecto: `true`).

## Flujos de trabajo habituales

- **Descartar unas vacaciones**: abre Cápsulas y busca la cápsula `journey` del viaje. Cada cápsula se puede guardar como álbum.
- **Revisar día a día**: abre la Línea de tiempo y profundiza en años → meses → días. Haz clic en un día para abrir la galería filtrada por él.
- **Mostrar lo que está oculto**: por defecto la galería oculta los parpadeos y las ráfagas y duplicados que no son la principal. Cuando algo está oculto, aparece abajo a la derecha el aviso "N fotos ocultas por los filtros actuales · Mostrar todo".
- **Volver a tus filtros**: el icono de fotos de la cabecera vuelve a la galería con los filtros, la ordenación y la posición en que la dejaste. Púlsalo dos veces, o restablece los filtros, para empezar desde los valores por defecto.

## Vista de línea de tiempo

Explora cronológicamente: los años se desglosan en meses y luego en un calendario de días que ocupa el ancho y el alto disponibles bajo la barra de herramientas. Cada mosaico muestra un recuento de fotos y una foto de portada. Haz clic en un día para abrir la galería filtrada por esa fecha; ordena allí.

Se aplican los cinco interruptores de ocultar de la galería (`hide_blinks`, `hide_bursts`, `hide_duplicates`, `hide_brackets`, `hide_panoramas`), con `viewer.defaults` como valor inicial, de modo que los recuentos de los mosaicos coinciden con lo que muestra la galería. Cuando algo está oculto, aparece en la barra de herramientas un botón `visibility_off` ("Algunas fotos están ocultas por tus filtros"); haz clic para borrar los cinco. Con una [carpeta](#filtro-por-carpeta) abierta en la galería, los recuentos y las fotos son los de esa carpeta.

**Barra de herramientas.** La barra bajo la navegación contiene, de izquierda a derecha: la ruta de navegación y el recuento de fotos del ámbito actual, el conmutador **Fotos** / **Calendario**, **Ir al mes** y el sentido del orden (vista Fotos), **Fechas** para un intervalo de fechas de captura, el conmutador de densidad por fecha y, cuando hay un intervalo, su chip. En pantallas pequeñas la fila superior conserva la ruta, el recuento y la etiqueta del intervalo; los demás controles pasan a una barra en la parte inferior de la pantalla: Ir al mes, la dirección de orden, **Fechas** (marcado con un punto mientras haya un intervalo), la densidad de fechas y el selector **Fotos** / **Calendario**. La elección entre **Fotos** y **Calendario** se recuerda en cada navegador.

**Densidad por fecha.** Una franja de barras sobre las fotos las cuenta por año, mes o día del ámbito actual. Haz clic en una barra para explorarla. Para filtrar las fechas de captura a un intervalo, arrastra sobre varias barras, o haz Mayús+clic primero en la primera barra y luego en la última; con el teclado, las flechas izquierda y derecha se mueven entre barras, Mayús más una flecha amplía un intervalo, Intro lo aplica y Esc lo cancela. Dentro de un año o un mes, **Periodo** alterna entre meses (días, dentro de un mes) y semanas ISO; el botón `show_chart` cambia a una escala logarítmica. El botón `bar_chart` de la barra de herramientas oculta la franja, y se recuerda por navegador. Por debajo de 1024 px de ancho, los controles de la franja quedan encima de las barras, y las barras se reparten el ancho en lugar de desplazarse, con una etiqueta cada pocas barras. En una pantalla táctil, deslice el dedo por las barras para leer cada recuento encima de ellas y levántelo para explorar la barra bajo el dedo, o levántelo fuera de las barras para cancelar; mantenga pulsado y deslice para seleccionar un intervalo, que se aplica al levantar el dedo.

**Días.** Cada día es una tarjeta de hasta ocho vistas previas. Desde 1280 px de ancho los días se colocan de dos en dos, y de tres en tres desde 1536 px; un día con más de cuatro vistas previas ocupa todo el ancho.

Abre `/timeline`. Se controla con `viewer.features.show_timeline` (por defecto: `true`).

## Vista de mapa

Mira las fotos en un mapa interactivo de Leaflet, agrupadas por nivel de zoom, a partir de sus coordenadas GPS del EXIF. Con una [carpeta](#filtro-por-carpeta) abierta en la galería, el mapa solo muestra sus fotos.

### Configuración inicial

Extrae las coordenadas GPS de las fotos existentes:

```bash
python facet.py --extract-gps    # Extract GPS lat/lng from EXIF into database
```

Las fotos nuevas obtienen sus coordenadas durante la puntuación.

Abre `/map`. Se controla con `viewer.features.show_map` (por defecto: `true`). El fondo por defecto de OpenStreetMap necesita conexión a internet, incluso en la aplicación instalada; una fuente propia del mismo origen no. Con `viewer.map_tile_url` configurado, un botón **Fuente del mapa** en el mapa alterna entre OpenStreetMap y tus teselas autoalojadas (la elección se guarda por navegador, y el mismo conmutador aparece sobre el mapa del diálogo de ubicación). OpenStreetMap dibuja exactamente las coordenadas WGS-84 que lleva el GPS EXIF, lo que importa en la China continental, donde los mapas base comerciales desplazan los pines por el datum GCJ-02. En modo oscuro, los mosaicos se muestran invertidos para ajustarse al tema.

### Lugares guardados y GPS manual

**Encuentra fotos sin ubicación.** En los filtros, abre **Ubicación** y activa **Sin geolocalización**. Se puede guardar en un álbum inteligente. Se desactiva al iniciar una búsqueda semántica/de similares o al elegir un radio en el mapa.

**Define la ubicación de una foto.** En modo de edición, abre **Añadir ubicación** o **Editar ubicación** en una foto. Busca en **Lugares guardados**, elige una **Ubicación reciente**, coloca un marcador o escribe coordenadas. **Guardar** la aplica.

**Define muchas a la vez.** Selecciona fotos y elige **Definir ubicación** (barra de selección, acciones móviles o menú contextual).

- **Solo fotos sin ubicación** está activado por defecto; desactívalo para sustituir las ubicaciones existentes.
- **Previsualizar cambios de ubicación** muestra cuántas cambiarán o se omitirán. Si algo cambia entretanto, previsualiza de nuevo.
- Hasta 1000 fotos visibles por lote, incluidas las selecciones de toda la vista.

**Lugares guardados.** Elige un punto y usa **Guardar este lugar** con un nombre (p. ej. "Trabajo"), o marca como favorito el punto de una foto geoetiquetada. Renombra o elimina desde la lista; eso no mueve las fotos ya asignadas. Cada editor tiene una lista privada: hasta 100 lugares guardados y 20 puntos recientes.

**Las ubicaciones manuales se mantienen.** Una ubicación definida en el visor sobrevive a los reescaneos y a la reextracción del EXIF, incluida una borrada. **Usar la ubicación del archivo** elimina la anulación y vuelve a leer el GPS del archivo (o lo borra si el archivo no tiene).

**Escritura en archivos.** Guardar nunca escribe el archivo de imagen. Una exportación explícita de metadatos escribe las ubicaciones manuales (y los borrados explícitos) en el sidecar XMP: en el visor o con `--export-sidecars`. La incrustación (**Escribir metadatos en el archivo**, o `--embed-originals`) también escribe el GPS EXIF en los originales compatibles. Ver [INTEROP](INTEROP.md).

### Búsqueda de lugares en línea

Usa **Dirección o negocio → Buscar en línea** para buscar un lugar con Photon (datos de OpenStreetMap, © colaboradores de OpenStreetMap). La consulta se envía solo cuando haces clic en **Buscar en línea** o pulsas Intro. Elige un resultado para previsualizarlo y luego **Guardar**. Los lugares guardados y las coordenadas funcionan sin conexión.

- `viewer.place_search_url` (por defecto `https://photon.komoot.io/api`) apunta al proveedor. Usa un Photon autoalojado, o `""` para desactivar la búsqueda.
- La demo pública no tiene garantía de disponibilidad. Usa un solo worker del visor con ella, ya que cada worker tiene su propio límite de frecuencia.
- Las consultas admiten entre 3 y 200 puntos de código Unicode y devuelven hasta cinco resultados en cinco segundos, en una respuesta de como máximo 64 KiB. Las etiquetas de resultado se limitan a 600 caracteres Unicode.
- Una caché por proceso guarda 128 búsquedas durante 15 minutos. En modo multiusuario cada cuenta ve solo sus propias entradas, pero la capacidad de 128 entradas y la limitación del proveedor se comparten en todo el proceso.
- Facet espera al menos un segundo entre llamadas al proveedor y nunca envía dos a la vez.
- Facet no registra las consultas. Configura tu proxy inverso para que no registre las cadenas de consulta.

### Enlaces y coordenadas de Google Maps

El diálogo de ubicación (una foto, o **Asignar ubicación** para una selección o toda una vista de álbum) también acepta puntos de Google Maps. No se guarda nada hasta pulsar **Guardar** (o previsualizar y aplicar un lote), como con cualquier otro punto.

- **Elegir en Google Maps** abre Google Maps en una pestaña nueva en el pin actual; si no hay, en la primera foto geolocalizada de la selección; si no, en el centro del mapa. Busca el sitio allí y cópialo.
- **Abrir en OpenStreetMap** abre openstreetmap.org en el mismo punto, con un marcador en las coordenadas: el mapa base más completo en la China continental, trazado sobre el mismo WGS-84 que llevan las coordenadas GPS.
- **Enlace de Google Maps o coordenadas**: pega y pulsa Intro o haz clic en **Ir al punto**. El pin se mueve al punto para que lo revises. Se acepta:
  - el par que Google copia al hacer clic derecho en el mapa, p. ej. `32.6064, -116.3239` (también vale un espacio en lugar de la coma);
  - grados, minutos y segundos como `32°36'23.0"N 116°19'26.0"W`;
  - una URL completa de Google Maps. El pin colocado (`!3d…!4d…`) prevalece sobre un valor `q=`, `query=`, `ll=` o `center=`, que prevalece sobre el centro de la vista `@lat,lon`;
  - un enlace corto (`maps.app.goo.gl/…`, `goo.gl/maps/…`). El navegador no puede abrirlos, así que la galería sigue la redirección (`POST /api/geo/resolve_maps_link`, solo en modo edición).
- La resolución de enlaces cortos solo consulta `maps.app.goo.gl`, `goo.gl`, `maps.google.com`, `www.google.com` y `google.com` por HTTPS, solo en direcciones públicas, con un máximo de 5 redirecciones en 5 segundos, y nunca lee el cuerpo de una página. Cualquier otro host se rechaza sin petición. Los enlaces no se registran.
- Facet no usa ninguna API de Google, clave de API ni teselas de Google: los términos de Google no permiten sus teselas dentro de otro mapa, por eso el mapa del diálogo nunca es de Google — sigue siendo OpenStreetMap o muestra las teselas autoalojadas del operador cuando `viewer.map_tile_url` está configurado.

## Cápsulas

Presentaciones temáticas agrupadas por tema, lugar, personas y tiempo. Abre `/capsules` y haz clic en una cápsula para reproducirla.

### Tipos de cápsula

Facet genera cápsulas a partir de tu biblioteca:

- **Journey**: viajes detectados mediante agrupación por GPS, con nombres de destino obtenidos por geocodificación inversa ("Viaje a Roma — marzo de 2025")
- **Moments with [Person]**: las mejores fotos de cada persona reconocida
- **Seasonal Palette**: fotos agrupadas por estación + año
- **Golden Collection**: el 1 % superior por puntuación agregada
- **Color Story**: grupos visualmente similares mediante agrupación de embeddings CLIP
- **This Week, Years Ago**: "En este día" ampliado a la semana natural, de lunes a domingo
- **Location**: grupos de fotos geoetiquetadas con nombres de lugar
- **Favorites**: fotos favoritas agrupadas por año y estación
- **Basadas en dimensiones**: por cámara, objetivo, categoría, patrón de composición, rango de distancia focal, hora del día, valoración por estrellas y combinaciones

Las fotos que has rechazado nunca aparecen en una cápsula: ni como portada, ni en su presentación, ni en un álbum guardado a partir de ella. En modo multiusuario cuentan los rechazos de cada usuario.

### Pase de diapositivas

Haz clic en la tarjeta de una cápsula para iniciar una presentación:
- **Transiciones temáticas**: deslizamiento (viajes), zoom (retratos), kenburns (doradas/estacionales), fundido (por defecto)
- **Encadenado automático**: cuando termina una cápsula, una tarjeta muestra la siguiente
- **Mezclar y reanudar**: las fotos se mezclan; tu posición se conserva por cápsula
- **Agrupación adaptativa**: los retratos se muestran en paralelo para ajustarse a la pantalla
- **Guardar como álbum**: conserva cualquier cápsula como álbum; un cuadro de diálogo pide el nombre, con el título mostrado ya escrito
- **Controles**: Espacio pausa y reanuda, ← → retroceden y avanzan, F alterna la pantalla completa y Esc cierra. Mueve el puntero para mostrar la barra inferior: su control deslizante fija de 1 a 15 segundos por foto (una diapositiva de retratos en paralelo dura eso por cada foto). El navegador recuerda la duración para todas las presentaciones, incluidas las de la galería y los álbumes compartidos.

### Frescura

Las cápsulas se reconstruyen según un horario (por defecto: una vez por semana, 168 horas, con cambio el lunes) y al arrancar el visor. **Regenerar** en la cabecera las actualiza ahora. Vuelve a abrir una cápsula para reproducir su selección de fotos actualizada. Las fotos enviadas a la papelera, movidas o marcadas como desaparecidas nunca llenan una cápsula. Entre dos reconstrucciones, los recuentos y las portadas de la lista siguen lo que aún se puede abrir, y una cápsula que se queda con menos fotos de las que necesita no aparece.

### Geocodificación inversa

Las cápsulas de ubicación y de viaje muestran nombres de lugar (p. ej., "París, Francia") mediante el paquete sin conexión `reverse_geocoder`. Sin llamadas a API; los resultados se guardan en caché en la base de datos.

Instalación: `pip install reverse_geocoder`

### Configuración

Consulta [Configuración — Cápsulas](CONFIGURATION.md#cápsulas) para todos los ajustes.

## Vista de carpetas

Explora por directorio en `/folders`.

- Las migas de pan suben por el árbol.
- Cada carpeta muestra como portada su foto de mayor puntuación.
- Haz clic en una carpeta para abrirla, o en una foto para abrirla en la galería.
- Cada tarjeta de carpeta tiene una acción de filtro que abre la galería restringida a esa carpeta.
- En modo multiusuario, solo ves tus directorios.

### Filtro por carpeta

La sección **Carpeta** de la barra lateral de filtros tiene **Elegir carpeta…**, un selector que recorre el árbol. Al aplicarlo, la galería se restringe a esa carpeta **y sus subcarpetas**. Se muestra como chip, se combina con otros filtros, sobrevive a una recarga (parámetro de URL `path_prefix`) y se guarda en los álbumes inteligentes.

Acota la cuadrícula de fotos, los recuentos por tipo y las listas de cámaras, objetivos, etiquetas, personas, patrones de composición y colores de la barra lateral, que muestran entonces lo que contiene la carpeta. Los números de las listas cuentan todas las fotos de la carpeta, antes de las opciones de ocultar, igual que los de la biblioteca; los recuentos por tipo siguen las opciones de ocultar. Una persona se ofrece cuando puede ver suficientes fotos suyas en toda la biblioteca (`min_photos_for_person`) y al menos una está en la carpeta. Las páginas **Estadísticas**, **Línea de tiempo** y **Mapa** también siguen la carpeta: una etiqueta la nombra y su cruz vuelve a mostrar toda la biblioteca. La carpeta vuelve tras recargar la página o en la siguiente visita a la galería; para dejarla del todo, quítala allí. Los controles deslizantes de la barra lateral siguen abarcando toda la biblioteca.

## Diálogo de filtro GPS

Filtra las fotos por ubicación con un selector de mapa:

- Haz clic en el botón del filtro de ubicación para abrir el mapa.
- Haz clic o arrastra para definir un punto central.
- Ajusta el control deslizante del radio.
- Las fotos dentro del radio aparecen en la galería.
- Requiere coordenadas GPS (ejecuta `--extract-gps` si las fotos tienen datos GPS en el EXIF).

## Sugerencias de fusión

Encuentra grupos de personas que pueden ser la misma persona. Abre `/merge-suggestions` o ve desde la página Gestionar personas.

- **Control deslizante del umbral de similitud**: más bajo muestra más sugerencias, más alto menos
- **Fusionar**: acepta una sugerencia
- **Fusión por lotes**: fusiona varias sugerencias a la vez
- Las sugerencias descartadas no se vuelven a proponer
- CLI: `python facet.py --suggest-person-merges`

## Exportación al editor

Escribe valoraciones, favoritos y rechazos en sidecars XMP para que darktable, Lightroom y otros editores los recojan. Requiere el modo de edición.

- **Desde la galería**: selecciona fotos y abre **Acciones → Exportar**.
- **Desde un álbum**: exporta todo el álbum como sidecars, o copia/enlaza simbólicamente sus archivos a una carpeta (misma lista de permitidas que [Descartar a carpeta](#descartar-a-carpeta)). Los álbumes usan su pertenencia almacenada, álbumes inteligentes incluidos.
- **Escribir metadatos en el archivo**: en el detalle de la foto, incrusta la valoración y las palabras clave en el original (JPEG/HEIC/TIFF/PNG/DNG mediante exiftool) además de escribir el sidecar. Los archivos RAW propietarios nunca se modifican. Se controla con `viewer.features.show_embed_metadata` (por defecto: `true`).
- **Lightroom** (modo de edición): **Descargar manifiesto de Lightroom** guarda `facet_manifest.json` para la selección del diálogo, para el paso **Facet: Apply ratings and flags...** de `facet.lrplugin`. **Importar estado de Lightroom…** lee el `facet_lightroom_state.json` del menú **Facet: Export Lightroom State to Facet...** del plugin (gana Lightroom en valoración y pick/rechazo) e informa de los recuentos de coincidentes/no coincidentes/cambiados. No hace falta ejecutar `--import-lightroom`. Ver [Lightroom Classic](INTEROP.md#lightroom-classic).

**Previsualiza antes de escribir.** Elige las opciones y pulsa **Previsualizar exportación**. Despliega las entradas de los archivos para revisar destinos y metadatos; después pulsa **Confirmar exportación** para iniciar el trabajo. La vista previa no escribe archivos. Si se pierde la respuesta de confirmación, comprueba su comprobante en el diálogo antes de iniciar otra exportación.

**Límites y progreso.**

- Las exportaciones están limitadas a 10 000 fotos, tanto para selecciones como para vistas filtradas y álbumes. Un conjunto mayor se rechaza antes de escribir nada; acota los filtros y reinténtalo.
- Las exportaciones se ejecutan en segundo plano, con progreso y recuentos de escritos/sin cambios/omitidos/errores. Un sidecar que ya lo contiene todo se deja como está y cuenta como sin cambios, con [una excepción](INTEROP.md#qué-se-transfiere); la vista previa lo marca como **Al día**. **Detener tras el archivo actual** cancela entre archivos; los sidecars completados permanecen.
- Solo se ejecuta un trabajo de biblioteca a la vez. Mientras se ejecuta una exportación, los escaneos, recálculos y reentrenamientos automáticos esperan o se rechazan, y una exportación se rechaza mientras se ejecuta alguno de ellos.
- Cerrar el diálogo deja de vigilar el progreso, no la exportación.
- Vuelve a abrir Exportar al editor para ver tus 20 exportaciones más recientes. **Vista previa de archivos pendientes** muestra una vista previa de los archivos fallidos, omitidos y sin procesar. Revísala y pulsa **Confirmar exportación** para iniciar un nuevo trabajo. Un archivo interrumpido durante la escritura puede escribirse de nuevo.

## Descarga

Descarga fotos desde el detalle de la foto o la barra de selección. El menú de descarga por foto lista los tipos disponibles para esa foto, incluidos los perfiles de darktable configurados:

- **Original** (`original`): el archivo tal cual (JPG/HEIF), o un RAW convertido a JPEG con el mismo renderizado que muestra el visor. Por tanto, un fotograma de bracketing se descarga sin corrección de exposición: ver [CONFIGURATION.md](CONFIGURATION.md#las-tomas-de-un-horquillado-se-representan-sin-corrección).
- **darktable** (`darktable`): el RAW acompañante convertido con un perfil darktable con nombre. Recurre al original si no hay RAW acompañante.
- **RAW** (`raw`): el archivo RAW acompañante tal cual. No disponible en álbumes compartidos.

Un archivo RAW acompañante recién añadido puede tardar hasta cinco minutos en aparecer en este menú y en el selector JPG | RAW de la página de la foto.

La descarga de varias fotos seleccionadas, en la galería o en un álbum compartido, muestra una notificación con el recuento en curso, una barra de progreso y **Cancelar**, y luego un mensaje cuando se guarda el último archivo. Una foto que falla (un error de renderizado de darktable, un archivo que ya no está en el disco) se omite y se cuenta, y el resto se sigue descargando. Una conexión o sesión perdida, o tres fallos seguidos (un enlace compartido revocado, un servidor caído), detienen la descarga. El mensaje final espera a que desaparezca una oferta de **Deshacer** que siga en pantalla en lugar de reemplazarla.

**Recorte social con detección de saliencia.** Con `viewer.features.show_social_export` activado (por defecto `true`) y la edición desbloqueada, la barra de descarga del detalle de la foto tiene un menú **Recorte social**. Lista `social_export.presets` (cuadrado 1:1, retrato 4:5, historia 9:16 por defecto). Al elegir uno se descarga un JPEG a resolución completa recortado a esa proporción y centrado en el sujeto. El sujeto procede del cuadro de sujeto de BiRefNet (`photos.subject_bbox`, de `--recompute-saliency`), si no de los rostros detectados, si no del centro. La información emergente del menú muestra cuál se usó (`saliency` / `faces` / `center`).

Endpoints: [API.md — Descarga](../API.md#download).

## Descarte

El cuarto oscuro muestra el nombre enfocado y ofrece Conservar, Rechazar y Confirmar en la vista individual. Conservar y Rechazar cambian el borrador del grupo; Confirmar usa la confirmación diferida y Deshacer existentes. Las flechas y los atajos de zoom siguen disponibles al enfocar un botón; los campos y las teclas modificadas conservan su comportamiento nativo. Los controles estrechos y táctiles tienen objetivos de 44 píxeles. En teléfonos, Pantalla completa está en Inspeccionar.

Cancelar la cuenta atrás tiene un área táctil y restaura el foco. La ampliación de la lupa está etiquetada.

Un borrador sin fotos conservadas desactiva Confirmar tanto en la cuadrícula como en el cuarto oscuro; los atajos explican qué falta. Reabrir un grupo pendiente muestra su cuenta atrás y Cancelar. Tras la última confirmación, el foco vuelve a esa cuenta atrás. Las vistas estrechas de cuatro paneles usan cabeceras compactas y el ajuste de lupa tiene su propia fila en teléfonos.

Durante la cuenta atrás de confirmación no se puede cambiar la selección capturada; Deshacer permite editar de nuevo. Sin fotos conservadas, Confirmar queda desactivado y explica el motivo. Rechazar todo el grupo mantiene su confirmación independiente.

La página de descarte (`/culling`, modo de edición) agrupa tomas casi idénticas para que conserves la mejor de cada una y rechaces el resto. Elige las mejores de cada grupo; al confirmar se rechazan las demás. Una foto que ya conservaste (**Mantenida**) empieza conservada en cada grupo, así que confirmar nunca la rechaza salvo que la deselecciones. Las confirmaciones se aplazan y se pueden deshacer (ver [Deshacer](#deshacer)).

La **Granularidad** (el primer control de la barra de herramientas) elige cómo se agrupan las fotos:

- **Todas** (por defecto): ráfagas y grupos de similares combinados. Los fotogramas de un horquillado de exposición o de una panorámica nunca están en él (ver **Conjuntos que se conservan enteros**).
- **Ráfagas**: fotos tomadas muy cerca en el tiempo.
- **Similares**: fotos parecidas sea cual sea su momento, por similitud CLIP/SigLIP. Un control deslizante define lo estricta que es (más bajo encuentra parecidos más laxos). Una escena mayor que `similarity_groups.max_group_size` se divide con un umbral más estricto en lugar de descartarse, y una tarjeta que muestra menos fotos de las que tiene su grupo indica «N de M fotos mostradas».
- **Casi iguales**: una segunda mirada a los casi duplicados que las demás vistas dejan fuera. Facet puntúa *pares* de fotos con tres señales: lo parecidas que se ven (los embeddings de imagen guardados), contenido casi idéntico (el hash perceptual, que detecta reguardados y redimensionados) y lo cerca en el tiempo que se tomaron (con la misma cámara). También lee fotos ya revisadas o dentro de una ráfaga, de modo que una toma nueva parecida a una conservada antes por fin se encuentra con ella: la conservada antes empieza marcada como conservada y la tarjeta dice «una conservada antes». Cada tarjeta enumera su evidencia («96 % parecidas · 10 s de diferencia · misma cámara»). Un fotograma de una serie de exposición o de una panorámica nunca se empareja (esas series se conservan enteras), y se omiten los pares que comparten ráfaga o cuyas dos fotos ya están decididas; cada foto aparece en un solo par, primero la coincidencia más fuerte. Nada es automático: aquí no hay auto-selección, orden ni umbral, y confirmar un par funciona como confirmar un grupo similar.
- **Escenas**: tramos cronológicos de captura, cada uno encabezado por su intervalo de tiempo y su momento narrativo principal. Requiere `viewer.features.show_scenes`.
- **Horquillados de exposición**: conjuntos encontrados por [`--detect-sequences`](COMMANDS.md), la exposición base primero, cada fotograma con la insignia de su compensación (`-2 EV` … `+2 EV`).
- **Panorámicas**: barridos encontrados por [`--detect-panoramas`](COMMANDS.md), en orden de captura, con el fotograma central marcado.
- **Panorámicas HDR**: barridos de panorámica con una dispersión de exposición superior a `hdr_min_span_stops`. Un conjunto HDR con trípode aparece primero en **Horquillados de exposición** y pasa aquí (como `hdr_panorama`) cuando la pasada de panorámicas reconoce el barrido. Si nunca lo hace, sigue siendo un bracketing.

**Conjuntos que se conservan enteros.** Los horquillados de exposición, las panorámicas y las panorámicas HDR tienen flujos propios. Sus fotogramas nunca aparecen en Todas, Ráfagas, Similares ni Escenas, aunque el conjunto se haya tomado en la misma ráfaga que otras fotos, y confirmar uno de esos grupos nunca conserva ni rechaza un fotograma de un conjunto. Una foto que queda sola en una ráfaga así pasa a **Similares** en su lugar. Todos los fotogramas empiezan conservados y confirmar no registra pares de comparación. El doble clic ("conservar solo esta") no hace nada allí. Estos flujos ignoran los interruptores `hide_*` de la galería y muestran todos los fotogramas. Para descartar las exposiciones laterales, usa el recorte de bracketings del descarte automático (más abajo).

Un grupo que se queda con menos de 2 fotogramas tras quitar las fotos ya rechazadas se elimina del flujo. En **Ráfagas**, el fotograma restante pasa a **Similares** en su lugar, igual que el único fotograma de una ráfaga que cae dentro del álbum que estás revisando.

**Ordenación.** El **modo de ordenación** (más fácil primero, más redundante, mejor, más reciente, necesita comparaciones, **más antigua primero**) está junto a la granularidad, con un botón de flecha que lo invierte. Más antigua primero también ordena las fotos *dentro* de cada grupo por hora de captura, lo que conviene a bracketings y panorámicas.

La granularidad, la ordenación y la categoría se guardan en `localStorage`. Los controles que no se aplican se ocultan (sin ordenación ni umbral en el modo de escenas; sin botón de ámbito si no hay álbumes manuales). Por debajo de 1024 px de ancho, la barra de herramientas pasa a ser una barra inferior cuyos controles se reparten en más filas, con **Confirmar todo** en la última.

**Tamaño de los fotogramas.** Los fotogramas se dimensionan según el ancho disponible. Un grupo de hasta cuatro ocupa una sola fila; uno mayor se reparte en una cuadrícula de fotogramas de al menos 224 px de ancho. En teléfonos los fotogramas se apilan, uno por fila. Cada fotograma muestra la foto entera, sin recortar.

**Enviar todas las rechazadas a la papelera (del sistema).** Este botón de la barra de herramientas previsualiza todas las fotos rechazadas visibles para ti en toda la biblioteca, incluidos los fotogramas ocultos. Ignora los filtros de álbum, fecha y galería. **Aplicar** envía los archivos a la papelera del sistema del equipo de Facet. A diferencia de **Eliminar**, las filas de la biblioteca y las decisiones permanecen, para My Taste. Las fotos enviadas a la papelera quedan marcadas **En la papelera** y salen de la galería y del cuarto oscuro.

- La vista previa funciona como la de [Descartar a carpeta](#descartar-a-carpeta): **Deshacer rechazo** saca una foto, y **Marcar como desaparecidas** oculta las fotos rechazadas cuyo archivo ya falta. **Revisar todos los rechazos en la galería** abre la galería con todas las fotos rechazadas, incluidos los fotogramas de los grupos.
- Requiere acceso de edición, `viewer.cull.allow_trash` y compatibilidad con la papelera.
- Limitado a 10 000 fotos. Para más, usa Mostrar solo rechazadas en la galería, acota por fecha o álbum, y usa Descartar a carpeta → Enviar rechazadas a la papelera por lotes. Desactiva los filtros que ocultan grupos para incluir todos los fotogramas rechazados.
- El RAW y los archivos sidecar asociados son opcionales.
- Si los archivos resueltos, las opciones o el destino cambiaron desde la vista previa, Aplicar se rechaza; previsualiza de nuevo. La comprobación compara nombres de archivo y ajustes, no el contenido de los archivos, y no bloquea los archivos.
- Un fallo del sistema de archivos a mitad deja enviados a la papelera los archivos completados; el diálogo permanece abierto para una nueva vista previa.
- En contenedores, la papelera y la recuperación dependen del sistema de archivos del servidor.

> **Advertencia:** en una biblioteca compartida, Enviar todas las rechazadas a la papelera usa solo *tus* rechazos. Envía a la papelera los archivos compartidos aunque otro usuario los haya conservado, marcado como favoritos o valorado. Revisa la vista previa.

**Descarte con ámbito.** Acota el cuarto oscuro con parámetros de URL: `?group_by=scene` para escenas, `?album=<id>` para un álbum, `?from=&to=` para una ventana de hora de captura (texto EXIF o fechas ISO como `2026-06-01`). Un banner muestra el ámbito con **Salir de la escena**. Las ráfagas que cruzan el borde de la ventana siguen mostrando todos sus fotogramas.

**Intervalo de fechas.** El botón de **intervalo de fechas** (icono `date_range`) ofrece **Últimos 7 días**, **Últimos 30 días**, **Este año**, **El año pasado**, **Intervalo personalizado...** y **Todas las fechas**. Las fechas se escriben como las escribe el idioma del visor (español `1 jul 2026`).

- Se combina con el ámbito del álbum. Las fotos sin fecha de captura salen de un intervalo con fechas.
- Los valores predefinidos se resuelven al elegirlos, así que un "Últimos 7 días" guardado en marcadores es una ventana fija.
- El intervalo vive solo en la URL (`?from=2026-07-01&to=2026-07-31`), no en `localStorage`.
- Cambiarlo recarga el flujo: se confirma una confirmación pendiente y se descartan las selecciones y omisiones sin confirmar.

**Línea de My Taste.** Cada confirmación registra comparaciones `source='culling'` que entrenan el clasificador personal. El diálogo de Ayuda (menú de usuario → Ayuda) muestra "My Taste · N comparaciones" (`GET /api/ranker/status`) y lista los atajos de descarte.

**Perfiles por género.** El selector de **Perfil** aplica un preajuste de género que define de una vez el rigor, el presupuesto de fotos conservadas, el umbral de similitud y los límites de ojos cerrados / mala expresión. Deportes conserva solo la más nítida de una ráfaga, las bodas conservan más variantes con los ojos abiertos, los conciertos y la fauna relajan los límites de rostro. La elección y el control deslizante de rigor se guardan en `localStorage`. Cambiar un control a mano muestra "Personalizado". Los preajustes viven en [`cull_profiles`](CONFIGURATION.md#perfiles-de-descarte-por-género) (`GET /api/culling/profiles`).

### Descarte automático

Las puntuaciones, favoritos y decisiones de conservar o rechazar existentes se preservan por defecto. Los clientes de API y MCP pueden usar `decision_policy` con valor `replace` para volver a evaluarlos.

El **Descarte automático** de la barra de herramientas descarta todo un ámbito de una pasada.

1. Elige el ámbito: todos los grupos, o solo ráfagas / similares / escenas, opcionalmente un álbum o una ventana de fechas.
2. Define el **rigor** (más alto conserva menos por grupo).
3. Previsualiza. Cada grupo conserva su mejor foto más todo lo que caiga dentro del margen de rigor (al menos un mínimo por grupo), y rechaza el resto.
4. Confirma. Se registran los rechazos, las fotos conservadas se marcan como **Conservada**, y My Taste aprende de ello.

- La vista previa es una **simulación**: no se escribe nada.
- Un álbum opcional de **Destacadas** reúne la mejor foto de cada grupo con una puntuación de al menos `auto_cull.highlights_min`.
- Una insignia "mejor foto en este grupo" señala los grupos donde el descarte automático conservaría un fotograma distinto de la principal actual.
- Cuando se ha entrenado una cabeza de clasificación de conservación y supera su umbral de precisión, elige ella la foto a conservar (`keeper_prob`). Si no, lo hace la heurística habitual.
- El botón está oculto en las granularidades que se conservan enteras. En un ámbito mixto, los bracketings se deciden primero.
- Configúralo con el bloque [`auto_cull`](CONFIGURATION.md#descarte-automático) (`POST /api/culling/auto`). Ejecútalo desde la terminal con `python facet.py --auto-cull`: ver [Descarte](COMMANDS.md#descarte-desde-la-terminal).

**Recorte de bracketings redundantes** (`trim_brackets`, desactivado por defecto) es la única forma en que el descarte automático reduce un conjunto. Cuando la exposición base de un bracketing no recorta ni sombras ni luces, los fotogramas laterales no aportan nada, así que solo se conserva el fotograma base. Los conjuntos cuyo recorte base nunca se midió se dejan como están.

### Modo plan del asistente

Cuando un asistente conectado mediante [Agentes de IA (MCP)](AGENTS.md) previsualiza un descarte automático (`auto_cull`, o `ui_show_culling_plan`), tu pestaña abierta carga ese plan en `/culling`. Es el cuarto oscuro normal (lupa `Z`, comparar 2 / 4 a la vez, peaking), con las fotos a conservar del plan ya preseleccionadas.

- Un banner dice **Plan del asistente · x/y confirmados · Salir**.
- Cada grupo tiene un chip como **#3 · motivo · conservar 2 / rechazar 1 sugeridos**. Un chip azul de cabecera es la nota del asistente sobre el grupo.
- Un punto en un fotograma significa que lo cambiaste respecto al plan.
- Una insignia discontinua **Asistente: conservar** / **Asistente: rechazar** es la sugerencia del asistente, con su motivo en la información emergente. Haz clic (o Intro/Espacio) para aplicarla; aun así confirmas el grupo.
- Confirma grupo a grupo como de costumbre, con la cuenta atrás y **Deshacer**. Las confirmaciones en modo plan nunca añaden a un álbum de destacadas.
- Un grupo de ráfaga o de similares confirmado sale del plan. Un grupo de escena confirmado no se registra, así que la siguiente vista previa puede proponerlo de nuevo.
- Confirmar una ráfaga rechaza solo los miembros mostrados; los miembros fuera del álbum o de la ventana de fechas no se tocan.
- La ordenación y el umbral están bloqueados. Mover el control de rigor o cambiar el **intervalo de fechas** vuelve a planificar; tus cambios y los grupos confirmados se conservan. **Todas las fechas** puede alcanzar el límite del plan (`plan_truncated`).
- **Salir**, o cambiar la agrupación, el ámbito o la ordenación, abandona el modo plan. Salir de `/culling` y volver lo restaura; recargar lo descarta.
- Si la biblioteca cambió desde la vista previa, un aviso indica que el plan está desactualizado. Los grupos demasiado grandes se dejan fuera y se cuentan en un aviso.

El asistente lee tu progreso con `ui_get_context` (`culling`: grupos confirmados, pendientes y modificados) y no aplica nada desde la pestaña. Ver [Modo plan en `/culling`](AGENTS.md#los-resultados-se-muestran-en-tu-pestaña).

### Pantalla completa

Pulsa **`F`** (o el interruptor de la cabecera) para revisar a pantalla completa sin la interfaz de la aplicación. Pulsa `F` o `Esc` para salir.

Pulsa **`S`** (o el botón de pila de la cabecera) para apilar el grupo abierto con el fotograma enfocado como portada. Las decisiones no se tocan y se ofrece Deshacer. No se ofrece para grupos con fotogramas de bracketing o panorámica, ni con una foto ya en una pila.

### Lupa / zoom con la tecla Z

Pulsa **`Z`** en la vista individual para alternar una lupa (ajustar ↔ 2×; rueda o `+`/`-` hasta 800 %). Al ampliar más allá del ajuste, el panel carga el `/image` a resolución completa, para que juzgues el enfoque sobre píxeles reales. Las miniaturas son de 640 px y la vista ajustada es un renderizado de hasta 1920 px; la lupa va más allá.

- En la tira de contactos de Escenas, `Z` alterna una lupa al pasar el cursor con un control deslizante de zoom.
- Los paneles muestran primero la miniatura almacenada y luego pasan al renderizado nítido. Los fotogramas siguiente y anterior se precargan (salvo con el ahorro de datos activado).
- Un renderizado que no puede empezar en 5 s se sustituye por la miniatura durante 60 segundos.

**Lupa al pasar el cursor en el cuarto oscuro.** Una lupa redonda sigue al cursor sobre el fotograma principal, cada panel de comparación y los primeros planos de rostros, mostrando píxeles a resolución completa. Un interruptor de la barra de herramientas la activa o desactiva (activada por defecto, guardada por navegador). Se pausa mientras el fotograma está ampliado más allá del ajuste, funciona a pantalla completa y sigue a `←`/`→`.

### Insignias por cara

En el visor ampliado del descarte, cada rostro lleva sus propias insignias: ojos abiertos/cerrados, mala expresión y confianza de detección. Puedes ver qué rostro de una foto de grupo tiene los ojos cerrados. Se obtienen por grupo con `POST /api/culling-group/faces`.

**Panel de rostros.** Los recortes de rostro se colorean en verde / naranja / rojo según sus puntuaciones de ojos abiertos y sonrisa.

- Los controles de **ojos** y **sonrisa** ajustan lo que cuenta como parpadeo o expresión débil. Empiezan en `face_detection.eyes_closed_max` y `face_detection.poor_expression_min` (ambos `4.0` por defecto).
- **Tamaño** (64–256 px, pasos de 16, `112px` por defecto) cambia el tamaño de los recortes. Los valores de los controles se guardan por navegador.
- Tras usar un control con el ratón, las teclas de flecha vuelven al cuarto oscuro (`←`/`→` fotograma, `↑`/`↓` conservar/rechazar). Pulsa Tab hasta un control para ajustarlo con el teclado.

**Tira de primeros planos del sujeto (grupos sin rostros).** Para los grupos sin rostros significativos (fauna, macro, productos), el cuarto oscuro muestra lado a lado el sujeto principal de cada fotograma, recortado del cuadro de sujeto de BiRefNet. Cada recorte tiene una insignia de nitidez (10 = la más nítida del grupo) y un aro verde / ámbar / rojo. Haz clic en un recorte para saltar a esa foto. No se ejecuta ningún modelo (`POST /api/culling-group/subjects`). Para una biblioteca existente, ejecuta antes `python facet.py --recompute-saliency` (GPU); hasta entonces la tira no aparece.

**Sujeto clave (destino del zoom + persona clave).** Ampliar (**`Z`**, doble clic o el primer paso de la rueda) se centra en el sujeto clave del fotograma en lugar del centro: su mejor rostro, o el cuadro de sujeto si no tiene. Cuando haces tú mismo un desplazamiento o zoom en un fotograma, Facet deja de reencuadrarlo. Una persona con nombre que gana recibe una píldora ámbar con su nombre en la tira de rostros. Las personas con nombre a media distancia vencen a desconocidos más grandes; un rostro diminuto del fondo no gana. No se guarda nada. Los cuadros son fracciones del fotograma completo (`normalized_frame_xyxy`). Endpoints: `POST /api/photos/key_subjects`, `GET /api/photo/key_subject`.

**Comparación sincronizada (2 / 4 a la vez).** Los botones Individual / Comparar 2 / Comparar 4 de la cabecera cambian de vista. En el modo de comparación todos los paneles comparten un mismo desplazamiento/zoom, así que comparas el recorte idéntico. El doble clic alterna ajustar ↔ zoom. Al ajustar, cada panel muestra `/thumbnail?size=1920`; ampliado, carga el `/image` a resolución completa. El pellizco táctil aún no está implementado; usa la rueda del ratón.

**Deslizar para conservar o rechazar (táctil).** En un dispositivo táctil, arrastra el fotograma a la derecha para conservar o a la izquierda para rechazar. Se inclina y se tiñe de verde (CONSERVAR) o rojo (RECHAZAR).

- Pasado el 35 % del ancho (al menos 48 px), soltar confirma la misma decisión que `↑` / `↓` y pasa al siguiente fotograma. Si no llega, vuelve a su sitio.
- Un arrastre vertical se ignora.
- Cada deslizamiento muestra **Deshacer**, que restaura la decisión y vuelve a ese fotograma.
- Solo en la vista individual, a escala ajustada, con un dedo o lápiz. Una pista de una línea se muestra hasta que se descarta.

**Vista previa del aspecto editado.** En la vista individual, el menú de la **paleta** lista "Original" más cada estilo de darktable configurado, para que puedas descartar con el aspecto revelado.

- Facet renderiza el original mediante darktable-cli (`--style`, limitado a `preview_max_edge`). Si falla, vuelve a Original.
- El estilo permanece para el grupo actual y se restablece al reabrir el cuarto oscuro.
- Solo se muestra cuando hay un estilo configurado **y** se encuentra darktable-cli. Los estilos deben existir en la configuración de darktable del usuario que ejecuta el visor.
- Los renderizados se guardan en caché en disco.
- Endpoint: `GET /api/photo/cull_preview?path=&style=` (edición). Se configura mediante [`raw_processor.darktable.cull_styles`](CONFIGURATION.md#decodificación-raw).

## Vista de escenas

Una vista de **solo lectura** de la biblioteca como escenas cronológicas, en orden narrativo, con cabeceras de fecha/momento y una lupa al pasar el cursor. Abierta a **todos los usuarios autenticados**.

- Una escena nueva empieza cuando pasan más de `scenes.gap_minutes` entre tomas (ampliado en sesiones espaciadas). Los tramos muy largos se dividen.
- Abre **Escenas** en la navegación principal para toda la biblioteca, o la acción **Mostrar escenas de este álbum** de la cuadrícula de Álbumes; un selector cambia de álbum. El elemento de navegación depende de `viewer.features.show_scenes`.
- Los botones Atrás y Adelante del navegador restauran el álbum seleccionado. Si la primera página no se carga, pulsa **Reintentar** para volver a cargarla sin cambiar de álbum.
- Cada escena tiene un botón **Descartar esta escena**, solo de edición, que abre el [Descarte](#descarte) en esa escena (`/culling?group_by=scene&album=&from=&to=`). Cuando se confirman todos los grupos de la escena, el Descarte pasa a la siguiente escena de esta lista y la indica; tras la última, vuelve aquí. Una confirmación fallida se queda en la escena.
- Con los momentos narrativos calculados, cada escena se titula con su momento principal, y `scenes.split_on_moment_change` puede dividir un tramo donde cambia el momento.
- Las escenas menores que `scenes.min_size` se omiten; se cargan como máximo `scenes.max_photos` fotos.

Se controla con `viewer.features.show_scenes` (por defecto: `true`). Ver [Configuración — Escenas](CONFIGURATION.md#escenas) para `gap_minutes`, `min_size`, `max_photos`, `max_scene_size`, `adaptive` y `adaptive_k`.

## Momentos narrativos

Facet etiqueta cada foto con la actividad que muestra. El vocabulario **general** por defecto: celebración, comida, playa, actividad acuática, montañas, naturaleza y fauna, paisaje urbano, monumento de viaje, concierto, deporte, reunión de grupo, retrato, niños, mascotas, vida nocturna, ceremonia, paisaje escénico, nieve e invierno, interior del hogar, carretera y vehículo, u `other`. Hay disponible un vocabulario `wedding` como género opcional.

- Se ejecuta en local, sin pasada de modelo adicional: la leyenda de IA de cada foto se compara con los prompts de texto de cada momento (se usa el embedding de la imagen cuando no hay leyenda). El suavizado de la línea de tiempo corrige las lecturas erróneas aisladas.
- Un desempate VLM opcional (12gb/16gb/24gb) vuelve a comprobar los fotogramas de baja confianza.
- Se **ejecuta automáticamente al final de cada escaneo**. La primera pasada sobre una biblioteca existente codifica todas las leyendas (se recomienda GPU). Vuelve a etiquetarlo todo con `python facet.py --recompute-moments`.
- Los momentos aparecen como títulos de escena y como filtro de la galería (`GET /api/photos?narrative_moment=beach`, opciones desde `GET /api/filter_options/narrative_moments`).
- El vocabulario es configurable: ver [Configuración — Momentos narrativos](CONFIGURATION.md#narrative-moments).

**Confianza del momento.** Cada etiqueta tiene una confianza (`narrative_moment_confidence`). Las etiquetas por debajo de `viewer.moment_confidence_min` (por defecto `0` = nunca atenuar) aparecen atenuadas con "(incierto)" en las cabeceras de Escenas y Descarte y en la información emergente. La confianza también es una ordenación (**Confianza del momento**, bajo Contenido) y un filtro de rango 0–1 (`min_moment_confidence` / `max_moment_confidence`, sección **Momentos** de la barra lateral).

## Limpieza de basura

Una cola de revisión rápida para capturas de pantalla, documentos escaneados, recibos, memes y diapositivas. Ejecuta `python facet.py --detect-junk` (también se ejecuta tras cada escaneo) para rellenar `junk_kind`. Si no hay nada que revisar, la página indica qué reúne la cola y da ese comando para comprobar ahora toda la biblioteca. Ver [Configuración — Limpieza de basura](CONFIGURATION.md#limpieza-de-basura).

Abre **Limpieza de basura** en la navegación (`/junk`, solo edición):

- **Menú de tipo** — «Todos los tipos» y el número de candidatos restantes por tipo (`GET /api/filter_options/junk_kinds`), sin las fotos rechazadas por este usuario.

El título, Rechazar todo y la ampliación de la lupa son visibles. Un fallo indica que la decisión no se guardó; el foco vuelve a la cola tras decidir o reintentar.

- **Recuento de candidatas**: baja a medida que decides.
- **Conservar**: quita la foto de la cola **para siempre** (`not_junk`); las ejecuciones posteriores de `--detect-junk` la omiten.
- **Rechazar**: marca la foto como rechazada (no se elimina nada).
- **Rechazar todas las mostradas**: rechaza todas las candidatas cargadas, tras confirmar.
- **Lupa**: pulsa **`Z`** (o el interruptor de la barra de herramientas) para ampliar texto pequeño.

Conservar y Rechazar permanecen visibles, con controles nombrados y aptos para uso táctil. Un error de lectura muestra Reintentar en lugar de una cola vacía. Cargar más repite la página fallida y tiene en cuenta los candidatos ya decididos. Al rechazar todos los mostrados se desactivan las decisiones incompatibles. Cambiar de cuenta o salir detiene los lotes posteriores; no deshace un lote ya aceptado por el servidor.

Las fotos basura siguen visibles en la galería normal. Filtra por ellas con `?junk_kind=<kind>` o `?junk_kind=any` (excluye `not_junk`).

Se controla con `viewer.features.show_junk_sweep` (por defecto: `true`).

## Modo de comparación por pares

Clasifica fotos juzgándolas de dos en dos; los votos alimentan el ajuste de pesos. Abre `/compare` (botón Comparar en la cabecera). Requiere un `edition_password` no vacío (un solo usuario) o el rol `admin`/`superadmin` (multiusuario). La página se abre en la pestaña **Pesos**.

### Pestaña Comparación A/B

Elige un ganador, marca un empate u omite. Una barra de progreso cuenta hasta 50 votos, con los totales de victorias de A/B y empates. Un filtro de categoría acota la sesión; un desplegable de estrategia elige los pares:

| Estrategia | Descripción |
|----------|-------------|
| `learning` | Por defecto. Primero pares diversos, luego los pares en los que más discrepa el clasificador personal (los más informativos) |
| `uncertainty` | Fotos con puntuaciones similares (las más informativas) |
| `boundary` | Rango de puntuación 6–8 (zona ambigua) |
| `active` | Fotos con menos comparaciones (garantiza la cobertura) |
| `random` | Pares aleatorios (línea base) |

**Atajos de teclado:**

| Tecla | Acción |
|-----|--------|
| `←` | Gana la foto izquierda |
| `→` | Gana la foto derecha |
| `T` | Empate |
| `S` | Omitir el par |
| `Escape` | Cerrar el modal de anulación de categoría |

### Pestaña Sugerencias de pesos

Compara los pesos aprendidos de tus votos con los actuales, con la precisión del modelo antes/después y las 10 mejores fotos ahora frente a tras recalcular.

- **Aplicar** escribe los pesos sugeridos; **Recalcular** repuntúa la categoría (ambos en modo de edición).
- **Aplicar** aparece solo cuando la sugerencia supera a los pesos actuales en comparaciones reservadas (`suggest_changes`, la misma prueba que `--optimize-weights`, ver [COMMANDS.md](COMMANDS.md)).
- A diferencia de `--optimize-weights`, **Aplicar** no recentra la bonificación de la categoría, así que su puntuación media puede moverse.

### Pestaña Pesos

Un control deslizante por métrica para la categoría seleccionada, con una vista previa de la puntuación en vivo. **Guardar** escribe `scoring_config.json` (con copia de seguridad); **Recalcular puntuaciones** lo aplica; **Restablecer** recarga los pesos almacenados.

### Pestaña Instantáneas

Guarda los pesos actuales como una instantánea con nombre y restaura cualquier anterior. Una instantánea también restaura la bonificación de la categoría (`modifiers.bonus`). Las instantáneas anteriores a la 1.21, de `calibrate.py`, o de `others` no llevan bonificación y la dejan sin cambios.

### Prioridad de categorías y contextos de puntuación

Las categorías se comprueban en orden ascendente de `priority`; gana la primera que coincide. Ver [Evaluación de filtros](SCORING.md#cómo-funciona-la-puntuación) y [Contextos de puntuación](CONFIGURATION.md#contextos-de-puntuación). Dos herramientas solo de edición cambian esto sin editar `scoring_config.json`:

- **Prioridad global**: reordena el orden de evaluación base.
- **Contextos de puntuación**: preajustes (`default`, `action_stage`, `party_event`, `portrait_session`, `wildlife`, `landscape`, `motorsport`) que promueven algunas categorías y excluyen otras, sin cambiar el orden global. Edita cualquier preajuste que no sea `default` en la pestaña **Contexto de puntuación**: arrastra (o sube/baja) las categorías promovidas, alterna las exclusiones, guarda. Una categoría listada en ambas gana como excluida. `label_key` y `suggest_from_moments` no se pueden editar aquí. Asigna un contexto por álbum (ver [Contexto de puntuación](#contexto-de-puntuación)) o por foto (más abajo).

Ninguna de las dos repuntúa fotos por sí sola. Después, ejecuta un recálculo (`POST /api/scan/recompute`) y vigila `GET /api/scan/recompute_status`. Salir de la vista detiene sus consultas de progreso, no el recálculo que se está ejecutando en el servidor. Un escaneo o recálculo que ya se ejecute desde una terminal impide iniciar otro desde el visor. Con `normalization.per_category` activado, un recálculo puede no converger del todo: ver [Normalización](CONFIGURATION.md#normalización) y [Reordenar la prioridad global](CONFIGURATION.md#reordenar-la-prioridad-global).

**Colisiones de categoría** (`GET /api/stats/categories/overlap`) muestra qué categoría de mayor prioridad está capturando las fotos de una categoría. Por categoría lista **Asignadas**, **Coinciden con los filtros** (si se evaluara sola) y **Capturadas por una de mayor prioridad** (`matched - assigned`, con mínimo 0). **Pares con más colisiones** clasifica las categorías por fotos compartidas. La categoría comodín `default` se deja fuera, ya que coincide con todo.

### Anulación de categoría

Reasigna la categoría de una foto desde la vista de comparación: edita la insignia de categoría, elige una categoría, ejecuta "Analizar conflictos de filtros" para ver qué filtros la excluyen, y aplica. La anulación es persistente: sobrevive a los recálculos hasta que la borres (`POST /api/comparison/override_category`, `POST /api/comparison/clear_category_override`).

El visor ampliado de fotos tiene las mismas acciones en **Definir categoría de puntuación…** / **Borrar anulación** (solo edición). La flecha del chip de categoría abre **¿por qué no es de otra categoría?**: elige una categoría y lista los filtros que excluyen la foto y lo que necesitaría cada uno, p. ej. *"Sube shutter_speed_max de 0.02 a 0.033"*. Esto se muestra cuando una categoría es inalcanzable para una foto, algo que reordenar no puede arreglar (`POST /api/comparison/suggest_filters`).

## Estadísticas EXIF

La página Estadísticas (`/stats`) tiene 5 pestañas. El resumen muestra los recuentos de fotos, personas y rostros y la puntuación media; los filtros también están disponibles en móviles. Los selectores de **categoría** e **intervalo de fechas** filtran todos los gráficos. Con una [carpeta](#filtro-por-carpeta) abierta en la galería, cada gráfico abarca solo esa carpeta. En modo multiusuario cada usuario ve las estadísticas de sus propias fotos visibles.

### Pestañas

| Pestaña | Descripción |
|-----|-------------|
| **Equipo** | Cuerpos de cámara, objetivos y combinaciones (los 20 principales de cada uno) |
| **Ajustes de disparo** | Distribuciones de ISO, apertura, distancia focal y velocidad de obturación |
| **Línea de tiempo** | Fotos a lo largo del tiempo |
| **Categorías** | Análisis de categorías, gestión de pesos y correlaciones de puntuación |
| **Correlaciones** | Gráficos de correlación X/Y personalizados entre métricas, con agrupación. La pestaña se abre con las puntuaciones por año, y los gráficos sugeridos (ruido según ISO por cámara, puntuación por categoría, puntuación por distancia focal) rellenan el formulario y dibujan el gráfico con un clic. Mientras no edites el formulario, un cambio de filtro vuelve a dibujar el gráfico; después de una edición, lo hace el botón de actualizar **Cargar correlaciones** |

En **Correlaciones**, cambiar una opción de la consulta borra el resultado anterior; pulsa **Cargar correlaciones** para obtener la nueva selección antes de exportar el CSV. El gráfico y el CSV describen la misma selección cargada. Cambiar el estilo o el tema del gráfico conserva esa selección.

### Pestaña Categorías

Cuatro subpestañas:

| Subpestaña | Descripción |
|---------|-------------|
| **Desglose** | Recuentos de fotos por categoría, puntuaciones medias, histogramas de distribución de puntuaciones |
| **Pesos** | Comparación en gráfico de radar (hasta 5 categorías), mapa de calor de pesos y editor de pesos (modo de edición) |
| **Correlaciones** | Mapa de calor de correlación de Pearson que muestra cómo influye cada dimensión en el agregado, con vista de detalle al hacer clic |
| **Solapamiento** | Análisis de solapamiento de filtros que muestra qué categorías comparten fotos coincidentes |

Cada gráfico tiene un botón `?` que explica cómo leerlo; un interruptor en la barra de subpestañas muestra todas las explicaciones.

### Editor de pesos (modo de edición)

En la subpestaña Pesos, con el modo de edición activado:

1. Selecciona una categoría en el desplegable
2. Ajusta los controles deslizantes de peso (uno por métrica, deben sumar 100 %)
3. Usa "Normalizar a 100" para equilibrar automáticamente
4. Expande la sección Modificadores para ajustar bonificaciones/penalizaciones
5. La **Vista previa de la distribución de puntuaciones** muestra un histograma en vivo de antes/después
6. Haz clic en **Guardar** para actualizar `scoring_config.json` (crea una copia de seguridad con marca de tiempo)
7. Haz clic en **Recalcular puntuaciones** (aparece tras guardar) para aplicar los pesos a esa categoría

## Atajos de teclado (galería)

Los atajos de una sola tecla están inactivos mientras el foco está en un campo de texto, menú o lista.

| Tecla | Acción |
|-----|--------|
| `←` `→` `↑` `↓` | Mueve el marcador de foto actual entre las tarjetas de foto (columnas de la cuadrícula y filas del mosaico) |
| `Shift` + `←` `→` `↑` `↓` | Amplía o reduce la selección hasta la foto a la que te mueves; las fotos ya seleccionadas siguen seleccionadas |
| `PageUp` / `PageDown` | Sube o baja una pantalla de fotos, en la misma columna; con `Shift`, amplía la selección |
| `Enter` | Abre la foto enfocada |
| `Space` | Selecciona / deselecciona la foto enfocada |
| `Ctrl+A` / `Cmd+A` | Seleccionar todo: toda la vista filtrada desde una selección vacía, si no las fotos cargadas |
| `Escape` | Borra la selección (en modo de panel lateral, también suelta la foto retenida) |
| `Click` | Abre la foto (alterna la selección en el modo de selección) |
| `Shift+Click` | Selecciona un rango de fotos entre la última seleccionada y la pulsada, en el modo de selección |
| `Shift+F10` / `Menu` | Abre el menú contextual de la tarjeta de foto enfocada (el clic derecho hace lo mismo) |
| `1`–`5` | Valora la foto enfocada con 1–5 estrellas (modo de edición) |
| `K` | Conserva la foto enfocada (modo de edición) |
| `F` | Marca / desmarca como favorita la foto enfocada (modo de edición) |
| `X` o `0` | Rechaza / deshace el rechazo de la foto enfocada (modo de edición). En una tarjeta dentro de una selección de dos o más fotos, rechaza en su lugar toda la selección, con [Deshacer](#deshacer) cuando todas las fotos están cargadas y no pasan de 500 |
| `/` | Enfoca la búsqueda de la colección; la muestra primero en pantallas estrechas |
| `S` | Abre el editor de pilas para la selección explícita (modo de edición; reasignable, puede quedar sin asignar) |
| `Ctrl+Mayús+S` / `Cmd+Mayús+S` | Apila al instante la selección explícita sin pila en orden de selección, con la primera foto como portada (modo de edición; los miembros de pilas existentes abren el editor) |
| `A` | Añade la selección, o la foto enfocada si no hay nada seleccionado, a un álbum: escribe para encontrarlo, `Enter` añade (modo de edición) |
| `L` | Edita las etiquetas manuales de la selección, o de la foto enfocada si no hay nada seleccionado (modo de edición) |
| `Ctrl+Z` / `Cmd+Z` | Deshace el último cambio: pulsa la barra de aviso [Deshacer](#deshacer) mientras está visible o cancela una decisión de selección en cuenta atrás, salvo si después has valorado, marcado o apilado fotos; si no, deshace el cambio más reciente del [Historial de organización](#historial-de-organización), sin pasar nunca a uno más antiguo, salvo si no le queda ninguna foto (todas las páginas; el historial solo en modo de edición; no en campos de texto ni diálogos) |
| `Ctrl+Shift+Z` / `Cmd+Shift+Z` | Rehace el último cambio deshecho desde el [Historial de organización](#historial-de-organización) (todas las páginas, modo de edición; no en campos de texto ni diálogos) |
| `B` | Muestra / oculta la barra lateral de filtros |
| `V` | Alterna entre cuadrícula, mosaico y lista |
| `I` | Muestra / oculta el panel de detalles de la foto, si la ventana es lo bastante ancha |
| `T` | Cambia dónde se abren los detalles de la foto: hover, clic, panel lateral, desactivados |
| `H` | Muestra una foto por ráfaga, o todas las tomas |
| `Shift+H` | Muestra los parpadeos, ráfagas, duplicados, horquillados y panorámicas ocultos, o los vuelve a ocultar |
| `Ctrl+K` / `Cmd+K` | Busca acciones y páginas (todas las páginas con el menú principal) |
| `G`, luego `G` `P` `A` `M` `C` `S` | Va a la galería, las personas, los álbumes, el mapa, la selección o las estadísticas (todas las páginas con el menú principal; pulsa la segunda letra antes de 1,5 segundos) |
| `?` | Muestra la referencia de atajos de teclado (todas las páginas, incluidos los álbumes compartidos; también en menú de usuario → Ayuda) |

**Avanzar al guardar**, en los controles de vista, está desactivado por defecto. Actívalo para pasar a la siguiente foto después de guardar correctamente una valoración o usar los atajos de conservar o rechazar. Se aplica a la sesión actual; cambiar de foto, colección o cuenta mientras se guarda impide el avance automático.

**Reasignar teclas.** Menú de usuario → **Personalizar atajos** muestra las acciones por grupos. Haz clic en una acción y pulsa una tecla nueva (`Esc` o `Tab` cancela). Los dígitos, `Space` y `?` están reservados, y una tecla que ya usa otra acción en la misma página se rechaza. `G` funciona en todas las páginas y no puede pasar a ser `R`, `S`, `T`, `X` ni `Z`: las páginas de comparación y de descarte usan esas teclas. Una acción que se muestra con `Shift` lo conserva: solo cambia su letra. Las teclas con nombre, las combinaciones con `Ctrl` / `Cmd` y las letras después de `G` no se pueden cambiar. Si una actualización trae una acción cuya tecla ya usas, tu elección se mantiene y la acción nueva empieza *Sin asignar*. **Restablecer todo** restaura los valores por defecto. La asignación se guarda por navegador (`localStorage`). Las ayudas de los botones, la búsqueda de acciones y la referencia `?` siempre muestran las teclas en vigor.

**Buscar acciones y páginas.** `Ctrl+K` (`Cmd+K` en Mac) abre una lista de lo que puedes hacer ahora: las acciones de la página abierta, las de las fotos seleccionadas y las páginas del menú, cada una con su tecla. Escribe una o varias palabras, elige con `↑` `↓` y pulsa `Enter`. Las acciones que ahora no son posibles no aparecen: en modo de solo lectura no hay ninguna que cambie fotos.

**Álbumes compartidos, cuarto oscuro y presentaciones.** Un álbum compartido no tiene menú principal: allí `Ctrl+K` y `G` no hacen nada, y la referencia `?` solo muestra las teclas que funcionan. El cuarto oscuro de la selección y una presentación tienen sus propias teclas, así que `Ctrl+K`, `G` seguido de una letra y `?` no funcionan en ellos: en el cuarto oscuro, `G` muestra la cuadrícula de composición y `S` apila el grupo. La referencia `?` muestra esas teclas en *Cuarto oscuro* y *Presentación*.

**Foto actual.** La foto sobre la que actúan las teclas de valoración, favorito y rechazo tiene un contorno de 4 px; las demás tarjetas conservan su luminosidad normal. No se marca nada hasta que te mueves a una foto. Hacer clic en una foto mueve el marcador a ella. Cuando una tecla cambia lo que muestra la cuadrícula, como `H`, el marcador se queda en su foto, o pasa a la más cercana si esa ya no se muestra. Volver desde una foto deja el marcador en la última que viste. La pista de la tarjeta enfocada aparece solo en modo de edición con `viewer.features.show_rating_controls` activado.

**En la página de la foto**, `1`–`5`, la tecla de favorito y la de rechazo (`F` y `X` por defecto; `0` también rechaza) actúan sobre la foto abierta, en modo de edición con `viewer.features.show_rating_controls` activado. Las puntuaciones y favoritos mantienen la foto actual. Conservar/Rechazar en una cola de revisión de la galería actualiza la cola y abre la siguiente foto disponible, o vuelve a la galería si no queda ninguna. Las fotos de la línea de tiempo no avanzan así. Usa `←` `→` para navegar manualmente (fuera de la Línea de tiempo recorren primero el grupo o la pila de la foto abierta), o `↑` `↓` en pantallas anchas. La referencia `?` los lista en *Vista de foto*.

| Tecla en la página de la foto | Acción |
|-----|--------|
| `[` / `]` | Foto anterior / siguiente del grupo de la foto abierta, o de su pila; se detiene en ambos extremos |
| `O` | Cambia entre una edición con IA y su original |
| `Z` | Amplía a píxeles reales, o vuelve a Ajustar |
| `+` / `-` | Acerca / aleja |
| `Shift+F` | Cambia los recuadros de caras: al pasar el ratón, siempre, desactivados |
| `Backspace` | Vuelve atrás |

Usa **Copiar imagen** para copiar una representación PNG y pegarla en otra aplicación. Se copian los píxeles, no el archivo original ni sus metadatos; usa Descargar para obtener el original. Mientras se muestra el RAW, se copia la representación del RAW. El portapapeles requiere un navegador compatible y una conexión segura.

## Deshacer

Los cambios por lotes de favorito/rechazo/valoración y las confirmaciones aplazadas de descarte muestran una barra de aviso con **Deshacer** durante ~7 segundos. `Ctrl+Z` / `Cmd+Z` la pulsa mientras está visible; en un campo de texto, la tecla conserva su función habitual. También cancela una decisión de selección que sigue en cuenta atrás, empezando por la más reciente. Si después has valorado, marcado o apilado fotos, la tecla deshace primero esos cambios desde el [Historial de organización](#historial-de-organización). Sin barra de aviso ni cuenta atrás, también deshace desde el historial.

- Los cambios de indicadores por lotes se aplican al instante. **Deshacer** se ofrece para un máximo de 500 fotos, y no si el lote no cambió nada.
- Deshacer un cambio por lotes restaura su entrada del [Historial de organización](#historial-de-organización), todo o nada. Se rechaza, sin escribir nada, si alguna de las fotos ha cambiado desde entonces. `Ctrl+Shift+Z` / `Cmd+Shift+Z` lo rehace.
- Las confirmaciones de descarte se aplazan: el grupo desaparece al instante, pero no se guarda nada hasta que termina el plazo de deshacer.
- Cancelar esa confirmación aplazada impide su escritura; no es un Deshacer después de que la escritura se haya confirmado.
- Las ediciones de [tags manuales](#tags-manuales) no se pueden deshacer.

Para cambios más antiguos, ver [Historial de organización](#historial-de-organización).

## Aplicación web progresiva

Las compilaciones de producción se pueden instalar en la pantalla de inicio. La carcasa de la aplicación se carga sin conexión; las miniaturas y demás imágenes de la biblioteca no se guardan en caché sin conexión. Antes de reutilizar una copia guardada, el navegador la revalida con el servidor, de modo que una sesión revocada no puede volver a cargarla; una imagen ya mostrada en una pestaña abierta puede seguir visible en ella hasta que la pestaña se recargue. Las respuestas de la API nunca se almacenan en caché, salvo los paquetes de traducción. Después de una actualización, las pestañas abiertas pasan solas a la versión nueva: la aplicación la busca al arrancar, cuando su pestaña vuelve a mostrarse y cada 10 minutos. Una página que nadie ha tocado desde que se cargó se recarga enseguida. Una página en uso nunca se recarga mientras trabajas en ella: la versión nueva se aplica la próxima vez que pasas a otra página desde el menú principal, salvo que se fuera a perder algo que está en memoria, como una selección, una galería desplazada, un filtro puesto en otra página o una descarga en curso. Hasta entonces, la cabecera de la página muestra un icono de actualización que recarga la página.

> **Nota:** el navegador revalida cada imagen con el servidor antes de reutilizarla; tras cerrar sesión o revocar una sesión ya no se muestra una copia guardada. Los bytes ya entregados no se borran: las cuentas que no deban ver las fotos de las demás tampoco deberían compartir un perfil de navegador.

## Móvil

La cabecera del teléfono muestra siempre el botón de menú, y el título nombra la página actual. Las barras inferiores de las páginas comparten la misma fila de 56 px (altura, margen interior y espaciado); las de Selección y Limpieza se reparten en más filas cuando sus controles no caben. En Álbumes y Personas, sus botones llevan etiquetas desde 768 px de ancho. En **Personas**, **Actualizar caras** queda sobre las pestañas en teléfonos.

En pantallas pequeñas, la barra de selección flotante muestra botones táctiles para limpiar la selección, comparar (con dos o más fotos seleccionadas) y, en modo de edición, Conservar y Rechazar, además de un botón **Acciones**. **Acciones** abre una hoja inferior que recoge el menú Acciones de escritorio en el mismo orden, cada submenú como una sección con título: comparar, seleccionar todo e invertir; **Revisión** (Conservar, Rechazar, favorito, restablecer decisión, de 1 a 5 estrellas, borrar valoración); **Añadir al álbum**; **Marcar como serie**; **Editar metadatos**; **Descargar** (una sección solo cuando existen perfiles de darktable); luego apilar, copiar nombres, exportar, descartar a carpeta, actualizar, quitar de Facet y eliminar. Un comando que la selección no puede usar está desactivado, con el motivo debajo. Si la selección no cabe en el espacio de comparación, el botón de comparar queda desactivado y una nota indica los límites.

## Marco de fotos / Quiosco

Los marcos de fotos inteligentes, los paneles de Home Assistant y las pantallas al estilo ImmichFrame / Immich-Kiosk pueden obtener tus mejores tomas sin iniciar sesión. **No hay interfaz de cliente**: los dispositivos llaman a los endpoints con un **token de marco** de larga duración del bloque de configuración `frame`. Con `frame.tokens` vacío (el valor por defecto), la función está desactivada y todos los endpoints devuelven 404.

- **Qué se muestra.** Las fotos proceden de toda la biblioteca, no de las carpetas de un solo usuario. Se excluyen las fotos rechazadas, basura y con parpadeo, y también las que están en la papelera, movidas o desaparecidas. `frame.min_aggregate` (por defecto 7.0) define el mínimo de puntuación; `frame.favorites_only` y `frame.categories` lo acotan más.
- **Variedad.** Las fotos son una muestra aleatoria ponderada por puntuación, así que ves buenas tomas distintas en lugar de las mismas pocas.
- **Sin rutas de archivo.** Cada foto se direcciona con un id firmado opaco, de modo que quien tenga un token no puede saber dónde están tus archivos ni explorar otras filas.

| Endpoint | Devuelve | Caché |
|----------|---------|-------|
| `GET /api/frame/photos?token=&count=` | `{photos: [{id, caption?, date_taken?, width, height}]}` — `count` limitado por `frame.max_count` (por defecto 100), por defecto `frame.count` (20) | — |
| `GET /api/frame/image/{id}?token=&max_edge=` | el JPEG de la foto — original reducido a `max_edge` (limitado por `frame.max_edge`, por defecto 1920, y por el tope con el que se emitió el id), o la miniatura almacenada si el original no es accesible | inmutable de larga duración |
| `GET /api/frame/next?token=` | un JPEG curado aleatorio, distinto en cada llamada — para marcos sencillos y Home Assistant | `no-store` |

### Generar un token

Un token es cualquier cadena que elijas. Usa una larga y aleatoria y trátala como una contraseña:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Añádela a `frame.tokens` en `scoring_config.json`. Lista una por dispositivo; quita una para revocarla:

```json
"frame": {
  "tokens": ["Xu8w…your-random-token…"],
  "count": 20,
  "min_aggregate": 7.0,
  "max_edge": 1920,
  "favorites_only": false,
  "categories": []
}
```

### Receta de Home Assistant

`/api/frame/next` funciona como una [cámara genérica](https://www.home-assistant.io/integrations/generic/) de Home Assistant; cada actualización obtiene una toma nueva:

```yaml
camera:
  - platform: generic
    name: Facet Frame
    still_image_url: "http://facet.local:5000/api/frame/next?token=Xu8w…your-random-token…"
    verify_ssl: false
    framerate: 0.05  # actualiza cada ~20 s
```

Añade la cámara a una tarjeta Picture Glance / Picture Entity para tener un marco de fotos que se actualiza solo.

Para un cliente **al estilo ImmichFrame** que ejecuta su propia presentación, consulta periódicamente `GET /api/frame/photos?token=…&count=30` para obtener ids, y luego descarga cada `GET /api/frame/image/{id}?token=…&max_edge=1920`. Un id solo cambia cuando cambian la vista previa de la foto o `frame.max_edge`, y las imágenes se guardan en caché a largo plazo, así que cada foto se descarga una vez.

## Subida automática desde el teléfono

Envía fotos de tu teléfono a Facet. Un pequeño servidor **WebDAV** en `/dav` permite a PhotoSync (o a cualquier cliente WebDAV) subir a un **directorio de bandeja de entrada**. Pon la bandeja de entrada dentro de un directorio escaneado y ejecuta `facet.py --watch` sobre él: cada foto se puntúa a medida que llega.

- **Credenciales separadas.** El acceso usa HTTP Basic con un inicio de sesión de dispositivo compartido del bloque `upload` (`upload.username` / `upload.password`), no una cuenta de usuario.
- **Desactivado por defecto.** `/dav` devuelve **404** hasta que `upload.username`, `upload.password` y `upload.inbox_dir` estén todos definidos.
- **Confinado a la bandeja de entrada.** No se puede acceder a nada fuera de `upload.inbox_dir`. Los archivos están limitados a `upload.max_file_mb` (por defecto 500).
- **Métodos:** `OPTIONS`, `PROPFIND` (profundidad 0/1), `MKCOL`, `PUT`, `MOVE`, `DELETE`, `GET`, `HEAD`. `LOCK`/`UNLOCK` no están implementados; las aplicaciones de subida funcionan sin ellos.

### Configuración

```json
"upload": {
  "username": "phone",
  "password": "…a-long-random-shared-secret…",
  "inbox_dir": "/photos/inbox",
  "max_file_mb": 500
}
```

Mantén `inbox_dir` bajo un directorio escaneado para que `--watch` vea las subidas:

```bash
python facet.py /photos --watch
```

### Receta de PhotoSync

1. En PhotoSync, añade una configuración **WebDAV** (Configure → Add Configuration → WebDAV).
2. **URL / Servidor**: `http://<host>:5000/dav/` (`https://` tras un proxy inverso).
3. **Usuario / Contraseña**: tu `upload.username` / `upload.password`.
4. **Carpeta de destino**: la raíz (`/`) para la bandeja de entrada, o una subcarpeta.
5. En el equipo de Facet, vigila la bandeja de entrada para que se puntúen las subidas:

   ```bash
   python facet.py /photos --watch
   ```

### Prueba rápida con curl

```bash
curl -T photo.jpg -u phone:'…a-long-random-shared-secret…' http://<host>:5000/dav/photo.jpg
```

`201 Created` (o `204 No Content` al sobrescribir) significa que el archivo llegó a la bandeja de entrada; `--watch` lo puntúa poco después. Sin `watchdog`, como en la imagen de Docker, o si el visor está en otro equipo, `--watch` lo encuentra la próxima vez que lista las carpetas, en 10 minutos como máximo ([`--watch-poll`](COMMANDS.md#escaneo)).

## Configuración

### Ajustes de visualización

```json
{
  "viewer": {
    "display": {
      "tags_per_photo": 4,
      "card_width_px": 168,
      "image_width_px": 160,
      "image_jpeg_quality": 96
    }
  }
}
```

### Paginación

```json
{
  "viewer": {
    "pagination": {
      "default_per_page": 64
    }
  }
}
```

### Límites de los desplegables

```json
{
  "viewer": {
    "dropdowns": {
      "max_cameras": 50,
      "max_lenses": 50,
      "max_persons": 50,
      "max_tags": 20,
      "min_photos_for_person": 10
    }
  }
}
```

Aumenta `min_photos_for_person` para ocultar del desplegable de filtro a las personas con pocas fotos.

### Umbrales de calidad

```json
{
  "viewer": {
    "quality_thresholds": {
      "good": 6,
      "great": 7,
      "excellent": 8,
      "best": 9
    }
  }
}
```

### Filtros predeterminados

```json
{
  "viewer": {
    "defaults": {
      "hide_blinks": true,
      "hide_bursts": true,
      "hide_duplicates": true,
      "hide_brackets": true,
      "hide_panoramas": true,
      "hide_details": true,
      "hide_rejected": true,
      "sort": "aggregate",
      "sort_direction": "DESC",
      "type": ""
    },
    "default_category": ""
  }
}
```

### Pesos de las mejores selecciones

```json
{
  "viewer": {
    "photo_types": {
      "top_picks_min_score": 6.5,
      "top_picks_min_face_ratio": 0.2,
      "top_picks_weights": {
        "aggregate_percent": 30,
        "aesthetic_percent": 28,
        "composition_percent": 18,
        "face_quality_percent": 24
      }
    }
  }
}
```

## Rendimiento

### Bases de datos grandes (más de 50k fotos)

Ejecuta esto para mejorar el rendimiento:

```bash
python database.py --migrate-tags    # Consultas de etiquetas 10-50x más rápidas
python database.py --refresh-stats   # Precalcula las agregaciones
python database.py --optimize        # Desfragmenta la base de datos
```

`--migrate-tags` es una configuración única. Después, los escaneos, `--recompute-tags`, `--recompute-tags-vlm` y `tag_existing.py` mantienen la tabla de etiquetas al día. Hasta que lo ejecutes, los filtros de etiquetas usan un recurso más lento. Al ejecutarlo de nuevo, la tabla se sustituye en un solo paso: los filtros y las listas de etiquetas usan la tabla antigua hasta que la nueva está completa, también si la ejecución se interrumpe.

Comprueba la caché de estadísticas (vida de 5 minutos) con:

```bash
python database.py --stats-info
```

### Índices de la galería y caché de recuentos

Facet añade índices que mantienen rápidas las páginas y los recuentos de la galería en bibliotecas grandes. En una biblioteca de 130k fotos redujeron la página por defecto de unos 1,2 s a entre 26 y 38 ms con el recuento en caché, y a unos 104 ms justo después de un cambio en la base de datos.

- **Se construyen una vez, en segundo plano.** El primer inicio del visor tras una actualización construye los índices que falten mientras el visor ya sirve. En una biblioteca de 130k fotos el índice más grande tardó de 45 a 55 s en construirse y añadió unos 106 a 111 MB al tamaño de la base de datos. Mientras se escribe un índice, los guardados se rechazan brevemente con un mensaje "inténtalo de nuevo en un momento". Un escaneo con `python facet.py` o una ejecución de `python database.py` los construye antes. Ver [DEPLOYMENT.md](DEPLOYMENT.md#arranque-del-visor-e-índices-de-la-galería) para las escrituras durante la construcción, el apagado, `--workers N` y Docker.
- **Las escrituras se vuelven algo más lentas**: unos 0,5 a 0,7 ms más por fila cuando cambia una columna que llevan estos índices.
- **Caché de recuentos.** Los recuentos de la galería se guardan en caché durante 5 minutos. Cualquier cambio desde un proceso del mismo equipo (incluidos `--detect-junk` y `--recompute-*`) los actualiza.

## Endpoints de la API

La referencia de la API HTTP está en [API.md](../API.md). La documentación interactiva se sirve en `/api/docs` cuando el visor se inicia con `FACET_ENABLE_API_DOCS=1`.

## Fotos JPEG XL

Facet escanea JPEG XL (`.jxl`) con la dependencia principal `imagecodecs`, incluida en las instalaciones estándar y Docker. No hace falta ningún paquete adicional; los escaneos omiten `.jxl` solo si ese códec no está disponible.

- **Visualización.** Para la imagen a tamaño completo, los navegadores que aceptan `image/jxl` reciben el archivo original; los demás reciben un JPEG. Las miniaturas de la galería y la imagen ajustada de la página de la foto son JPEG.
- **Metadatos.** Los originales siguen siendo `.jxl`. Las ediciones de revisión van a sidecars, no al archivo.
- **Animaciones.** Solo se usa el primer fotograma.
- **Color.** Un JXL que reconstruye un JPEG conserva su perfil ICC y las vistas previas se convierten a sRGB. Para JXL nativo, el perfil de color incorporado no está disponible, así que las puntuaciones y vistas previas de archivos de amplia gama o HDR pueden no ser exactas en color. Las descargas del original conservan su profundidad de bits y perfil.
- **Límites.** La decodificación comprueba el límite de píxeles de Pillow antes de reservar píxeles, y la inspección de la cabecera del contenedor se detiene en 4096 cajas. El EXIF codificado y el descomprimido están limitados cada uno a 16 MiB; el EXIF excesivo se descarta y la imagen sigue siendo legible. Se guardan en caché como máximo cinco conversiones a JPEG. Los archivos con disposiciones de canal auxiliar no compatibles se rechazan.

## Solución de problemas

| Problema | Solución |
|-------|----------|
| Carga lenta de la página | Ejecuta `--migrate-tags` y `--optimize` |
| Los filtros no aparecen | Comprueba `--stats-info`, ejecuta `--refresh-stats` |
| El filtro de persona está vacío | Ejecuta `--cluster-faces-incremental` |
| Falta el botón Comparar | Define un `edition_password` no vacío (un solo usuario) o usa el rol `admin`/`superadmin` (multiusuario) |
| La contraseña no funciona | Comprueba `viewer.password` (un solo usuario) o verifica el hash de la contraseña (multiusuario) |
| Un usuario no ve fotos | Comprueba `directories` en su configuración de usuario y `shared_directories` |
| Falta el botón Escanear | Necesita `viewer.features.show_scan_button: true` más acceso de escaneo: ver [Activador de escaneo](#activador-de-escaneo) |
| La búsqueda no devuelve resultados | Asegúrate de que las fotos tienen datos `clip_embedding` (ejecuta antes la puntuación) |
| La búsqueda dice que la aceleración de Apple Silicon está ocupada | Reintenta cuando termine la tarea de modelo en curso |
| Crítica VLM no disponible | Necesita el perfil 12gb/16gb/24gb, `viewer.features.show_vlm_critique: true` y una sesión de edición |
| El mapa no muestra fotos | Ejecuta `--extract-gps`; comprueba que las fotos tienen datos GPS en el EXIF |
| Las leyendas no se generan | Requiere el perfil de VRAM 12gb/16gb/24gb para el subtitulado con VLM |
| Línea de tiempo vacía | Asegúrate de que las fotos tienen valores `date_taken` |
| Puerto 5000 en uso | Ejecuta `python viewer.py --port 5001` (o define `PORT=5001`). En macOS, el receptor AirPlay usa el 5000: elige otro puerto o desactívalo en Ajustes del Sistema → General → AirDrop y Handoff. |

### Revisar las marcas manuales de rostros guardadas

Encuentra las fotos cuyos rectángulos de rostro guardados necesitan comprobación. En la pestaña Revisión de la barra lateral de la galería, activa **Rostros manuales por revisar** (editores). Abre el editor de rostros de una foto y ajusta y guarda, o elimina, cada rectángulo marcado. La foto sale entonces de la lista. El filtro funciona en álbumes inteligentes y selecciones de toda la vista, y se muestra como un chip que se puede quitar.

- La lista refleja el último escaneo o comprobación del editor, no una vigilancia de archivos en vivo. Los escaneos comprueban las fotos con marcas manuales incluso con la detección de rostros desactivada.
- Abrir el editor vuelve a comprobar el original y es la referencia definitiva.
- Las marcas trasladadas por una revinculación (`relink_unverified`) siguen marcadas hasta que se vuelvan a guardar en el editor.
- Revisar nunca cambia los archivos originales. Las exportaciones y actualizaciones de la base de datos del visor conservan el estado de revisión.

## Corregir la fecha de captura

Corrige un reloj de cámara equivocado. En modo de edición, elige **Corregir fecha de captura** desde el icono de calendario junto a la fecha de la foto, o desde la barra de selección de la galería. Hasta 1000 fotos visibles, "Seleccionar todo en la vista" incluido.

- **Desplazar en** (por defecto): elige **Antes** o **Después** e introduce Días, Horas, Minutos y Segundos. Por defecto: 1 hora después. Los botones rápidos −1 h, +1 h, −1 d y +1 d se suman al desplazamiento.
- **Definir hora exacta**: introduce la fecha y hora correctas. Con una foto de referencia (la foto abierta, o la primera foto con fecha de la selección; no para "Seleccionar todo en la vista") el desplazamiento se deduce de ella y se aplica a cada foto seleccionada. Sin referencia (una foto sin fecha, "Seleccionar todo en la vista", o una selección sin fotos con fecha) la fecha y hora introducidas solo van a las fotos sin una fecha de captura utilizable; las fotos con fecha conservan la suya. Una sola foto sin fecha se abre en este modo.
- El desplazamiento no debe ser cero y como máximo de ±366 días.
- Un resumen indica el desplazamiento ("1 h 30 min después") o la hora que se define, y la vista previa muestra los recuentos de cambiadas/omitidas y las 20 primeras marcas de tiempo antiguas/nuevas.
- **Aplicar corrección (N)** la aplica. Si algo cambió entretanto, un error ofrece **Previsualizar** para actualizar.

**Qué cambia.**

- La hora de la cámara se desplaza tal cual: sin lógica de zona horaria ni de horario de verano.
- Se conserva la hora propia de la cámara. Antes de la primera corrección de una foto, Facet la guarda aparte; una corrección posterior nunca la sobrescribe. En su propia página, una foto corregida muestra **Hora corregida** con la corrección, como **(+3m)**, y debajo **Hora de la cámara** (**no registrada** en una foto corregida antes de que Facet la conservara, hasta que un reescaneo la tome del archivo; para ello, el archivo debe contener una fecha distinta de la corrección). Si una foto así se corrigió dos veces antes de la actualización y entre ambas se ejecutó **Escribir metadatos en el archivo**, su archivo contiene la primera corrección y el reescaneo la registra como hora de la cámara: Facet no puede distinguirlas. La tabla de vista previa muestra la hora de la cámara de cada foto.
- La ordenación, los filtros, la cronología, las escenas y las ráfagas usan la hora corregida.
- Solo se admiten fechas completas `YYYY:MM:DD HH:MM:SS` o `YYYY-MM-DD[T o espacio]HH:MM:SS`. Un desplazamiento omite las fechas desconocidas, solo con día, con zona horaria/subsegundos y las no válidas; una hora exacta definida sin referencia solo completa esas y omite toda foto con fecha.
- Las fechas corregidas sobreviven a los reescaneos y a las exportaciones incrementales de la base de datos del visor.
- **Usar fecha del archivo** quita la corrección y vuelve a leer el archivo. Sin fecha de archivo, la fecha de captura es desconocida. Cuando el archivo contiene una de las correcciones de la foto, porque **Escribir metadatos en el archivo** la puso ahí, la foto recibe en su lugar la hora de la cámara registrada. Si no hay ninguna registrada, conserva esa corrección como fecha y la hora de la cámara sigue siendo desconocida. Una foto que no tenía fecha antes de su primera corrección vuelve a quedar sin fecha.
- Un desplazamiento se suma a la hora que la foto tiene ahora. Cuando algunas fotos seleccionadas ya tienen una corrección, la vista previa dice cuántas, porque el desplazamiento se suma a la corrección anterior. Una hora exacta introducida para una sola foto sustituye su hora, así que no muestra ese aviso.
- Aplicar una corrección nunca escribe el original ni cambia la hora de su archivo. La exportación XMP escribe `exif:DateTimeOriginal`; **Escribir metadatos en el archivo** la escribe en el XMP del archivo y no toca su EXIF `DateTimeOriginal`, la hora de la cámara.
- Todas las horas de captura son horas locales, de zona horaria desconocida.
- Los grupos de ráfaga y secuencia no se recalculan; vuelve a ejecutar la detección si necesitas reagrupar.

Endpoints: `POST /api/photos/capture_date/preview`, `POST /api/photos/capture_date/apply`, `DELETE /api/photo/capture_date?path=` — ver [API.md](../API.md).

## Historial de organización

Revisa las ediciones recientes en toda la biblioteca y restaura los valores anteriores. En modo de edición, abre **Historial de organización** desde la navegación. Cada entrada indica qué cambió y muestra hasta seis de sus fotos, que se abren en una pestaña nueva; despliégala para ver los campos cambiados foto por foto. Elige **Restaurar…** y después **Restaurar** o **Cancelar**. Un conflicto se muestra en esa entrada y no escribe nada; si falla la carga, se ofrece Recargar en lugar de aparentar que el historial está vacío.

- **Qué se registra:** GPS, fechas de captura, decisiones de revisión, estrellas, favoritos y pilas manuales. No las etiquetas manuales, los archivos ni el reconocimiento facial. Un grupo de selección confirmado es una sola entrada, con las fotos conservadas y las rechazadas juntas. Al deshacerla vuelven las marcas, pero un grupo de ráfaga o de fotos similares sigue marcado como revisado y no vuelve a la página de descarte, a diferencia de una escena, un horquillado o una panorámica. Lo que My Taste aprendió de la confirmación también se conserva.
- El GPS y las fechas de captura son valores compartidos de la biblioteca. Las decisiones de revisión, estrellas y favoritos son tuyos.
- La lista de actividad del asistente es independiente.
- **Límites.** Las últimas **50 entradas por cuenta**, cada una con hasta **1000 fotos y 1 MiB** de valores. Las acciones de revisión filtradas más grandes se dividen en partes; una restauración cubre una parte. Un reemplazo de pilas puede cubrir hasta 2000 fotos en una entrada.
- El historial sobrevive a los reinicios y a las actualizaciones incrementales de la base de datos del visor. Una exportación del visor nueva/completa empieza vacía. No se sincroniza con otra base de datos.
- **Restaurar es todo o nada.** Se rechaza si el valor de alguna foto ha cambiado desde entonces, aunque se haya vuelto a cambiar. La edición de revisión privada de otra cuenta no bloquea la tuya. Los reescaneos, las importaciones y Deshacer también pueden invalidar entradas más antiguas. Los cambios deshechos desde el historial no cuentan: tras deshacer un cambio más reciente, un cambio más antiguo de las mismas fotos todavía se puede restaurar y volver a rehacer.
- Una entrada cuenta sus fotos eliminadas o que ya no son visibles para ti; la restauración abarca las demás, y su mensaje indica cuántas quedaron fuera. Una pila o una foto agrupada vuelve entera o no vuelve, y una entrada a la que no le queda ninguna foto no se puede restaurar.
- Una restauración añade su propia entrada y marca la original como restaurada.
- **Deshacer y rehacer con el teclado.** En modo de edición, `Ctrl+Z` / `Cmd+Z` deshace el cambio más reciente que sigue en vigor. Una barra Deshacer visible o una decisión de selección en cuenta atrás va primero, salvo si después has valorado, marcado o apilado fotos. Las entradas añadidas al deshacer se omiten. `Ctrl+Shift+Z` / `Cmd+Shift+Z` vuelve a poner el último cambio deshecho. Un cambio que aún se está guardando se guarda primero; si falla o tarda más de 15 segundos, no se deshace nada. Un cambio nuevo termina la cadena de rehacer, y `Ctrl+Shift+Z` no hace nada mientras se muestra una barra Deshacer o hay una decisión de selección en cuenta atrás. Una entrada dividida en partes se deshace una parte por pulsación, y el mensaje indica cuántas fotos quedan. Las pulsaciones rápidas se ejecutan una tras otra; un cambio nuevo descarta las que aún esperan, para que no lo deshagan. Deshacer y rehacer esperan al servidor 15 segundos como máximo. Después se descartan las pulsaciones en espera, se guardan los cambios nuevos, y un mensaje con **Ver historial** dice que Facet no sabe si el cambio se ha deshecho. Si el cambio más reciente no se puede restaurar, la tecla no cambia nada ni pasa a un cambio más antiguo: un mensaje dice por qué y **Ver historial** abre esta lista. Solo se omite una entrada a la que no le queda ninguna foto. Un cambio de hace más de 12 horas según el reloj del servidor, o registrado por una versión anterior de Facet, abre en su lugar esta lista, donde todavía puedes restaurarlo. La galería se actualiza tras cada restauración. Pulsar **Deshacer** en la barra de un cambio por lotes o de una pila también cuenta aquí: otro `Ctrl+Z` pasa al cambio anterior y `Ctrl+Shift+Z` vuelve a poner el cambio deshecho. En modo de solo lectura, las teclas no hacen nada.

### Procesamiento y comprobantes

Abre **Comprobantes de procesamiento y exportación** desde el submenú **Tareas y diagnóstico** del menú de usuario para inspeccionar las operaciones en segundo plano compatibles, sus identificadores de comprobante, su estado real y los recuentos de elementos. Las tareas completadas con elementos pendientes siguen indicándolo; no se inventa una posición en la cola. Cancelar surte efecto entre archivos. Reintentar repite la operación compatible para sus elementos fallidos, no una acción ajena. Si falla la lectura del estado, se ofrece recuperación. Las exportaciones de archivos conservan sus propias comprobaciones de vista previa, destino y titularidad; los comprobantes describen escrituras ya intentadas, no prometen que las escrituras separadas de archivos sean atómicas en conjunto.

## Caras sin nombre

Encuentra rostros sin asignar y grupos de personas sin nombre: `Filtros → Personas → Rostros sin nombre` (`faces_need_names=true`). Usa + para asignar un rostro, o pon nombre a un grupo en Personas. Las fotos sin rostros detectados se excluyen.

Los usuarios de solo lectura pueden explorar este filtro; asignar o poner nombre requiere acceso de edición.

## Asignar personas

El selector **Asignar rostro a persona** lista primero hasta 12 personas que asignaste recientemente en este navegador (por identidad con sesión iniciada). Después siguen las demás personas con nombre por número de rostros en las fotos que puedes ver. La búsqueda y la paginación cubren a todos.

- Una persona pasa a ser reciente solo tras una asignación correcta o al guardar un rostro manual.
- En local solo se guardan los id de persona. Cerrar sesión borra la lista.

## Actualizar metadatos y vista previa

Vuelve a leer los metadatos de una foto y reconstruye su vista previa sin un reescaneo completo. Las anotaciones manuales, valoraciones, rostros y puntuaciones de IA se conservan. Los originales nunca se escriben. Reescanea si los píxeles modificados necesitan nuevas puntuaciones o detección de rostros.

- Hasta 100 fotos seleccionadas; no se admiten selecciones de toda la vista.
- Los valores de origen ausentes no borran los almacenados. Sin `exiftool`, solo se actualiza la vista previa.
- Un archivo RAW que ha perdido más de 8 KB desde su escaneo pero muestra la misma imagen no se actualiza: probablemente quedó truncado por una copia interrumpida. Cópialo de nuevo. Si un programa redujo el archivo completo, escanea su carpeta con `--force`.
- El GPS y las fechas manuales se conservan.
- Se rechaza mientras se ejecuta otro trabajo de biblioteca; reinténtalo más tarde.
- Cada foto se guarda por separado; reintentar procesa los fallos.
- Hasta el siguiente reescaneo, los histogramas usan la nueva vista previa y la búsqueda por similitud de color omite la foto.
- Si cambió la propia imagen, el siguiente escaneo de su carpeta vuelve a puntuar la foto. Hasta entonces no se muestra el tamaño del archivo.
