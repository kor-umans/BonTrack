"""
Shared file-safety utilities used by export services.
"""
import os


def safe_image_path(image_path: str | None, upload_folder: str) -> str | None:
    """
    Return the absolute path only if image_path resolves inside upload_folder.
    Rejects traversal attempts like '../etc/passwd' or absolute paths.
    Returns None if the path is unsafe or the file doesn't exist.
    """
    if not image_path:
        return None

    # Only allow a plain filename (no directory separators)
    name = os.path.basename(image_path)
    if not name or name != image_path:
        return None

    abs_upload = os.path.realpath(upload_folder)
    abs_path   = os.path.realpath(os.path.join(abs_upload, name))

    # Must stay inside the upload folder
    if not abs_path.startswith(abs_upload + os.sep) and abs_path != abs_upload:
        return None

    return abs_path if os.path.isfile(abs_path) else None
