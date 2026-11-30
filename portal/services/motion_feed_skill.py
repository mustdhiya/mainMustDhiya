"""
Reusable Motion Feed Choreography Skill & Prompt Builder.
Reads choreography specs from `portal/skills/motion-feed/SKILL.md` and exposes
structured presets, pillar defaults, and Gemini prompt templates for Motion Feed.
"""
from pathlib import Path

SKILL_MD_PATH = Path(__file__).resolve().parent.parent / 'skills' / 'motion-feed' / 'SKILL.md'

MOTION_PRESETS = [
    {
        'key': 'ken_burns',
        'label': 'Ken Burns Pan & Zoom',
        'badge': 'CINEMATIC',
        'description': 'Zoom halus 1.00 -> 1.12 disertai geser kamera sinematik dengan tipografi stabil.',
        'default_direction': '0.0s-4.0s: Kamera zoom-in halus 12% ke titik fokus visual; badge & headline muncul elegan 0.2s dengan ease-out.',
    },
    {
        'key': 'kinetic_type',
        'label': 'Kinetic Typography',
        'badge': 'STAGGER',
        'description': 'Masuk bertahap Badge (0.0s) -> Headline (0.2s) -> Subheadline (0.45s) -> CTA pop (0.75s).',
        'default_direction': '0.0s: Badge masuk dari kiri; 0.2s: Headline slide-up tegas; 0.5s: Subheadline fade-in; 0.8s: CTA pop fokus.',
    },
    {
        'key': 'parallax_stagger',
        'label': 'Parallax Depth & Stagger',
        'badge': 'DEPTH 3D',
        'description': 'Latar dan lapisan kartu bergerak berlawanan arah menciptakan kedalaman 3D.',
        'default_direction': '0.0s-4.0s: Latar bergeser +3% sementara kartu konten bergerak berlawanan -2% untuk efek parallax berlapis.',
    },
    {
        'key': 'pulse_spotlight',
        'label': 'Spotlight Pulse',
        'badge': 'CONVERSION',
        'description': 'Sorotan aksen berdenyut lembut pada badge promo dan tombol CTA untuk memacu klik.',
        'default_direction': '0.0s-4.0s: Key-light aksen menyala ritmis di belakang penawaran; tombol CTA memantul lembut tiap 1.4 detik.',
    },
    {
        'key': 'editorial_wipe',
        'label': 'Editorial Wipe & Reveal',
        'badge': 'MAGAZINE',
        'description': 'Tirai aksen membuka foto beresolusi tinggi diikuti garis editorial dan tipografi.',
        'default_direction': '0.0s-0.7s: Sapuan garis aksen membuka kanvas visual; 0.7s-4.0s: Tipografi editorial naik perlahan dengan kontras tinggi.',
    },
    {
        'key': 'none',
        'label': 'Static Editorial',
        'badge': 'STATIC',
        'description': 'Frame statis tanpa animasi — cocok untuk ekspor poster cetak atau feed klasik.',
        'default_direction': 'Frame statis terkunci penuh untuk keterbacaan maksimal tanpa gerakan.',
    },
]

MOTION_PRESET_MAP = {p['key']: p for p in MOTION_PRESETS}

# Default motion preset mapped by slide index (1..9) per Motion Feed Skill rules
PILLAR_DEFAULT_MOTION = {
    1: 'ken_burns',
    2: 'kinetic_type',
    3: 'editorial_wipe',
    4: 'parallax_stagger',
    5: 'kinetic_type',
    6: 'kinetic_type',
    7: 'pulse_spotlight',
    8: 'ken_burns',
    9: 'pulse_spotlight',
}


def get_motion_skill_markdown() -> str:
    """Load the reusable Motion Feed SKILL.md rules."""
    try:
        return SKILL_MD_PATH.read_text(encoding='utf-8')
    except OSError:
        return ''


MOTION_FEED_SKILL_PROMPT = """ATURAN SKILL MOTION FEED (4:5 · 1080x1350):
- Pilih `motionPreset` dari: ken_burns, kinetic_type, parallax_stagger, pulse_spotlight, editorial_wipe.
- Hero/Action/Lifestyle -> ken_burns atau parallax_stagger; Proof/Compare/Tips -> kinetic_type atau editorial_wipe; Offer/CTA -> pulse_spotlight.
- Tulis `motionDirection` (1-2 kalimat bahasa Indonesia, TANPA emoji) berisi arahan kamera (0.0s-4.0s), urutan masuk tipografi, dan beat fokus CTA."""


def get_preset_meta(preset_key: str) -> dict:
    return MOTION_PRESET_MAP.get(preset_key, MOTION_PRESET_MAP['ken_burns'])


def build_motion_direction_prompt(brand_name: str, brand_voice: str, slide: dict, preset_key: str) -> str:
    preset = get_preset_meta(preset_key)
    return (
        f"Kamu adalah Motion Art Director untuk brand {brand_name} (brand voice: {brand_voice}).\n"
        f"{MOTION_FEED_SKILL_PROMPT}\n\n"
        f"SLIDE:\n"
        f"- Pilar: {slide.get('pillar', 'Hero Hook')}\n"
        f"- Badge: {slide.get('badge', '')}\n"
        f"- Headline: {slide.get('headline', '')}\n"
        f"- CTA: {slide.get('cta', '')}\n"
        f"- Preset dipilih: {preset['key']} ({preset['label']} — {preset['description']})\n\n"
        f"Kembalikan JSON object valid TANPA markdown:\n"
        f'{{"motionPreset": "{preset["key"]}", "motionDirection": "arahan koreografi 1-2 kalimat bahasa Indonesia tanpa emoji"}}'
    )
