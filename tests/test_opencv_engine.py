import io
import unittest

try:
    import cv2
    import numpy as np
    from PIL import Image
    HAVE = True
except ImportError:
    HAVE = False

if HAVE:
    from app.ai.engine import EngineNotAvailable, InvalidImageError
    from app.ai.imaging import make_thumbnail
    from app.ai.opencv_engine import MAX_SIDE, OpenCvEngine


def synthetic_photo(w=800, h=600, seed=0):
    """«Кожа» с градиентом освещения и шумом + тёмный рисунок; возвращает (jpeg-байты, маска рисунка)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w]
    light = 0.75 + 0.25 * (xx / w)
    skin = np.stack([210 * light, 165 * light, 140 * light], axis=2) + rng.normal(0, 4, (h, w, 3))
    img = np.clip(skin, 0, 255).astype(np.uint8)
    truth = np.zeros((h, w), np.uint8)
    cv2.circle(truth, (w // 2, h // 2), 150, 255, 6)
    cv2.line(truth, (200, 500), (600, 120), 255, 5)
    img[truth > 0] = (img[truth > 0] * 0.15 + np.array([45, 45, 55]) * 0.85).astype(np.uint8)
    for _ in range(40):  # одиночные тёмные пиксели-«пылинки»
        img[rng.integers(0, h), rng.integers(0, w)] = (60, 55, 50)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "JPEG", quality=90)
    return buf.getvalue(), truth


def png_bytes(arr):
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "PNG")
    return buf.getvalue()


@unittest.skipUnless(HAVE, "нужны numpy, opencv и Pillow")
class OpenCvEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = OpenCvEngine()

    def test_extracts_ink_on_white_background(self):
        photo, truth = synthetic_photo()
        res = self.engine.extract_sketch(photo)
        self.assertEqual((res.width, res.height, res.model), (800, 600, "opencv-extraction"))
        self.assertEqual(res.png[:8], b"\x89PNG\r\n\x1a\n")
        out = np.asarray(Image.open(io.BytesIO(res.png)).convert("L"))
        black = out < 128
        near_truth = cv2.dilate(truth, np.ones((5, 5), np.uint8)) > 0
        recall = (black & near_truth)[truth > 0].sum() / (truth > 0).sum()
        self.assertGreater(recall, 0.95)                          # рисунок найден
        self.assertEqual(int((black & ~near_truth).sum()), 0)     # фон и пылинки не попали в эскиз
        self.assertTrue(set(np.unique(out)) <= {0, 255})          # чёрная тушь на белом

    def test_min_area_param_controls_noise(self):
        photo, truth = synthetic_photo()
        noisy = self.engine.extract_sketch(photo, {"min_area": 0})
        clean = self.engine.extract_sketch(photo, {"min_area": 8})
        n = lambda r: int((np.asarray(Image.open(io.BytesIO(r.png)).convert("L")) < 128).sum())
        self.assertGreater(n(noisy), n(clean))

    def test_large_photo_is_downscaled(self):
        big = np.full((2400, 3200, 3), (210, 165, 140), np.uint8)
        res = self.engine.extract_sketch(png_bytes(big))
        self.assertEqual(max(res.width, res.height), MAX_SIDE)
        self.assertEqual((res.width, res.height), (1600, 1200))

    def test_plain_skin_gives_blank_sketch(self):
        flat = np.full((200, 200, 3), (210, 165, 140), np.uint8)
        res = self.engine.extract_sketch(png_bytes(flat))
        out = np.asarray(Image.open(io.BytesIO(res.png)).convert("L"))
        self.assertTrue((out == 255).all())

    def test_rejects_garbage_and_tiny_images(self):
        for data in (b"definitely not an image", b"\xff\xd8\xff\xe0 broken", b""):
            with self.assertRaises(InvalidImageError):
                self.engine.extract_sketch(data)
        with self.assertRaises(InvalidImageError):
            self.engine.extract_sketch(png_bytes(np.full((16, 16, 3), 200, np.uint8)))

    def test_rejects_bad_params(self):
        photo, _ = synthetic_photo(200, 200)
        for bad in ({"threshold": 0}, {"threshold": 255}, {"min_area": -1}, {"background_size": 2}):
            with self.assertRaises(ValueError):
                self.engine.extract_sketch(photo, bad)

    def test_other_operations_are_not_available(self):
        with self.assertRaises(EngineNotAvailable):
            self.engine.generate_design("дракон", "japanese")
        with self.assertRaises(EngineNotAvailable):
            self.engine.try_on(b"x", "arm")

    def test_thumbnail(self):
        photo, _ = synthetic_photo()
        sketch = self.engine.extract_sketch(photo)
        thumb = make_thumbnail(sketch.png)
        image = Image.open(io.BytesIO(thumb))
        self.assertEqual((image.format, max(image.size)), ("JPEG", 256))

    def test_thumbnail_flattens_transparency_to_white(self):
        rgba = np.zeros((100, 100, 4), np.uint8)
        image = Image.open(io.BytesIO(make_thumbnail(png_bytes(rgba))))
        self.assertGreater(np.asarray(image).min(), 250)


if __name__ == "__main__":
    unittest.main()
