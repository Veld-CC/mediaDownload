# mediaDownload.py

Script en Python para descargar fotos y videos de una URL web y de sus sub-rutas bajo el mismo prefijo de path. Recorre el HTML de cada página, extrae enlaces a medios y los guarda en carpetas locales.

## Requisitos

- Python 3.10 o superior
- Sin dependencias externas (solo biblioteca estándar)

## Uso básico

```bash
python3 descargar_medios.py https://ejemplo.com/contenido/
```

Por defecto los archivos se guardan en `./medios_descargados/`.

## Ejemplos

```bash
# Descargar todo bajo /contenido/ y sus sub-rutas
python3 descargar_medios.py https://gf.juanperez/contenido/

# Elegir carpeta de destino
python3 descargar_medios.py https://tu-sitio.com/contenido/ -o ./medios

# Solo la página indicada, sin seguir enlaces internos
python3 descargar_medios.py https://tu-sitio.com/contenido/ --solo-pagina

# Limitar profundidad de rastreo y pausa entre descargas
python3 descargar_medios.py https://tu-sitio.com/contenido/ --depth 2 --delay 1.0

# Cambiar el filtro de resolución mínima para imágenes
python3 descargar_medios.py https://tu-sitio.com/contenido/ --min-ancho 800 --min-alto 600
```

## Opciones

| Opción | Descripción | Default |
|--------|-------------|---------|
| `url` | URL base a analizar (obligatoria) | — |
| `-o`, `--output` | Carpeta de destino | `./medios_descargados` |
| `--depth` | Profundidad máxima de sub-rutas desde la URL base | Sin límite |
| `--solo-pagina` | Solo procesa la URL indicada, sin rastrear sub-páginas | Desactivado |
| `--delay` | Segundos de espera entre descargas | `0.5` |
| `--min-ancho` | Ancho mínimo en píxeles para guardar imágenes (exclusivo) | `500` |
| `--min-alto` | Alto mínimo en píxeles para guardar imágenes (exclusivo) | `500` |

## Alcance del rastreo

El script limita el recorrido al **mismo dominio** y al **prefijo de path** de la URL inicial:

- Con `https://ejemplo.com/contenido/` visita también `https://ejemplo.com/contenido/19-20`
- **No** visita rutas fuera del prefijo, como `https://ejemplo.com/otra-seccion/`
- **No** sigue enlaces a otros dominios

## Estructura de salida

```
medios_descargados/
├── imagenes/
│   └── ...
└── videos/
    └── ...
```

## Formatos soportados

**Imágenes:** `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.bmp`, `.svg`, `.avif`, `.ico`

**Videos:** `.mp4`, `.webm`, `.mov`, `.avi`, `.mkv`, `.m4v`, `.ogv`, `.mpeg`, `.mpg`

## Filtro de resolución (imágenes)

Solo se guardan imágenes cuyo ancho **y** alto sean **mayores** que los valores configurados (por defecto 500×500 px). La resolución se lee directamente de la cabecera del archivo, sin librerías adicionales (PNG, JPEG, GIF, BMP, WebP).

Las imágenes que no cumplan el umbral se omiten; los videos se descargan sin filtro de resolución.

## Detección de medios en HTML

El script busca URLs en:

- Etiquetas `<img>` (`src`, `data-src`, `data-lazy-src`, `data-original`, `srcset`)
- Etiquetas `<video>`, `<source>` y atributo `poster`
- Enlaces `<a href="...">` con extensión de imagen o video
- Enlaces `<link rel="icon|image">`

Si dos archivos distintos comparten nombre, se añade un sufijo hash para evitar sobrescrituras.

## Salida en consola

Durante la ejecución verás:

- Páginas analizadas
- Descargas exitosas con resolución (`→ Guardada (1920x1080)`)
- Imágenes omitidas por resolución (`⊘ Omitida (400x300 ≤ 500x500)`)
- Errores de red o lectura

Al finalizar muestra un resumen con totales descargados y omitidos.

## Limitaciones

- Solo procesa contenido HTML estático accesible por HTTP/HTTPS
- No ejecuta JavaScript ni simula un navegador completo
- Sitios con carga dinámica de medios pueden requerir otra herramienta
- Respeta un `User-Agent` identificable; algunos sitios pueden bloquearlo

## Licencia y uso responsable

Usa este script solo en sitios donde tengas permiso para descargar contenido. Respeta los términos de servicio del sitio y no sobrecargues el servidor (ajusta `--delay` si es necesario).
