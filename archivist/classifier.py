import datetime
import logging
from pathlib import Path
from typing import Optional, Dict

from PIL import Image
# ExifTags is imported for potential future use or documentation of IDs
from PIL.ExifTags import TAGS

logger = logging.getLogger(__name__)

# Category mapping based on extension as defined in the bootstrap prompt
EXTENSION_MAP: Dict[str, str] = {
    # Images
    "jpg": "Images",
    "jpeg": "Images",
    "png": "Images",
    "gif": "Images",
    "heic": "Images",
    "raw": "Images",
    "tiff": "Images",
    "bmp": "Images",
    "webp": "Images",
    "svg": "Images",
    
    # Video
    "mp4": "Video",
    "mov": "Video",
    "avi": "Video",
    "mkv": "Video",
    "m4v": "Video",
    "wmv": "Video",
    "flv": "Video",
    "webm": "Video",
    
    # Audio
    "mp3": "Audio",
    "flac": "Audio",
    "aac": "Audio",
    "wav": "Audio",
    "ogg": "Audio",
    "m4a": "Audio",
    "wma": "Audio",
    "aiff": "Audio",
    
    # Documents
    "pdf": "Documents",
    "doc": "Documents",
    "docx": "Documents",
    "xls": "Documents",
    "xlsx": "Documents",
    "ppt": "Documents",
    "pptx": "Documents",
    "odt": "Documents",
    "pages": "Documents",
    "numbers": "Documents",
    "key": "Documents",
    
    # Code
    "py": "Code",
    "js": "Code",
    "ts": "Code",
    "html": "Code",
    "css": "Code",
    "sh": "Code",
    "rb": "Code",
    "java": "Code",
    "c": "Code",
    "cpp": "Code",
    "h": "Code",
    "go": "Code",
    "rs": "Code",
    "sql": "Code",
    "yaml": "Code",
    "toml": "Code",
    "json": "Code",
    "xml": "Code",
    
    # Archives
    "zip": "Archives",
    "tar": "Archives",
    "gz": "Archives",
    "bz2": "Archives",
    "7z": "Archives",
    "rar": "Archives"
}

def get_file_category(file_path: Path) -> str:
    """
    Determine the category of a file based on its extension.
    
    Args:
        file_path: Path to the file.
        
    Returns:
        The category name (e.g., 'Images', 'Video', 'Other').
    """
    ext = file_path.suffix.lower().lstrip('.')
    return EXTENSION_MAP.get(ext, "Other")

def get_exif_date(file_path: Path) -> Optional[datetime.datetime]:
    """
    Try to extract the DateTimeOriginal from image EXIF metadata.
    
    Args:
        file_path: Path to the image file.
        
    Returns:
        A datetime object if successful, None otherwise.
    """
    # Pillow supports these formats for EXIF reading
    if file_path.suffix.lower() not in ['.jpg', '.jpeg', '.tiff', '.heic']:
        return None
    
    try:
        # Image.open does not read the whole file into memory
        with Image.open(file_path) as img:
            exif_data = img.getexif()
            if not exif_data:
                return None
            
            # Tag IDs:
            # 36867: DateTimeOriginal
            # 306: DateTime (fallback)
            for tag_id in [36867, 306]:
                value = exif_data.get(tag_id)
                if value and isinstance(value, str):
                    try:
                        # EXIF date format is typically "YYYY:MM:DD HH:MM:SS"
                        return datetime.datetime.strptime(value, "%Y:%m:%d %H:%M:%S")
                    except (ValueError, TypeError):
                        continue
    except Exception as e:
        logger.debug(f"Failed to extract EXIF from {file_path}: {e}")
        
    return None

def classify_file(file_path: Path, layout: str = "type_year") -> Path:
    """
    Determine the destination subfolder for a file based on its metadata and layout.
    
    The date is determined by (in order of priority):
    1. EXIF DateTimeOriginal
    2. File modification time (mtime)
    3. File creation time (ctime)
    4. Current date (last resort)
    
    Args:
        file_path: Path to the source file.
        layout: The layout strategy to use ('type_year', 'year_type', 'year_month', 'flat').
        
    Returns:
        A relative Path representing the destination subfolder (e.g., Images/2008).
    """
    category = get_file_category(file_path)
    dt: Optional[datetime.datetime] = None

    # 1. EXIF DateTimeOriginal
    dt = get_exif_date(file_path)

    if not dt:
        try:
            stat = file_path.stat()
            # 2. File modification time (mtime)
            # st_mtime is a float representing seconds since epoch
            dt = datetime.datetime.fromtimestamp(stat.st_mtime)
        except Exception:
            # 3. File creation time (ctime)
            try:
                stat = file_path.stat()
                dt = datetime.datetime.fromtimestamp(stat.st_ctime)
            except Exception:
                pass

    # 4. Current date (last resort)
    if not dt:
        dt = datetime.datetime.now()

    year = str(dt.year)
    month = f"{dt.month:02d}"

    if layout == "year_type":
        return Path(year) / category
    elif layout == "year_month":
        return Path(year) / month
    elif layout == "flat":
        return Path(".")
    else:
        # Default to type_year (Category/Year/)
        return Path(category) / year
