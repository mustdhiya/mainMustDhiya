---
name: motion-feed-choreography
description: Reusable choreography rules, preset specifications, timing curves, and AI art-direction prompt templates for animating 4:5 Instagram Feed Studio artboards and iPhone feed previews into Motion Feeds (WebM/GIF).
---

# Motion Feed Choreography Skill

Use this skill whenever generating AI motion direction (`motionDirection`), selecting or applying motion presets (`motionPreset`), or rendering animated 4:5 motion exports (`WebM` / `GIF`) for a tenant's 3x3 Instagram Feed.

## 1. Core Choreography Rules (4:5 Portrait, 1080×1350)
- **Zero-Emoji Rule:** All text, badges, captions, and motion direction notes must contain zero emojis.
- **Legibility First:** Typography must remain crisp and legible across the full timeline (`t = 0.0s` to `duration`). Never obscure the headline behind moving overlays.
- **Pillar-Aware Pacing:**
  - Slides 1, 4, 8 (Hero, Action, Lifestyle) favor smooth cinematic camera motion (`ken_burns`, `parallax_stagger`).
  - Slides 2, 5, 6 (Proof, Compare, Tips) favor structured sequential reveals (`kinetic_type`, `editorial_wipe`).
  - Slides 3, 7, 9 (Showcase, Offer, Direct CTA) favor focal callout energy (`pulse_spotlight`, `kinetic_type`).
- **Duration Window:** Standard loop duration is `2.5s` to `6.0s` (default `4.0s`) with `cubic-bezier(0.22, 1, 0.36, 1)` ease-out transitions.

## 2. Preset Behaviors & Layer Timings
| Preset Key | Camera / Background | Typography Layer | Accent / CTA Cue | Best Pillars |
|---|---|---|---|---|
| `ken_burns` | Scale `1.00 -> 1.12`, gentle pan `-2% -> +2%` | Subtle rise `10px -> 0` (`0.0s–0.7s`) | Steady anchor + soft sheen | Hero, Lifestyle, Showcase |
| `kinetic_type` | Soft ambient breathe `1.00 -> 1.04` | Staggered entrance: Badge (`0.0s`), Headline (`0.2s`), Subheadline (`0.45s`) | CTA pops at `0.75s` | Tips, Proof, Compare |
| `parallax_stagger` | Background pan `+3%` opposite to card `-2%` | Depth slide-in `18px -> 0` | Floating badge counter-shift | Action, Showcase, Hero |
| `pulse_spotlight` | Vignette & radial key-light breath (`0%–100%`) | Crisp bold lockup (`1.00 -> 1.02` emphasis) | Accent CTA rhythmic pulse (`1.2s` cycle) | Offer, Direct CTA |
| `editorial_wipe` | Curtain accent bar sweeps `0% -> 100%` (`0.0s–0.6s`) | Serif/Grotesk mask reveal from bottom | Top/bottom hairline rule draws across | Magazine, Showcase |
| `none` | Static locked frame (`1.00`) | Static high-contrast lockup | Static badge & CTA | Static print/poster export |

## 3. AI Motion Direction Prompt Schema
When asking Gemini to generate motion direction for a slide, instruct it to return concise JSON:
- `motion_preset`: one of `ken_burns`, `kinetic_type`, `parallax_stagger`, `pulse_spotlight`, `editorial_wipe`
- `motion_direction`: 1–2 crisp sentences in Indonesian describing:
  1. Camera/background move (`0.0s–duration`),
  2. Typography stagger sequence,
  3. CTA focal beat & mood aligned with brand voice.
