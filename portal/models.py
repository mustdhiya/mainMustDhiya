import uuid
from decimal import Decimal
from django.conf import settings
from django.contrib.auth.models import User
from django.db import models, transaction
from django.utils import timezone


class SubscriptionPackage(models.Model):
    """
    Paket Retainer & Penawaran PT Mustdhiya Teknologi Indonesia (MDT).
    1. Paid Pilot 14-Hari (Rp 1.500.000 - Rp 2.500.000)
    2. Starter Package (Rp 5.500.000/bln + Setup Rp 3.500.000)
    3. Growth Package (Rp 11.500.000/bln + Setup Rp 6.500.000)
    4. Business Package (Rp 22.000.000/bln + Setup Rp 12.000.000)
    """
    PACKAGE_CHOICES = [
        ('PILOT', 'Paid Pilot 14-Hari'),
        ('STARTER', 'Starter Package'),
        ('GROWTH', 'Growth Package'),
        ('BUSINESS', 'Business Package'),
    ]

    code = models.CharField(max_length=20, choices=PACKAGE_CHOICES, unique=True)
    name = models.CharField(max_length=120)
    tagline = models.CharField(max_length=255)
    monthly_price = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    monthly_price_display = models.CharField(
        max_length=100,
        help_text="Contoh: Rp 5.500.000/bln atau Rp 1.500.000 - Rp 2.500.000 (14 Hari)",
    )
    setup_fee = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    setup_fee_display = models.CharField(max_length=100, default="Termasuk Pilot")
    estimated_internal_team_cost = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        default=14500000,
        help_text="Pembanding biaya tim internal (Rp 14 Jt - Rp 16,5 Jt/bln)",
    )
    poster_quota = models.PositiveIntegerField(default=20, help_text="Kuota Poster / Carousel per bulan")
    video_quota = models.PositiveIntegerField(default=8, help_text="Kuota Short Video / Reels per bulan")
    automation_quota = models.PositiveIntegerField(default=5, help_text="Kuota Web / Workflow Automation task per bulan")
    guaranteed_sla_minutes = models.FloatField(default=1.5, help_text="Target SLA Respon CS WA AI (menit)")
    max_minor_revisions = models.PositiveIntegerField(default=2, help_text="Batas SOP Revisi Minor per item")
    features_json = models.JSONField(default=list, blank=True)
    is_popular = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['sort_order']
        verbose_name = 'Subscription Package'
        verbose_name_plural = 'Subscription Packages'

    def __str__(self):
        return f"{self.name} ({self.monthly_price_display})"

    @property
    def tco_savings_percentage(self) -> int:
        if not self.estimated_internal_team_cost or self.estimated_internal_team_cost <= 0:
            return 45
        if self.monthly_price <= 0:
            return 60
        diff = self.estimated_internal_team_cost - self.monthly_price
        pct = int(round((diff / self.estimated_internal_team_cost) * 100))
        return max(pct, 25)


class Tenant(models.Model):
    """
    Akun Multi-Tenant terisolasi untuk setiap Klien/Owner yang terikat dengan Paket Retainer aktifnya.
    """
    BATCH_CALENDAR_CHOICES = [
        ('APPROVED', 'Approved'),
        ('IN_REVIEW', 'In-Review'),
        ('PENDING', 'Pending'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=150, unique=True)
    industry_type = models.CharField(max_length=100, default='Klinik Kesehatan & Kecantikan')
    nib_or_reg_number = models.CharField(max_length=60, blank=True, default='')
    whatsapp_business_number = models.CharField(max_length=30, default='+62 811-555-0199')
    package = models.ForeignKey(
        SubscriptionPackage,
        on_delete=models.PROTECT,
        related_name='tenants',
    )
    spoc_name = models.CharField(
        max_length=100,
        default='Fitri Nur Andriyani',
        help_text="Dedicated Account Manager / SPOC Internal PT MDT",
    )
    spoc_role = models.CharField(max_length=100, default='SPOC & Operations Lead PT MDT')
    batch_calendar_status = models.CharField(
        max_length=20,
        choices=BATCH_CALENDAR_CHOICES,
        default='APPROVED',
        help_text="Status Kalender Batch Approval Bulanan",
    )
    batch_calendar_month = models.CharField(max_length=40, default='November 2026')
    evolution_stage = models.PositiveSmallIntegerField(
        default=5,
        help_text="Tahap Evolusi MDT: 1=Serve, 2=Understand, 3=Systemize, 4=Automate, 5=AI Copilot RAG",
    )
    # Konfigurasi Profil Bisnis & Strategi Marketing/Konten (Pegangan Permanen Karyawan & Agen AI)
    business_description = models.TextField(
        blank=True,
        default='',
        help_text="Pengenalan bisnis, layanan/produk unggulan, dan Unique Selling Proposition (USP)",
    )
    target_audience = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text="Profil pelanggan ideal, demografi, dan pain point utama",
    )
    brand_voice = models.CharField(
        max_length=120,
        blank=True,
        default='Profesional, Edukatif & Empatik',
        help_text="Gaya bahasa & tone of voice komunikasi brand",
    )
    marketing_strategy = models.TextField(
        blank=True,
        default='',
        help_text="Strategi marketing, fokus promo, objektif kampanye, & arah CTA konversi",
    )
    content_guidelines = models.TextField(
        blank=True,
        default='',
        help_text="Arahan konten yang akan di-up (pilar Reels/Carousel, struktur hook, & batasan/Don'ts)",
    )
    visual_identity_notes = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text="Palet warna brand, mood desain, & referensi visual",
    )
    is_onboarding_completed = models.BooleanField(
        default=False,
        help_text="Status apakah Owner sudah mengonfirmasi konfigurasi bisnis sebelum membuat penugasan",
    )
    onboarding_updated_at = models.DateTimeField(null=True, blank=True)
    contract_start_date = models.DateField(default=timezone.now)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['company_name']

    def __str__(self):
        return f"{self.company_name} [{self.package.name}]"

    @property
    def current_quota(self):
        return self.quotas.filter(is_current=True).first() or self.quotas.first()

    @property
    def has_business_dna(self) -> bool:
        return bool(self.is_onboarding_completed and self.business_description.strip())


class UserProfile(models.Model):
    """
    Sistem Otorisasi Berbasis Role (RBAC):
    - OWNER: Owner/Client bisnis (terikat pada 1 Tenant terisolasi)
    - SPOC_ADMIN: Admin/SPOC Internal MDT (Fitri Nur Andriyani - akses lintas Tenant)
    - CREATIVE_LEAD: Kepala Divisi Media & Konten MDT
    - TECH_LEAD: Kepala Divisi Web, AI RAG & Workflow Automation MDT
    """
    ROLE_CHOICES = [
        ('OWNER', 'Owner / Client Bisnis'),
        ('SPOC_ADMIN', 'Admin / SPOC MDT'),
        ('CREATIVE_LEAD', 'Creative Lead MDT'),
        ('TECH_LEAD', 'Tech & AI Lead MDT'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='members',
        help_text="Kosongkan jika user adalah tim internal PT MDT yang mengelola semua tenant.",
    )
    role = models.CharField(max_length=25, choices=ROLE_CHOICES, default='OWNER')
    job_title = models.CharField(max_length=120, default='Business Owner')
    phone_whatsapp = models.CharField(max_length=30, blank=True, default='')

    def __str__(self):
        tenant_label = self.tenant.company_name if self.tenant else 'PT MDT Internal'
        return f"{self.user.get_full_name() or self.user.username} - {self.get_role_display()} ({tenant_label})"

    @property
    def is_internal_mdt(self) -> bool:
        return self.role in ('SPOC_ADMIN', 'CREATIVE_LEAD', 'TECH_LEAD') or self.user.is_staff


class UsageQuota(models.Model):
    """
    Modul 1: Monitoring Limitasi & Kuota Real-Time per Bulan untuk setiap Tenant.
    """
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='quotas')
    period_month = models.CharField(max_length=30, default='November 2026')
    is_current = models.BooleanField(default=True)

    # 1. Kuota Konten Poster / Carousel (Contoh: Sisa 12 dari 20 Slot Bulan Ini -> terpakai 8)
    poster_total = models.PositiveIntegerField(default=20)
    poster_used = models.PositiveIntegerField(default=8)

    # 2. Kuota Short Video / Reels (Contoh: Sisa 4 dari 8 Video Bulan Ini -> terpakai 4)
    video_total = models.PositiveIntegerField(default=8)
    video_used = models.PositiveIntegerField(default=4)

    # Kuota Web & Workflow Automation
    automation_total = models.PositiveIntegerField(default=6)
    automation_used = models.PositiveIntegerField(default=2)

    # 3. Status SLA & Bandwidth CS WA AI
    wa_response_avg_minutes = models.FloatField(
        default=1.2,
        help_text="Response Time Average dalam menit (Target < 1.5m / < 2m)",
    )
    wa_uptime_percent = models.FloatField(default=99.9)
    wa_monthly_chats_handled = models.PositiveIntegerField(default=1420)
    wa_ai_resolved_percent = models.FloatField(default=94.5)

    # 4. Tracker Revisi Minor (Aturan SOP: Maks 2x Revisi Minor per item)
    max_revisions_per_item = models.PositiveIntegerField(default=2)
    total_minor_revisions_used = models.PositiveIntegerField(default=3)
    change_order_count = models.PositiveIntegerField(
        default=0,
        help_text="Jumlah tiket yang melewati batas 2x revisi minor (Change Order)",
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_current', '-updated_at']
        verbose_name = 'Usage Quota'
        verbose_name_plural = 'Usage Quotas'

    def __str__(self):
        return f"Kuota {self.tenant.company_name} ({self.period_month})"

    @property
    def poster_remaining(self) -> int:
        return max(self.poster_total - self.poster_used, 0)

    @property
    def poster_usage_percent(self) -> int:
        if self.poster_total == 0:
            return 0
        return min(int(round((self.poster_used / self.poster_total) * 100)), 100)

    @property
    def poster_remaining_percent(self) -> int:
        if self.poster_total == 0:
            return 0
        return min(int(round((self.poster_remaining / self.poster_total) * 100)), 100)

    @property
    def video_remaining(self) -> int:
        return max(self.video_total - self.video_used, 0)

    @property
    def video_usage_percent(self) -> int:
        if self.video_total == 0:
            return 0
        return min(int(round((self.video_used / self.video_total) * 100)), 100)

    @property
    def video_remaining_percent(self) -> int:
        if self.video_total == 0:
            return 0
        return min(int(round((self.video_remaining / self.video_total) * 100)), 100)

    @property
    def automation_remaining(self) -> int:
        return max(self.automation_total - self.automation_used, 0)

    @property
    def automation_remaining_percent(self) -> int:
        if self.automation_total == 0:
            return 0
        return min(int(round((self.automation_remaining / self.automation_total) * 100)), 100)


class InstructionTicket(models.Model):
    """
    Modul 3: Single Intake Point ("Command Center / New Brief Ticket").
    Otomatis mengurangi kuota UsageQuota ketika status berubah menjadi DONE.
    """
    DIVISION_CHOICES = [
        ('CS_AI', '1. Divisi CS WhatsApp & AI Automation'),
        ('MEDIA_CONTENT', '2. Divisi Media & Konten'),
        ('WEB_SEO', '3. Divisi Web Application & SEO'),
        ('WORKFLOW_AUTO', '4. Divisi Workflow Automation'),
    ]

    QUOTA_CATEGORY_CHOICES = [
        ('POSTER', 'Slot Kuota Poster / Carousel'),
        ('VIDEO', 'Slot Kuota Short Video / Reels'),
        ('AUTOMATION', 'Slot Web / Workflow / AI Update'),
        ('NONE', 'Maintenance / FAQ Update (Tanpa Potong Slot Konten)'),
    ]

    PRIORITY_CHOICES = [
        ('NORMAL', 'Normal (Sesuai Batch SLA)'),
        ('URGENT', 'Urgent (Prioritas Eksekusi < 24 Jam)'),
    ]

    STATUS_CHOICES = [
        ('SUBMITTED', 'Submitted'),
        ('IN_PROGRESS', 'In Progress'),
        ('INTERNAL_REVIEW', 'Internal Review'),
        ('CLIENT_APPROVAL', 'Client Approval'),
        ('DONE', 'Done'),
    ]

    STATUS_ORDER = ['SUBMITTED', 'IN_PROGRESS', 'INTERNAL_REVIEW', 'CLIENT_APPROVAL', 'DONE']

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='tickets')
    ticket_number = models.CharField(max_length=30, unique=True, blank=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='submitted_tickets',
    )
    assigned_spoc = models.CharField(max_length=100, default='Fitri Nur Andriyani (SPOC MDT)')
    division = models.CharField(max_length=30, choices=DIVISION_CHOICES, default='MEDIA_CONTENT')
    quota_category = models.CharField(
        max_length=20,
        choices=QUOTA_CATEGORY_CHOICES,
        default='POSTER',
        help_text="Menentukan jenis kuota yang otomatis dipotong saat tiket berstatus Done.",
    )
    title = models.CharField(max_length=200)
    description = models.TextField()
    attachment = models.FileField(upload_to='brief_attachments/%Y/%m/', null=True, blank=True)
    attachment_reference_name = models.CharField(
        max_length=180,
        blank=True,
        default='',
        help_text="Nama file referensi atau link aset",
    )
    priority = models.CharField(max_length=15, choices=PRIORITY_CHOICES, default='NORMAL')
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default='SUBMITTED')

    # Revision & SOP Guardrail
    revision_count = models.PositiveIntegerField(default=0)
    max_allowed_revisions = models.PositiveIntegerField(default=2)
    is_change_order = models.BooleanField(
        default=False,
        help_text="True jika revisi melebihi batas SOP Maksimal 2x Revisi Minor",
    )

    # Idempotent flag agar pengurangan kuota hanya dieksekusi 1 kali saat Status = DONE
    quota_deducted = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Instruction Ticket'
        verbose_name_plural = 'Instruction Tickets'

    def __str__(self):
        return f"[{self.ticket_number}] {self.title} ({self.get_status_display()})"

    DIVISION_SHORT = {
        'CS_AI': 'CS WA & AI',
        'MEDIA_CONTENT': 'Media & Konten',
        'WEB_SEO': 'Web & SEO',
        'WORKFLOW_AUTO': 'Workflow',
    }

    @property
    def division_short(self) -> str:
        return self.DIVISION_SHORT.get(self.division, self.get_division_display())

    @property
    def status_step_index(self) -> int:
        try:
            return self.STATUS_ORDER.index(self.status) + 1
        except ValueError:
            return 1

    @property
    def status_progress_percent(self) -> int:
        mapping = {
            'SUBMITTED': 20,
            'IN_PROGRESS': 45,
            'INTERNAL_REVIEW': 70,
            'CLIENT_APPROVAL': 90,
            'DONE': 100,
        }
        return mapping.get(self.status, 20)

    def infer_default_quota_category(self) -> str:
        if self.division == 'MEDIA_CONTENT':
            lowered = f"{self.title} {self.description}".lower()
            if any(k in lowered for k in ['video', 'reel', 'reels', 'tiktok', 'shorts', 'clip']):
                return 'VIDEO'
            return 'POSTER'
        if self.division in ('WEB_SEO', 'WORKFLOW_AUTO'):
            return 'AUTOMATION'
        return 'NONE'

    def save(self, *args, **kwargs):
        if not self.ticket_number:
            timestamp_part = timezone.now().strftime('%y%m')
            random_part = uuid.uuid4().hex[:4].upper()
            self.ticket_number = f"MDT-{timestamp_part}-{random_part}"

        if self.revision_count > self.max_allowed_revisions:
            self.is_change_order = True

        # Check if transitioning to DONE and quota has not been deducted yet
        should_deduct = (self.status == 'DONE' and not self.quota_deducted)
        if self.status == 'DONE' and not self.completed_at:
            self.completed_at = timezone.now()

        with transaction.atomic():
            if should_deduct:
                quota = self.tenant.current_quota
                if quota:
                    if self.quota_category == 'POSTER' and quota.poster_used < quota.poster_total:
                        quota.poster_used += 1
                    elif self.quota_category == 'VIDEO' and quota.video_used < quota.video_total:
                        quota.video_used += 1
                    elif self.quota_category == 'AUTOMATION' and quota.automation_used < quota.automation_total:
                        quota.automation_used += 1
                    quota.save()
                self.quota_deducted = True

            super().save(*args, **kwargs)


class RevisionLog(models.Model):
    """
    Catatan histori revisi untuk setiap InstructionTicket.
    Memantau aturan SOP: Maksimal 2x Revisi Minor per item.
    Revisi ke-3+ otomatis ditandai sebagai Change Order.
    """
    ticket = models.ForeignKey(InstructionTicket, on_delete=models.CASCADE, related_name='revisions')
    requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    revision_number = models.PositiveIntegerField(default=1)
    notes = models.TextField()
    triggered_change_order = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['revision_number', 'created_at']

    def __str__(self):
        co_flag = " [CHANGE ORDER]" if self.triggered_change_order else ""
        return f"Revisi #{self.revision_number} - {self.ticket.ticket_number}{co_flag}"


class ReportDocument(models.Model):
    """
    Modul 2: Laporan Mingguan (Weekly Performance), Laporan Bulanan (Monthly Executive Summary),
    dan Invoice / Factsheet Resmi PT MDT.
    """
    REPORT_TYPE_CHOICES = [
        ('WEEKLY', 'Weekly Performance Report'),
        ('MONTHLY', 'Monthly Executive Summary & TCO Analysis'),
        ('INVOICE', 'Official Retainer Invoice & Factsheet PT MDT'),
    ]

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='reports')
    report_type = models.CharField(max_length=20, choices=REPORT_TYPE_CHOICES, default='WEEKLY')
    title = models.CharField(max_length=200)
    period_label = models.CharField(max_length=80, default='Minggu ke-1 November 2026')
    document_number = models.CharField(max_length=60, default='INV/MDT/2026/XI/001')

    # Metrik Weekly & Monthly
    wa_chats_total = models.PositiveIntegerField(default=385)
    sales_conversions_count = models.PositiveIntegerField(default=64)
    conversion_rate_percent = models.FloatField(default=16.6)
    published_contents_count = models.PositiveIntegerField(default=7)
    traffic_growth_percent = models.FloatField(default=38.4)

    # TCO Savings vs Gaji Tim Internal (Rp 14 Juta - Rp 16.5 Juta)
    internal_team_estimated_cost = models.DecimalField(max_digits=12, decimal_places=0, default=15500000)
    mdt_retainer_cost = models.DecimalField(max_digits=12, decimal_places=0, default=5500000)
    tco_savings_amount = models.DecimalField(max_digits=12, decimal_places=0, default=10000000)
    tco_savings_percent = models.FloatField(default=64.5)

    executive_summary = models.TextField(blank=True, default='')
    next_month_strategy = models.TextField(blank=True, default='')
    highlights_json = models.JSONField(default=list, blank=True)
    published_at = models.DateField(default=timezone.now)

    class Meta:
        ordering = ['-published_at', '-id']

    def __str__(self):
        return f"{self.get_report_type_display()} - {self.tenant.company_name} ({self.period_label})"

    @property
    def report_type_short(self) -> str:
        return {'WEEKLY': 'Mingguan', 'MONTHLY': 'Bulanan', 'INVOICE': 'Invoice'}.get(self.report_type, self.report_type)


class KnowledgeBaseEmbedding(models.Model):
    """
    Representasi Knowledge Base Modular untuk AI Copilot RAG 24/7 (n8n + Flowise + PostgreSQL pgvector).
    Menyimpan topik SOP/FAQ klinik/bisnis beserta metadata vector embedding (1536-dim compatible).
    """
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='knowledge_chunks')
    category = models.CharField(max_length=80, default='SOP Layanan & Harga')
    question_pattern = models.CharField(max_length=255)
    approved_answer = models.TextField()
    embedding_model = models.CharField(max_length=80, default='text-embedding-3-small (pgvector 1536d)')
    vector_preview = models.JSONField(
        default=list,
        blank=True,
        help_text="Preview dimensi awal vektor embedding untuk kompatibilitas PostgreSQL pgvector & SQLite",
    )
    is_synced_to_flowise = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"[{self.tenant.company_name}] {self.question_pattern}"


class AuditLeadRequest(models.Model):
    """
    Menyimpan permintaan dari CTA Utama Landing Page:
    - [Coba Paid Pilot 14-Hari]
    - [Klaim Free Audit CS WA] (Mystery Shopping CS Audit Report 1-Halaman)
    """
    REQUEST_TYPE_CHOICES = [
        ('FREE_AUDIT', 'Klaim Free Mystery Shopping Audit CS WA (1-Halaman)'),
        ('PAID_PILOT', 'Daftar Paid Pilot 14-Hari (Rp 1,5 Jt - Rp 2,5 Jt)'),
        ('RETAINER_CONSULT', 'Konsultasi Paket Retainer DDaaS'),
    ]

    request_type = models.CharField(max_length=25, choices=REQUEST_TYPE_CHOICES, default='FREE_AUDIT')
    owner_name = models.CharField(max_length=120)
    business_name = models.CharField(max_length=150)
    industry = models.CharField(max_length=100, default='Klinik / Growing SMB')
    whatsapp_number = models.CharField(max_length=35)
    target_cs_whatsapp = models.CharField(
        max_length=35,
        blank=True,
        default='',
        help_text="Nomor WA Admin/CS bisnis yang ingin di-audit kecepatan responnya pada jam sibuk/malam",
    )
    selected_package_code = models.CharField(max_length=30, blank=True, default='PILOT')
    ctv_keyword = models.CharField(
        max_length=30,
        blank=True,
        default='AUDIT',
        help_text="Keyword CTV: SYSTEM, SOLUSI, PARTNER, AUDIT, HEMAT, CHECK, AIDA",
    )
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.business_name} ({self.owner_name}) - {self.get_request_type_display()}"

    @property
    def request_type_short(self) -> str:
        return {'FREE_AUDIT': 'Free Audit', 'PAID_PILOT': 'Paid Pilot', 'RETAINER_CONSULT': 'Retainer'}.get(self.request_type, self.request_type)


OMNICHANNEL_CHANNEL_CHOICES = [
    ('WHATSAPP', 'WhatsApp'),
    ('TELEGRAM', 'Telegram'),
    ('INSTAGRAM', 'Instagram'),
    ('SHOPEE', 'Shopee'),
    ('TOKOPEDIA', 'Tokopedia'),
    ('TIKTOK', 'TikTok'),
]

AUTO_REPLY_MODE_CHOICES = [
    ('AI_AUTO', 'AI Auto-Reply 24/7'),
    ('HYBRID_DRAFT', 'Hybrid AI + SPOC Review'),
    ('HUMAN_ONLY', 'Human Admin Only'),
]

SESSION_STATUS_CHOICES = [
    ('ONGOING', 'Sedang Berlangsung'),
    ('COMPLETED', 'Sudah Berlangsung'),
]


class OmnichannelCSConfig(models.Model):
    """
    Konfigurasi AI Customer Service per-tenant dan per-channel across 6 platform:
    WhatsApp, Telegram, Instagram, Shopee, Tokopedia, dan TikTok.
    Dapat dijalankan lokal (simulasi/webhook) tanpa memerlukan API key eksternal aktif.
    """
    CHANNEL_CHOICES = OMNICHANNEL_CHANNEL_CHOICES
    AUTO_REPLY_MODE_CHOICES = AUTO_REPLY_MODE_CHOICES
    CHANNEL_ORDER = ['WHATSAPP', 'TELEGRAM', 'INSTAGRAM', 'SHOPEE', 'TOKOPEDIA', 'TIKTOK']

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='omnichannel_configs',
    )
    channel = models.CharField(max_length=20, choices=OMNICHANNEL_CHANNEL_CHOICES)
    is_enabled = models.BooleanField(default=True)
    auto_reply_mode = models.CharField(
        max_length=20,
        choices=AUTO_REPLY_MODE_CHOICES,
        default='AI_AUTO',
    )
    channel_identifier = models.CharField(
        max_length=120,
        blank=True,
        default='',
        help_text="Nomor WA Business, username bot Telegram, handle IG/TikTok, atau nama toko Shopee/Tokopedia",
    )
    ai_persona_prompt = models.TextField(
        blank=True,
        default='',
        help_text="Instruksi persona & gaya jawaban AI khusus channel ini",
    )
    use_business_dna = models.BooleanField(
        default=True,
        help_text="Gunakan otomatis Brand & Marketing DNA tenant sebagai konteks jawaban AI",
    )
    greeting_message = models.TextField(blank=True, default='')
    fallback_message = models.TextField(blank=True, default='')
    follow_up_keywords = models.CharField(
        max_length=255,
        blank=True,
        default='harga,promo,booking,daftar,cicilan,konsultasi,komplain,refund',
        help_text="Kata kunci pemicu otomatis indikator Perlu Di-Up (pisahkan dengan koma)",
    )
    escalation_target = models.CharField(
        max_length=120,
        blank=True,
        default='Fitri Nur Andriyani (SPOC MDT)',
    )
    sla_target_minutes = models.FloatField(default=1.5)
    webhook_secret = models.CharField(
        max_length=120,
        blank=True,
        default='',
        help_text="Opsional: token rahasia khusus channel ini untuk validasi webhook n8n",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['tenant', 'channel']
        verbose_name = 'Omnichannel CS Config'
        verbose_name_plural = 'Omnichannel CS Configs'
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'channel'],
                name='uniq_omnichannel_cfg_tenant_channel',
            ),
        ]

    def __str__(self):
        state = 'Aktif' if self.is_enabled else 'Nonaktif'
        return f"[{self.tenant.company_name}] {self.get_channel_display()} ({state})"

    @property
    def is_local_ready(self) -> bool:
        return bool(self.is_enabled)

    @property
    def follow_up_keywords_list(self) -> list[str]:
        return [kw.strip().lower() for kw in (self.follow_up_keywords or '').split(',') if kw.strip()]


class OmnichannelChatSession(models.Model):
    """
    Audit log sesi percakapan Omnichannel AI CS (Sedang Berlangsung / Sudah Berlangsung)
    beserta indikator Perlu Di-Up (needs_follow_up) dan transkrip percakapan.
    """
    CHANNEL_CHOICES = OMNICHANNEL_CHANNEL_CHOICES
    STATUS_CHOICES = SESSION_STATUS_CHOICES
    SOURCE_CHOICES = [
        ('SIMULATION', 'Simulasi Lokal'),
        ('WEBHOOK', 'Webhook n8n'),
        ('MANUAL', 'Input Manual Admin'),
    ]

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='omnichannel_sessions',
    )
    config = models.ForeignKey(
        OmnichannelCSConfig,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sessions',
    )
    channel = models.CharField(max_length=20, choices=OMNICHANNEL_CHANNEL_CHOICES)
    external_session_id = models.CharField(
        max_length=120,
        blank=True,
        help_text="ID unik sesi chat dari platform/n8n atau simulasi lokal",
    )
    customer_name = models.CharField(max_length=120, default='Pelanggan')
    customer_handle = models.CharField(
        max_length=120,
        blank=True,
        default='',
        help_text="Nomor WA, @username Telegram/IG/TikTok, atau ID buyer Shopee/Tokopedia",
    )
    status = models.CharField(
        max_length=20,
        choices=SESSION_STATUS_CHOICES,
        default='ONGOING',
    )
    needs_follow_up = models.BooleanField(
        default=False,
        help_text="Tandai True jika sesi berstatus Perlu Di-Up oleh Admin/SPOC",
    )
    follow_up_resolved = models.BooleanField(
        default=False,
        help_text="True jika tindak lanjut Perlu Di-Up sudah selesai ditangani",
    )
    follow_up_reason = models.CharField(max_length=255, blank=True, default='')
    last_message_preview = models.CharField(max_length=255, blank=True, default='')
    ai_summary = models.TextField(blank=True, default='')
    transcript_json = models.JSONField(
        default=list,
        blank=True,
        help_text="Array pesan [{role, sender, text, timestamp, ai_generated}]",
    )
    message_count = models.PositiveIntegerField(default=0)
    ai_handled = models.BooleanField(default=True)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default='WEBHOOK')
    started_at = models.DateTimeField(default=timezone.now)
    last_message_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-last_message_at', '-id']
        verbose_name = 'Omnichannel Chat Session'
        verbose_name_plural = 'Omnichannel Chat Sessions'
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'channel', 'external_session_id'],
                name='uniq_omnichannel_sess_tenant_ch_ext',
            ),
        ]
        indexes = [
            models.Index(
                fields=['tenant', 'status', 'needs_follow_up'],
                name='idx_omni_sess_t_st_fu',
            ),
            models.Index(
                fields=['tenant', 'channel', '-last_message_at'],
                name='idx_omni_sess_t_ch_lma',
            ),
        ]

    def __str__(self):
        fu = ' [Perlu Di-Up]' if self.is_pending_follow_up else ''
        return f"[{self.get_channel_display()}] {self.customer_name} - {self.get_status_display()}{fu}"

    @property
    def is_pending_follow_up(self) -> bool:
        return bool(self.needs_follow_up and not self.follow_up_resolved)

    @property
    def follow_up_label(self) -> str:
        if self.needs_follow_up and not self.follow_up_resolved:
            return 'Perlu Di-Up'
        if self.needs_follow_up and self.follow_up_resolved:
            return 'Sudah Di-Up'
        return 'Normal'

    def save(self, *args, **kwargs):
        if not self.external_session_id:
            self.external_session_id = f"CHAT-{uuid.uuid4().hex[:10].upper()}"
        self.external_session_id = self.external_session_id[:120]
        self.customer_name = (self.customer_name or 'Pelanggan')[:120]
        self.customer_handle = (self.customer_handle or '')[:120]
        self.follow_up_reason = (self.follow_up_reason or '')[:255]
        self.last_message_preview = (self.last_message_preview or '')[:255]

        if isinstance(self.transcript_json, list) and self.transcript_json:
            self.message_count = max(self.message_count, len(self.transcript_json))

        if self.status == 'COMPLETED' and not self.ended_at:
            self.ended_at = self.last_message_at or timezone.now()
        elif self.status == 'ONGOING' and self.ended_at is not None:
            self.ended_at = None

        super().save(*args, **kwargs)
