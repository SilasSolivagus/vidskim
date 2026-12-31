from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from vidskim import ocr
from vidskim.types import KeyframeItem


def test_detect_ocr_engine():
    assert ocr.detect_ocr_engine() in {"apple-vision", "rapidocr", "none"}


def make_slide(path, title):
    image = Image.new("RGB", (640, 160), "white")
    draw = ImageDraw.Draw(image)
    label = Image.new("L", (128, 16), "white")
    ImageDraw.Draw(label).text((0, 0), title, fill="black", font=ImageFont.load_default())
    image.paste(label.resize((512, 64)), (20, 8))
    # Draw 二十 explicitly so the fixture also works on hosts without CJK fonts.
    for line in [(30, 90, 70, 90), (20, 135, 80, 135),
                 (95, 108, 155, 108), (125, 78, 125, 142)]:
        draw.line(line, fill="black", width=5)
    image.save(path)
    return image.tobytes()


def test_adjacent_ocr_deduplication(tmp_path, monkeypatch):
    titles = ["Lesson", "Lesson", "Review"]
    frames = [KeyframeItem(i, f"{i}.png") for i in range(len(titles))]
    readings = {
        make_slide(tmp_path / frame.path, title): f"{title}\n二十"
        for frame, title in zip(frames, titles)
    }

    def read_slide(path: Path):
        with Image.open(path) as image:
            return readings[image.tobytes()]

    monkeypatch.setattr(ocr, "ocr_image_rapidocr", read_slide)
    result, engine = ocr.run_ocr_on_keyframes(frames, tmp_path, engine="rapidocr")
    assert engine == "rapidocr"
    assert [frame.ocr_text for frame in result] == [f"{title}\n二十" for title in titles]
    assert [frame.ocr_deduped for frame in result] == [False, True, False]


def test_parallel_ocr_preserves_order_and_dedup(tmp_path, monkeypatch):
    import time

    titles = ["Alpha", "Beta", "Beta", "Gamma", "Delta"]
    frames = [KeyframeItem(i * 3, f"f_{i}.png") for i in range(len(titles))]
    readings = {
        make_slide(tmp_path / frame.path, title): title
        for frame, title in zip(frames, titles)
    }

    def slow_reader(path: Path):
        # Reverse sleep so earlier frames finish later, proving order preservation
        if "f_0" in path.name:
            time.sleep(0.03)
        with Image.open(path) as image:
            return readings[image.tobytes()]

    monkeypatch.setattr(ocr, "ocr_image_rapidocr", slow_reader)
    result, _ = ocr.run_ocr_on_keyframes(frames, tmp_path, engine="rapidocr", max_workers=4)
    assert [f.ocr_text for f in result] == titles
    assert [f.ocr_deduped for f in result] == [False, False, True, False, False]
