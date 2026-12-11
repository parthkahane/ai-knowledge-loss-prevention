import os
import io
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from backend import sources
from tests.index_helpers import index_for_test


class SourcesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"EDI_SQLITE_PATH": self.tmp.name + "/test.sqlite3", "EDI_DEMO_PASSWORD": "test", "EDI_AUTO_GRAPH_SYNC": "0"})
        self.env.start()
        sources.sessions.clear()
        self.token = "Bearer " + sources.login(sources.Login(username="atlas", password="test"))["token"]

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_versions_deletion_and_isolation(self):
        first = sources.ingest("Atlas", "upload:new.txt", "new.txt", b"Asha performed a test restore.")
        same = sources.ingest("Atlas", "upload:new.txt", "new.txt", b"Asha performed a test restore.")
        self.assertEqual((first["status"], first["chunks"], same["status"], same["chunks"]), ("created", 1, "unchanged", 0))
        chunk = f'{first["source_id"]}:1:0'
        self.assertIn("Asha", sources.get_chunk("Atlas", chunk, self.token)["text"])
        with self.assertRaises(HTTPException) as access:
            sources.get_chunk("Borealis", chunk, self.token)
        self.assertEqual(access.exception.status_code, 403)
        changed = sources.ingest("Atlas", "upload:new.txt", "new.txt", b"Asha performed a second restore.")
        self.assertEqual(changed["version"], 2)
        self.assertTrue(changed["pending"])
        self.assertIn("test restore", sources.get_chunk("Atlas", chunk, self.token)["text"])
        index_for_test()
        with self.assertRaises(HTTPException) as stale:
            sources.get_chunk("Atlas", chunk, self.token)
        self.assertEqual(stale.exception.status_code, 404)
        sources.delete_source("Atlas", first["source_id"], self.token)
        with self.assertRaises(HTTPException):
            sources.get_chunk("Atlas", f'{first["source_id"]}:2:0', self.token)
        self.assertEqual(sources.list_sources("Atlas", self.token), [])

    def test_failed_replacement_keeps_old_version(self):
        first = sources.ingest("Atlas", "upload:test.txt", "test.txt", b"Original text")
        with self.assertRaises(ValueError):
            sources.ingest("Atlas", "upload:test.txt", "test.txt", b"\xff")
        self.assertEqual(sources.get_chunk("Atlas", f'{first["source_id"]}:1:0', self.token)["text"], "Original text")

    def test_demo_folder_reimport(self):
        paths = sorted(Path("data/demo/initial").iterdir())
        self.assertEqual(len(paths), 3)
        def run():
            return [sources.ingest("Atlas", f"folder:{p.resolve()}", p.name, p.read_bytes()) for p in paths]
        first, second = run(), run()
        self.assertEqual([x["status"] for x in first], ["created"] * 3)
        self.assertEqual(sum(x["chunks"] for x in first), 3)
        self.assertEqual([x["status"] for x in second], ["unchanged"] * 3)
        self.assertEqual(sum(x["chunks"] for x in second), 0)

    def test_supported_docx_pdf_and_email_are_readable(self):
        from docx import Document
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        document = Document()
        document.add_paragraph("Asha performed the production restore.")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "First check"
        table.cell(0, 1).text = "Confirm the backup timestamp."
        document.add_paragraph("End of recovery note.")
        docx = io.BytesIO()
        document.save(docx)
        parsed_docx = sources.parse_file("notes.docx", docx.getvalue())
        self.assertIn("Asha performed", parsed_docx)
        self.assertIn("Confirm the backup timestamp.", parsed_docx)
        self.assertLess(parsed_docx.index("backup timestamp"), parsed_docx.index("End of recovery note"))

        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 14 Tf 72 720 Td (Backup timestamp confirmed.) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
        pdf = io.BytesIO()
        writer.write(pdf)
        self.assertIn("Backup timestamp confirmed", sources.parse_file("notes.pdf", pdf.getvalue()))

        email = EmailMessage()
        email["Subject"] = "Recovery review"
        email["From"] = "demo@example.invalid"
        email.set_content("The reviewer checked the recovery note.")
        email.add_alternative("<p>HTML alternative</p>", subtype="html")
        parsed = sources.parse_file("review.eml", email.as_bytes())
        self.assertIn("Subject: Recovery review", parsed)
        self.assertIn("The reviewer checked the recovery note.", parsed)

    def test_blank_pdf_explains_ocr_and_corrupt_docx_is_rejected(self):
        from pypdf import PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        pdf = io.BytesIO()
        writer.write(pdf)
        with self.assertRaisesRegex(ValueError, "scanned PDFs require OCR"):
            sources.parse_file("scan.pdf", pdf.getvalue())
        with self.assertRaisesRegex(ValueError, "Could not read broken.docx"):
            sources.parse_file("broken.docx", b"not a word file")


if __name__ == "__main__":
    unittest.main()
