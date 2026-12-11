FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# OCR uchun tesseract va tillar (o'zbek, rus, ingliz)
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-uzb tesseract-ocr-uzb-cyrl tesseract-ocr-rus tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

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
