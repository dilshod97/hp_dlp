# Debian 12 (bookworm) stable bazasi
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# ESLATMA: OCR (rasmdan matn o'qish) uchun tesseract alohida o'rnatiladi. Ba'zi serverlarda
# tashqi Debian repolari cheklangan bo'lgani uchun build vaqtida o'rnatilmaydi — backend OCR'siz
# ham to'liq ishlaydi (app/ocr.py tesseract yo'qligida bo'sh matn qaytaradi). OCR kerak bo'lsa,
# konteynerga keyin o'rnatiladi:
#   docker compose exec -u root backend apt-get update && \
#     apt-get install -y tesseract-ocr tesseract-ocr-uzb tesseract-ocr-uzb-cyrl tesseract-ocr-rus
#
# PDF eksport: lotin matn (asosiy til) shriftsiz ham to'g'ri chiqadi. KIRILL matn PDF'da
# to'g'ri chiqishi uchun Unicode shrift kerak (CSV/XLSX kirillni har doim to'g'ri saqlaydi).
# Shriftni runtime'da o'rnatish (yoki app/fonts/DejaVuSans.ttf qilib joylash):
#   docker compose exec -u root backend apt-get update && apt-get install -y fonts-dejavu-core

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Root bo'lmagan foydalanuvchi (konteyner buzilsa ham tizimga to'liq kirish yo'q)
RUN useradd --system --uid 10001 --home /app hpdlp \
    && mkdir -p /app/media /app/license \
    && chown -R hpdlp:hpdlp /app/media /app/license
USER hpdlp

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
