import json
from pathlib import Path
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import OperationalError, connections
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    AuditLeadRequest,
    InstructionTicket,
    KnowledgeBaseEmbedding,
    LandingPageConfig,
    ReportDocument,
    RevisionLog,
    SubscriptionPackage,
    Tenant,
    UsageQuota,
    WhatsAppLead,
)
from .permissions import (
    CanTransitionTicketStatus,
    IsAuthenticatedTenantOrMDTStaff,
    get_user_role,
    is_internal_mdt_user,
)
from .demo_guard import ensure_seed_data_guarded, block_if_production
from .seed_data import is_demo_mode
from .omnichannel_views import build_omnichannel_dashboard_context
from .services.lead_notifier import notify_new_audit_lead
from .services.mustdhiya_proof_catalog import get_proof_and_revenue_context
from .serializers import (
    AuditLeadRequestSerializer,
    InstructionTicketSerializer,
    ReportDocumentSerializer,
    RevisionLogSerializer,
    SubscriptionPackageSerializer,
    TenantSerializer,
    UsageQuotaSerializer,
)


# ==============================================================================
# 1. PUBLIC LANDING PAGE & DIRECT RESPONSE FUNNEL VIEWS
# ==============================================================================

TEAM_PORTFOLIO_FILES = {
    'fauzan': 'fauzan.html',
    'fitri': 'fitri.html',
    'zeva': 'zeva.html',
}

LANDING_WYSIWYG_ALLOWED_KEYS = {
    'hero_eyebrow',
    'hero_title',
    'hero_subtitle',
    'hero_cta_primary',
    'hero_cta_secondary',
    'divisi_eyebrow',
    'divisi_title',
    'divisi_subtitle',
    'paket_eyebrow',
    'paket_title',
    'paket_subtitle',
    'bukti_eyebrow',
    'bukti_title',
    'brida_title',
    'tentang_eyebrow',
    'tentang_title',
    'faq_eyebrow',
    'faq_title',
    'cta_badge',
    'cta_title',
    'cta_subtitle',
}

LANDING_WYSIWYG_ALLOWED_SECTIONS = {
    'divisi',
    'paket',
    'bukti-pendapatan',
    'eksplorasi',
    'tentang',
    'faq',
}


def _can_edit_landing(user) -> bool:
    """Hanya SUPER_ADMIN / SPOC_ADMIN (atau superuser) yang dapat mengedit Landing Page."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return get_user_role(user) in ('SUPER_ADMIN', 'SPOC_ADMIN')


def team_portfolio_view(request, member_slug):
    """Menampilkan halaman portofolio interaktif lengkap dari tim kepemimpinan PT MDT."""
    filename = TEAM_PORTFOLIO_FILES.get(member_slug.lower())
    if not filename:
        raise Http404("Portofolio tim tidak ditemukan.")
    file_path = Path(settings.BASE_DIR) / 'portal' / 'static' / 'portal' / 'team' / filename
    if not file_path.exists():
        raise Http404("File portofolio tidak tersedia.")
    return HttpResponse(file_path.read_text(encoding='utf-8'), content_type='text/html; charset=utf-8')


def landing_page_view(request):
    """
    Halaman Utama (Landing Page) PT MUSTDHIYA TEKNOLOGI INDONESIA (MDT)
    Digital Department as a Service (DDaaS) & AI Business Automation.
    """
    ensure_seed_data_guarded()
    packages = SubscriptionPackage.objects.all().order_by('sort_order')

    comparison_rows = [
        {
            'dimension': 'Cakupan Layanan',
            'internal': 'Parsial, rekrut 4–5 orang',
            'agency': 'Branding & iklan, tanpa CS',
            'freelancer': 'Tugas eceran',
            'mdt': 'CS WA AI + Konten + Web + Workflow',
        },
        {
            'dimension': 'Respon CS WhatsApp',
            'internal': '20–45 menit, jam kerja',
            'agency': 'Tidak ditangani',
            'freelancer': 'Tanpa SLA',
            'mdt': '< 1,5 menit, 24/7',
        },
        {
            'dimension': 'Biaya',
            'internal': 'Rp 14–16,5 Jt/bln + BPJS & THR',
            'agency': 'Mahal, paket kreatif saja',
            'freelancer': 'Tidak stabil',
            'mdt': 'Flat retainer, hemat 40–70%',
        },
        {
            'dimension': 'Kontrol Operasional',
            'internal': 'Diawasi owner setiap hari',
            'agency': 'Rawan scope creep & revisi',
            'freelancer': 'Sulit dikoordinasi',
            'mdt': 'Batch approval & maks. 2x revisi',
        },
        {
            'dimension': 'Risiko Turnover',
            'internal': 'Tinggi',
            'agency': 'Rendah',
            'freelancer': 'Sangat tinggi',
            'mdt': 'Nol, garansi pengganti',
        },
        {
            'dimension': 'Teknologi & AI',
            'internal': 'Terbatas',
            'agency': 'Tools iklan saja',
            'freelancer': 'Jarang',
            'mdt': 'Self-hosted RAG (n8n, Flowise, pgvector)',
        },
    ]

    evolution_stages = [
        {'step': '01', 'name': 'Serve', 'icon': 'headset',
         'desc': 'Tim profesional menangani CS & konten untuk memetakan masalah riil.'},
        {'step': '02', 'name': 'Understand', 'icon': 'search',
         'desc': 'Analisis pertanyaan berulang, keberatan harga, dan alur konversi.'},
        {'step': '03', 'name': 'Systemize', 'icon': 'list-checks',
         'desc': 'SOP, knowledge base modular, dan kalender konten bulanan.'},
        {'step': '04', 'name': 'Automate', 'icon': 'workflow',
         'desc': 'Webhook n8n, sinkronisasi CRM, dan reminder otomatis.'},
        {'step': '05', 'name': 'AI Copilot', 'icon': 'bot',
         'desc': 'RAG 24/7 dengan respon < 1,5 menit tanpa halusinasi.'},
    ]

    owner_pillars = [
        {'icon': 'users', 'title': 'Rekrutmen & Manajemen',
         'before': 'Kelola 4–5 staf terpisah dengan turnover tinggi.',
         'after': '1 retainer, tim lengkap dikelola penuh.'},
        {'icon': 'wallet', 'title': 'Overhead Finansial',
         'before': 'Gaji tim Rp 14–16,5 Jt/bln + BPJS & THR.',
         'after': 'Mulai Rp 4,5–5,5 Jt/bln, hemat 40–70%.'},
        {'icon': 'repeat', 'title': 'Pabrik Revisi Agensi',
         'before': 'Fokus likes, revisi tanpa batas.',
         'after': 'Batch approval bulanan, maks. 2x revisi.'},
        {'icon': 'user-cog', 'title': 'Ketergantungan Owner',
         'before': 'Owner membalas chat hingga malam.',
         'after': 'Operasional system-dependent (E-Myth & EOS).'},
    ]

    active_tenants = Tenant.objects.filter(is_active=True).select_related('package')
    proof_context = get_proof_and_revenue_context(active_tenants=active_tenants)

    lp_cfg = None
    try:
        lp_cfg = LandingPageConfig.objects.filter(slug='main').first()
    except OperationalError:
        lp_cfg = None

    lp_blocks = lp_cfg.blocks_json if lp_cfg and isinstance(lp_cfg.blocks_json, dict) else {}
    lp_hidden_sections = (
        lp_cfg.hidden_sections_json
        if lp_cfg and isinstance(lp_cfg.hidden_sections_json, list)
        else []
    )
    can_edit_landing = _can_edit_landing(request.user)

    context = {
        'packages': packages,
        'comparison_rows': comparison_rows,
        'evolution_stages': evolution_stages,
        'owner_pillars': owner_pillars,
        'ctv_keywords': ['SYSTEM', 'SOLUSI', 'PARTNER', 'AUDIT', 'HEMAT', 'CHECK', 'AIDA'],
        'revenue_summary': proof_context['revenue_summary'],
        'revenue_breakdown': proof_context['revenue_breakdown'],
        'featured_portfolios': proof_context['portfolio_projects'][:4],
        'featured_transfers': proof_context['project_transfers'][:6],
        'partner_logos': proof_context['partner_logos'],
        'bimbel_highlights': proof_context['bimbel_2025_proofs'][:4] + proof_context['bimbel_2024_proofs'][:2],
        'media_highlights': proof_context['media_highlights'][:4],
        'brida_recommendation': proof_context['brida_recommendation'],
        'lp_blocks': lp_blocks,
        'lp_hidden_sections': lp_hidden_sections,
        'can_edit_landing': can_edit_landing,
        'lp_wysiwyg_bootstrap': {
            'blocks': lp_blocks,
            'hiddenSections': lp_hidden_sections,
            'saveUrl': '/api/v1/landing/wysiwyg/save/',
        },
    }
    return render(request, 'portal/landing.html', context)


@require_POST
def save_landing_wysiwyg_view(request):
    """Menyimpan atau mereset kustomisasi WYSIWYG Landing Page (RBAC: SUPER_ADMIN / SPOC_ADMIN)."""
    if not _can_edit_landing(request.user):
        return JsonResponse(
            {'ok': False, 'error': 'Akses ditolak. Hanya Admin MDT yang dapat mengubah Landing Page.'},
            status=403,
        )

    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': 'Payload JSON tidak valid.'}, status=400)

    cfg, _ = LandingPageConfig.objects.get_or_create(slug='main')
    if payload.get('action') == 'reset':
        cfg.blocks_json = {}
        cfg.hidden_sections_json = []
        cfg.theme_overrides_json = {}
        cfg.updated_by = request.user
        cfg.save()
        return JsonResponse({'ok': True, 'reset': True, 'blocks': {}, 'hidden_sections': []})

    raw_blocks = payload.get('blocks') or {}
    clean_blocks = {}
    if isinstance(raw_blocks, dict):
        for key, val in raw_blocks.items():
            if key in LANDING_WYSIWYG_ALLOWED_KEYS and isinstance(val, str):
                text = val.strip()[:500]
                if text:
                    clean_blocks[key] = text

    raw_hidden = payload.get('hidden_sections') or []
    clean_hidden = []
    if isinstance(raw_hidden, list):
        for sec in raw_hidden:
            if isinstance(sec, str) and sec in LANDING_WYSIWYG_ALLOWED_SECTIONS and sec not in clean_hidden:
                clean_hidden.append(sec)

    cfg.blocks_json = clean_blocks
    cfg.hidden_sections_json = clean_hidden
    cfg.updated_by = request.user
    cfg.save()
    return JsonResponse({
        'ok': True,
        'blocks': cfg.blocks_json,
        'hidden_sections': cfg.hidden_sections_json,
        'updated_at': cfg.updated_at.isoformat(),
    })


def proof_portfolio_view(request):
    """
    Halaman Publik Transparansi Pendapatan, Portofolio Proyek, Bukti Transfer Bank,
    dan Sertifikat Prestasi PT Mustdhiya Teknologi Indonesia (MDT).
    """
    ensure_seed_data_guarded()
    active_tenants = Tenant.objects.filter(is_active=True).select_related('package')
    context = get_proof_and_revenue_context(active_tenants=active_tenants)
    context['active_tenants_list'] = [
        {
            'name': t.company_name,
            'industry': t.industry_type,
            'package_name': t.package.name if t.package else '-',
            'monthly_price_display': t.package.monthly_price_display if t.package else '-',
        }
        for t in active_tenants
    ]
    return render(request, 'portal/proof_portfolio.html', context)


@require_POST
def submit_audit_lead_view(request):
    """
    Menangani form CTA Utama dari Landing Page:
    - [Coba Paid Pilot 14-Hari]
    - [Klaim Free Audit CS WA]
    Dilengkapi honeypot anti-spam, rate-limit ringan per IP, dan notifikasi real-time WA/Email.
    """
    if (request.POST.get('company_website') or '').strip():
        messages.success(request, 'Permintaan Anda telah diterima.')
        return redirect('portal:landing')

    forwarded_for = (request.META.get('HTTP_X_FORWARDED_FOR') or '').split(',')[0].strip()
    client_ip = forwarded_for or (request.META.get('REMOTE_ADDR') or 'unknown')
    rl_key = f'lead_submit_rl:{client_ip}'
    rl_count = cache.get(rl_key, 0)
    if rl_count >= 10:
        messages.error(request, 'Terlalu banyak percobaan pengiriman dalam waktu singkat. Silakan coba beberapa menit lagi.')
        return redirect('portal:landing')
    cache.set(rl_key, rl_count + 1, 600)

    request_type = request.POST.get('request_type', 'FREE_AUDIT')
    owner_name = request.POST.get('owner_name', '').strip()
    business_name = request.POST.get('business_name', '').strip()
    industry = request.POST.get('industry', 'Klinik / Growing SMB').strip()
    whatsapp_number = request.POST.get('whatsapp_number', '').strip()
    target_cs_whatsapp = request.POST.get('target_cs_whatsapp', '').strip()
    selected_package_code = request.POST.get('selected_package_code', 'PILOT').strip()
    ctv_keyword = request.POST.get('ctv_keyword', 'AUDIT').strip().upper()
    notes = request.POST.get('notes', '').strip()

    if not owner_name or not business_name or not whatsapp_number:
        messages.error(request, 'Mohon lengkapi Nama Owner, Nama Bisnis/Klinik, dan Nomor WhatsApp Anda.')
        return redirect('portal:landing')

    lead = AuditLeadRequest.objects.create(
        request_type=request_type,
        owner_name=owner_name,
        business_name=business_name,
        industry=industry,
        whatsapp_number=whatsapp_number,
        target_cs_whatsapp=target_cs_whatsapp,
        selected_package_code=selected_package_code,
        ctv_keyword=ctv_keyword or 'AUDIT',
        notes=notes,
    )
    notify_new_audit_lead(lead)

    if request_type == 'FREE_AUDIT':
        messages.success(request, f"Permintaan audit CS WA untuk {lead.business_name} diterima. Hasil dikirim ke {lead.whatsapp_number}.")
    else:
        messages.success(request, f"Pendaftaran {lead.selected_package_code} untuk {lead.business_name} tercatat. Tim SPOC akan menghubungi Anda.")
    return redirect('portal:landing')


@require_GET
def healthz_view(request):
    """Healthcheck endpoint untuk uptime monitoring & Docker HEALTHCHECK."""
    db_status = 'ok'
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception:
        return JsonResponse({'ok': False, 'service': 'mdt-portal', 'db': 'error'}, status=503)
    return JsonResponse({'ok': True, 'service': 'mdt-portal', 'db': db_status})


@require_GET
def robots_txt_view(request):
    """robots.txt untuk mesin pencari publik."""
    scheme = 'https' if request.is_secure() else request.scheme
    host = request.get_host() or 'mustdhiya.com'
    lines = [
        'User-agent: *',
        'Allow: /',
        'Allow: /portofolio-bukti-tf/',
        'Allow: /kebijakan-privasi/',
        'Allow: /syarat-ketentuan/',
        'Disallow: /dashboard/',
        'Disallow: /admin/',
        'Disallow: /api/',
        f'Sitemap: {scheme}://{host}/sitemap.xml',
    ]
    return HttpResponse('\n'.join(lines) + '\n', content_type='text/plain; charset=utf-8')


@require_GET
def sitemap_xml_view(request):
    """Sitemap XML ringkas untuk halaman publik utama PT MDT."""
    scheme = 'https' if request.is_secure() else request.scheme
    host = request.get_host() or 'mustdhiya.com'
    base = f'{scheme}://{host}'
    urls = [
        ('/', '1.0', 'weekly'),
        ('/portofolio-bukti-tf/', '0.9', 'weekly'),
        ('/kebijakan-privasi/', '0.5', 'monthly'),
        ('/syarat-ketentuan/', '0.5', 'monthly'),
    ]
    entries = []
    for path_str, prio, freq in urls:
        entries.append(
            f'  <url><loc>{base}{path_str}</loc><changefreq>{freq}</changefreq><priority>{prio}</priority></url>'
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + '\n'.join(entries)
        + '\n</urlset>\n'
    )
    return HttpResponse(xml, content_type='application/xml; charset=utf-8')


def privacy_policy_view(request):
    """Halaman Kebijakan Privasi resmi PT Mustdhiya Teknologi Indonesia."""
    context = {
        'doc_slug': 'privacy',
        'doc_badge': 'Perlindungan Data & Privasi (UU PDP)',
        'doc_title': 'Kebijakan Privasi',
        'doc_subtitle': (
            'Komitmen PT Mustdhiya Teknologi Indonesia dalam melindungi data bisnis klien, '
            'percakapan pelanggan, dan aset operasional di seluruh layanan DDaaS & AI Automation.'
        ),
        'doc_updated': 'Desember 2026',
        'doc_sections': [
            {
                'heading': 'Identitas Pengendali Data',
                'paragraphs': [
                    'Layanan portal dan platform automasi di domain mustdhiya.com dikelola oleh PT Mustdhiya Teknologi Indonesia (NIB 1609260063203), berkedudukan di Kota Samarinda, Kalimantan Timur, dan merupakan startup binaan Inkubasi Bisnis FST UMKT serta peraih Rekomendasi RIIM Startup BRIDA Provinsi Kalimantan Timur.',
                ],
                'bullets': [],
            },
            {
                'heading': 'Data yang Dikumpulkan & Tujuan Pemrosesan',
                'paragraphs': [
                    'Kami hanya mengumpulkan data yang diperlukan untuk penyelenggaraan layanan Digital Department as a Service (DDaaS), audit CS WhatsApp, dan operasional Client Portal.',
                ],
                'bullets': [
                    'Data profil bisnis klien (nama perusahaan, industri, nomor WhatsApp bisnis, merek, dan panduan konten).',
                    'Data akun pengguna terotorisasi (nama, email, peran RBAC: Owner, SPOC Admin, Creative, Tech, Super Admin).',
                    'Log percakapan WhatsApp AI & status funnel prospek milik tenant guna keperluan laporan SLA, First Response Time (FRT), dan handoff ke admin manusia.',
                ],
            },
            {
                'heading': 'Isolasi Multi-Tenant & Keamanan Teknis',
                'paragraphs': [
                    'Setiap klien (tenant) beroperasi dalam ruang data terisolasi. Hak akses antar-tenant dijaga dengan kontrol peran (RBAC) berbasis server yang menolak akses lintas-tenant (HTTP 403), koneksi terenkripsi HTTPS/TLS, serta tanda tangan webhook HMAC-SHA256.',
                ],
                'bullets': [],
            },
            {
                'heading': 'Hak Subjek Data & Kontak',
                'paragraphs': [
                    'Pengguna dan perwakilan klien berhak mengajukan permintaan pembaruan, ekspor laporan, atau penghapusan data sesuai ketentuan Undang-Undang Perlindungan Data Pribadi (UU No. 27 Tahun 2022) melalui Dedicated SPOC PT MDT atau kanal kontak resmi pada Client Portal.',
                ],
                'bullets': [],
            },
        ],
    }
    return render(request, 'portal/legal_page.html', context)


def terms_conditions_view(request):
    """Halaman Syarat & Ketentuan Layanan DDaaS PT Mustdhiya Teknologi Indonesia."""
    context = {
        'doc_slug': 'terms',
        'doc_badge': 'Ketentuan Layanan & SLA Operasional',
        'doc_title': 'Syarat & Ketentuan Layanan',
        'doc_subtitle': (
            'Ketentuan penggunaan Client Portal, layanan Digital Department as a Service (DDaaS), '
            'sistem CS WhatsApp AI, dan standar revisi operasional PT Mustdhiya Teknologi Indonesia.'
        ),
        'doc_updated': 'Desember 2026',
        'doc_sections': [
            {
                'heading': 'Ruang Lingkup Layanan DDaaS',
                'paragraphs': [
                    'PT Mustdhiya Teknologi Indonesia menyediakan tim eksekusi operasional digital terpadu (Divisi CS AI, Media & Konten, Web & SEO, Workflow Automation, dan Dedicated SPOC) sesuai paket berlangganan aktif (Paid Pilot, Starter, Growth, atau Business).',
                ],
                'bullets': [],
            },
            {
                'heading': 'Kuota Bulanan & Batas Revisi SOP',
                'paragraphs': [
                    'Penggunaan kuota poster, video, dan automasi tercatat secara real-time di dashboard tenant. Setiap deliverable mengikuti SOP standar untuk menjaga kecepatan produksi.',
                ],
                'bullets': [
                    'Setiap item materi konten atau tugas berhak atas maksimal 2 (dua) kali revisi minor tanpa biaya tambahan.',
                    'Perubahan di luar ruang lingkup awal atau melebihi batas revisi dicatat sebagai Change Order setelah disetujui oleh Owner dan SPOC.',
                ],
            },
            {
                'heading': 'Kepatuhan Sistem CS WhatsApp AI & Handoff Manusia',
                'paragraphs': [
                    'Asisten Virtual AI hanya merespons berdasarkan Knowledge Base resmi yang disetujui klien. Untuk pertanyaan sensitif atau konfirmasi transaksi/biaya khusus, sistem menjeda respons AI secara otomatis agar ditindaklanjuti oleh Admin resmi klien.',
                ],
                'bullets': [],
            },
            {
                'heading': 'Pembayaran, Retainer & Pembatalan',
                'paragraphs': [
                    'Aktivasi layanan berlangganan dimulai setelah verifikasi pembayaran setup fee (bila berlaku) dan biaya retainer periode berjalan. Klien dapat memantau status tagihan dan invoice melalui SPOC serta Super Admin Console.',
                ],
                'bullets': [],
            },
        ],
    }
    return render(request, 'portal/legal_page.html', context)


# ==============================================================================
# 2. MULTI-TENANT AUTHENTICATION VIEWS (/login & /logout)
# ==============================================================================

def portal_login_view(request):
    """
    Halaman Login Terdedikasi (/login) untuk Owner/Klien & Tim Internal SPOC PT MDT.
    Mendukung login via Username atau Email + Quick Demo Switcher.
    """
    ensure_seed_data_guarded()

    if request.user.is_authenticated:
        return redirect('portal:dashboard')

    if request.method == 'POST':
        identifier = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()

        user = authenticate(request, username=identifier, password=password)
        if user is None:
            # Coba cari berdasarkan email
            matched_user = User.objects.filter(email__iexact=identifier).first()
            if matched_user:
                user = authenticate(request, username=matched_user.username, password=password)

        if user is not None:
            login(request, user)
            role_label = user.profile.get_role_display() if hasattr(user, 'profile') else 'Member'
            messages.success(request, f"Selamat datang kembali, {user.get_full_name() or user.username} ({role_label}).")
            return redirect('portal:dashboard')
        else:
            messages.error(request, 'Kredensial tidak valid. Silakan gunakan akun terdaftar.')

    demo_accounts = [] if not is_demo_mode() else [
        {
            'username': 'dr_hendra',
            'name': 'dr. Hendra Wijaya, Sp.DVE',
            'role_badge': 'Owner · Growth',
            'tenant_name': 'Klinik Estetika & Derma Borneo Utama',
            'is_internal': False,
        },
        {
            'username': 'fitri_spoc',
            'name': 'Fitri Nur Andriyani',
            'role_badge': 'Admin SPOC',
            'tenant_name': 'Semua tenant',
            'is_internal': True,
        },
        {
            'username': 'drg_maya',
            'name': 'drg. Maya Kusuma, Sp.Ort',
            'role_badge': 'Owner · Business',
            'tenant_name': 'Borneo Dental & Orthodontic Center',
            'is_internal': False,
        },
        {
            'username': 'tech_lead',
            'name': 'Dhiya Mustofa',
            'role_badge': 'Tech Lead',
            'tenant_name': 'AI, Web & Workflow',
            'is_internal': True,
        },
    ]

    return render(request, 'portal/login.html', {'demo_accounts': demo_accounts})


@block_if_production
def quick_demo_login_view(request, username: str):
    """
    Memudahkan pengujian langsung berbagai Role & Multi-Tenant Isolation dengan 1 klik.
    Hanya tersedia saat DEBUG=True (development); production -> HTTP 403.
    """
    ensure_seed_data_guarded()
    user = get_object_or_404(User, username=username)
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    role_display = user.profile.get_role_display() if hasattr(user, 'profile') else 'User'
    messages.info(
        request,
        f"Mode Sesi Aktif: {user.get_full_name() or user.username} — {role_display}."
    )
    return redirect('portal:dashboard')


def portal_logout_view(request):
    logout(request)
    messages.info(request, 'Anda telah keluar dari Client Portal PT Mustdhiya Teknologi Indonesia.')
    return redirect('portal:login')


# ==============================================================================
# 3. CLIENT & SPOC PORTAL DASHBOARD (/dashboard)
# ==============================================================================

def _resolve_active_tenant(request):
    """
    Mengambil Tenant aktif berdasarkan isolasi multi-tenant:
    - Jika user adalah OWNER, selalu terkunci pada tenant miliknya sendiri.
    - Jika user adalah tim internal PT MDT (SPOC_ADMIN / CREATIVE_LEAD / TECH_LEAD),
      dapat memilih tenant melalui query parameter ?tenant=<slug>.
    """
    all_tenants = Tenant.objects.select_related('package').all()
    if is_internal_mdt_user(request.user):
        requested_slug = request.GET.get('tenant') or request.POST.get('tenant_slug')
        if requested_slug:
            selected = all_tenants.filter(slug=requested_slug).first()
            if selected:
                return selected, all_tenants, True
        return all_tenants.first(), all_tenants, True

    profile = getattr(request.user, 'profile', None)
    if profile and profile.tenant:
        return profile.tenant, Tenant.objects.filter(id=profile.tenant_id), False

    return all_tenants.first(), all_tenants, False


@login_required(login_url='/login/')
def dashboard_view(request):
    """
    Dashboard Utama Owner/Klien & Admin SPOC (/dashboard):
    - Modul 1: Monitoring Limitasi & Kuota Real-Time (Card Progress Bar & SVG Circular Chart)
    - Modul 2: Laporan Mingguan & Bulanan (Weekly Performance, Monthly Executive TCO Summary, Invoice)
    - Modul 3: Single Intake Point ("Command Center / New Brief Ticket")
    """
    ensure_seed_data_guarded()
    active_tenant, accessible_tenants, is_internal = _resolve_active_tenant(request)
    quota = active_tenant.current_quota

    # Filter tiket & tab aktif Workspace Owner (tasks | reports | dna)
    division_filter = request.GET.get('division', '')
    status_filter = request.GET.get('status', '')
    raw_tab = (request.GET.get('tab') or 'tasks').strip().lower()
    active_tab = raw_tab if raw_tab in ('tasks', 'reports', 'dna') else 'tasks'
    if division_filter or status_filter:
        active_tab = 'tasks'

    tickets_qs = InstructionTicket.objects.filter(tenant=active_tenant).prefetch_related('revisions')
    if division_filter:
        tickets_qs = tickets_qs.filter(division=division_filter)
    if status_filter:
        tickets_qs = tickets_qs.filter(status=status_filter)

    reports = ReportDocument.objects.filter(tenant=active_tenant)
    weekly_report = reports.filter(report_type='WEEKLY').first()
    monthly_report = reports.filter(report_type='MONTHLY').first()
    invoice_report = reports.filter(report_type='INVOICE').first()

    knowledge_chunks = KnowledgeBaseEmbedding.objects.filter(tenant=active_tenant)
    recent_leads = AuditLeadRequest.objects.all()[:6] if is_internal else []

    # Ringkasan Prospek WA real untuk strip KPI Owner & kartu Inbox terbaru
    wa_leads_qs = WhatsAppLead.objects.filter(tenant=active_tenant)
    wa_leads_summary = {
        'total': wa_leads_qs.count(),
        'perlu_di_up': wa_leads_qs.filter(handoff_status='PERLU_DI_UP').count(),
        'admin_confirmed': wa_leads_qs.filter(admin_chat_confirmed=True).count(),
        'closing': wa_leads_qs.filter(funnel_status='CLOSING').count(),
        'bot_paused': wa_leads_qs.filter(is_ai_paused=True).count(),
    }
    recent_wa_leads = list(wa_leads_qs.order_by('-updated_at', '-id')[:5])

    # Hitung ringkasan status tiket
    all_tenant_tickets = InstructionTicket.objects.filter(tenant=active_tenant)
    ticket_counts = {
        'total': all_tenant_tickets.count(),
        'submitted': all_tenant_tickets.filter(status='SUBMITTED').count(),
        'in_progress': all_tenant_tickets.filter(status='IN_PROGRESS').count(),
        'internal_review': all_tenant_tickets.filter(status='INTERNAL_REVIEW').count(),
        'client_approval': all_tenant_tickets.filter(status='CLIENT_APPROVAL').count(),
        'done': all_tenant_tickets.filter(status='DONE').count(),
        'change_orders': all_tenant_tickets.filter(is_change_order=True).count(),
    }
    status_tabs = [
        ('', 'Semua', ticket_counts['total']),
        ('SUBMITTED', 'Submitted', ticket_counts['submitted']),
        ('IN_PROGRESS', 'In Progress', ticket_counts['in_progress']),
        ('INTERNAL_REVIEW', 'Review', ticket_counts['internal_review']),
        ('CLIENT_APPROVAL', 'Approval', ticket_counts['client_approval']),
        ('DONE', 'Done', ticket_counts['done']),
    ]

    # Data agen & workstation untuk Isometric Virtual Office Canvas (Claude-Office style)
    workstation_specs = [
        {
            'agent_id': 'agent-cs-ai',
            'division_code': 'CS_AI',
            'name': 'CS WA & AI',
            'role_title': 'AI Hybrid CS & RAG Specialist',
            'room': 'Office',
            'x': 33,
            'y': 59,
            'home_gx': 2.6,
            'home_gy': 5.2,
            'shirt_color': '#10B981',
            'hair_color': '#1E293B',
            'icon': 'bot',
        },
        {
            'agent_id': 'agent-media',
            'division_code': 'MEDIA_CONTENT',
            'name': 'Media & Konten',
            'role_title': 'Creative Poster & Reels Producer',
            'room': 'Office',
            'x': 43,
            'y': 37,
            'home_gx': 2.5,
            'home_gy': 2.2,
            'shirt_color': '#3B82F6',
            'hair_color': '#78350F',
            'icon': 'film',
        },
        {
            'agent_id': 'agent-workflow',
            'division_code': 'WORKFLOW_AUTO',
            'name': 'Workflow n8n',
            'role_title': 'n8n & CRM Automation Engineer',
            'room': 'Server',
            'x': 45,
            'y': 50,
            'home_gx': 4.1,
            'home_gy': 3.7,
            'shirt_color': '#F59E0B',
            'hair_color': '#312E81',
            'icon': 'workflow',
        },
        {
            'agent_id': 'agent-web-seo',
            'division_code': 'WEB_SEO',
            'name': 'Web & SEO',
            'role_title': 'Full-Stack Web & SEO Architect',
            'room': 'Office',
            'x': 60,
            'y': 63,
            'home_gx': 5.8,
            'home_gy': 4.8,
            'shirt_color': '#8B5CF6',
            'hair_color': '#1C1917',
            'icon': 'globe',
        },
    ]

    office_agents = []
    agents_payload = []
    for spec in workstation_specs:
        div_tickets = all_tenant_tickets.filter(division=spec['division_code'])
        total_div = div_tickets.count()
        done_div = div_tickets.filter(status='DONE').count()
        pending_tickets = div_tickets.exclude(status='DONE')
        pending_div = pending_tickets.count()
        approval_div = div_tickets.filter(status__in=['CLIENT_APPROVAL', 'INTERNAL_REVIEW']).count()
        next_ticket = pending_tickets.first() or div_tickets.first()

        if approval_div > 0:
            state = 'READY'
        elif pending_div > 0:
            state = 'WORKING'
        else:
            state = 'IDLE'

        office_agents.append({
            **spec,
            'total_count': total_div,
            'done_count': done_div,
            'pending_count': pending_div,
            'approval_count': approval_div,
            'state': state,
            'next_ticket': next_ticket,
        })
        agents_payload.append({
            **spec,
            'total_count': total_div,
            'done_count': done_div,
            'pending_count': pending_div,
            'approval_count': approval_div,
            'state': state,
            'next_ticket_id': next_ticket.id if next_ticket else None,
            'next_ticket_number': next_ticket.ticket_number if next_ticket else '',
            'next_ticket_title': next_ticket.title if next_ticket else 'Standby menunggu instruksi baru',
            'next_ticket_status': next_ticket.get_status_display() if next_ticket else 'Idle',
        })

    tickets_payload = [
        {
            'id': t.id,
            'ticket_number': t.ticket_number,
            'division': t.division,
            'division_short': t.division_short,
            'title': t.title,
            'status': t.status,
            'status_display': t.get_status_display(),
            'status_progress_percent': t.status_progress_percent,
            'priority': t.priority,
            'quota_category': t.quota_category,
            'revision_count': t.revision_count,
            'max_allowed_revisions': t.max_allowed_revisions,
            'is_change_order': t.is_change_order,
        }
        for t in all_tenant_tickets
    ]

    office_state_json = json.dumps({
        'tenant_name': active_tenant.company_name,
        'spoc_name': active_tenant.spoc_name,
        'is_onboarding_completed': active_tenant.is_onboarding_completed,
        'brand_voice': active_tenant.brand_voice,
        'target_audience': active_tenant.target_audience,
        'marketing_strategy': active_tenant.marketing_strategy,
        'content_guidelines': active_tenant.content_guidelines,
        'counts': ticket_counts,
        'agents': agents_payload,
        'tickets': tickets_payload,
    })

    owner_command_items = [
        {'type': 'Aksi Cepat', 'title': 'Buat Brief Instruksi Baru', 'subtitle': 'Kirim tugas baru ke tim SPOC & AI', 'action': 'open_brief'},
        {'type': 'Aksi Cepat', 'title': 'Edit Panduan & DNA Bisnis', 'subtitle': 'Perbarui strategi marketing & aturan konten', 'action': 'open_config'},
        {'type': 'Halaman', 'title': 'Prospek & Chat WA', 'subtitle': f"{wa_leads_summary['total']} prospek · {wa_leads_summary['perlu_di_up']} perlu di-up", 'url': f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}'},
        {'type': 'Halaman', 'title': 'AI Feed Studio (3x3)', 'subtitle': 'Desain & edit feed Instagram WYSIWYG', 'url': f'/dashboard/feed-studio/?tenant={active_tenant.slug}'},
        {'type': 'Halaman', 'title': 'Performa & Riset (Socify + AdSpy)', 'subtitle': 'Analitik konten, content plan & kompetitor', 'url': f'/dashboard/socify/?tenant={active_tenant.slug}'},
        {'type': 'Tab', 'title': 'Laporan & Dokumen PDF', 'subtitle': 'Performa mingguan, TCO, & unduh invoice', 'tab': 'reports'},
    ]
    for t in all_tenant_tickets[:25]:
        owner_command_items.append({
            'type': 'Tiket',
            'title': f'{t.ticket_number} · {t.title}',
            'subtitle': f'{t.division_short} · {t.get_status_display()}',
            'ticket_id': t.id,
        })
    for l in wa_leads_qs.order_by('-updated_at', '-id')[:15]:
        owner_command_items.append({
            'type': 'Prospek WA',
            'title': f'{l.display_name or "Prospek WA"} ({l.phone_number})',
            'subtitle': f'{l.get_funnel_status_display()} · {l.get_handoff_status_display()}',
            'url': f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}&q={l.phone_number}',
        })
    for r in reports[:10]:
        owner_command_items.append({
            'type': 'Laporan',
            'title': r.title,
            'subtitle': f'{r.report_type_short} · {r.document_number}',
            'tab': 'reports',
        })
    for kb in knowledge_chunks[:15]:
        owner_command_items.append({
            'type': 'Knowledge Base',
            'title': kb.question_pattern,
            'subtitle': kb.category,
            'tab': 'dna',
        })

    context = {
        'active_tenant': active_tenant,
        'accessible_tenants': accessible_tenants,
        'is_internal': is_internal,
        'user_role': get_user_role(request.user),
        'active_tab': active_tab,
        'quota': quota,
        'tickets': tickets_qs,
        'ticket_counts': ticket_counts,
        'active_tasks_count': ticket_counts['total'] - ticket_counts['done'],
        'wa_leads_summary': wa_leads_summary,
        'recent_wa_leads': recent_wa_leads,
        'owner_command_items': owner_command_items,
        'office_agents': office_agents,
        'office_state_json': office_state_json,
        'status_tabs': status_tabs,
        'division_filter': division_filter,
        'status_filter': status_filter,
        'weekly_report': weekly_report,
        'monthly_report': monthly_report,
        'invoice_report': invoice_report,
        'reports': reports,
        'knowledge_chunks': knowledge_chunks,
        'recent_leads': recent_leads,
        'division_choices': InstructionTicket.DIVISION_CHOICES,
        'quota_category_choices': InstructionTicket.QUOTA_CATEGORY_CHOICES,
        'priority_choices': InstructionTicket.PRIORITY_CHOICES,
        'status_choices': InstructionTicket.STATUS_CHOICES,
    }
    context.update(build_omnichannel_dashboard_context(request, active_tenant))
    return render(request, 'portal/dashboard.html', context)


@login_required(login_url='/login/')
@require_POST
def create_ticket_view(request):
    """
    Modul 3: Single Intake Point ("Command Center / New Brief Ticket").
    Menerima instruksi dari Owner untuk 4 Divisi Target dan meneruskannya ke SPOC Fitri Nur Andriyani.
    """
    active_tenant, _, _ = _resolve_active_tenant(request)
    division = request.POST.get('division', 'MEDIA_CONTENT')
    quota_category = request.POST.get('quota_category', 'AUTO')
    title = request.POST.get('title', '').strip()
    description = request.POST.get('description', '').strip()
    priority = request.POST.get('priority', 'NORMAL')
    attachment_reference_name = request.POST.get('attachment_reference_name', '').strip()
    attachment_file = request.FILES.get('attachment')

    if not title or not description:
        messages.error(request, 'Judul dan deskripsi brief wajib diisi.')
        return redirect(f"/dashboard/?tenant={active_tenant.slug}#tickets")

    ticket = InstructionTicket(
        tenant=active_tenant,
        created_by=request.user,
        assigned_spoc=f"{active_tenant.spoc_name} (SPOC MDT)",
        division=division,
        title=title,
        description=description,
        priority=priority,
        status='SUBMITTED',
    )

    if attachment_file:
        ticket.attachment = attachment_file
        if not attachment_reference_name:
            attachment_reference_name = attachment_file.name
    ticket.attachment_reference_name = attachment_reference_name

    if quota_category == 'AUTO' or not quota_category:
        ticket.quota_category = ticket.infer_default_quota_category()
    else:
        ticket.quota_category = quota_category

    ticket.save()

    messages.success(request, f"Tiket {ticket.ticket_number} terkirim ke {ticket.division_short}.")
    return redirect(f"/dashboard/?tenant={active_tenant.slug}#ticket-{ticket.id}")


@login_required(login_url='/login/')
@require_POST
def transition_ticket_status_view(request, ticket_id: int):
    """
    Mengubah status InstructionTicket (Submitted -> In Progress -> Internal Review -> Client Approval -> Done).
    Saat status mencapai DONE, model otomatis memotong kuota UsageQuota tenant sebanyak 1 slot.
    """
    ticket = get_object_or_404(InstructionTicket, pk=ticket_id)
    active_tenant, _, is_internal = _resolve_active_tenant(request)

    if not is_internal and ticket.tenant_id != active_tenant.id:
        messages.error(request, 'Akses ditolak: Anda hanya dapat mengelola tiket milik tenant Anda sendiri.')
        return redirect('portal:dashboard')

    new_status = request.POST.get('status', '').strip()
    valid_statuses = dict(InstructionTicket.STATUS_CHOICES).keys()
    if new_status not in valid_statuses:
        messages.error(request, 'Status tiket tidak valid.')
        return redirect(f"/dashboard/?tenant={ticket.tenant.slug}#ticket-{ticket.id}")

    was_deducted = ticket.quota_deducted
    ticket.status = new_status
    ticket.save()

    if new_status == 'DONE' and not was_deducted and ticket.quota_deducted:
        messages.success(request, f"{ticket.ticket_number} selesai. Kuota {ticket.get_quota_category_display()} berkurang 1 slot.")
    else:
        messages.info(request, f"Status {ticket.ticket_number}: {ticket.get_status_display()}.")
    return redirect(f"/dashboard/?tenant={ticket.tenant.slug}#ticket-{ticket.id}")


@login_required(login_url='/login/')
@require_POST
def request_ticket_revision_view(request, ticket_id: int):
    """
    Mencatat permintaan revisi pada InstructionTicket.
    Menerapkan aturan SOP PT MDT: Maksimal 2x Revisi Minor per item.
    Jika revisi ke-3+, otomatis memberi indikator Change Order.
    """
    ticket = get_object_or_404(InstructionTicket, pk=ticket_id)
    active_tenant, _, is_internal = _resolve_active_tenant(request)

    if not is_internal and ticket.tenant_id != active_tenant.id:
        messages.error(request, 'Akses ditolak.')
        return redirect('portal:dashboard')

    notes = request.POST.get('revision_notes', '').strip()
    if not notes:
        notes = 'Penyesuaian minor copywriting & tata letak visual sesuai catatan review Owner.'

    next_rev_num = ticket.revisions.count() + 1
    is_over_sop = next_rev_num > ticket.max_allowed_revisions

    RevisionLog.objects.create(
        ticket=ticket,
        requested_by=request.user,
        revision_number=next_rev_num,
        notes=notes,
        triggered_change_order=is_over_sop,
    )

    if is_over_sop:
        messages.warning(request, f"Revisi ke-{next_rev_num} pada {ticket.ticket_number} tercatat sebagai Change Order (maks. {ticket.max_allowed_revisions}x).")
    else:
        messages.info(request, f"Revisi {next_rev_num}/{ticket.max_allowed_revisions} untuk {ticket.ticket_number} terkirim.")
    return redirect(f"/dashboard/?tenant={ticket.tenant.slug}#ticket-{ticket.id}")


@login_required(login_url='/login/')
@require_POST
def update_business_config_view(request):
    """
    Menyimpan Konfigurasi Profil Bisnis, Strategi Marketing, & Panduan Konten (Brand DNA) dari Owner.
    Data ini menjadi pegangan permanen (Shared Memory) bagi SPOC dan seluruh karyawan/agen AI
    untuk setiap penugasan berikutnya, serta tersinkron otomatis ke Knowledge Base RAG.
    """
    active_tenant, _, _ = _resolve_active_tenant(request)

    company_name = request.POST.get('company_name', '').strip()
    industry_type = request.POST.get('industry_type', '').strip()
    business_description = request.POST.get('business_description', '').strip()
    target_audience = request.POST.get('target_audience', '').strip()
    brand_voice = request.POST.get('brand_voice', '').strip()
    marketing_strategy = request.POST.get('marketing_strategy', '').strip()
    content_guidelines = request.POST.get('content_guidelines', '').strip()
    visual_identity_notes = request.POST.get('visual_identity_notes', '').strip()
    next_action = request.POST.get('next_action', 'save_only').strip()

    if not business_description or not marketing_strategy or not content_guidelines:
        messages.error(request, 'Mohon lengkapi Pengenalan Bisnis, Strategi Marketing, dan Panduan Konten.')
        return redirect(f"/dashboard/?tenant={active_tenant.slug}&open_config=1")

    if company_name:
        active_tenant.company_name = company_name
    if industry_type:
        active_tenant.industry_type = industry_type

    active_tenant.business_description = business_description
    active_tenant.target_audience = target_audience
    active_tenant.brand_voice = brand_voice or 'Profesional, Edukatif & Empatik'
    active_tenant.marketing_strategy = marketing_strategy
    active_tenant.content_guidelines = content_guidelines
    active_tenant.visual_identity_notes = visual_identity_notes
    active_tenant.is_onboarding_completed = True
    active_tenant.onboarding_updated_at = timezone.now()
    active_tenant.save()

    # Sinkronkan otomatis ke Knowledge Base Vector Store agar AI & Karyawan selalu mengacu pada DNA terbaru
    KnowledgeBaseEmbedding.objects.update_or_create(
        tenant=active_tenant,
        category='Brand & Marketing DNA (Owner)',
        question_pattern='Panduan Profil Bisnis, Strategi Marketing & Standar Konten Wajib Owner',
        defaults={
            'approved_answer': (
                f"Profil Bisnis: {business_description} | Target Audiens: {target_audience} | "
                f"Tone of Voice: {active_tenant.brand_voice} | Strategi Marketing: {marketing_strategy} | "
                f"Panduan Konten: {content_guidelines} | Visual: {visual_identity_notes}"
            ),
            'is_synced_to_flowise': True,
        },
    )

    if next_action == 'open_brief':
        messages.success(
            request,
            f"Konfigurasi Bisnis & Panduan Konten {active_tenant.company_name} tersimpan sebagai pegangan seluruh tim. Silakan buat penugasan Anda."
        )
        return redirect(f"/dashboard/?tenant={active_tenant.slug}&open_brief=1#virtual-office")

    messages.success(
        request,
        f"Konfigurasi Profil Bisnis & Panduan Marketing/Konten {active_tenant.company_name} berhasil diperbarui untuk seluruh karyawan & agen AI."
    )
    return redirect(f"/dashboard/?tenant={active_tenant.slug}#business-dna")


@login_required(login_url='/login/')
@require_POST
def update_batch_calendar_view(request):
    """
    Mengubah status Kalender Batch Approval Bulanan (Approved / In-Review / Pending).
    """
    active_tenant, _, _ = _resolve_active_tenant(request)
    new_calendar_status = request.POST.get('batch_calendar_status', 'APPROVED')
    if new_calendar_status in dict(Tenant.BATCH_CALENDAR_CHOICES):
        active_tenant.batch_calendar_status = new_calendar_status
        active_tenant.save()
        messages.success(
            request,
            f"Status Kalender Batch Approval Bulanan ({active_tenant.batch_calendar_month}) "
            f"diperbarui menjadi: {active_tenant.get_batch_calendar_status_display()}."
        )
    return redirect(f"/dashboard/?tenant={active_tenant.slug}")


@login_required(login_url='/login/')
@block_if_production
@require_POST
def reset_demo_tickets_view(request):
    """
    Mengembalikan status tiket & kuota demo ke kondisi awal (4 aktif / 1 selesai)
    agar Owner dapat menguji kembali simulasi penyelesaian tugas & efek suara.
    Diblokir di PRODUCTION karena menghapus seluruh tenant (termasuk data produksi).
    """
    Tenant.objects.all().delete()
    ensure_seed_data_guarded()
    messages.success(request, 'Simulasi tiket & kuota berhasil di-reset ke kondisi awal (4 tugas aktif).')
    return redirect('portal:dashboard')


@login_required(login_url='/login/')
def download_report_document_view(request, report_id: int):
    """
    Menampilkan & Mengunduh (Print-to-PDF Ready) Laporan Resmi / Executive Summary / Invoice & Factsheet PT MDT.
    """
    ensure_seed_data_guarded()
    report = get_object_or_404(ReportDocument, pk=report_id)
    active_tenant, _, is_internal = _resolve_active_tenant(request)

    if not is_internal and report.tenant_id != active_tenant.id:
        messages.error(request, 'Anda tidak memiliki akses ke dokumen tenant lain.')
        return redirect('portal:dashboard')

    quota = report.tenant.current_quota
    return render(
        request,
        'portal/report_print.html',
        {
            'report': report,
            'tenant': report.tenant,
            'quota': quota,
        },
    )


# ==============================================================================
# 4. CLEAN REST API ENDPOINTS (DRF - Siap Integrasi React/Next.js / HTMX)
# ==============================================================================

class PackageListAPIView(generics.ListAPIView):
    """GET /api/v1/packages/ — Daftar Paket Penawaran & Retainer PT MDT"""
    permission_classes = [AllowAny]
    serializer_class = SubscriptionPackageSerializer

    def get_queryset(self):
        ensure_seed_data_guarded()
        return SubscriptionPackage.objects.all().order_by('sort_order')


class TenantListAPIView(generics.ListAPIView):
    """GET /api/v1/tenants/ — Daftar Tenant sesuai otorisasi Role"""
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]
    serializer_class = TenantSerializer

    def get_queryset(self):
        ensure_seed_data_guarded()
        if is_internal_mdt_user(self.request.user):
            return Tenant.objects.select_related('package').all()
        profile = getattr(self.request.user, 'profile', None)
        if profile and profile.tenant:
            return Tenant.objects.filter(id=profile.tenant_id)
        return Tenant.objects.none()


class UsageQuotaAPIView(generics.ListAPIView):
    """GET /api/v1/quotas/ — Data Real-Time Kuota & SLA CS WA AI"""
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]
    serializer_class = UsageQuotaSerializer

    def get_queryset(self):
        ensure_seed_data_guarded()
        if is_internal_mdt_user(self.request.user):
            tenant_slug = self.request.query_params.get('tenant')
            qs = UsageQuota.objects.select_related('tenant').all()
            if tenant_slug:
                qs = qs.filter(tenant__slug=tenant_slug)
            return qs
        profile = getattr(self.request.user, 'profile', None)
        if profile and profile.tenant:
            return UsageQuota.objects.filter(tenant=profile.tenant)
        return UsageQuota.objects.none()


class InstructionTicketListCreateAPIView(generics.ListCreateAPIView):
    """
    GET & POST /api/v1/tickets/
    Single Intake Point API untuk membuat & memantau InstructionTicket.
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]
    serializer_class = InstructionTicketSerializer

    def get_queryset(self):
        ensure_seed_data_guarded()
        if is_internal_mdt_user(self.request.user):
            tenant_slug = self.request.query_params.get('tenant')
            qs = InstructionTicket.objects.select_related('tenant').prefetch_related('revisions').all()
            if tenant_slug:
                qs = qs.filter(tenant__slug=tenant_slug)
            return qs
        profile = getattr(self.request.user, 'profile', None)
        if profile and profile.tenant:
            return InstructionTicket.objects.filter(tenant=profile.tenant).prefetch_related('revisions')
        return InstructionTicket.objects.none()

    def perform_create(self, serializer):
        profile = getattr(self.request.user, 'profile', None)
        tenant = serializer.validated_data.get('tenant')
        if not is_internal_mdt_user(self.request.user) and profile and profile.tenant:
            tenant = profile.tenant
        serializer.save(created_by=self.request.user, tenant=tenant)


class InstructionTicketTransitionAPIView(APIView):
    """
    POST /api/v1/tickets/<pk>/transition/
    Mengubah status tiket & memicu otomatisasi pemotongan kuota saat status == 'DONE'.
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff, CanTransitionTicketStatus]

    def post(self, request, pk: int):
        ticket = get_object_or_404(InstructionTicket, pk=pk)
        self.check_object_permissions(request, ticket)

        new_status = request.data.get('status')
        if new_status not in dict(InstructionTicket.STATUS_CHOICES):
            return Response(
                {'error': 'Status tidak valid.', 'valid_choices': list(dict(InstructionTicket.STATUS_CHOICES).keys())},
                status=status.HTTP_400_BAD_REQUEST,
            )

        was_deducted = ticket.quota_deducted
        ticket.status = new_status
        ticket.save()

        return Response({
            'message': f'Status tiket {ticket.ticket_number} diubah menjadi {ticket.get_status_display()}.',
            'quota_auto_deducted_now': bool(new_status == 'DONE' and not was_deducted and ticket.quota_deducted),
            'ticket': InstructionTicketSerializer(ticket).data,
            'updated_quota': UsageQuotaSerializer(ticket.tenant.current_quota).data,
        })


class InstructionTicketRevisionAPIView(APIView):
    """
    POST /api/v1/tickets/<pk>/revision/
    Menambahkan revisi pada tiket dan mendeteksi otomatis Change Order jika > 2x revisi minor.
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]

    def post(self, request, pk: int):
        ticket = get_object_or_404(InstructionTicket, pk=pk)
        self.check_object_permissions(request, ticket)

        notes = request.data.get('notes', 'Revisi minor melalui API Portal.')
        next_num = ticket.revisions.count() + 1
        rev = RevisionLog.objects.create(
            ticket=ticket,
            requested_by=request.user,
            revision_number=next_num,
            notes=notes,
            triggered_change_order=(next_num > ticket.max_allowed_revisions),
        )
        ticket.refresh_from_db()
        return Response({
            'message': 'Revisi tercatat.',
            'is_change_order': ticket.is_change_order,
            'revision': RevisionLogSerializer(rev).data,
            'ticket': InstructionTicketSerializer(ticket).data,
        }, status=status.HTTP_201_CREATED)


class ReportDocumentListAPIView(generics.ListAPIView):
    """GET /api/v1/reports/ — Daftar Laporan Mingguan, Bulanan & Invoice TCO"""
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]
    serializer_class = ReportDocumentSerializer

    def get_queryset(self):
        ensure_seed_data_guarded()
        if is_internal_mdt_user(self.request.user):
            return ReportDocument.objects.select_related('tenant').all()
        profile = getattr(self.request.user, 'profile', None)
        if profile and profile.tenant:
            return ReportDocument.objects.filter(tenant=profile.tenant)
        return ReportDocument.objects.none()


class AuditLeadCreateAPIView(generics.CreateAPIView):
    """POST /api/v1/leads/ — Endpoint publik untuk form Free Audit CS WA & Paid Pilot"""
    permission_classes = [AllowAny]
    serializer_class = AuditLeadRequestSerializer
