"""
Views & DRF API endpoints for AI Feed Studio Pro + Motion Feed + Poster Quota Enforcement.
RBAC strictly enforces `SPOC_ADMIN` (cross-tenant) and `OWNER` (own active tenant only).
"""
from django.contrib.auth.decorators import login_required
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import render
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import FeedStudioProject, Tenant
from .permissions import (
    IsSocifySPOCOrOwner,
    get_user_role,
    is_spoc_admin,
    resolve_socify_api_tenant,
)
from .demo_guard import ensure_seed_data_guarded, block_if_production
from .services.feed_studio_service import (
    PALETTE_PRESETS,
    PILLARS,
    consume_poster_quota,
    generate_feed_strategy_server,
    generate_slide_image_server,
    generate_slide_motion_server,
    get_or_create_feed_project,
    get_or_create_poster_quota,
    serialize_quota,
)
from .services.motion_feed_skill import MOTION_PRESETS, get_motion_skill_markdown
from .services.socify_strategist import strip_emojis


def _resolve_feed_studio_tenant(request):
    """
    Resolve tenant aktif untuk AI Feed Studio Pro dengan isolasi RBAC ketat:
    - SPOC_ADMIN (atau superuser) dan OWNER tenant terkait yang diizinkan.
    - Role lain (CREATIVE_LEAD, TECH_LEAD) serta akses lintas-tenant oleh OWNER ditolak HTTP 403.
    """
    ensure_seed_data_guarded()
    role = get_user_role(request.user)
    is_spoc = is_spoc_admin(request.user)

    if not is_spoc and role != 'OWNER':
        return None, [], False, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Halaman AI Feed Studio hanya untuk SPOC Admin dan Owner.'
        )

    profile = getattr(request.user, 'profile', None)
    user_tenant = getattr(profile, 'tenant', None)
    requested_slug = (request.GET.get('tenant') or request.POST.get('tenant_slug') or '').strip()

    if is_spoc:
        accessible_tenants = list(Tenant.objects.filter(is_active=True).order_by('company_name'))
        active_tenant = None
        if requested_slug:
            active_tenant = Tenant.objects.filter(slug=requested_slug, is_active=True).first()
            if not active_tenant:
                raise Http404('Tenant tidak ditemukan atau tidak aktif.')
        if not active_tenant:
            active_tenant = accessible_tenants[0] if accessible_tenants else None
        return active_tenant, accessible_tenants, True, None

    if not user_tenant or not user_tenant.is_active:
        return None, [], False, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Akun Owner belum terhubung ke Tenant aktif.'
        )

    if requested_slug and requested_slug != user_tenant.slug:
        return None, [user_tenant], False, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Anda tidak memiliki izin mengakses Feed Studio tenant lain.'
        )

    return user_tenant, [user_tenant], False, None


def _serialize_project(project: FeedStudioProject, tenant: Tenant, quota_dict: dict) -> dict:
    return {
        'tenantSlug': tenant.slug,
        'tenantName': tenant.company_name,
        'brand': {
            'name': project.brand_name or tenant.company_name,
            'handle': project.brand_handle or tenant.slug,
            'bio': project.brand_bio,
            'niche': project.niche_description,
            'audience': project.target_audience,
            'goal': project.campaign_goal or 'Brand Awareness',
            'typoStyle': project.typo_style or 'grotesk',
        },
        'palette': {
            'primary': project.color_primary or '#1C1917',
            'accent': project.color_accent or '#C59B76',
            'surface': project.color_surface or '#FAF8F5',
        },
        'generationMode': project.generation_mode or 'full_ai',
        'motion': {
            'preset': project.motion_preset or 'ken_burns',
            'durationSec': float(project.motion_duration_sec or 4.0),
            'loop': bool(project.motion_loop),
        },
        'posts': project.slides_json or [],
        'quota': quota_dict,
    }


@login_required(login_url='/login/')
def feed_studio_view(request):
    """Halaman utama AI Feed Studio Pro & Motion Feed terintegrasi dengan tema portal MDT."""
    active_tenant, accessible_tenants, is_admin, forbidden_res = _resolve_feed_studio_tenant(request)
    if forbidden_res:
        return forbidden_res

    project = get_or_create_feed_project(active_tenant)
    quota = get_or_create_poster_quota(active_tenant)
    quota_dict = serialize_quota(quota)

    studio_bootstrap = _serialize_project(project, active_tenant, quota_dict)
    studio_bootstrap['pillars'] = PILLARS
    studio_bootstrap['palettePresets'] = PALETTE_PRESETS
    studio_bootstrap['motionPresets'] = MOTION_PRESETS

    context = {
        'active_tenant': active_tenant,
        'accessible_tenants': accessible_tenants,
        'is_admin': is_admin,
        'user_role': get_user_role(request.user),
        'project': project,
        'quota': quota_dict,
        'pillars': PILLARS,
        'palette_presets': PALETTE_PRESETS,
        'motion_presets': MOTION_PRESETS,
        'motion_skill_excerpt': get_motion_skill_markdown()[:1400],
        'studio_bootstrap': studio_bootstrap,
    }
    return render(request, 'portal/feed_studio.html', context)


def _safe_int(val, default: int, lo: int, hi: int) -> int:
    try:
        parsed = int(val)
    except (TypeError, ValueError):
        parsed = default
    return max(lo, min(hi, parsed))


class FeedStudioSaveAPIView(APIView):
    """
    POST /api/v1/feed-studio/save/
    Menyimpan perubahan kustomisasi brand, palet, preset motion, dan 9 slide ke database.
    """
    permission_classes = [IsSocifySPOCOrOwner]

    def post(self, request, *args, **kwargs):
        data = request.data or {}
        tenant = resolve_socify_api_tenant(request, explicit_slug=data.get('tenant_slug'))
        project = get_or_create_feed_project(tenant)

        brand = data.get('brand') or {}
        palette = data.get('palette') or {}
        motion = data.get('motion') or {}
        posts = data.get('posts')

        if brand.get('name'):
            project.brand_name = strip_emojis(str(brand['name']))[:150]
        if brand.get('handle') is not None:
            project.brand_handle = strip_emojis(str(brand['handle'])).lstrip('@')[:100]
        if brand.get('bio') is not None:
            project.brand_bio = strip_emojis(str(brand['bio']))
        if brand.get('niche') is not None:
            project.niche_description = strip_emojis(str(brand['niche']))
        if brand.get('audience') is not None:
            project.target_audience = strip_emojis(str(brand['audience']))[:255]
        if brand.get('goal'):
            project.campaign_goal = strip_emojis(str(brand['goal']))[:80]
        if brand.get('typoStyle') in ('grotesk', 'geometric', 'editorial'):
            project.typo_style = brand['typoStyle']

        for attr, key in (('color_primary', 'primary'), ('color_accent', 'accent'), ('color_surface', 'surface')):
            val = str(palette.get(key) or '').strip()
            if val.startswith('#') and len(val) in (4, 7):
                setattr(project, attr, val)

        if data.get('generationMode') in ('full_ai', 'fast_studio'):
            project.generation_mode = data['generationMode']

        if motion.get('preset'):
            project.motion_preset = str(motion['preset'])[:30]
        if motion.get('durationSec') is not None:
            try:
                project.motion_duration_sec = max(2.0, min(8.0, float(motion['durationSec'])))
            except (TypeError, ValueError):
                pass
        if motion.get('loop') is not None:
            project.motion_loop = bool(motion['loop'])

        if isinstance(posts, list) and len(posts) == 9:
            cleaned_posts = []
            for idx, p in enumerate(posts):
                if not isinstance(p, dict):
                    continue
                img_url = p.get('imageUrl')
                if img_url and not (
                    isinstance(img_url, str)
                    and img_url.startswith(('data:image/', '/media/', 'https://image.pollinations.ai/'))
                ):
                    img_url = None
                raw_weight = str(p.get('textWeight') or 'black').strip()
                text_weight = raw_weight if raw_weight in ('normal', 'bold', 'black') else 'black'
                raw_color = str(p.get('textColor') or '').strip()
                text_color = raw_color if (raw_color.startswith('#') and len(raw_color) in (4, 7)) else ''
                raw_align = str(p.get('textAlign') or 'left').strip()
                text_align = raw_align if raw_align in ('left', 'center', 'right') else 'left'
                raw_filter = str(p.get('imageFilter') or 'none').strip()
                img_filter = raw_filter if raw_filter in ('none', 'warm', 'cool', 'contrast', 'matte', 'bw') else 'none'

                cleaned_posts.append({
                    'index': idx + 1,
                    'pillar': strip_emojis(str(p.get('pillar') or PILLARS[idx]['name']))[:40],
                    'badge': strip_emojis(str(p.get('badge') or ''))[:40],
                    'headline': strip_emojis(str(p.get('headline') or ''))[:120],
                    'subheadline': strip_emojis(str(p.get('subheadline') or ''))[:300],
                    'cta': strip_emojis(str(p.get('cta') or ''))[:40],
                    'layoutType': _safe_int(p.get('layoutType'), idx + 1, 1, 100),
                    'overlayOpacity': _safe_int(p.get('overlayOpacity'), 55, 10, 90),
                    'fontScale': _safe_int(p.get('fontScale'), 100, 75, 135),
                    'imagePrompt': strip_emojis(str(p.get('imagePrompt') or ''))[:600],
                    'imageUrl': img_url,
                    'caption': strip_emojis(str(p.get('caption') or '')),
                    'hashtags': strip_emojis(str(p.get('hashtags') or '')),
                    'motionPreset': str(p.get('motionPreset') or 'ken_burns')[:30],
                    'motionDirection': strip_emojis(str(p.get('motionDirection') or ''))[:400],
                    'textItalic': bool(p.get('textItalic', False)),
                    'textWeight': text_weight,
                    'textUppercase': True if p.get('textUppercase') is None else bool(p.get('textUppercase')),
                    'textColor': text_color,
                    'textAlign': text_align,
                    'headOffsetX': _safe_int(p.get('headOffsetX'), 0, -80, 80),
                    'headOffsetY': _safe_int(p.get('headOffsetY'), 0, -80, 80),
                    'imageFilter': img_filter,
                    'imageBrightness': _safe_int(p.get('imageBrightness'), 100, 75, 130),
                    'imageContrast': _safe_int(p.get('imageContrast'), 100, 80, 135),
                    'imageBlur': _safe_int(p.get('imageBlur'), 0, 0, 6),
                    'imageZoom': _safe_int(p.get('imageZoom'), 100, 100, 135),
                    'imagePosition': (str(p.get('imagePosition') or '50% 50%').strip()[:20] or '50% 50%'),
                    'imageSource': str(p.get('imageSource') or '')[:30],
                })
            if len(cleaned_posts) == 9:
                project.slides_json = cleaned_posts

        project.updated_by = request.user
        project.save()

        quota_dict = serialize_quota(get_or_create_poster_quota(tenant))
        return Response({'ok': True, 'quota': quota_dict})


class FeedStudioGenerateBatchAPIView(APIView):
    """
    POST /api/v1/feed-studio/generate-batch/
    Validasi & konsumsi 9 kuota poster di server, lalu generate strategi + copy + motion
    choreography 3x3 via Gemini (`ai_gateway.py`).
    """
    permission_classes = [IsSocifySPOCOrOwner]

    def post(self, request, *args, **kwargs):
        data = request.data or {}
        tenant = resolve_socify_api_tenant(request, explicit_slug=data.get('tenant_slug'))

        required_slots = 9
        allowed, quota_dict = consume_poster_quota(tenant, required_slots)
        if not allowed:
            return Response(
                {
                    'ok': False,
                    'code': 'QUOTA_EXCEEDED',
                    'error': (
                        f"Kuota poster tidak mencukupi untuk membuat 1 paket 3x3 (butuh {required_slots} poster, "
                        f"sisa kuota {quota_dict['poster_remaining']} dari {quota_dict['poster_total']})."
                    ),
                    'required': required_slots,
                    'quota': quota_dict,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        brand = data.get('brand') or {}
        palette = data.get('palette') or {}
        ref_image = str(data.get('refImageBase64') or '')

        result = generate_feed_strategy_server(
            tenant=tenant,
            brand_ctx=brand,
            palette=palette,
            ref_image_data_url=ref_image,
        )

        project = get_or_create_feed_project(tenant)
        project.brand_name = strip_emojis(str(brand.get('name') or project.brand_name))[:150]
        project.brand_handle = strip_emojis(str(brand.get('handle') or project.brand_handle)).lstrip('@')[:100]
        project.brand_bio = result['bio']
        project.niche_description = strip_emojis(str(brand.get('niche') or project.niche_description))
        project.target_audience = strip_emojis(str(brand.get('audience') or project.target_audience))[:255]
        project.campaign_goal = strip_emojis(str(brand.get('goal') or project.campaign_goal))[:80]
        if brand.get('typoStyle') in ('grotesk', 'geometric', 'editorial'):
            project.typo_style = brand['typoStyle']
        for attr, key in (('color_primary', 'primary'), ('color_accent', 'accent'), ('color_surface', 'surface')):
            val = str(palette.get(key) or '').strip()
            if val.startswith('#') and len(val) in (4, 7):
                setattr(project, attr, val)
        if data.get('generationMode') in ('full_ai', 'fast_studio'):
            project.generation_mode = data['generationMode']
        project.slides_json = result['posts']
        project.updated_by = request.user
        project.save()

        batch_token = TimestampSigner().sign(f"{tenant.id}:batch9")
        return Response({
            'ok': True,
            'bio': result['bio'],
            'posts': result['posts'],
            'source': result['source'],
            'batch_token': batch_token,
            'quota': quota_dict,
        })


class FeedStudioGenerateSlideImageAPIView(APIView):
    """
    POST /api/v1/feed-studio/generate-image/
    Generate 1 gambar poster (konsumsi 1 slot kuota kecuali `batch_reserved=True` dari batch 9 yang sudah memotong 9 slot).
    """
    permission_classes = [IsSocifySPOCOrOwner]

    def post(self, request, *args, **kwargs):
        data = request.data or {}
        tenant = resolve_socify_api_tenant(request, explicit_slug=data.get('tenant_slug'))

        # Only honor batch_reserved when accompanied by a valid signed batch_token for this tenant
        consume_slot = True
        if data.get('batch_reserved') and data.get('batch_token'):
            try:
                unsigned = TimestampSigner().unsign(str(data['batch_token']), max_age=600)
                if unsigned == f"{tenant.id}:batch9":
                    consume_slot = False
            except (BadSignature, SignatureExpired):
                consume_slot = True

        if consume_slot:
            allowed, quota_dict = consume_poster_quota(tenant, 1)
            if not allowed:
                return Response(
                    {
                        'ok': False,
                        'code': 'QUOTA_EXCEEDED',
                        'error': (
                            f"Kuota poster habis ({quota_dict['poster_used']}/{quota_dict['poster_total']} terpakai). "
                            "Tidak dapat me-regenerate gambar AI baru."
                        ),
                        'required': 1,
                        'quota': quota_dict,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            quota_dict = serialize_quota(get_or_create_poster_quota(tenant))

        palette = data.get('palette') or {}
        image_prompt = str(data.get('imagePrompt') or '')
        img_result = generate_slide_image_server(tenant=tenant, image_prompt=image_prompt, palette=palette)

        slide_idx = data.get('slideIndex')
        if img_result.get('image_url') and isinstance(slide_idx, int) and 0 <= slide_idx < 9:
            project = get_or_create_feed_project(tenant)
            slides = list(project.slides_json or [])
            if len(slides) == 9:
                slides[slide_idx]['imageUrl'] = img_result['image_url']
                project.slides_json = slides
                project.updated_by = request.user
                project.save(update_fields=['slides_json', 'updated_by', 'updated_at'])

        return Response({
            'ok': True,
            'image_url': img_result['image_url'],
            'source': img_result['source'],
            'quota': quota_dict,
        })


class FeedStudioGenerateMotionAPIView(APIView):
    """
    POST /api/v1/feed-studio/generate-motion/
    Generate arahan koreografi Motion Feed via Gemini (`ai_gateway` + `motion_feed_skill`).
    """
    permission_classes = [IsSocifySPOCOrOwner]

    def post(self, request, *args, **kwargs):
        data = request.data or {}
        tenant = resolve_socify_api_tenant(request, explicit_slug=data.get('tenant_slug'))

        slide = data.get('slide') or {}
        preset_key = str(data.get('motionPreset') or slide.get('motionPreset') or 'ken_burns')
        motion_res = generate_slide_motion_server(tenant=tenant, slide=slide, preset_key=preset_key)

        slide_idx = data.get('slideIndex')
        if isinstance(slide_idx, int) and 0 <= slide_idx < 9:
            project = get_or_create_feed_project(tenant)
            slides = list(project.slides_json or [])
            if len(slides) == 9:
                slides[slide_idx]['motionPreset'] = motion_res['motionPreset']
                slides[slide_idx]['motionDirection'] = motion_res['motionDirection']
                project.slides_json = slides
                project.updated_by = request.user
                project.save(update_fields=['slides_json', 'updated_by', 'updated_at'])

        return Response({'ok': True, **motion_res})
