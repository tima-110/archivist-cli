import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from archivist.classifier import get_file_category, get_exif_date, classify_file, EXTENSION_MAP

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
        # Default
        assert classify_file(test_path) == Path("Images/2023")

def test_all_extension_map_categories():
    """Verify that all entries in EXTENSION_MAP return expected category."""
    for ext, category in EXTENSION_MAP.items():
        assert get_file_category(Path(f"file.{ext}")) == category
