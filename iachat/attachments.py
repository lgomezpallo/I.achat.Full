"""Bounded local extraction of user-provided documents. No external network calls."""
import base64
import binascii
import io
import posixpath
import re
from html.parser import HTMLParser
from pathlib import PurePath
from urllib.parse import unquote
from xml.etree import ElementTree
from zipfile import ZipFile

MAX_FILE_BYTES = 8_000_000
MAX_TOTAL_CHARS = 18_000
# Explicit long-text analysis requests may attach bigger documents; the
# analysis module still bounds how much text it sends to the model.
LONG_TEXT_MAX_CHARS = 240_000
LONG_TEXT_MAX_FILE_BYTES = 8_000_000
LONG_TEXT_MAX_PDF_PAGES = 250
LONG_TEXT_MAX_DOCX_PARAGRAPHS = 2_500

OFFICE_EXTENSIONS = ("docx", "xlsx")
ZIP_DOCUMENT_EXTENSIONS = ("docx", "xlsx", "pptx", "odt", "ods", "odp", "epub")
TEXT_EXTENSIONS = frozenset((
    "txt", "text", "md", "markdown", "csv", "tsv", "json", "jsonl", "ndjson",
    "xml", "html", "htm", "xhtml", "yaml", "yml", "toml", "ini", "cfg", "conf",
    "log", "rst", "tex", "srt", "vtt", "sql", "properties", "env", "py", "js",
    "ts", "tsx", "jsx", "css", "scss", "c", "h", "cpp", "hpp", "java", "kt",
    "go", "rs", "rb", "php", "sh", "ps1", "bat", "cmd", "r", "m", "swift",
    "dart", "lua", "pl", "asm", "eml",
))
# Executables and opaque containers are never decoded as text.
BLOCKED_EXTENSIONS = frozenset((
    "exe", "dll", "so", "bin", "com", "msi", "scr", "apk", "jar", "class",
    "pyc", "pyo", "o", "a", "lib", "iso", "img", "dmg", "vhd", "vmdk", "deb",
    "rpm", "wasm", "zip", "rar", "7z", "tar", "gz", "tgz", "bz2", "xz",
))
_RTF_SKIP_DESTINATIONS = frozenset((
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "header",
    "footer", "headerl", "headerr", "headerf", "footerl", "footerr", "footerf",
    "listtable", "listoverridetable", "revtbl", "generator", "themedata",
    "colorschememapping", "datastore", "latentstyles", "rsidtbl", "xmlnstbl",
    "filetbl", "bkmkstart", "bkmkend", "fldinst", "pgdsctbl", "aftncn",
    "footnote", "annotation", "shpinst", "nonshppict",
))


class AttachmentError(ValueError):
    pass


class _HTMLTextParser(HTMLParser):
    BLOCK = frozenset((
        "p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
        "tr", "table", "section", "article", "blockquote", "pre", "hr", "dt", "dd",
    ))
    SKIP = frozenset(("script", "style", "head"))

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_startendtag(self, tag, attrs):
        if tag in self.BLOCK:
            self.parts.append("\n")
        elif tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def text(self):
        raw = "".join(self.parts)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def _html_to_text(markup):
    parser = _HTMLTextParser()
    try:
        parser.feed(markup)
        parser.close()
    except Exception:
        return ""
    return parser.text()


def _decode_xml(data):
    return data.decode("utf-8", "replace")


def _pptx_text(zf):
    names = sorted(
        (n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
        key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)),
    )
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    sections = []
    for index, name in enumerate(names[:400], 1):
        try:
            root = ElementTree.fromstring(zf.read(name))
        except Exception:
            continue
        paragraphs = []
        for paragraph in root.iter(ns + "p"):
            line = "".join(node.text or "" for node in paragraph.iter(ns + "t")).strip()
            if line:
                paragraphs.append(line)
        if paragraphs:
            sections.append("[DIAPOSITIVA %d]\n%s" % (index, "\n".join(paragraphs)))
    return "\n\n".join(sections)


def _odf_text(zf):
    names = set(zf.namelist())
    if "content.xml" not in names:
        return ""
    try:
        root = ElementTree.fromstring(zf.read("content.xml"))
    except Exception:
        return ""
    lines = []
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in ("p", "h"):
            line = " ".join("".join(element.itertext()).split())
            if line:
                lines.append(line)
    return "\n".join(lines[:5000])


class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.href = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.parts = []

    def handle_data(self, data):
        if self.href is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            label = " ".join("".join(self.parts).split())
            if label:
                self.links.append((self.href, label))
            self.href = None
            self.parts = []


def _epub_structure(zf):
    names = set(zf.namelist())
    order = []
    toc = {}
    manifest = {}
    try:
        container = ElementTree.fromstring(zf.read("META-INF/container.xml"))
        opf_path = None
        for element in container.iter():
            if element.tag.rsplit("}", 1)[-1] == "rootfile":
                opf_path = element.attrib.get("full-path")
                if opf_path:
                    break
        if opf_path and opf_path in names:
            opf_dir = posixpath.dirname(opf_path)
            opf = ElementTree.fromstring(zf.read(opf_path))
            for element in opf.iter():
                if element.tag.rsplit("}", 1)[-1] == "item":
                    item_id = element.attrib.get("id")
                    href = element.attrib.get("href")
                    if item_id and href:
                        path = posixpath.normpath(posixpath.join(opf_dir, unquote(href.split("#")[0])))
                        manifest[item_id] = (
                            path, element.attrib.get("media-type", ""),
                            element.attrib.get("properties", ""),
                        )
            for element in opf.iter():
                if element.tag.rsplit("}", 1)[-1] == "itemref":
                    entry = manifest.get(element.attrib.get("idref"))
                    if entry and entry[0] in names and entry[0] not in order:
                        order.append(entry[0])
            ncx_path = next(
                (path for path, media, _ in manifest.values()
                 if "dtbncx" in media or path.lower().endswith(".ncx")), None,
            )
            if ncx_path and ncx_path in names:
                try:
                    ncx = ElementTree.fromstring(zf.read(ncx_path))
                    for point in ncx.iter():
                        if point.tag.rsplit("}", 1)[-1] != "navPoint":
                            continue
                        label = ""
                        src = ""
                        for child in point.iter():
                            tag = child.tag.rsplit("}", 1)[-1]
                            if tag == "navLabel":
                                label = " ".join("".join(child.itertext()).split())
                            elif tag == "content":
                                src = child.attrib.get("src", "")
                        if label and src:
                            target = posixpath.normpath(posixpath.join(
                                posixpath.dirname(ncx_path), unquote(src.split("#")[0])))
                            toc.setdefault(target, label[:120])
                except Exception:
                    pass
            nav_path = next(
                (path for path, _, props in manifest.values()
                 if "nav" in props.split()), None,
            )
            if nav_path and nav_path in names:
                try:
                    parser = _LinkParser()
                    parser.feed(zf.read(nav_path).decode("utf-8", "replace"))
                    parser.close()
                    for href, label in parser.links:
                        target = posixpath.normpath(posixpath.join(
                            posixpath.dirname(nav_path), unquote(href.split("#")[0])))
                        toc.setdefault(target, label[:120])
                except Exception:
                    pass
    except Exception:
        pass
    if not order:
        order = sorted(n for n in names if n.lower().endswith((".xhtml", ".html", ".htm")))
    return order, toc


def _epub_text(zf):
    order, toc = _epub_structure(zf)
    sections = []
    for path in order[:400]:
        try:
            raw = zf.read(path)
        except Exception:
            continue
        try:
            markup = raw.decode("utf-8")
        except UnicodeDecodeError:
            markup = raw.decode("latin-1", "replace")
        text = _html_to_text(markup)
        if not text:
            continue
        label = toc.get(path)
        if label and label.casefold()[:40] not in text[:200].casefold():
            text = "## " + label + "\n\n" + text
        sections.append(text)
    return "\n\n".join(sections)


def _rtf_to_text(raw):
    source = raw.decode("latin-1", "replace")
    out = []
    stack = []
    skip = False
    uc = 1
    i = 0
    total = len(source)
    while i < total:
        char = source[i]
        if char == "{":
            stack.append((skip, uc))
            i += 1
        elif char == "}":
            if stack:
                skip, uc = stack.pop()
            i += 1
        elif char == "\\":
            i += 1
            if i >= total:
                break
            nxt = source[i]
            if nxt == "'":
                try:
                    code = int(source[i + 1:i + 3], 16)
                    if not skip:
                        out.append(bytes([code]).decode("cp1252", "replace"))
                except ValueError:
                    pass
                i += 3
            elif nxt in "\\{}":
                if not skip:
                    out.append(nxt)
                i += 1
            elif nxt == "~":
                if not skip:
                    out.append("\u00a0")
                i += 1
            elif nxt == "*":
                skip = True
                i += 1
            elif nxt in "\r\n":
                if not skip:
                    out.append("\n")
                i += 1
            else:
                j = i
                while j < total and source[j].isalpha():
                    j += 1
                word = source[i:j]
                k = j
                if k < total and source[k] == "-":
                    k += 1
                while k < total and source[k].isdigit():
                    k += 1
                param = source[j:k]
                if k < total and source[k] == " ":
                    k += 1
                i = k
                if word in _RTF_SKIP_DESTINATIONS:
                    skip = True
                elif word == "uc":
                    try:
                        uc = int(param or "1")
                    except ValueError:
                        uc = 1
                elif skip:
                    pass
                elif word in ("par", "line", "sect", "page", "row"):
                    out.append("\n")
                elif word == "tab":
                    out.append("\t")
                elif word in ("cell", "nestcell"):
                    out.append(" | ")
                elif word == "emdash":
                    out.append("—")
                elif word == "endash":
                    out.append("–")
                elif word in ("lquote", "rquote"):
                    out.append("'")
                elif word in ("ldblquote", "rdblquote"):
                    out.append('"')
                elif word == "bullet":
                    out.append("- ")
                elif word == "u":
                    try:
                        code = int(param)
                        if code < 0:
                            code += 65536
                        out.append(chr(code))
                    except ValueError:
                        pass
                    i += max(0, uc)
        elif char in "\r\n":
            i += 1
        else:
            if not skip:
                out.append(char)
            i += 1
    text = "".join(out)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _looks_like_text(content):
    if "\x00" in content:
        return False
    sample = content[:4000]
    if not sample:
        return True
    bad = sum(1 for ch in sample if ord(ch) < 9 or 13 < ord(ch) < 32)
    return bad <= max(2, len(sample) // 20)


def _decode_text(raw):
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) and len(raw) > 2:
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def _read_zip_document(ext, raw, max_docx_paragraphs, max_chars):
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            max_members = 3000 if ext in ("epub", "odt", "ods", "odp") else 1000
            max_uncompressed = 80_000_000 if ext in ("epub", "odt", "ods", "odp") else 15_000_000
            if len(members) > max_members or sum(m.file_size for m in members) > max_uncompressed:
                raise AttachmentError("office_document_too_large")
            if any(m.flag_bits & 1 for m in members):
                raise AttachmentError("encrypted_office_document")
            if ext == "docx":
                from docx import Document
                doc = Document(io.BytesIO(raw))
                paragraphs = [p.text for p in doc.paragraphs[:max_docx_paragraphs] if p.text.strip()]
                for table in doc.tables[:20]:
                    for row in table.rows[:100]:
                        paragraphs.append(" | ".join(cell.text for cell in row.cells[:30]))
                return "\n".join(paragraphs)
            if ext == "xlsx":
                from openpyxl import load_workbook
                book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
                try:
                    lines = []
                    for sheet in book.worksheets[:5]:
                        lines.append("[HOJA: " + sheet.title + "]")
                        for row in sheet.iter_rows(min_row=1, max_row=200, max_col=30, values_only=True):
                            if any(value is not None for value in row):
                                lines.append(" | ".join("" if value is None else str(value)[:500] for value in row))
                            if sum(len(line) for line in lines) > max_chars:
                                break
                    return "\n".join(lines)
                finally:
                    book.close()
            if ext == "pptx":
                return _pptx_text(archive)
            if ext == "epub":
                return _epub_text(archive)
            return _odf_text(archive)
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError("office_document_unreadable") from exc


def extract(attachments, *, max_chars=MAX_TOTAL_CHARS, max_file_bytes=MAX_FILE_BYTES,
            max_pdf_pages=40, max_docx_paragraphs=400):
    remaining = max_chars
    sections = []
    names = []
    if len(attachments) > 3:
        raise AttachmentError("too_many_attachments")
    for item in attachments:
        name = PurePath(item.name.replace("\\", "/")).name[:180]
        ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
        if ext in BLOCKED_EXTENSIONS:
            raise AttachmentError("unsupported_attachment_type")
        if len(item.content_base64) > (max_file_bytes * 4 // 3) + 8:
            raise AttachmentError("attachment_too_large")
        try:
            raw = base64.b64decode(item.content_base64, validate=True)
        except (ValueError, binascii.Error):
            raise AttachmentError("invalid_attachment_encoding")
        if len(raw) > max_file_bytes:
            raise AttachmentError("attachment_too_large")
        if ext in ZIP_DOCUMENT_EXTENSIONS:
            content = _read_zip_document(ext, raw, max_docx_paragraphs, max_chars)
        elif ext == "pdf":
            try:
                from pypdf import PdfReader
                pdf = PdfReader(io.BytesIO(raw), strict=False)
                if len(pdf.pages) > max_pdf_pages:
                    raise AttachmentError("pdf_too_many_pages")
                content = "\n".join(page.extract_text() or "" for page in pdf.pages)
            except AttachmentError:
                raise
            except Exception:
                raise AttachmentError("pdf_text_unreadable")
            if not content.strip():
                # A scanned PDF has no text layer; read it locally with OCR.
                try:
                    from .ocr_tool import ocr_pdf
                    content = ocr_pdf(raw)
                except Exception:
                    content = ""
        elif ext == "rtf":
            try:
                content = _rtf_to_text(raw)
            except Exception as exc:
                raise AttachmentError("office_document_unreadable") from exc
        else:
            known_text = ext in TEXT_EXTENSIONS
            try:
                content = _decode_text(raw)
            except UnicodeDecodeError:
                raise AttachmentError("text_file_not_utf8" if known_text
                                      else "unsupported_attachment_type")
            if not known_text and not _looks_like_text(content):
                raise AttachmentError("unsupported_attachment_type")
        content = content.strip()
        if not content:
            raise AttachmentError("attachment_contains_no_text")
        names.append(name)
        sections.append("[DOCUMENTO: " + name + "]\n" + content[:remaining] + "\n[/DOCUMENTO]")
        remaining -= min(remaining, len(content))
        if remaining <= 0:
            break
    return "\n\n".join(sections), names


def extract_images(attachments):
    """Validate still images and return ephemeral data URLs; never persist bytes."""
    images = []
    names = []
    formats = {
        "jpg": ("jpeg", lambda b: b.startswith(bytes.fromhex("ffd8ff"))),
        "jpeg": ("jpeg", lambda b: b.startswith(bytes.fromhex("ffd8ff"))),
        "png": ("png", lambda b: b.startswith(bytes.fromhex("89504e470d0a1a0a"))),
        "webp": ("webp", lambda b: b.startswith(b"RIFF") and b[8:12] == b"WEBP"),
    }
    if len(attachments) > 5:
        raise AttachmentError("too_many_attachments")
    for item in attachments:
        name = PurePath(item.name.replace("\\", "/")).name[:180]
        ext = name.lower().rsplit(".", 1)[-1]
        if ext not in formats:
            raise AttachmentError("unsupported_image_type")
        if len(item.content_base64) > 2_750_000:
            raise AttachmentError("image_too_large")
        try:
            raw = base64.b64decode(item.content_base64, validate=True)
        except (ValueError, binascii.Error):
            raise AttachmentError("invalid_image_encoding")
        if not raw or len(raw) > MAX_FILE_BYTES:
            raise AttachmentError("image_too_large")
        mime, signature_ok = formats[ext]
        if not signature_ok(raw):
            raise AttachmentError("image_signature_invalid")
        images.append("data:image/" + mime + ";base64," + item.content_base64)
        names.append(name)
    return images, names
