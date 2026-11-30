# ── PT Mustdhiya Teknologi Indonesia — Django Production Container ──
FROM python:3.13-slim

# Prevent .pyc files & enable unbuffered stdout/stderr for Docker logs
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install system deps for PyMySQL (pure-python, no extra libs needed)
# and for Pillow (libjpeg, zlib)
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        libjpeg62-turbo-dev \
        zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project source
COPY . .

# Collect static files (WhiteNoise serves them)
RUN USE_SQLITE=1 python manage.py collectstatic --noinput

EXPOSE 8000

CMD ["gunicorn", "mainMustDhiya.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "3", \
     "--timeout", "120", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
