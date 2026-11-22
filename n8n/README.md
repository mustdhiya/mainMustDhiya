# Integrasi Workflow n8n Omnichannel AI CS (`n8n.mustdhiya.com`)

File workflow `n8n/omnichannel_ai_cs_webhook_n8n_mustdhiya.json` dirancang untuk di-import langsung ke **n8n.mustdhiya.com** guna meneruskan event percakapan dari 6 channel (**WhatsApp, Telegram, Instagram, Shopee, Tokopedia, TikTok**) ke endpoint webhook Django di `mustdhiya.com`.

## 1. Langkah Import ke `n8n.mustdhiya.com`

1. Buka dashboard **https://n8n.mustdhiya.com** -> **Workflows** -> **Import from File**.
2. Pilih file `n8n/omnichannel_ai_cs_webhook_n8n_mustdhiya.json`.
3. Set Environment Variables pada instance n8n (Settings / Docker env / `.env` n8n):
   - `MDT_PORTAL_BASE_URL=https://mustdhiya.com` (atau `http://127.0.0.1:8001` untuk pengujian lokal)
   - `MDT_OMNICHANNEL_WEBHOOK_SECRET=<token-rahasia-yang-sama-dengan-Django-.env>`
4. Pastikan file `.env` Django di cPanel memiliki nilai `MDT_OMNICHANNEL_WEBHOOK_SECRET` yang identik.
5. Aktifkan workflow (`Active = ON`). URL webhook produksi akan aktif di:
   `https://n8n.mustdhiya.com/webhook/mdt-omnichannel-cs`

## 2. Arsitektur 6 Node Workflow

1. **Webhook Trigger (Omnichannel)** — Menerima HTTP `POST` di path `/webhook/mdt-omnichannel-cs` (`responseMode: responseNode`).
2. **Normalize 6-Channel Payload** — Menormalisasi alias channel (`WA`, `TG`, `IG`, `SHP`, `TOKPED`, `TT`), status (`ONGOING` / `COMPLETED`), dan flag `needs_follow_up` / `perlu_di_up`.
3. **Validate Channel** — Memastikan channel termasuk salah satu dari `WHATSAPP`, `TELEGRAM`, `INSTAGRAM`, `SHOPEE`, `TOKOPEDIA`, `TIKTOK`.
4. **Forward to mustdhiya.com Django Webhook** — Mengirim `POST` ke `{{ $env.MDT_PORTAL_BASE_URL }}/api/v1/omnichannel/webhook/` dengan header `X-MDT-Webhook-Token`.
5. **Respond Success** — Mengembalikan respons JSON & `audit_counts` terbaru (`200`).
6. **Respond Invalid Channel (400)** — Menolak channel tidak dikenal (`400`).

## 3. Contoh Payload Uji per Channel

### WhatsApp / Telegram / Instagram / Shopee / Tokopedia / TikTok

```json
{
  "tenant_slug": "klinik-estetika-borneo",
  "channel": "SHOPEE",
  "session_id": "SHP-LIVE-001",
  "customer_name": "Tari Anggraeni",
  "customer_handle": "tari_shop99",
  "sender_role": "CUSTOMER",
  "message": "Min, paket skincare post-laser belum sampai, minta cek resi dan promo refill.",
  "ai_reply": "Mohon maaf Kak Tari, permintaan cek resi kami teruskan ke admin SPOC kami.",
  "status": "ONGOING",
  "needs_follow_up": true,
  "follow_up_reason": "Komplain keterlambatan resi + minta promo refill",
  "ai_summary": "Pembeli Shopee menanyakan resi terlambat dan minat promo refill.",
  "ai_handled": true
}
```

### Pengujian Validasi Channel Tidak Valid (Diharapkan HTTP `400`)

```json
{
  "tenant_slug": "klinik-estetika-borneo",
  "channel": "LINE_UNKNOWN",
  "session_id": "TEST-400",
  "message": "Tes channel tidak valid"
}
```
