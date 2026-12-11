"""Media (skrinshot, ushlangan fayl) — faqat imzolangan qisqa muddatli havola orqali.

Havolani faqat kuzatuv huquqi bor foydalanuvchiga panel API beradi (auth.sign_media).
Imzosiz/muddati o'tgan/media papkasidan tashqaridagi so'rov rad etiladi.
Rasm bo'lmagan fayllar har doim "yuklab olish" sifatida (attachment) beriladi — brauzerda
HTML/JS sifatida ochilmaydi (XSS himoyasi).
"""
import mimetypes
import os

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..auth import verify_media
from ..config import settings

router = APIRouter(prefix="/api/v1/media", tags=["media"])

_IMAGE = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp"}


@router.get("/{path:path}")
def get_media(path: str, e: int = 0, s: str = ""):
    if not verify_media(path, e, s):
        raise HTTPException(status_code=403, detail="Havola yaroqsiz yoki muddati o'tgan")
    root = os.path.realpath(settings.media_dir)
    full = os.path.realpath(os.path.join(root, path))
    if not full.startswith(root + os.sep) or not os.path.isfile(full):
        raise HTTPException(status_code=404, detail="Topilmadi")
    mime = mimetypes.guess_type(full)[0] or "application/octet-stream"
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=600",
               "Content-Security-Policy": "default-src 'none'; img-src 'self'; sandbox"}
    if mime in _IMAGE:
        return FileResponse(full, media_type=mime, headers=headers)
    return FileResponse(full, media_type="application/octet-stream", filename=os.path.basename(full),
                        headers=headers)   # filename -> Content-Disposition: attachment
