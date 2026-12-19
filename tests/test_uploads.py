import unittest

from app.domain.errors import NoFileUploaded, PayloadTooLarge, UnsupportedMediaType, ValidationFailed
from app.services.job_inputs import (ExtractInput, decode_extract_input, encode_extract_input,
                                     sketch_id_for_job)
from app.services.uploads import MAX_UPLOAD_BYTES, validate_upload
from app.domain.errors import JobFailure
from uuid import UUID

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
JPG = b"\xff\xd8\xff\xe0" + b"0" * 20


class UploadTests(unittest.TestCase):
    def test_png_and_jpeg_accepted_by_magic_bytes(self):
        a = validate_upload("tattoo.png", PNG, None)
        b = validate_upload("photo.jpg", JPG, "  Мой эскиз  ")
        self.assertEqual((a.ext, a.content_type), ("png", "image/png"))
        self.assertEqual((b.ext, b.content_type, b.title), ("jpg", "image/jpeg", "Мой эскиз"))

    def test_extension_in_name_is_not_trusted(self):
        self.assertEqual(validate_upload("evil.png", JPG, None).ext, "jpg")
        with self.assertRaises(UnsupportedMediaType):
            validate_upload("photo.jpg", b"GIF89a" + b"0" * 20, None)
        with self.assertRaises(UnsupportedMediaType):
            validate_upload("doc.png", b"%PDF-1.7 ...", None)
        with self.assertRaises(UnsupportedMediaType):
            validate_upload("a.jpg", b"<html>not an image</html>", None)

    def test_empty_or_missing_file_is_400(self):
        for data in (None, b""):
            with self.assertRaises(NoFileUploaded) as cm:
                validate_upload("a.png", data, None)
            self.assertEqual(cm.exception.status_code, 400)

    def test_size_limit_10mb(self):
        validate_upload("a.png", PNG + b"0" * (MAX_UPLOAD_BYTES - len(PNG)), None)  # ровно 10 МБ
        with self.assertRaises(PayloadTooLarge) as cm:
            validate_upload("a.png", PNG + b"0" * (MAX_UPLOAD_BYTES - len(PNG) + 1), None)
        self.assertEqual(cm.exception.status_code, 413)

    def test_bad_filenames_are_422(self):
        for name in (None, "", "..", "a/b.png", "a\\b.png", "a\x00.png", "x" * 256 + ".png"):
            with self.assertRaises(ValidationFailed, msg=repr(name)) as cm:
                validate_upload(name, PNG, None)
            self.assertEqual(cm.exception.message, "Некорректное имя файла")

    def test_title_limit_100(self):
        self.assertEqual(len(validate_upload("a.png", PNG, "я" * 100).title), 100)
        with self.assertRaises(ValidationFailed):
            validate_upload("a.png", PNG, "я" * 101)
        self.assertIsNone(validate_upload("a.png", PNG, "   ").title)

    def test_status_codes_match_error_catalog(self):
        self.assertEqual(UnsupportedMediaType.status_code, 415)
        self.assertEqual(UnsupportedMediaType.message, "Неподдерживаемый формат (только JPEG/PNG)")
        self.assertEqual(PayloadTooLarge.message, "Файл превышает 10 MB")


class JobInputTests(unittest.TestCase):
    def test_roundtrip_with_unicode_title(self):
        ref = encode_extract_input(ExtractInput("raw/a.jpg", "Ёлка"))
        self.assertEqual(decode_extract_input(ref), ExtractInput("raw/a.jpg", "Ёлка"))

    def test_bare_s3_key_is_accepted(self):
        self.assertEqual(decode_extract_input("raw/a.jpg"), ExtractInput("raw/a.jpg", None))

    def test_broken_input_is_permanent_failure(self):
        for bad in ("{not json", '{"title": "x"}', '{"raw_key": 5}', '{"raw_key": "a", "title": 3}'):
            with self.assertRaises(JobFailure) as cm:
                decode_extract_input(bad)
            self.assertEqual(cm.exception.code, "invalid_input")

    def test_sketch_id_is_deterministic(self):
        jid = UUID("14f9e689-0f5c-4916-9cce-886ff2276f1c")
        self.assertEqual(sketch_id_for_job(jid), "sk_14f9e6890f5c49169cce886f")
        self.assertRegex(sketch_id_for_job(jid), r"^sk_[0-9a-f]{24}$")


if __name__ == "__main__":
    unittest.main()
