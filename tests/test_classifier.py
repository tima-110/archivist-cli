import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from archivist.classifier import get_file_category, get_exif_date, classify_file, _get_file_year, _get_file_month, YEAR_BASED_EXTENSIONS, EXTENSION_MAP

def test_get_file_category_known_extensions():
    assert get_file_category(Path("photo.jpg")) == "Images"
    assert get_file_category(Path("video.mp4")) == "Video"
    assert get_file_category(Path("song.mp3")) == "Audio"
    assert get_file_category(Path("document.pdf")) == "Documents"
    assert get_file_category(Path("script.py")) == "Code"
    assert get_file_category(Path("archive.zip")) == "Archives"

def test_get_file_category_case_insensitivity():
    assert get_file_category(Path("PHOTO.JPG")) == "Images"
    assert get_file_category(Path("Video.mP4")) == "Video"

def test_get_file_category_unknown_extension():
    assert get_file_category(Path("unknown.xyz")) == "Other"
    assert get_file_category(Path("no_extension")) == "Other"

@patch("archivist.classifier.Image.open")
def test_get_exif_date_datetime_original(mock_open):
    # Mocking Image object and its getexif method
    mock_img = MagicMock()
    mock_exif = {36867: "2023:01:01 12:00:00"}  # 36867 is DateTimeOriginal
    mock_img.getexif.return_value = mock_exif
    mock_open.return_value.__enter__.return_value = mock_img
    
    dt = get_exif_date(Path("test.jpg"))
    assert dt == datetime.datetime(2023, 1, 1, 12, 0, 0)

@patch("archivist.classifier.Image.open")
def test_get_exif_date_datetime_fallback(mock_open):
    mock_img = MagicMock()
    mock_exif = {306: "2022:12:31 23:59:59"}  # 306 is DateTime
    mock_img.getexif.return_value = mock_exif
    mock_open.return_value.__enter__.return_value = mock_img
    
    dt = get_exif_date(Path("test.jpg"))
    assert dt == datetime.datetime(2022, 12, 31, 23, 59, 59)

@patch("archivist.classifier.Image.open")
def test_get_exif_date_heic(mock_open):
    mock_img = MagicMock()
    mock_exif = {36867: "2024:02:20 10:00:00"}
    mock_img.getexif.return_value = mock_exif
    mock_open.return_value.__enter__.return_value = mock_img
    
    dt = get_exif_date(Path("test.heic"))
    assert dt == datetime.datetime(2024, 2, 20, 10, 0, 0)

def test_get_exif_date_unsupported_extension():
    assert get_exif_date(Path("test.txt")) is None

@patch("archivist.classifier.Image.open")
def test_get_exif_date_no_exif(mock_open):
    mock_img = MagicMock()
    mock_img.getexif.return_value = {}
    mock_open.return_value.__enter__.return_value = mock_img
    
    assert get_exif_date(Path("test.jpg")) is None

@patch("archivist.classifier.get_exif_date")
@patch("pathlib.Path.stat")
def test_classify_file_priority_exif(mock_stat, mock_get_exif):
    mock_get_exif.return_value = datetime.datetime(2021, 5, 20)
    
    dest = classify_file(Path("test.jpg"), layout="type_year")
    assert dest == Path("Images/2021")
    mock_stat.assert_not_called()

@patch("archivist.classifier.get_exif_date")
@patch("pathlib.Path.stat")
def test_classify_file_priority_mtime(mock_stat, mock_get_exif):
    mock_get_exif.return_value = None
    mock_stat_result = MagicMock()
    mock_stat_result.st_mtime = datetime.datetime(2020, 6, 15).timestamp()
    mock_stat.return_value = mock_stat_result
    
    dest = classify_file(Path("test.png"), layout="type_year")
    assert dest == Path("Images/2020")

@patch("archivist.classifier.get_exif_date")
@patch("pathlib.Path.stat")
def test_classify_file_priority_ctime(mock_stat, mock_get_exif):
    """Test that classify_file falls back to ctime if mtime access fails."""
    mock_get_exif.return_value = None
    
    mock_stat_result = MagicMock()
    # Mocking it so that st_mtime access raises an Exception, triggering the fallback
    type(mock_stat_result).st_mtime = property(lambda x: exec('raise(Exception("no mtime"))'))
    mock_stat_result.st_ctime = datetime.datetime(2019, 4, 10).timestamp()
    mock_stat.return_value = mock_stat_result
    
    dest = classify_file(Path("test.png"), layout="type_year")
    assert dest == Path("Images/2019")

@patch("archivist.classifier.get_exif_date")
@patch("pathlib.Path.stat")
@patch("archivist.classifier.datetime")
def test_classify_file_priority_now(mock_datetime, mock_stat, mock_get_exif):
    mock_get_exif.return_value = None
    mock_stat.side_effect = Exception("Stat failed")
    
    # Configure mock_datetime.datetime.now() to return a real datetime object
    mock_now = datetime.datetime(2024, 1, 1)
    mock_datetime.datetime.now.return_value = mock_now
    
    dest = classify_file(Path("test.unknown"), layout="type_year")
    assert dest == Path("Other/2024")

def test_classify_file_layouts():
    # We'll use a fixed date by mocking get_exif_date
    with patch("archivist.classifier.get_exif_date") as mock_get_exif:
        mock_get_exif.return_value = datetime.datetime(2023, 3, 15)

        test_path = Path("test.jpg")

        assert classify_file(test_path, layout="type_year") == Path("Images/2023")
        assert classify_file(test_path, layout="year_type") == Path("2023/Images")
        assert classify_file(test_path, layout="year_month") == Path("2023/03")
        assert classify_file(test_path, layout="flat") == Path(".")
        assert classify_file(test_path, layout="preserve", relative_path="Photos/vacation/test.jpg") == Path("Images/2023")
        # Default (preserve)
        assert classify_file(test_path) == Path("Images/2023")

def test_classify_file_preserve_layout():
    """Test the preserve layout with relative paths and year_file_types."""
    with patch("archivist.classifier.get_exif_date") as mock_get_exif:
        mock_get_exif.return_value = datetime.datetime(2023, 3, 15)

        # JPEG with relative_path: should go to Category/Year (year-based)
        jpeg_path = Path("photo.jpg")
        assert classify_file(jpeg_path, layout="preserve", relative_path="vacation/photo.jpg") == Path("Images/2023")

        # Non-JPEG with relative_path: should preserve directory structure
        py_path = Path("main.py")
        assert classify_file(py_path, layout="preserve", relative_path="my-app/src/main.py") == Path("my-app/src")

        # Non-JPEG at root of source: should go to "."
        txt_path = Path("readme.txt")
        assert classify_file(txt_path, layout="preserve", relative_path="readme.txt") == Path(".")

        # Empty relative_path: should fall back to "."
        assert classify_file(txt_path, layout="preserve", relative_path="") == Path(".")

        # Custom year_file_types: only jpg, not jpeg-like extensions
        assert classify_file(jpeg_path, layout="preserve", relative_path="photo.jpg", year_file_types={"jpg"}) == Path("Images/2023")

        # PNG with default year_file_types: should preserve structure, not year-based
        png_path = Path("screenshot.png")
        assert classify_file(png_path, layout="preserve", relative_path="project/screenshot.png") == Path("project")

        # Empty year_file_types: no files are year-based, all preserve structure
        assert classify_file(jpeg_path, layout="preserve", relative_path="vacation/photo.jpg", year_file_types=set()) == Path("vacation")

@patch("archivist.classifier.get_exif_date")
def test_get_file_year_exif(mock_get_exif):
    mock_get_exif.return_value = datetime.datetime(2023, 7, 4)
    assert _get_file_year(Path("test.jpg")) == "2023"

@patch("archivist.classifier.get_exif_date")
def test_get_file_month_exif(mock_get_exif):
    mock_get_exif.return_value = datetime.datetime(2023, 7, 4)
    assert _get_file_month(Path("test.jpg")) == "07"

def test_year_based_extensions_default():
    assert "jpg" in YEAR_BASED_EXTENSIONS
    assert "jpeg" in YEAR_BASED_EXTENSIONS
    assert "png" not in YEAR_BASED_EXTENSIONS

def test_all_extension_map_categories():
    """Verify that all entries in EXTENSION_MAP return expected category."""
    for ext, category in EXTENSION_MAP.items():
        assert get_file_category(Path(f"file.{ext}")) == category
