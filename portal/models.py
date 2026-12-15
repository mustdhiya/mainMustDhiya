import uuid
from decimal import Decimal
from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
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
    api_key = models.CharField(
        max_length=64,
        blank=True,
        default='',
        help_text="API Key tenant untuk header X-Tenant-API-Key pada integrasi n8n + Flowise",
    )
    webhook_secret = models.CharField(
        max_length=128,
        blank=True,
        default='',
        help_text="Secret HMAC-SHA256 untuk validasi header X-MDT-Signature dari n8n",
    )
    contract_start_date = models.DateField(default=timezone.now)
    # Bonus limit yang diberikan oleh SUPER_ADMIN (di luar paket retainer)
    bonus_limit = models.PositiveIntegerField(
        default=0,
        help_text="Jumlah kuota tambahan yang diberikan oleh Super Admin (di luar paket resmi).",
    )
    bonus_limit_note = models.CharField(
        max_length=300,
        blank=True,
        default='',
        help_text="Catatan / alasan pemberian bonus limit.",
    )
    bonus_limit_granted_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Waktu terakhir bonus limit diberikan/di-update.",
    )
    bonus_limit_granted_by = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='bonus_grants',
        help_text="User yang memberikan bonus limit ini.",
    )

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['company_name']

    def save(self, *args, **kwargs):
        if not self.api_key:
            self.api_key = f"mdt_{uuid.uuid4().hex[:24]}"
        if not self.webhook_secret:
            self.webhook_secret = uuid.uuid4().hex
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.company_name} [{self.package.name}]"

    @property
    def current_quota(self):
        return self.quotas.filter(is_current=True).first() or self.quotas.first()

    @property
    def has_business_dna(self) -> bool:
        return bool(self.is_onboarding_completed and self.business_description.strip())

    @property
    def effective_monthly_revenue(self) -> int:
        """Omzet bulanan terkini: pakai billing record terbaru bila ada, selain itu harga paket."""
        latest = self.billing_records.order_by('-updated_at').first()
        if latest and latest.monthly_revenue > 0:
            return int(latest.monthly_revenue)
        return int(self.package.monthly_price or 0)

    @property
    def setup_fee_collected(self) -> int:
        """Total setup fee yang sudah tercatat dibayar pada billing record (Rp)."""
        return sum(int(r.setup_fee_paid or 0) for r in self.billing_records.all())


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
        ('SUPER_ADMIN', 'Super Admin / MDT Head'),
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
        return self.role in ('SPOC_ADMIN', 'CREATIVE_LEAD', 'TECH_LEAD', 'SUPER_ADMIN') or self.user.is_staff

    @property
    def is_super_admin(self) -> bool:
        return self.role == 'SUPER_ADMIN'

    @property
    def is_mdt_employee(self) -> bool:
        """Karyawan/agen internal PT MDT yang bisa ditempatkan ke divisi (bukan Owner/Client)."""
        return self.role in ('SPOC_ADMIN', 'CREATIVE_LEAD', 'TECH_LEAD', 'SUPER_ADMIN')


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


class RevenueConfig(models.Model):
    """
    Konfigurasi pembagian pendapatan global (satu baris, dikelola Super Admin).
    Dipakai untuk menghitung laba bersih & distribusi dana lintas tenant di
    dashboard Super Admin (bagian Analitik Keuangan).
    - platform_share_pct  : porsi PT MDT (platform, lisensi, infrastruktur & overhead).
    - owner_share_pct     : porsi Owner/Client (paling sedikit 50% agar tetap adil).
    - owner_share_pct = 100 - platform_share_pct secara otomatis.
    - co_cost_pct         : persentase biaya COGS (biaya produksi) terhadap omzet.
    """
    platform_share_pct = models.PositiveIntegerField(
        default=50,
        help_text="Porsi platform PT MDT dalam pendapatan (%). Sisanya jatuh ke Owner/Client.",
    )
    co_cost_pct = models.PositiveIntegerField(
        default=25,
        help_text="Biaya produksi / COGS terhadap omzet (%) untuk menghitung laba bersih.",
    )
    notes = models.CharField(max_length=300, blank=True, default='')
    updated_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='revenue_config_updates',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Revenue Config'
        verbose_name_plural = 'Revenue Configs'

    @property
    def owner_share_pct(self) -> int:
        """Porsi owner = sisa setelah porsi platform (tetap >= 50 untuk menjaga keadilan)."""
        platform = int(self.platform_share_pct)
        owner = 100 - platform
        return max(owner, 50)

    def __str__(self):
        return f"Platform {self.platform_share_pct}% / Owner {self.owner_share_pct}% / COGS {self.co_cost_pct}%"


class DivisionAssignment(models.Model):
    """
    Penempatan pekerja (karyawan/agen MDT) ke divisi operasional MDT.
    Satu pekerja dapat ditempatkan di banyak divisi (polymorphic via user + role + divisi).
    Digunakan di dashboard Super Admin bagian 'Tim & Divisi'.
    """
    DIVISION_CHOICES = [
        ('CS_AI', 'Divisi CS WhatsApp & AI Automation'),
        ('MEDIA_CONTENT', 'Divisi Media & Konten'),
        ('WEB_SEO', 'Divisi Web Application & SEO'),
        ('WORKFLOW_AUTO', 'Divisi Workflow Automation'),
        ('OPERATIONS', 'Divisi Operations / SPOC'),
    ]

    user = models.ForeignKey(
        'auth.User', on_delete=models.CASCADE, related_name='divisions',
        help_text="Pekerja / karyawan / agen MDT yang ditempatkan.",
    )
    division = models.CharField(max_length=30, choices=DIVISION_CHOICES, default='OPERATIONS')
    role_label = models.CharField(
        max_length=120, blank=True, default='',
        help_text="Label jabatan bebas (mis. 'Designer Konten', 'Dev Automation').",
    )
    active = models.BooleanField(default=True)
    assigned_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=300, blank=True, default='')

    class Meta:
        ordering = ['-active', 'division', 'user__username']
        unique_together = ('user', 'division')
        verbose_name = 'Division Assignment'
        verbose_name_plural = 'Division Assignments'

    def __str__(self):
        return f"{self.user.username} -> {self.get_division_display()}"


class TenantBillingRecord(models.Model):
    """
    Catatan tagihan/pendapatan per tenant (manual, input oleh Super Admin).
    Memungkinkan pencatatan omzet bulanan & setup fee yang sebenarnya,
    sehingga analisa laba & distribusi bisa memakai angka riil, bukan estimasi paket.
    """
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name='billing_records',
    )
    billing_period = models.CharField(max_length=30, default='', help_text="mis. 'Desember 2026'")
    monthly_revenue = models.PositiveBigIntegerField(
        default=0, help_text="Omzet bulanan tenant ini (Rp). 0 = pakai harga paket.",
    )
    setup_fee_paid = models.PositiveBigIntegerField(
        default=0, help_text="Setup fee yang sudah dibayar (Rp).",
    )
    notes = models.CharField(max_length=300, blank=True, default='')
    created_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='billing_records',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-billing_period', 'id']
        unique_together = ('tenant', 'billing_period')
        verbose_name = 'Tenant Billing Record'
        verbose_name_plural = 'Tenant Billing Records'

    def __str__(self):
        return f"{self.tenant_id} @ {self.billing_period}"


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



class WhatsAppChannelConfig(models.Model):
    """
    Konfigurasi Koneksi Gateway WA & AI CS per-tenant (WAHA / Evolution API / Meta Cloud API).
    Satu instance per Tenant (OneToOne) yang menyimpan:
    - Nomor WA CS (dinormalisasi E.164 saat save)
    - Nama sesi gateway (untuk WAHA/Evolution)
    - URL API + ID Chatflow Flowise
    - Nomor notifikasi handoff saat status PERLU_DI_UP
    - Saklar ON/OFF AI CS
    """
    GATEWAY_CHOICES = [
        ('WAHA', 'WAHA (WhaApp HTTP API)'),
        ('EVOLUTION_API', 'Evolution API'),
        ('META_CLOUD_API', 'Meta Cloud API'),
    ]

    tenant = models.OneToOneField(
        Tenant,
        on_delete=models.CASCADE,
        related_name='wa_channel_config',
    )
    whatsapp_number = models.CharField(
        max_length=32,
        default='',
        blank=True,
        help_text="Nomor WA CS. Format otomatis E.164 (0815... -> 62815... / 815... -> 62815...).",
    )
    wa_gateway_provider = models.CharField(
        max_length=30,
        choices=GATEWAY_CHOICES,
        default='WAHA',
        verbose_name='Gateway',
    )
    wa_session_name = models.CharField(
        max_length=120,
        blank=True,
        default='',
        help_text="Nama sesi gateway WAHA / Evolution API. Auto-generate dari slug tenant bila kosong.",
    )
    flowise_api_url = models.URLField(
        max_length=255,
        default='https://flowise.mustdhiya.com',
        blank=True,
    )
    flowise_chatflow_id = models.CharField(
        max_length=128,
        blank=True,
        default='',
        help_text="ID chatflow Flowise (bisa UUID atau slug).",
    )
    is_ai_active = models.BooleanField(
        default=True,
        help_text="Saklar ON/OFF AI CS untuk tenant ini. Jika OFF, webhook n8n tidak memproses.",
    )
    handoff_notify_number = models.CharField(
        max_length=32,
        blank=True,
        default='',
        help_text="Nomor WA PIC / Admin untuk notifikasi handoff saat status PERLU_DI_UP.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'WhatsApp Channel Config'
        verbose_name_plural = 'WhatsApp Channel Configs'
        ordering = ['tenant']

    def save(self, *args, **kwargs):
        self.whatsapp_number = normalize_wa_e164(self.whatsapp_number)
        self.handoff_notify_number = normalize_wa_e164(self.handoff_notify_number)
        if not self.wa_session_name:
            self.wa_session_name = self.tenant.slug.replace('-', '_') if self.tenant_id else ''
        super().save(*args, **kwargs)

    @property
    def wa_link(self) -> str:
        """Link siap pakai: https://wa.me/<number>?text=... (untuk ditempel di landing page klien)."""
        from urllib.parse import quote
        text = quote(f"Halo, saya ingin tanya PMB {self.tenant.company_name if self.tenant_id else 'klien'}.")
        return f"https://wa.me/{self.whatsapp_number}?text={text}" if self.whatsapp_number else ''

    def __str__(self):
        label = f"{self.tenant.company_name if self.tenant_id else 'Unknown'}"
        state = 'AI ON' if self.is_ai_active else 'AI OFF'
        return f"{label} - {self.get_wa_gateway_provider_display()} ({state})"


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
    FOLLOWUP_STATUS_CHOICES = [
        ('NEW', 'Baru'),
        ('CONTACTED', 'Dihubungi'),
        ('AUDIT_SENT', 'Audit Terkirim'),
        ('CONVERTED', 'Jadi Tenant'),
        ('ARCHIVED', 'Arsip'),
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
    followup_status = models.CharField(
        max_length=20,
        choices=FOLLOWUP_STATUS_CHOICES,
        default='NEW',
        db_index=True,
    )
    followup_notes = models.CharField(max_length=300, blank=True, default='')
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
    ('WEB_WIDGET', 'Web Widget'),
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
    CHANNEL_ORDER = ['WHATSAPP', 'TELEGRAM', 'INSTAGRAM', 'SHOPEE', 'TOKOPEDIA', 'TIKTOK', 'WEB_WIDGET']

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
    confidence_threshold = models.FloatField(
        default=0.85,
        help_text="Angka keyakinan minimum AI sebelum membalas. Di bawah nilai ini otomatis PERLU_DI_UP.",
    )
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


def normalize_wa_e164(raw_phone: str) -> str:
    """Normalisasi nomor WhatsApp ke format digit E.164 (contoh: 62812xxx)."""
    digits = ''.join(ch for ch in str(raw_phone or '') if ch.isdigit())
    if digits.startswith('0'):
        digits = '62' + digits[1:]
    elif digits.startswith('8'):
        digits = '62' + digits
    return digits[:32]


class WhatsAppLead(models.Model):
    """
    Tracking Prospek CS WhatsApp (4-Stage Funnel) terintegrasi real-time dengan n8n + Flowise RAG.
    Terikat ketat pada Tenant untuk isolasi multi-tenant (HTTP 403).
    """
    FUNNEL_STATUS_CHOICES = [
        ('MENJAWAB', 'Menjawab'),
        ('TERTARIK', 'Tertarik'),
        ('SANGAT_TERTARIK', 'Sangat Tertarik'),
        ('CLOSING', 'Closing'),
    ]
    FUNNEL_RANK = {
        'MENJAWAB': 1,
        'TERTARIK': 2,
        'SANGAT_TERTARIK': 3,
        'CLOSING': 4,
    }
    HANDOFF_STATUS_CHOICES = [
        ('AI_HANDLED', 'AI Handled'),
        ('PERLU_DI_UP', 'Perlu Di-Up'),
        ('RESOLVED', 'Resolved'),
    ]
    SOURCE_CHANNEL_CHOICES = [
        ('META_ADS', 'Meta Ads'),
        ('OUTREACH_APOTEK', 'Outreach Apotek'),
        ('OUTREACH_SMK', 'Outreach SMK'),
        ('REFERRAL_MHS', 'Referral Mahasiswa'),
        ('ORGANIC', 'Organic / Website'),
        ('OTHER', 'Lainnya'),
    ]

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='whatsapp_leads',
    )
    phone_number = models.CharField(
        max_length=32,
        db_index=True,
        help_text="Nomor WhatsApp format E.164 (contoh: 6281234567890)",
    )
    display_name = models.CharField(max_length=120, blank=True, default='')
    funnel_status = models.CharField(
        max_length=25,
        choices=FUNNEL_STATUS_CHOICES,
        default='MENJAWAB',
    )
    handoff_status = models.CharField(
        max_length=20,
        choices=HANDOFF_STATUS_CHOICES,
        default='AI_HANDLED',
    )
    is_ai_paused = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Jika True, bot AI dijeda untuk sesi prospek ini agar Admin asli bisa membalas tanpa terganggu bot.",
    )
    admin_chat_confirmed = models.BooleanField(
        default=False,
        db_index=True,
        help_text="True jika bot menawarkan pengalihan ke Admin asli dan prospek mengonfirmasi ingin chat dengan Admin.",
    )
    confidence_score = models.FloatField(
        default=1.0,
        help_text="Skor confidence AI Flowise/n8n (0.0 - 1.0); < 0.85 otomatis memicu PERLU_DI_UP",
    )
    first_response_time_sec = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="First Response Time (FRT) dalam detik untuk bukti SLA < 120 detik",
    )
    source_channel = models.CharField(
        max_length=40,
        default='ORGANIC',
        db_index=True,
        help_text="Kanal akuisisi prospek (META_ADS, OUTREACH_APOTEK, OUTREACH_SMK, REFERRAL_MHS, ORGANIC)",
    )
    lead_metadata = models.JSONField(
        default=dict,
        blank=True,
        help_text="Metadata fleksibel per tenant (misal: segmen, prodi, gratispol_eligible, layanan)",
    )
    verified_closing_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_wa_closings',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        verbose_name = 'WhatsApp Lead'
        verbose_name_plural = 'WhatsApp Leads'
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'phone_number'],
                name='uniq_wa_lead_tenant_phone',
            ),
        ]
        indexes = [
            models.Index(fields=['tenant', 'funnel_status'], name='idx_wa_lead_t_funnel'),
            models.Index(fields=['tenant', 'handoff_status'], name='idx_wa_lead_t_handoff'),
            models.Index(fields=['tenant', 'source_channel'], name='idx_wa_lead_t_source'),
        ]

    def __str__(self):
        label = self.display_name or self.phone_number
        return f"[{self.tenant.slug}] {label} ({self.get_funnel_status_display()})"

    @property
    def frt_display(self) -> str:
        if self.first_response_time_sec is None:
            return '-'
        if self.first_response_time_sec < 60:
            return f"{self.first_response_time_sec} dtk"
        mins = self.first_response_time_sec / 60.0
        return f"{mins:.1f} mnt"

    @property
    def source_channel_display(self) -> str:
        mapping = dict(self.SOURCE_CHANNEL_CHOICES)
        return mapping.get(self.source_channel, self.source_channel.replace('_', ' ').title())

    def save(self, *args, **kwargs):
        self.phone_number = normalize_wa_e164(self.phone_number)
        self.display_name = (self.display_name or '')[:120]
        self.source_channel = (self.source_channel or 'ORGANIC').strip().upper()[:40]
        if self.confidence_score is not None:
            self.confidence_score = max(0.0, min(1.0, float(self.confidence_score)))
            if self.confidence_score < 0.85 and self.handoff_status == 'AI_HANDLED':
                self.handoff_status = 'PERLU_DI_UP'
        if self.funnel_status == 'CLOSING' and not self.verified_closing_at:
            self.verified_closing_at = timezone.now()
        super().save(*args, **kwargs)


class WhatsAppMessageLog(models.Model):
    """
    Riwayat transkrip percakapan WhatsApp per prospek dari n8n + Flowise atau Human Agent.
    """
    SENDER_CHOICES = [
        ('USER', 'User / Prospek'),
        ('AI_FLOWISE', 'AI Flowise'),
        ('HUMAN_AGENT', 'Human Agent'),
    ]

    lead = models.ForeignKey(
        WhatsAppLead,
        on_delete=models.CASCADE,
        related_name='message_logs',
    )
    sender = models.CharField(max_length=20, choices=SENDER_CHOICES, default='USER')
    message_text = models.TextField()
    n8n_execution_id = models.CharField(max_length=120, null=True, blank=True)
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['timestamp', 'id']
        verbose_name = 'WhatsApp Message Log'
        verbose_name_plural = 'WhatsApp Message Logs'

    def __str__(self):
        return f"[{self.lead.phone_number}] {self.sender}: {self.message_text[:40]}"


class ContentItem(models.Model):
    """
    Master Konten Socify (Kanban, Content Calendar, & Script Workspace) per Tenant.
    """
    PLATFORM_CHOICES = [
        ('instagram', 'Instagram'),
        ('tiktok', 'TikTok'),
        ('youtube', 'YouTube'),
        ('linkedin', 'LinkedIn'),
    ]
    PILLAR_CHOICES = [
        ('edukasi', 'Edukasi'),
        ('studi_kasus', 'Studi Kasus'),
        ('hard_sell', 'Hard Sell'),
    ]
    FORMAT_CHOICES = [
        ('reels', 'Reels'),
        ('carousel', 'Carousel'),
        ('short', 'Short'),
        ('video', 'Video'),
    ]
    STATUS_CHOICES = [
        ('idea', 'Idea'),
        ('scripting', 'Scripting'),
        ('production', 'Production'),
        ('approval', 'Approval'),
        ('published', 'Published'),
    ]

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='socify_contents',
    )
    platform = models.CharField(max_length=20, choices=PLATFORM_CHOICES)
    content_pillar = models.CharField(max_length=20, choices=PILLAR_CHOICES)
    format = models.CharField(max_length=20, choices=FORMAT_CHOICES)
    title = models.CharField(max_length=200, blank=True, default='')
    hook_text = models.TextField()
    script_body = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='idea')
    scheduled_date = models.DateField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    post_url = models.URLField(max_length=500, blank=True, default='')
    utm_code = models.CharField(max_length=64, unique=True, db_index=True, blank=True)
    target_url = models.URLField(max_length=500, blank=True, default='')
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_socify_contents',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Socify Content Item'
        verbose_name_plural = 'Socify Content Items'
        indexes = [
            models.Index(fields=['tenant', 'status'], name='idx_soc_cnt_t_status'),
            models.Index(fields=['tenant', 'platform'], name='idx_soc_cnt_t_plat'),
            models.Index(fields=['tenant', 'scheduled_date'], name='idx_soc_cnt_t_sched'),
        ]

    @property
    def display_title(self) -> str:
        return (self.title or '').strip() or (self.hook_text or '')[:80]

    def _generate_unique_utm_code(self) -> str:
        raw_slug = getattr(self.tenant, 'slug', '') if self.tenant_id else ''
        slug_prefix = ''.join(ch for ch in raw_slug.lower() if ch.isalnum() or ch == '-')[:12].strip('-') or 'mdt'
        for _ in range(10):
            candidate = f"soc-{slug_prefix}-{uuid.uuid4().hex[:8]}"
            if not ContentItem.objects.filter(utm_code=candidate).exclude(pk=self.pk).exists():
                return candidate
        return f"soc-{slug_prefix}-{uuid.uuid4().hex[:16]}"[:64]

    def save(self, *args, **kwargs):
        self.title = (self.title or '')[:200]
        self.utm_code = (self.utm_code or '').strip()[:64]
        if not self.utm_code:
            self.utm_code = self._generate_unique_utm_code()
        super().save(*args, **kwargs)

    def __str__(self):
        tenant_slug = self.tenant.slug if self.tenant_id else 'no-tenant'
        return f"[{tenant_slug}] {self.get_platform_display()} - {self.display_title[:50]} ({self.utm_code})"


class ContentMetricsSnapshot(models.Model):
    """
    Time-series metrics snapshot per ContentItem (H+1, H+7, hingga H+30).
    """
    EXTRACTION_SOURCE_CHOICES = [
        ('ai_screenshot', 'AI Screenshot'),
        ('ai_screenrecord', 'AI Screenrecord'),
        ('manual', 'Manual'),
        ('api', 'API'),
    ]

    content = models.ForeignKey(
        ContentItem,
        on_delete=models.CASCADE,
        related_name='snapshots',
    )
    recorded_at = models.DateTimeField(default=timezone.now, db_index=True)
    views = models.PositiveIntegerField(default=0)
    likes = models.PositiveIntegerField(default=0)
    comments = models.PositiveIntegerField(default=0)
    shares = models.PositiveIntegerField(default=0)
    saves = models.PositiveIntegerField(default=0)
    avg_watch_time_sec = models.FloatField(default=0.0)
    retention_3s_pct = models.FloatField(default=0.0)
    extraction_source = models.CharField(
        max_length=20,
        choices=EXTRACTION_SOURCE_CHOICES,
        default='manual',
    )
    raw_ai_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['recorded_at', 'id']
        verbose_name = 'Socify Metrics Snapshot'
        verbose_name_plural = 'Socify Metrics Snapshots'
        indexes = [
            models.Index(fields=['content', 'recorded_at'], name='idx_soc_snap_cnt_rec'),
        ]

    @property
    def engagement_total(self) -> int:
        return int((self.likes or 0) + (self.comments or 0) + (self.shares or 0) + (self.saves or 0))

    @property
    def engagement_rate_pct(self) -> float:
        return round((self.engagement_total / self.views) * 100.0, 2) if self.views else 0.0

    @property
    def day_offset(self) -> int:
        rec = self.recorded_at
        if rec is None or not self.content_id:
            return 0
        if timezone.is_naive(rec):
            rec = timezone.make_aware(rec, timezone.get_current_timezone())
        baseline = self.content.published_at
        if baseline is None:
            baseline = (
                ContentMetricsSnapshot.objects
                .filter(content_id=self.content_id)
                .order_by('recorded_at', 'id')
                .values_list('recorded_at', flat=True)
                .first()
            ) or rec
        if timezone.is_naive(baseline):
            baseline = timezone.make_aware(baseline, timezone.get_current_timezone())
        return max(0, (rec - baseline).days)

    @property
    def day_label(self) -> str:
        return f"H+{self.day_offset}"

    def save(self, *args, **kwargs):
        if self.raw_ai_json is None:
            self.raw_ai_json = {}
        super().save(*args, **kwargs)

    def __str__(self):
        title = self.content.display_title[:35] if self.content_id else 'no-content'
        return f"{title} ({self.day_label}, views={self.views})"


class AttributionEvent(models.Model):
    """
    Full-funnel attribution event (Click -> WhatsApp Lead -> Meeting Booked -> Closed Won).
    """
    EVENT_TYPE_CHOICES = [
        ('click', 'Shortlink Click'),
        ('wa_lead', 'WhatsApp Lead'),
        ('meeting_booked', 'Meeting Booked'),
        ('closed_won', 'Closed Won'),
    ]

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='socify_attributions',
    )
    content = models.ForeignKey(
        ContentItem,
        on_delete=models.CASCADE,
        related_name='attribution_events',
    )
    wa_lead = models.ForeignKey(
        WhatsAppLead,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='socify_attribution_events',
    )
    event_type = models.CharField(max_length=24, choices=EVENT_TYPE_CHOICES, db_index=True)
    source_channel = models.CharField(max_length=50, blank=True, default='socify_shortlink')
    lead_phone = models.CharField(max_length=32, blank=True, default='')
    lead_name = models.CharField(max_length=120, blank=True, default='')
    deal_value = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    metadata_json = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-occurred_at', '-id']
        verbose_name = 'Socify Attribution Event'
        verbose_name_plural = 'Socify Attribution Events'
        indexes = [
            models.Index(fields=['tenant', 'event_type', '-occurred_at'], name='idx_soc_attr_t_evt_occ'),
            models.Index(fields=['content', 'event_type'], name='idx_soc_attr_cnt_evt'),
        ]

    def clean(self):
        if self.content_id and self.tenant_id and self.content.tenant_id != self.tenant_id:
            raise ValidationError({'content': 'ContentItem harus berasal dari Tenant yang sama.'})
        if self.wa_lead_id and self.tenant_id and self.wa_lead.tenant_id != self.tenant_id:
            raise ValidationError({'wa_lead': 'WhatsAppLead harus berasal dari Tenant yang sama.'})

    def save(self, *args, **kwargs):
        if not self.tenant_id and self.content_id:
            self.tenant_id = self.content.tenant_id
        if self.metadata_json is None:
            self.metadata_json = {}
        if self.deal_value is None:
            self.deal_value = Decimal('0')
        self.source_channel = (self.source_channel or 'socify_shortlink')[:50]
        self.lead_phone = (self.lead_phone or '')[:32]
        self.lead_name = (self.lead_name or '')[:120]
        super().save(*args, **kwargs)

    def __str__(self):
        tenant_slug = self.tenant.slug if self.tenant_id else 'no-tenant'
        utm = self.content.utm_code if self.content_id else 'no-content'
        return f"[{tenant_slug}] {self.get_event_type_display()} -> {utm}"


class BrandInsightMemory(models.Model):
    """
    Performance-Grounded RAG memory per Tenant (Top Performer, Average, Underperformer).
    """
    TIER_CHOICES = [
        ('top_performer', 'Top Performer'),
        ('average', 'Average'),
        ('underperformer', 'Underperformer'),
    ]

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='socify_insights',
    )
    content = models.ForeignKey(
        ContentItem,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='insight_memories',
    )
    performance_tier = models.CharField(max_length=20, choices=TIER_CHOICES, db_index=True)
    engagement_rate_pct = models.FloatField(default=0.0)
    roi_score = models.FloatField(default=0.0)
    insight_summary = models.TextField()
    hook_pattern = models.CharField(max_length=255, blank=True, default='')
    recommended_action = models.TextField(blank=True, default='')
    metrics_snapshot_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Socify Brand Insight Memory'
        verbose_name_plural = 'Socify Brand Insight Memories'
        indexes = [
            models.Index(fields=['tenant', 'performance_tier', '-created_at'], name='idx_soc_ins_t_tier_crt'),
        ]

    def clean(self):
        if self.content_id and self.tenant_id and self.content.tenant_id != self.tenant_id:
            raise ValidationError({'content': 'ContentItem harus berasal dari Tenant yang sama.'})

    def save(self, *args, **kwargs):
        if not self.tenant_id and self.content_id:
            self.tenant_id = self.content.tenant_id
        if self.metrics_snapshot_json is None:
            self.metrics_snapshot_json = {}
        self.hook_pattern = (self.hook_pattern or '')[:255]
        super().save(*args, **kwargs)

    def __str__(self):
        tenant_slug = self.tenant.slug if self.tenant_id else 'no-tenant'
        label = self.hook_pattern or self.insight_summary[:40]
        return f"[{tenant_slug}] {self.get_performance_tier_display()} - {label}"


class ContentToolkitProfile(models.Model):
    """
    The Ultimate Content Creation Toolkit — Setup Foundation per Tenant:
    Ikigai 4 Kuadran, Niche & Value Statement, Audience Profile (ICP), serta status analisis Admin.
    """
    ANALYSIS_MODE_CHOICES = [
        ('AUTO', 'Analisis Otomatis (AI)'),
        ('MANUAL', 'Analisis Manual Admin'),
        ('HYBRID', 'Hybrid (AI + Kurasi Admin)'),
    ]

    tenant = models.OneToOneField(
        Tenant,
        on_delete=models.CASCADE,
        related_name='toolkit_profile',
    )
    # 01. Ikigai 4 Kuadran + Niche & Value
    ikigai_love = models.JSONField(default=list, blank=True)
    ikigai_skill = models.JSONField(default=list, blank=True)
    ikigai_world_needs = models.JSONField(default=list, blank=True)
    ikigai_paid_for = models.JSONField(default=list, blank=True)
    niche_final = models.CharField(max_length=255, blank=True, default='')
    core_value = models.TextField(blank=True, default='')
    bio_formula = models.TextField(blank=True, default='')

    # 02. Audience Profile (Demografis & Psikografis)
    persona_name = models.CharField(max_length=120, blank=True, default='')
    age_range = models.CharField(max_length=60, blank=True, default='')
    gender_focus = models.CharField(max_length=80, blank=True, default='')
    location_focus = models.CharField(max_length=150, blank=True, default='')
    occupation = models.CharField(max_length=150, blank=True, default='')
    income_range = models.CharField(max_length=100, blank=True, default='')
    primary_platforms = models.CharField(max_length=150, blank=True, default='Instagram + TikTok')
    active_hours = models.CharField(max_length=120, blank=True, default='Pagi 07.00-08.30 · Malam 20.00-22.30')
    pain_points = models.TextField(blank=True, default='')
    desires = models.TextField(blank=True, default='')
    fears = models.TextField(blank=True, default='')
    language_style = models.CharField(max_length=180, blank=True, default='')
    buying_triggers = models.TextField(blank=True, default='')
    persona_statement = models.TextField(blank=True, default='')

    # Tata Kelola Analisis Admin (Otomatis & Manual)
    analysis_mode = models.CharField(max_length=15, choices=ANALYSIS_MODE_CHOICES, default='HYBRID')
    analysis_notes = models.TextField(blank=True, default='')
    is_published_to_client = models.BooleanField(default=True)
    last_analyzed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analyzed_toolkit_profiles',
    )
    last_analyzed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Content Toolkit Profile'
        verbose_name_plural = 'Content Toolkit Profiles'

    def __str__(self):
        return f"Toolkit Profile - {self.tenant.company_name}"


class AdSpyItem(models.Model):
    """
    All-in-One Ads Intelligence Dashboard (Ad Explorer, Trending Ads, Product & Competitor Research,
    AI Ad Analyzer & Generate Similar Ad) terisolasi per Tenant.
    """
    PLATFORM_CHOICES = [
        ('META', 'Meta Ads'),
        ('TIKTOK', 'TikTok Ads'),
        ('INSTAGRAM', 'Instagram Ads'),
        ('GOOGLE', 'Google Ads'),
    ]
    FORMAT_CHOICES = [
        ('VIDEO', 'Video Ad'),
        ('IMAGE', 'Image Ad'),
        ('CAROUSEL', 'Carousel'),
    ]
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'),
        ('INACTIVE', 'Inactive'),
    ]
    PERIOD_CHOICES = [
        ('24H', '24 Jam'),
        ('7D', '7 Hari'),
        ('30D', '30 Hari'),
    ]
    ANALYSIS_SOURCE_CHOICES = [
        ('AUTO_AI', 'Otomatis AI'),
        ('MANUAL_ADMIN', 'Manual Admin'),
    ]

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='adspy_items',
    )
    platform = models.CharField(max_length=20, choices=PLATFORM_CHOICES, default='META', db_index=True)
    country = models.CharField(max_length=80, default='Indonesia', db_index=True)
    niche = models.CharField(max_length=80, default='Health', db_index=True)
    ad_format = models.CharField(max_length=20, choices=FORMAT_CHOICES, default='VIDEO')
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='ACTIVE', db_index=True)
    is_trending = models.BooleanField(default=False, db_index=True)
    period_bucket = models.CharField(max_length=10, choices=PERIOD_CHOICES, default='7D')

    advertiser_name = models.CharField(max_length=150)
    brand_domain = models.CharField(max_length=180, blank=True, default='')
    ad_title = models.CharField(max_length=255)
    product_name = models.CharField(max_length=180, blank=True, default='')
    landing_page_url = models.URLField(max_length=500, blank=True, default='')
    creative_preview_url = models.URLField(max_length=500, blank=True, default='')

    active_days = models.PositiveIntegerField(default=14)
    creative_variations = models.PositiveIntegerField(default=3)
    cta_count = models.PositiveIntegerField(default=1)
    engagement_score = models.FloatField(default=75.0)
    product_opportunity_score = models.PositiveSmallIntegerField(
        default=0,
        help_text="Skor indikator riset produk 0-100 berdasarkan durasi aktif, variasi kreatif & engagement.",
    )

    # AI Ad Analyzer & Manual Admin Breakdown
    ai_hook = models.TextField(blank=True, default='')
    ai_pain_point = models.TextField(blank=True, default='')
    ai_desire = models.TextField(blank=True, default='')
    ai_copywriting = models.TextField(blank=True, default='')
    ai_marketing_angle = models.TextField(blank=True, default='')
    ai_cta = models.CharField(max_length=255, blank=True, default='')
    ai_creative_strategy = models.TextField(blank=True, default='')
    ai_landing_page_analysis = models.TextField(blank=True, default='')
    ai_similar_ad_concept = models.TextField(blank=True, default='')

    analysis_source = models.CharField(max_length=20, choices=ANALYSIS_SOURCE_CHOICES, default='AUTO_AI')
    is_saved_collection = models.BooleanField(default=False)
    is_published_to_client = models.BooleanField(default=True)
    first_seen_date = models.DateField(default=timezone.now)
    analyzed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analyzed_adspy_items',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_trending', '-product_opportunity_score', '-created_at']
        verbose_name = 'AdSpy Intelligence Item'
        verbose_name_plural = 'AdSpy Intelligence Items'
        indexes = [
            models.Index(fields=['tenant', 'platform', 'status'], name='idx_adspy_t_plat_st'),
            models.Index(fields=['tenant', 'is_trending', 'period_bucket'], name='idx_adspy_t_trend_per'),
        ]

    def compute_opportunity_score(self) -> int:
        days_pts = min(self.active_days, 30) / 30.0 * 35.0
        var_pts = min(self.creative_variations, 10) / 10.0 * 30.0
        eng_pts = min(max(self.engagement_score, 0.0), 100.0) / 100.0 * 25.0
        cta_pts = min(self.cta_count, 5) / 5.0 * 10.0
        return max(0, min(100, int(round(days_pts + var_pts + eng_pts + cta_pts))))

    def save(self, *args, **kwargs):
        if not self.product_opportunity_score:
            self.product_opportunity_score = self.compute_opportunity_score()
        self.ad_title = (self.ad_title or '')[:255]
        self.advertiser_name = (self.advertiser_name or '')[:150]
        self.ai_cta = (self.ai_cta or '')[:255]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.tenant.slug}] {self.platform}: {self.ad_title[:50]}"


class ToolkitContentPlan(models.Model):
    """
    Monthly/Weekly Planner (FLSR), Content Brief (HTPC), dan Performance Tracker
    dengan Verdict otomatis (WINNING / GOOD / OPTIMASI / STOP) atau override manual Admin.
    """
    FUNNEL_CHOICES = [
        ('ENGAGEMENT', 'Engagement'),
        ('AUTHORITY', 'Authority'),
        ('SALES', 'Sales'),
    ]
    STATUS_CHOICES = [
        ('IDE', 'Ide'),
        ('ON_PROCESS', 'On Process'),
        ('DONE', 'Done'),
        ('POSTED', 'Posted'),
    ]
    VERDICT_CHOICES = [
        ('WINNING', 'Winning'),
        ('GOOD', 'Good'),
        ('OPTIMASI', 'Optimasi'),
        ('STOP', 'Stop'),
    ]

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='toolkit_plans',
    )
    funnel_layer = models.CharField(max_length=20, choices=FUNNEL_CHOICES, default='ENGAGEMENT')
    topic = models.CharField(max_length=255)
    flsr_reference_url = models.URLField(max_length=500, blank=True, default='')
    platform = models.CharField(max_length=50, default='IG + TikTok')
    format_type = models.CharField(max_length=40, default='Reels')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='IDE')
    scheduled_date = models.DateField(null=True, blank=True)

    # Yearly Content Plan (batch generate)
    week_number = models.PositiveSmallIntegerField(
        null=True, blank=True, db_index=True,
        help_text="Minggu ke-N dalam 1 tahun (1-52). NULL untuk tracker manual.",
    )
    batch_id = models.CharField(
        max_length=36, blank=True, default='',
        db_index=True,
        help_text="UUID batch generate; kosong untuk tracker manual.",
    )

    # HTPC Content Brief
    hook_category = models.CharField(max_length=40, blank=True, default='CURIOSITY')
    hook_text = models.TextField(blank=True, default='')
    tension_text = models.TextField(blank=True, default='')
    payoff_text = models.TextField(blank=True, default='')
    ctv_text = models.TextField(blank=True, default='')

    # Performance Tracker
    views = models.PositiveIntegerField(default=0)
    likes = models.PositiveIntegerField(default=0)
    comments = models.PositiveIntegerField(default=0)
    shares = models.PositiveIntegerField(default=0)
    saves = models.PositiveIntegerField(default=0)
    save_rate_pct = models.FloatField(default=0.0)
    verdict = models.CharField(max_length=20, choices=VERDICT_CHOICES, default='OPTIMASI')
    verdict_override = models.BooleanField(default=False)
    learning_notes = models.TextField(blank=True, default='')
    is_published_to_client = models.BooleanField(default=True)
    evaluated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Toolkit Content Plan & Tracker'
        verbose_name_plural = 'Toolkit Content Plans & Trackers'

    def save(self, *args, **kwargs):
        self.save_rate_pct = round((self.saves / self.views) * 100.0, 2) if self.views > 0 else 0.0
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.tenant.slug}] {self.funnel_layer}: {self.topic[:45]} ({self.verdict})"


class FeedStudioProject(models.Model):
    """
    AI Feed Studio Pro per Tenant: menyimpan konfigurasi brand (pre-filled dari
    Konfigurasi Bisnis & Panduan Konten), palet warna, preset Motion Feed, dan 9 slide 3x3.
    """
    TYPO_CHOICES = [
        ('grotesk', 'Modern Grotesk (Plus Jakarta Sans)'),
        ('geometric', 'Bold Geometric (Space Grotesk)'),
        ('editorial', 'Editorial Serif (Playfair Display)'),
    ]
    MODE_CHOICES = [
        ('full_ai', 'Full AI (Copy + Images)'),
        ('fast_studio', 'Fast Studio Mode'),
    ]
    MOTION_PRESET_CHOICES = [
        ('ken_burns', 'Ken Burns Pan & Zoom'),
        ('kinetic_type', 'Kinetic Typography'),
        ('parallax_stagger', 'Parallax Depth & Stagger'),
        ('pulse_spotlight', 'Spotlight Pulse'),
        ('editorial_wipe', 'Editorial Wipe & Reveal'),
        ('none', 'Static Editorial'),
    ]

    tenant = models.OneToOneField(
        Tenant,
        on_delete=models.CASCADE,
        related_name='feed_studio',
    )
    brand_name = models.CharField(max_length=150, blank=True, default='')
    brand_handle = models.CharField(max_length=100, blank=True, default='')
    brand_bio = models.TextField(blank=True, default='')
    niche_description = models.TextField(blank=True, default='')
    target_audience = models.CharField(max_length=255, blank=True, default='')
    campaign_goal = models.CharField(max_length=80, blank=True, default='Brand Awareness')
    typo_style = models.CharField(max_length=20, choices=TYPO_CHOICES, default='grotesk')
    color_primary = models.CharField(max_length=16, default='#1C1917')
    color_accent = models.CharField(max_length=16, default='#C59B76')
    color_surface = models.CharField(max_length=16, default='#FAF8F5')
    generation_mode = models.CharField(max_length=20, choices=MODE_CHOICES, default='full_ai')

    # Motion Feed choreography settings
    motion_preset = models.CharField(max_length=30, choices=MOTION_PRESET_CHOICES, default='ken_burns')
    motion_duration_sec = models.FloatField(default=4.0)
    motion_loop = models.BooleanField(default=True)

    # 9 slides JSON (badge, headline, subheadline, cta, layoutType, overlayOpacity, fontScale,
    # imagePrompt, imageUrl, caption, hashtags, motionPreset, motionDirection)
    slides_json = models.JSONField(default=list, blank=True)

    updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='updated_feed_studios',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Feed Studio Project'
        verbose_name_plural = 'Feed Studio Projects'

    def __str__(self):
        return f"Feed Studio - {self.tenant.company_name}"


class ApiToken(models.Model):
    """
    API Token untuk semua role (OWNER, SPOC_ADMIN, CREATIVE_LEAD, TECH_LEAD, SUPER_ADMIN).
    Digunakan untuk autentikasi API & integrasi n8n / Flowise / webhook eksternal.
    SUPER_ADMIN dapat membuat token untuk semua role; OWNER hanya untuk tenant-nya.
    """
    SCOPE_CHOICES = [
        ('READ_ONLY', 'Read Only'),
        ('READ_WRITE', 'Read / Write'),
        ('WEBHOOK_ONLY', 'Webhook Only (n8n / Flowise)'),
        ('FULL_ACCESS', 'Full Access (admin)'),
    ]

    user = models.ForeignKey(
        'auth.User',
        on_delete=models.CASCADE,
        related_name='api_tokens',
    )
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='api_tokens',
        help_text="Kosongkan untuk token SUPER_ADMIN yang lintas tenant.",
    )
    token = models.CharField(
        max_length=128,
        unique=True,
        default=uuid.uuid4,
        editable=False,
        db_index=True,
    )
    label = models.CharField(
        max_length=120,
        default='API Token',
        help_text="Label deskriptif (mis. 'n8n webhook STIKSAM', 'Flowise RAG clinic').",
    )
    scope = models.CharField(
        max_length=30,
        choices=SCOPE_CHOICES,
        default='READ_WRITE',
    )
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tokens_created',
    )
    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Kosong = tidak ada masa kadaluarsa. Isi untuk token sementara.",
    )
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'API Token'
        verbose_name_plural = 'API Tokens'

    @property
    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return self.expires_at < timezone.now()

    def regenerate(self) -> str:
        self.token = str(uuid.uuid4())
        self.save(update_fields=['token', 'updated_at'])
        return self.token

    def __str__(self):
        label = self.label or self.token[:12]
        state = 'ACTIVE' if self.is_active and not self.is_expired else 'INACTIVE'
        return f"Token {label} ({state})"


class LandingPageConfig(models.Model):
    """Menyimpan kustomisasi konten & visibilitas bagian Landing Page (WYSIWYG Editor)."""
    slug = models.SlugField(max_length=40, unique=True, default='main')
    blocks_json = models.JSONField(default=dict, blank=True)
    hidden_sections_json = models.JSONField(default=list, blank=True)
    theme_overrides_json = models.JSONField(default=dict, blank=True)
    updated_by = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='landing_configs_updated',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Landing Page Config'
        verbose_name_plural = 'Landing Page Configs'

    def __str__(self):
        return f"LandingPageConfig ({self.slug})"


class SuperAdminAuditLog(models.Model):
    """Jejak audit aktivitas sensitif yang dieksekusi dari Konsol Super Admin."""
    actor = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='super_admin_audit_logs',
    )
    action = models.CharField(max_length=60, db_index=True)
    target_type = models.CharField(max_length=40, default='')
    target_label = models.CharField(max_length=180, default='')
    detail = models.CharField(max_length=400, blank=True, default='')
    ip_address = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Super Admin Audit Log'
        verbose_name_plural = 'Super Admin Audit Logs'

    def __str__(self):
        actor_name = self.actor.username if self.actor else 'system'
        return f"[{self.action}] {actor_name} -> {self.target_label}"
