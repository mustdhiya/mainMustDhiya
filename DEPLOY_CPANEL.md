# Panduan Deployment Production cPanel (`mustdhiya.com`)

Proyek **PT Mustdhiya Teknologi Indonesia (MDT)** sudah dikonfigurasi siap production untuk **cPanel Phusion Passenger (Python 3.13)** menggunakan `WhiteNoise`, `.env`, `PyMySQL`, dan keamanan HTTPS.

---

## Langkah 1: Upload / Pull Kode ke cPanel
Pastikan seluruh file proyek berada di direktori aplikasi cPanel (misal `/home/prep8924/mainMustDhiya`), termasuk:
- `passenger_wsgi.py`
- `requirements.txt`
- `manage.py`
- folder `mainMustDhiya/` dan `portal/`

---

## Langkah 2: Buat File `.env` di Server cPanel
Salin `.env.example` menjadi `.env` di `/home/prep8924/mainMustDhiya/.env`, lalu isi kredensial production:

```env
DJANGO_SECRET_KEY=<hasil-generate-secret-key-acak-50-karakter>
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=mustdhiya.com,www.mustdhiya.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://mustdhiya.com,https://www.mustdhiya.com
DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_SECURE_HSTS_SECONDS=31536000

MYSQL_DB=prep8924_mustdhiya
MYSQL_USER=prep8924_mdtuser
MYSQL_PASSWORD=password_mysql_cpanel_anda
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_AUTO_CREATE_DB=False
```

> Cara membuat `DJANGO_SECRET_KEY` yang aman di Terminal cPanel:
> ```bash
> python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
> ```

---

## Langkah 3: Jalankan Perintah Setup di Terminal cPanel
Masuk ke virtual environment Python App cPanel Anda, lalu jalankan:

```bash
source /home/prep8924/virtualenv/mainMustDhiya/3.13/bin/activate
cd /home/prep8924/mainMustDhiya

# 1. Install dependensi production (ringan & cepat)
pip install -r requirements.txt

# 2. Kumpulkan seluruh static files (CSS, JS, gambar Virtual Office) untuk WhiteNoise
python manage.py collectstatic --noinput

# 3. Jalankan migrasi database MySQL cPanel
python manage.py migrate

# 4. (Opsional) Isi data awal paket, tenant, dan akun demo
python manage.py seed_mdt

# 5. Verifikasi keamanan production
python manage.py check --deploy

# 6. Restart Phusion Passenger
mkdir -p tmp && touch tmp/restart.txt
```

---

## Catatan Pengaturan "Setup Python App" di cPanel
- **Application root:** `mainMustDhiya`
- **Application URL:** `mustdhiya.com`
- **Application startup file:** `passenger_wsgi.py`
- **Application Entry point:** `application`
