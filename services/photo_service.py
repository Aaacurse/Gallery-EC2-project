from pathlib import Path
from PIL import Image,ImageOps
from dotenv import load_dotenv
import os

load_dotenv(override=True)

PHOTO_DIR=Path(os.getenv("PHOTO_DIR","photos")).expanduser().resolve()

ALLOWED_EXTENSIONS={
    ".jpg",".jpeg",".png",".webp",".gif"
}

def get_all_photos():
    if not PHOTO_DIR.exists():
        return []
    
    photos=[
        file.relative_to(PHOTO_DIR).as_posix() for file in PHOTO_DIR.rglob("*") if file.is_file() and file.suffix.lower() in ALLOWED_EXTENSIONS
    ]
    
    return sorted(photos)

def get_all_photos_paths():
    if not PHOTO_DIR.exists():
        return []
    
    return [
        file
        for file in PHOTO_DIR.rglob("*")
        if file.is_file() and file.suffix.lower() in ALLOWED_EXTENSIONS
    ]
    
THUMBNAIL_DIR=PHOTO_DIR.parent/f"{PHOTO_DIR.name}_thumbnails"


def get_thumbnail_path(filename):
    original_path = (PHOTO_DIR / filename).resolve()

    if not original_path.is_relative_to(PHOTO_DIR.resolve()):
        raise ValueError("Invalid file path")

    if not original_path.is_file():
        raise FileNotFoundError(filename)

    relative_path = original_path.relative_to(PHOTO_DIR.resolve())

    thumbnail_path = (THUMBNAIL_DIR / relative_path).with_suffix(".webp")

    thumbnail_path.parent.mkdir(parents=True, exist_ok=True)

    if (
        not thumbnail_path.exists()
        or original_path.stat().st_mtime > thumbnail_path.stat().st_mtime
    ):
        with Image.open(original_path) as image:
            image = ImageOps.exif_transpose(image)
            image.thumbnail((400, 400))

            image.save(
                thumbnail_path,
                "WEBP",
                quality=70,
                method=4
            )
    return thumbnail_path
