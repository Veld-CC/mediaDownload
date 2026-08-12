#!/usr/bin/env python3
"""
Descarga fotos y videos de una URL y sus sub-rutas bajo el mismo prefijo.
Solo guarda imágenes con resolución mayor a 500x500 px (configurable).

Ejemplo: con https://gf.juanperez/contenido/ también visita
         https://gf.juanperez/contenido/19-20 pero no /otra-seccion/

Uso:
    python3 descargar_medios.py https://gf.juanperez/contenido/
    python3 descargar_medios.py https://tu-sitio.com/contenido/ -o ./medios
    python3 descargar_medios.py https://tu-sitio.com/contenido/ --solo-pagina
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import struct
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse, unquote
from urllib.request import Request, urlopen

# Extensiones reconocidas como imagen o video
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".avif", ".ico"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".avi", ".mkv", ".m4v", ".ogv", ".mpeg", ".mpg"}

USER_AGENT = (
    "Mozilla/5.0 (compatible; MediaDownloader/1.0; +https://example.com/bot)"
)


class PathScope:
    """Limita el rastreo a una URL base y sus sub-rutas."""

    def __init__(self, start_url: str) -> None:
        parsed = urlparse(start_url)
        self.domain = parsed.netloc.lower()
        path = unquote(parsed.path).rstrip("/") or "/"
        self.path_prefix = path

    def normalize_page_url(self, url: str) -> str | None:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return None
        if parsed.netloc.lower() != self.domain:
            return None
        path = unquote(parsed.path).rstrip("/") or "/"
        normalized = f"{parsed.scheme}://{parsed.netloc}{path}"
        if parsed.query:
            normalized += f"?{parsed.query}"
        return normalized

    def is_in_scope(self, url: str) -> bool:
        normalized = self.normalize_page_url(url)
        if not normalized:
            return False
        path = unquote(urlparse(normalized).path).rstrip("/") or "/"
        if self.path_prefix == "/":
            return True
        return path == self.path_prefix or path.startswith(self.path_prefix + "/")


class MediaHTMLParser(HTMLParser):
    """Extrae URLs de imágenes, videos y enlaces internos del HTML."""

    def __init__(self, base_url: str, scope: PathScope) -> None:
        super().__init__()
        self.base_url = base_url
        self.scope = scope
        self.images: set[str] = set()
        self.videos: set[str] = set()
        self.pages: set[str] = set()

    def _normalize(self, url: str | None) -> str | None:
        if not url:
            return None
        url = url.strip()
        if not url or url.startswith(("data:", "javascript:", "mailto:", "#")):
            return None
        return urljoin(self.base_url, url)

    def _maybe_add_media(self, url: str | None) -> None:
        normalized = self._normalize(url)
        if not normalized:
            return
        path = urlparse(normalized).path.lower()
        ext = Path(unquote(path)).suffix.lower()
        if ext in IMAGE_EXTENSIONS:
            self.images.add(normalized)
        elif ext in VIDEO_EXTENSIONS:
            self.videos.add(normalized)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)

        if tag == "img":
            for key in ("src", "data-src", "data-lazy-src", "data-original"):
                self._maybe_add_media(attr.get(key))
            srcset = attr.get("srcset")
            if srcset:
                for part in srcset.split(","):
                    candidate = part.strip().split()[0] if part.strip() else ""
                    self._maybe_add_media(candidate)

        elif tag == "video":
            self._maybe_add_media(attr.get("src"))
            self._maybe_add_media(attr.get("poster"))

        elif tag == "source":
            self._maybe_add_media(attr.get("src"))

        elif tag == "a":
            href = self._normalize(attr.get("href"))
            if not href:
                return
            path = urlparse(href).path.lower()
            ext = Path(unquote(path)).suffix.lower()
            if ext in IMAGE_EXTENSIONS:
                self.images.add(href)
            elif ext in VIDEO_EXTENSIONS:
                self.videos.add(href)
            elif (not ext or ext in {".html", ".htm", ".php", ""}) and self.scope.is_in_scope(href):
                normalized = self.scope.normalize_page_url(href)
                if normalized:
                    self.pages.add(normalized)

        elif tag == "link":
            rel = (attr.get("rel") or "").lower()
            if "icon" in rel or "image" in rel:
                self._maybe_add_media(attr.get("href"))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def fetch_url(url: str, timeout: int = 30) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def parse_page(url: str, scope: PathScope) -> MediaHTMLParser:
    html_bytes = fetch_url(url)
    charset = "utf-8"
    match = re.search(rb'charset=["\']?([\w-]+)', html_bytes[:4096], re.I)
    if match:
        charset = match.group(1).decode("ascii", errors="ignore")

    parser = MediaHTMLParser(url, scope)
    parser.feed(html_bytes.decode(charset, errors="replace"))
    return parser


def safe_filename(url: str) -> str:
    parsed = urlparse(url)
    name = unquote(Path(parsed.path).name)
    if not name or name in {".", ".."}:
        name = hashlib.sha256(url.encode()).hexdigest()[:16]
    return re.sub(r'[^\w.\- ]', "_", name)


def get_image_dimensions(data: bytes) -> tuple[int, int] | None:
    """Obtiene ancho x alto leyendo la cabecera del archivo (sin dependencias externas)."""
    if len(data) < 24:
        return None

    # PNG
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        return width, height

    # GIF
    if data[:6] in (b"GIF87a", b"GIF89a"):
        width, height = struct.unpack("<HH", data[6:10])
        return width, height

    # BMP
    if data[:2] == b"BM" and len(data) >= 26:
        width, height = struct.unpack("<ii", data[18:26])
        return abs(width), abs(height)

    # WebP
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        if data[12:16] == b"VP8 " and len(data) >= 30:
            width = struct.unpack("<H", data[26:28])[0] & 0x3FFF
            height = struct.unpack("<H", data[28:30])[0] & 0x3FFF
            return width, height
        if data[12:16] == b"VP8L" and len(data) >= 25:
            bits = struct.unpack("<I", data[21:25])[0]
            width = (bits & 0x3FFF) + 1
            height = ((bits >> 14) & 0x3FFF) + 1
            return width, height
        if data[12:16] == b"VP8X" and len(data) >= 30:
            width = 1 + struct.unpack("<I", data[24:27] + b"\x00")[0]
            height = 1 + struct.unpack("<I", data[27:30] + b"\x00")[0]
            return width, height

    # JPEG
    if data[:2] == b"\xff\xd8":
        stream = io.BytesIO(data)
        stream.read(2)
        while True:
            marker_prefix = stream.read(1)
            if not marker_prefix:
                break
            if marker_prefix != b"\xff":
                continue
            marker = stream.read(1)
            if not marker or marker == b"\xff":
                continue
            if marker in {b"\xc0", b"\xc1", b"\xc2", b"\xc3", b"\xc5", b"\xc6", b"\xc7",
                          b"\xc9", b"\xca", b"\xcb", b"\xcd", b"\xce", b"\xcf"}:
                stream.read(3)  # length + precision
                height, width = struct.unpack(">HH", stream.read(4))
                return width, height
            if marker == b"\xd9":  # EOI
                break
            length_bytes = stream.read(2)
            if len(length_bytes) < 2:
                break
            length = struct.unpack(">H", length_bytes)[0]
            if length < 2:
                break
            stream.read(length - 2)

    return None


def meets_min_resolution(
    width: int, height: int, min_width: int, min_height: int
) -> bool:
    return width > min_width and height > min_height


def download_image(
    url: str,
    output_dir: Path,
    min_width: int,
    min_height: int,
    timeout: int = 60,
) -> str:
    """Devuelve 'saved', 'skipped' o 'failed'."""
    filename = safe_filename(url)
    dest = output_dir / filename

    if dest.exists():
        stem, suffix = dest.stem, dest.suffix
        digest = hashlib.md5(url.encode()).hexdigest()[:8]
        dest = output_dir / f"{stem}_{digest}{suffix}"

    try:
        data = fetch_url(url, timeout=timeout)
    except (HTTPError, URLError, TimeoutError) as exc:
        print(f"  ✗ Error descargando {url}: {exc}", file=sys.stderr)
        return "failed"

    dimensions = get_image_dimensions(data)
    if dimensions is None:
        print(f"  ⊘ Omitida (no se pudo leer resolución): {url}", file=sys.stderr)
        return "failed"

    width, height = dimensions
    if not meets_min_resolution(width, height, min_width, min_height):
        print(f"  ⊘ Omitida ({width}x{height} ≤ {min_width}x{min_height}): {url}")
        return "skipped"

    dest.write_bytes(data)
    print(f"    → Guardada ({width}x{height})")
    return "saved"


def download_file(url: str, output_dir: Path, timeout: int = 60) -> Path | None:
    filename = safe_filename(url)
    dest = output_dir / filename

    # Evitar sobrescribir archivos distintos con el mismo nombre
    if dest.exists():
        stem, suffix = dest.stem, dest.suffix
        digest = hashlib.md5(url.encode()).hexdigest()[:8]
        dest = output_dir / f"{stem}_{digest}{suffix}"

    try:
        data = fetch_url(url, timeout=timeout)
        dest.write_bytes(data)
        return dest
    except (HTTPError, URLError, TimeoutError) as exc:
        print(f"  ✗ Error descargando {url}: {exc}", file=sys.stderr)
        return None


def crawl(
    start_url: str,
    output_dir: Path,
    max_depth: int | None,
    delay: float,
    same_page_only: bool,
    min_width: int,
    min_height: int,
) -> tuple[int, int, int]:
    scope = PathScope(start_url)
    start_normalized = scope.normalize_page_url(start_url)
    if not start_normalized:
        print("Error: URL inicial no válida.", file=sys.stderr)
        return 0, 0, 0

    visited_pages: set[str] = set()
    downloaded_images: set[str] = set()
    downloaded_videos: set[str] = set()

    queue: list[tuple[str, int]] = [(start_normalized, 0)]

    images_dir = output_dir / "imagenes"
    videos_dir = output_dir / "videos"
    images_dir.mkdir(parents=True, exist_ok=True)
    videos_dir.mkdir(parents=True, exist_ok=True)

    ok_images = 0
    ok_videos = 0
    skipped_images = 0

    while queue:
        page_url, depth = queue.pop(0)
        if page_url in visited_pages:
            continue
        visited_pages.add(page_url)

        print(f"\nAnalizando: {page_url}")
        try:
            parser = parse_page(page_url, scope)
        except (HTTPError, URLError, TimeoutError) as exc:
            print(f"  ✗ No se pudo leer la página: {exc}", file=sys.stderr)
            continue

        for img_url in sorted(parser.images):
            if img_url in downloaded_images:
                continue
            downloaded_images.add(img_url)
            print(f"  ↓ Imagen: {img_url}")
            result = download_image(
                img_url, images_dir, min_width, min_height
            )
            if result == "saved":
                ok_images += 1
            elif result == "skipped":
                skipped_images += 1
            if delay:
                time.sleep(delay)

        for vid_url in sorted(parser.videos):
            if vid_url in downloaded_videos:
                continue
            downloaded_videos.add(vid_url)
            print(f"  ↓ Video: {vid_url}")
            if download_file(vid_url, videos_dir):
                ok_videos += 1
            if delay:
                time.sleep(delay)

        if not same_page_only and (max_depth is None or depth < max_depth):
            for next_url in sorted(parser.pages):
                if next_url not in visited_pages:
                    queue.append((next_url, depth + 1))

    return ok_images, ok_videos, skipped_images


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Descarga fotos y videos de una URL y sus sub-rutas "
            "(ej: /contenido/ y /contenido/19-20)."
        )
    )
    parser.add_argument(
        "url",
        help="URL base (ej: https://gf.juanperez/contenido/)",
    )
    parser.add_argument(
        "-o", "--output",
        default="./medios_descargados",
        help="Carpeta de destino (default: ./medios_descargados)",
    )
    parser.add_argument(
        "--depth",
        type=int,
        default=None,
        help=(
            "Profundidad máxima de sub-rutas desde la URL base "
            "(default: sin límite dentro del prefijo)"
        ),
    )
    parser.add_argument(
        "--solo-pagina",
        action="store_true",
        help="Solo la URL indicada, sin seguir sub-rutas",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.5,
        help="Segundos entre descargas (default: 0.5)",
    )
    parser.add_argument(
        "--min-ancho",
        type=int,
        default=500,
        help="Ancho mínimo en píxeles (default: 500, exclusivo)",
    )
    parser.add_argument(
        "--min-alto",
        type=int,
        default=500,
        help="Alto mínimo en píxeles (default: 500, exclusivo)",
    )

    args = parser.parse_args()

    if not args.url.startswith(("http://", "https://")):
        print("Error: la URL debe empezar con http:// o https://", file=sys.stderr)
        return 1

    output_dir = Path(args.output).resolve()
    scope = PathScope(args.url)
    print(f"Destino: {output_dir}")
    print(f"URL base: {args.url}")
    print(f"Alcance: {scope.path_prefix}/* (mismo dominio)")
    print(f"Filtro imágenes: solo > {args.min_ancho}x{args.min_alto}px")
    if args.solo_pagina:
        print("Modo: solo la URL indicada")

    images, videos, skipped = crawl(
        start_url=args.url,
        output_dir=output_dir,
        max_depth=args.depth,
        delay=max(0.0, args.delay),
        same_page_only=args.solo_pagina,
        min_width=args.min_ancho,
        min_height=args.min_alto,
    )

    print(f"\nListo: {images} imagen(es) y {videos} video(s) descargados.")
    print(f"  Imágenes omitidas por resolución: {skipped}")
    print(f"  Imágenes → {output_dir / 'imagenes'}")
    print(f"  Videos   → {output_dir / 'videos'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
