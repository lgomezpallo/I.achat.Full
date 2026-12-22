"""Offline attachment tests; never contact Router or consume tokens."""
import base64
import unittest
from types import SimpleNamespace
from iachat.attachments import extract, AttachmentError

def file(name, raw):
    return SimpleNamespace(name=name, content_base64=base64.b64encode(raw).decode())

class AttachmentsTest(unittest.TestCase):
    def test_text_extract(self):
        text, names = extract([file("notes.txt", b"Buenos dias")])
        self.assertIn("Buenos dias", text)
        self.assertEqual(names, ["notes.txt"])

    def test_markdown_extract(self):
        text, _ = extract([file("doc.md", b"# Titulo")])
        self.assertIn("# Titulo", text)

    def test_data_file_extract(self):
        for name, raw, marker in [
            ("datos.csv", b"nombre,valor\nobra,123", "obra,123"),
            ("datos.json", b'{"obra":123}', '"obra":123'),
            ("reporte.html", b"<p>Informe de prueba</p>", "Informe de prueba"),
        ]:
            with self.subTest(name=name):
                text, names = extract([file(name, raw)])
                self.assertIn(marker, text)
                self.assertEqual(names, [name])

    def test_docx_and_xlsx_extract(self):
        import io
        from docx import Document
        from openpyxl import Workbook
        document = Document()
        document.add_heading("Informe", 1)
        document.add_paragraph("Reparación de sumidero")
        docx_data = io.BytesIO()
        document.save(docx_data)
        text, names = extract([file("informe.docx", docx_data.getvalue())])
        self.assertIn("Reparación de sumidero", text)
        self.assertEqual(names, ["informe.docx"])
        book = Workbook()
        book.active.append(["obra", "estado"])
        book.active.append(["123", "pendiente"])
        xlsx_data = io.BytesIO()
        book.save(xlsx_data)
        text, names = extract([file("planilla.xlsx", xlsx_data.getvalue())])
        self.assertIn("123 | pendiente", text)
        self.assertEqual(names, ["planilla.xlsx"])
        book.active["B3"] = "=1+1"
        xlsx_data = io.BytesIO()
        book.save(xlsx_data)
        text, _ = extract([file("formulas.xlsx", xlsx_data.getvalue())])
        self.assertIn("=1+1", text)

    def test_reject_corrupt_office_file(self):
        with self.assertRaises(AttachmentError):
            extract([file("falso.docx", b"not-a-zip")])

    def test_unsupported(self):
        with self.assertRaises(AttachmentError):
            extract([file("private.exe", b"abc")])

    def test_binary_text(self):
        with self.assertRaises(AttachmentError):
            extract([file("no.txt", b"\xff\xfe")])

    def test_too_large(self):
        with self.assertRaises(AttachmentError):
            extract([file("big.txt", b"x" * 8000001)])

    def test_epub_extract_in_spine_order_without_markup(self):
        import io
        import zipfile
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("mimetype", "application/epub+zip")
            archive.writestr("META-INF/container.xml", '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
            archive.writestr("OEBPS/content.opf", '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0"><manifest><item id="c1" href="cap%C3%ADtulo1.xhtml" media-type="application/xhtml+xml"/><item id="c2" href="cap2.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c2"/><itemref idref="c1"/></spine></package>')
            archive.writestr("OEBPS/capítulo1.xhtml", '<html><head><title>Oculto</title><style>p{color:red}</style></head><body><h1>Capítulo 1</h1><p>Primer <b>texto</b>.</p></body></html>')
            archive.writestr("OEBPS/cap2.xhtml", '<html><body><h1>Capítulo 2</h1><p>Segundo texto.</p></body></html>')
        text, names = extract([file("libro.epub", buffer.getvalue())])
        self.assertEqual(names, ["libro.epub"])
        self.assertIn("Capítulo 1", text)
        self.assertIn("Primer texto.", text)
        self.assertIn("Segundo texto.", text)
        self.assertNotIn("color:red", text)
        self.assertLess(text.index("Capítulo 2"), text.index("Capítulo 1"))

    def test_pptx_and_odt_extract(self):
        import io
        import zipfile
        pptx = io.BytesIO()
        with zipfile.ZipFile(pptx, "w") as archive:
            archive.writestr("ppt/slides/slide1.xml", '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Hola diapositiva</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
        text, _ = extract([file("charla.pptx", pptx.getvalue())])
        self.assertIn("Hola diapositiva", text)
        self.assertIn("DIAPOSITIVA 1", text)
        odt = io.BytesIO()
        with zipfile.ZipFile(odt, "w") as archive:
            archive.writestr("content.xml", '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text><text:h>Informe ODT</text:h><text:p>Contenido del documento.</text:p></office:text></office:body></office:document-content>')
        text, _ = extract([file("informe.odt", odt.getvalue())])
        self.assertIn("Informe ODT", text)
        self.assertIn("Contenido del documento.", text)

    def test_rtf_extract(self):
        raw = b"{\\rtf1\\ansi{\\fonttbl{\\f0 Arial;}}\\f0 Hola \\b mundo\\b0\\par Segunda linea}"
        text, names = extract([file("carta.rtf", raw)])
        self.assertEqual(names, ["carta.rtf"])
        self.assertIn("Hola mundo", text)
        self.assertIn("Segunda linea", text)
        self.assertNotIn("Arial", text)

    def test_unknown_text_extension_accepts_utf8(self):
        text, names = extract([file("notas.foo", "Texto plano raro".encode())])
        self.assertIn("Texto plano raro", text)
        self.assertEqual(names, ["notas.foo"])

    def test_unknown_binary_extension_rejected(self):
        with self.assertRaises(AttachmentError):
            extract([file("datos.dat", b"\x00\x01\x02\x03\xff\xfe")])

    def test_corrupt_epub_rejected(self):
        with self.assertRaises(AttachmentError):
            extract([file("roto.epub", b"no-es-zip")])

    def test_epub_toc_labels_become_chapter_headings(self):
        import io
        import zipfile
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("mimetype", "application/epub+zip")
            archive.writestr("META-INF/container.xml", '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
            archive.writestr("OEBPS/content.opf", '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0"><manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/><item id="c1" href="cap1.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c1"/></spine></package>')
            archive.writestr("OEBPS/toc.ncx", '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><navMap><navPoint id="n1"><navLabel><text>Capítulo 1</text></navLabel><content src="cap1.xhtml"/></navPoint></navMap></ncx>')
            archive.writestr("OEBPS/cap1.xhtml", '<html><body><p>Había una vez un texto sin encabezado.</p></body></html>')
        text, _ = extract([file("conindice.epub", buffer.getvalue())])
        self.assertIn("## Capítulo 1", text)
        self.assertIn("Había una vez un texto sin encabezado.", text)

    def test_max_three(self):
        with self.assertRaises(AttachmentError):
            extract([file("a.txt", b"a")] * 4)

if __name__ == "__main__":
    unittest.main()
