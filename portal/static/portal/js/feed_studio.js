/**
 * AI Feed Studio Pro + Motion Feed Choreography & Poster Quota Engine
 * All AI strategy, vision, image & motion generation routes strictly through Django APIs.
 */
(function () {
  const bootEl = document.getElementById('feed-studio-bootstrap');
  if (!bootEl) return;
  const BOOT = JSON.parse(bootEl.textContent || '{}');

  const PILLARS = BOOT.pillars || [];
  const MOTION_PRESETS = BOOT.motionPresets || [];

  const state = {
    tenantSlug: BOOT.tenantSlug || '',
    brand: Object.assign({
      name: 'Brand',
      handle: 'brand',
      bio: '',
      niche: '',
      audience: '',
      goal: 'Brand Awareness',
      typoStyle: 'grotesk',
    }, BOOT.brand || {}),
    palette: Object.assign({
      primary: '#1C1917',
      accent: '#C59B76',
      surface: '#FAF8F5',
    }, BOOT.palette || {}),
    generationMode: BOOT.generationMode || 'full_ai',
    motion: Object.assign({
      preset: 'ken_burns',
      durationSec: 4.0,
      loop: true,
      playing: true,
    }, BOOT.motion || {}),
    quota: Object.assign({
      period_month: 'November 2026',
      poster_total: 20,
      poster_used: 0,
      poster_remaining: 20,
      poster_usage_percent: 0,
    }, BOOT.quota || {}),
    refImageBase64: null,
    refMimeType: 'image/png',
    extractedPalette: null,
    posts: Array.isArray(BOOT.posts) ? BOOT.posts : [],
    completedFlags: Array(9).fill(true),
    selectedIndex: 0,
    detailIndex: null,
    zoom: 100,
  };

  let isGenerating = false;
  let skipRequested = false;
  let generationRunId = 0;
  let saveDebounce = null;
  let phoneDebounce = null;
  let wysiwygEditMode = true;
  let photoPanMode = false;
  let activeWysiwygField = 'headline';
  const undoStack = [];
  const redoStack = [];
  const MAX_UNDO = 30;

  function cloneSnapshot() {
    return JSON.stringify({ posts: state.posts, palette: state.palette });
  }

  function pushUndoSnapshot() {
    const snap = cloneSnapshot();
    if (undoStack.length && undoStack[undoStack.length - 1] === snap) return;
    undoStack.push(snap);
    if (undoStack.length > MAX_UNDO) undoStack.shift();
    redoStack.length = 0;
    syncWysiwygToolbar();
  }

  window.wysiwygUndo = function () {
    if (!undoStack.length) return;
    redoStack.push(cloneSnapshot());
    const prev = JSON.parse(undoStack.pop());
    if (Array.isArray(prev.posts)) state.posts = prev.posts;
    if (prev.palette) state.palette = prev.palette;
    renderAllViews();
    scheduleServerSave();
    showToast('Undo diterapkan.');
  };

  window.wysiwygRedo = function () {
    if (!redoStack.length) return;
    undoStack.push(cloneSnapshot());
    const next = JSON.parse(redoStack.pop());
    if (Array.isArray(next.posts)) state.posts = next.posts;
    if (next.palette) state.palette = next.palette;
    renderAllViews();
    scheduleServerSave();
    showToast('Redo diterapkan.');
  };

  // Expose state read-only accessor for inspector buttons
  window.feedStudioState = state;

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(';') : [];
    for (const raw of cookies) {
      const c = raw.trim();
      if (c.startsWith(name + '=')) return decodeURIComponent(c.slice(name.length + 1));
    }
    return '';
  }

  async function postJson(url, payload) {
    const res = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': getCookie('csrftoken'),
      },
      body: JSON.stringify(Object.assign({ tenant_slug: state.tenantSlug }, payload || {})),
    });
    const data = await res.json().catch(() => ({ ok: false, error: 'Invalid server response' }));
    return { ok: res.ok, status: res.status, data };
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function hexToRgba(hex, alpha) {
    if (alpha === undefined) alpha = 1;
    const clean = (hex || '#1C1917').replace('#', '');
    const full = clean.length === 3 ? clean.split('').map((x) => x + x).join('') : clean;
    const num = parseInt(full, 16) || 0;
    return `rgba(${(num >> 16) & 255}, ${(num >> 8) & 255}, ${num & 255}, ${alpha})`;
  }

  function shadeHex(hex, percent) {
    const clean = (hex || '#1C1917').replace('#', '');
    const full = clean.length === 3 ? clean.split('').map((x) => x + x).join('') : clean;
    const num = parseInt(full, 16) || 0;
    const r = Math.min(255, Math.max(0, ((num >> 16) & 255) + percent));
    const g = Math.min(255, Math.max(0, ((num >> 8) & 255) + percent));
    const b = Math.min(255, Math.max(0, (num & 255) + percent));
    return `#${((1 << 24) + (r << 16) + (g << 8) + b).toString(16).slice(1)}`;
  }

  function getContrastColor(hex) {
    const clean = (hex || '#C59B76').replace('#', '');
    const full = clean.length === 3 ? clean.split('').map((x) => x + x).join('') : clean;
    const num = parseInt(full, 16) || 0;
    const r = (num >> 16) & 255, g = (num >> 8) & 255, b = num & 255;
    return (r * 299 + g * 587 + b * 114) / 1000 >= 145 ? '#1C1917' : '#FFFFFF';
  }

  function getFontFamilyCSS() {
    if (state.brand.typoStyle === 'geometric') return "'Space Grotesk', sans-serif";
    if (state.brand.typoStyle === 'editorial') return "'Playfair Display', Georgia, serif";
    return "'Plus Jakarta Sans', sans-serif";
  }

  function getFontClass() {
    if (state.brand.typoStyle === 'geometric') return 'font-geometric';
    if (state.brand.typoStyle === 'editorial') return 'font-editorial';
    return 'font-grotesk';
  }

  function getBrandInitials(name) {
    const words = (name || 'AF').trim().split(/\s+/);
    if (words.length >= 2) return (words[0][0] + words[1][0]).toUpperCase();
    return (name || 'AF').slice(0, 2).toUpperCase();
  }

  // Procedural studio visual fallback (zero-CORS, crisp editorial geometry)
  function generateStudioProceduralVisual(postIndex, palette) {
    const w = 720, h = 900;
    const c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    const ctx = c.getContext('2d');
    const pHex = (palette && palette.primary) || '#1C1917';
    const aHex = (palette && palette.accent) || '#C59B76';
    const isLight = Boolean(palette && palette.isLight);

    const bg = ctx.createLinearGradient(0, 0, w, h);
    if (isLight) {
      bg.addColorStop(0, shadeHex(pHex, 8));
      bg.addColorStop(0.55, pHex);
      bg.addColorStop(1, shadeHex(pHex, -10));
    } else {
      bg.addColorStop(0, shadeHex(pHex, 20));
      bg.addColorStop(0.55, pHex);
      bg.addColorStop(1, shadeHex(pHex, -32));
    }
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    const lightX = (postIndex % 3 === 0) ? w * 0.78 : (postIndex % 3 === 1 ? w * 0.25 : w * 0.5);
    const lightY = h * (0.22 + (postIndex % 4) * 0.12);
    const rad = ctx.createRadialGradient(lightX, lightY, 10, lightX, lightY, w * 0.75);
    rad.addColorStop(0, hexToRgba(aHex, isLight ? 0.22 : 0.38));
    rad.addColorStop(0.45, hexToRgba(aHex, isLight ? 0.08 : 0.10));
    rad.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = rad;
    ctx.fillRect(0, 0, w, h);

    const rad2 = ctx.createRadialGradient(w - lightX, h * 0.82, 20, w - lightX, h * 0.82, w * 0.65);
    rad2.addColorStop(0, isLight ? 'rgba(28,25,23,0.05)' : 'rgba(255,255,255,0.14)');
    rad2.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = rad2;
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    ctx.strokeStyle = isLight ? 'rgba(28,25,23,0.10)' : 'rgba(255,255,255,0.16)';
    ctx.lineWidth = 2;
    if (postIndex % 3 === 0) {
      ctx.beginPath();
      ctx.moveTo(w * 0.08, h); ctx.lineTo(w * 0.30, h * 0.44);
      ctx.lineTo(w * 0.70, h * 0.44); ctx.lineTo(w * 0.92, h);
      ctx.moveTo(w * 0.5, h * 0.44); ctx.lineTo(w * 0.5, h);
      ctx.moveTo(w * 0.18, h * 0.68); ctx.lineTo(w * 0.82, h * 0.68);
      ctx.stroke();
      ctx.fillStyle = hexToRgba(aHex, isLight ? 0.32 : 0.82);
      ctx.beginPath();
      ctx.arc(w * 0.66, h * 0.52, 46, 0, Math.PI * 2);
      ctx.fill();
    } else if (postIndex % 3 === 1) {
      for (let r = 90; r <= 340; r += 62) {
        ctx.beginPath();
        ctx.arc(w * 0.52, h * 0.46, r, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.fillStyle = hexToRgba(aHex, isLight ? 0.10 : 0.14);
      ctx.beginPath();
      ctx.moveTo(0, h * 0.12); ctx.lineTo(w, h * 0.36);
      ctx.lineTo(w, h * 0.58); ctx.lineTo(0, h * 0.34);
      ctx.closePath(); ctx.fill();
    } else {
      for (let gx = 90; gx < w; gx += 90) { ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, h); ctx.stroke(); }
      for (let gy = 110; gy < h; gy += 110) { ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(w, gy); ctx.stroke(); }
      ctx.fillStyle = hexToRgba(aHex, isLight ? 0.12 : 0.22);
      ctx.fillRect(w * 0.18, h * 0.28, w * 0.64, h * 0.42);
      ctx.strokeStyle = hexToRgba(aHex, isLight ? 0.38 : 0.7);
      ctx.lineWidth = 3;
      ctx.strokeRect(w * 0.18, h * 0.28, w * 0.64, h * 0.42);
    }
    ctx.restore();

    return c.toDataURL('image/jpeg', 0.9);
  }

  function showToast(msg, isError) {
    const el = document.getElementById('studioToast');
    const txt = document.getElementById('studioToastText');
    const dot = document.getElementById('studioToastDot');
    if (!el || !txt) return;
    txt.textContent = msg;
    if (dot) dot.className = isError ? 'w-2 h-2 rounded-full bg-red-500 shrink-0' : 'w-2 h-2 rounded-full bg-sage shrink-0';
    el.classList.remove('translate-y-24', 'opacity-0');
    clearTimeout(window._studioToastTimer);
    window._studioToastTimer = setTimeout(() => {
      el.classList.add('translate-y-24', 'opacity-0');
    }, 3400);
  }

  // Update Quota HUD across header, setup modal, and inspector
  function updateQuotaUI(quota) {
    if (quota) state.quota = quota;
    const q = state.quota;
    const rem = Number(q.poster_remaining || 0);
    const total = Number(q.poster_total || 0);
    const used = Number(q.poster_used || 0);
    const pct = total > 0 ? Math.min(100, Math.round((used / total) * 100)) : 0;

    const pill = document.getElementById('quotaHeaderPill');
    const text = document.getElementById('quotaHeaderText');
    const setupBanner = document.getElementById('setupQuotaNotice');
    const setupBar = document.getElementById('setupQuotaBar');
    const btnGenBatch = document.getElementById('btnConfirmBatchGen');
    const btnRegen = document.getElementById('btnInspRegenAI');

    if (text) text.textContent = `Kuota: ${rem}/${total}`;
    if (pill) {
      pill.classList.toggle('border-red-300', rem < 1);
      pill.classList.toggle('bg-red-50', rem < 1);
      pill.classList.toggle('text-red-800', rem < 1);
      pill.classList.toggle('border-amber-300', rem >= 1 && rem < 9);
      pill.classList.toggle('bg-amber-50', rem >= 1 && rem < 9);
    }
    if (setupBanner) {
      if (rem >= 9) {
        setupBanner.innerHTML = `<strong class="text-sage">Kuota Cukup:</strong> Sisa <strong>${rem}</strong> dari ${total} slot poster (${q.period_month}). Generate paket 3x3 akan memakai <strong>9 slot</strong>.`;
        setupBanner.className = 'rounded-2xl border border-sage/30 bg-sage-light/60 p-3 text-xs text-charcoal';
      } else if (rem >= 1) {
        setupBanner.innerHTML = `<strong class="text-amber-900">Kuota Tidak Cukup untuk 9 Feed:</strong> Tersisa <strong>${rem}</strong> dari ${total} slot (butuh 9). Anda masih bisa melakukan <em>Regenerate Single Slide</em> atau edit manual.`;
        setupBanner.className = 'rounded-2xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950';
      } else {
        setupBanner.innerHTML = `<strong class="text-red-800">Kuota Poster Habis (0/${total}):</strong> Hubungi Admin MDT atau upgrade paket untuk menambah kuota poster bulan ini.`;
        setupBanner.className = 'rounded-2xl border border-red-300 bg-red-50 p-3 text-xs text-red-900';
      }
    }
    if (setupBar) setupBar.value = pct;
    if (btnGenBatch) {
      btnGenBatch.disabled = rem < 9;
      btnGenBatch.classList.toggle('opacity-50', rem < 9);
      btnGenBatch.classList.toggle('cursor-not-allowed', rem < 9);
    }
    if (btnRegen) {
      btnRegen.disabled = rem < 1;
      btnRegen.classList.toggle('opacity-50', rem < 1);
    }
  }

  function effectiveMotionPreset(post) {
    if (!state.motion.playing) return 'none';
    return (post && post.motionPreset) || state.motion.preset || 'ken_burns';
  }

  function motionClassAttr(post, compact, opts) {
    if (opts && opts.forExport) return '';
    const preset = effectiveMotionPreset(post);
    if (!preset || preset === 'none' || compact) return '';
    return `motion-active motion-${preset}`;
  }

  // -------------------------------------------------------------------------
  // PROMPT BLUEPRINT DETECTION & VISUAL GRADING HELPERS
  // -------------------------------------------------------------------------
  function hasRealGeneratedImage(post) {
    if (!post || !post.imageUrl) return false;
    if (post.imageSource === 'procedural') return false;
    const url = String(post.imageUrl).trim();
    if (!url || url.startsWith('data:image/svg+xml')) return false;
    return true;
  }

  function getSlideFilterCss(post) {
    const preset = (post && post.imageFilter) || 'none';
    const brightness = Number(post?.imageBrightness ?? 100);
    const contrast = Number(post?.imageContrast ?? 100);
    const blur = Number(post?.imageBlur ?? 0);
    const parts = [];
    if (preset === 'warm') parts.push('sepia(0.24) saturate(1.18)');
    else if (preset === 'cool') parts.push('hue-rotate(12deg) saturate(1.06)');
    else if (preset === 'contrast') parts.push('contrast(1.18) saturate(1.12)');
    else if (preset === 'matte') parts.push('contrast(0.9) saturate(0.88)');
    else if (preset === 'bw') parts.push('grayscale(1) contrast(1.12)');
    if (brightness !== 100) parts.push(`brightness(${(brightness / 100).toFixed(2)})`);
    if (contrast !== 100) parts.push(`contrast(${(contrast / 100).toFixed(2)})`);
    if (blur > 0) parts.push(`blur(${blur}px)`);
    return parts.length ? parts.join(' ') : 'none';
  }

  function buildExternalPromptStripHTML(post, idx) {
    if (!wysiwygEditMode || hasRealGeneratedImage(post) || !state.completedFlags[idx]) return '';
    const promptText = String(post.imagePrompt || `Editorial 4:5 photography for ${state.brand.name || 'brand'}`).trim();
    return `
      <details class="prompt-faq rounded-xl border border-sand-300/75 bg-white/80 text-left transition hover:bg-white">
        <summary class="flex cursor-pointer items-center justify-between gap-1.5 px-2.5 py-1.5 select-none">
          <span class="inline-flex min-w-0 items-center gap-1 font-mono text-[9px] font-bold uppercase tracking-wider text-charcoal-muted">
            <svg class="prompt-faq-chevron h-3 w-3 shrink-0 text-amber-700 transition-transform duration-200" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>
            <span class="truncate">Prompt AI</span>
          </span>
          <button type="button" onclick="event.preventDefault(); event.stopPropagation(); window.regenerateSingleSlideImage(${idx})"
                  class="shrink-0 rounded-md bg-charcoal px-2 py-0.5 text-[8.5px] font-bold text-sand-50 hover:bg-charcoal/90 transition">
            Generate
          </button>
        </summary>
        <div class="border-t border-sand-200/80 px-2.5 pb-2 pt-1.5">
          <p class="font-mono text-[8.5px] leading-relaxed text-charcoal-subtle">${escapeHtml(promptText)}</p>
          <div class="mt-1.5 flex items-center gap-1.5">
            <button type="button" onclick="event.stopPropagation(); window.copySlideImagePrompt(${idx})"
                    class="rounded-md border border-sand-300 bg-sand-50 px-2 py-0.5 text-[8.5px] font-bold text-charcoal hover:bg-sand-100 transition">
              Copy
            </button>
            <button type="button" onclick="event.stopPropagation(); window.openSlidePromptInInspector(${idx})"
                    class="rounded-md border border-sand-300 bg-sand-50 px-2 py-0.5 text-[8.5px] font-bold text-sage hover:bg-sand-100 transition">
              Edit Prompt
            </button>
          </div>
        </div>
      </details>
    `;
  }

  function decoratePosterOutput(rawHtml, post, compact, opts) {
    const filterCss = getSlideFilterCss(post);
    const imgPos = (post && post.imagePosition) || '50% 50%';
    const zoom = Number(post?.imageZoom ?? 100);
    const imgStyles = [`object-position:${imgPos}`];
    if (filterCss !== 'none') imgStyles.push(`filter:${filterCss}`);
    if (zoom !== 100 && (!state.motion.playing || (opts && opts.forExport))) {
      imgStyles.push(`transform:scale(${(zoom / 100).toFixed(2)})`);
    }
    const imgStyleAttr = `style="${imgStyles.join(';')}"`;

    return rawHtml.replace(/m-layer-bg"/g, `m-layer-bg" ${imgStyleAttr}`);
  }

  // -------------------------------------------------------------------------
  // 100 DISTINCT EDITORIAL POSTER STYLES (10 Archetypes x 10 Skins)
  // -------------------------------------------------------------------------
  function renderPosterHTML(post, compact, opts) {
    const styleDef = typeof window.getFeedStyleById === 'function'
      ? window.getFeedStyleById(post.layoutType || post.index || 1)
      : null;
    const skinPalette = (styleDef && styleDef.skin && styleDef.skin.bgColor)
      ? {
          primary: styleDef.skin.bgColor,
          accent: styleDef.skin.accentColor || state.palette.accent,
          isLight: styleDef.skin.bgMode === 'light',
        }
      : { primary: state.palette.primary, accent: state.palette.accent, isLight: false };
    const imgSrc = post.imageUrl || generateStudioProceduralVisual((post.index || 1) - 1, skinPalette);
    const isExport = Boolean(opts && opts.forExport);
    const allowWysiwyg = Boolean(wysiwygEditMode && !compact && !isExport && !photoPanMode);
    if (typeof window.renderStyledPosterInnerHTML === 'function') {
      const inner = window.renderStyledPosterInnerHTML(post, state, compact, {
        escapeHtml,
        getContrastColor,
        hexToRgba,
        motionClassAttr: (p, c) => motionClassAttr(p, c, opts),
        imgSrc,
        wysiwyg: allowWysiwyg,
      });
      return decoratePosterOutput(inner, post, compact, opts);
    }
    return decoratePosterOutput(renderPosterInnerHTML(post, compact), post, compact, opts);
  }

  function renderPosterInnerHTML(post, compact) {
    const { primary, accent, surface } = state.palette;
    const accentText = getContrastColor(accent);
    const fontCls = getFontClass();
    const overlayAlpha = ((post.overlayOpacity ?? 55) / 100).toFixed(2);
    const scale = (post.fontScale ?? 100) / 100;
    const imgSrc = post.imageUrl || generateStudioProceduralVisual((post.index || 1) - 1, state.palette);
    const handleStr = `@${(state.brand.handle || 'brand').replace('@', '').toUpperCase()}`;
    const brandUpper = (state.brand.name || 'BRAND').toUpperCase();
    const lt = Number(post.layoutType) || post.index || 1;
    const motionCls = motionClassAttr(post, compact);
    const dur = `${Number(state.motion.durationSec || 4.0).toFixed(1)}s`;
    const iter = state.motion.loop ? 'infinite' : '1';
    const motionStyle = `--motion-dur:${dur};--motion-iter:${iter};`;

    const hSize = compact ? `${(8.5 * scale).toFixed(1)}px` : `${(12.5 * scale).toFixed(1)}px`;
    const sSize = compact ? '6px' : '8.5px';
    const pad = compact ? 'p-1.5' : 'p-2.5';

    const footer = compact ? '' : `
      <div class="pt-1 mt-1 border-t border-white/15 flex items-center justify-between gap-1.5 text-[7.5px] font-bold tracking-wider uppercase text-white/80 z-10 shrink-0 m-layer-footer">
        <span class="min-w-0 truncate">${escapeHtml(handleStr)}</span>
        <span class="shrink-0 whitespace-nowrap opacity-75">0${post.index}/09</span>
      </div>
    `;

    if (lt === 1) {
      return `
        <div class="w-full h-full ${pad} flex flex-col justify-between text-white relative overflow-hidden ${fontCls} ${motionCls}" style="background:${primary};${motionStyle}">
          <div class="flex items-center justify-between gap-1 z-10 shrink-0 m-layer-badge">
            <span class="min-w-0 text-[7.5px] font-extrabold tracking-widest uppercase opacity-90 truncate">${escapeHtml(brandUpper)}</span>
            <span class="px-1.5 py-0.5 rounded text-[7px] font-extrabold uppercase shrink-0" style="background:${accent};color:${accentText};">${escapeHtml(post.badge)}</span>
          </div>
          <div class="my-1 z-10 shrink-0 m-layer-head">
            <h3 class="break-words line-clamp-2 font-extrabold uppercase leading-[1.06] tracking-tight" style="font-size:${hSize};color:${surface};">${escapeHtml(post.headline)}</h3>
            ${!compact ? `<p class="mt-0.5 leading-tight text-white/80 line-clamp-1 m-layer-sub" style="font-size:${sSize};">${escapeHtml(post.subheadline)}</p>` : ''}
          </div>
          <div class="flex-1 min-h-[42px] relative rounded-lg overflow-hidden border border-white/15 my-0.5">
            <img src="${imgSrc}" alt="" class="w-full h-full object-cover m-layer-bg" />
            <div class="absolute inset-0" style="background:linear-gradient(180deg, transparent 25%, rgba(0,0,0,${overlayAlpha}) 100%);"></div>
            ${!compact ? `<span class="absolute bottom-1.5 right-1.5 px-1.5 py-0.5 rounded-full text-[7px] font-extrabold uppercase shadow m-layer-cta" style="background:${accent};color:${accentText};">${escapeHtml(post.cta)}</span>` : ''}
          </div>
          ${footer}
        </div>
      `;
    }

    if (lt === 2) {
      const starSvg = `<svg class="${compact ? 'w-2 h-2' : 'w-2.5 h-2.5'}" viewBox="0 0 24 24" fill="${accent}"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>`;
      return `
        <div class="w-full h-full relative flex flex-col justify-between ${pad} text-white overflow-hidden ${fontCls} ${motionCls}" style="background:${primary};${motionStyle}">
          <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover m-layer-bg" />
          <div class="absolute inset-0" style="background:linear-gradient(180deg, ${hexToRgba(primary, 0.72)} 0%, ${hexToRgba(primary, overlayAlpha)} 55%, ${hexToRgba(primary, 0.92)} 100%);"></div>
          <div class="relative z-10 flex items-center justify-between gap-1 m-layer-badge">
            <span class="shrink-0 whitespace-nowrap px-1.5 py-0.5 rounded text-[7px] font-extrabold uppercase" style="background:${accent};color:${accentText};">${escapeHtml(post.badge)}</span>
            <span class="min-w-0 truncate text-[7.5px] font-bold tracking-wider uppercase opacity-85">${escapeHtml(brandUpper)}</span>
          </div>
          <div class="relative z-10 my-auto m-layer-head">
            <h3 class="font-extrabold uppercase leading-[1.08] mb-2" style="font-size:${hSize};color:${surface};">${escapeHtml(post.headline)}</h3>
            <div class="${compact ? 'p-1.5' : 'p-2.5'} rounded-xl border border-white/20 backdrop-blur-md shadow-lg m-layer-sub" style="background:${hexToRgba(surface, 0.95)};color:#1C1917;">
              <div class="flex items-center gap-0.5 mb-1">${starSvg}${starSvg}${starSvg}${starSvg}${starSvg}</div>
              <p class="font-semibold leading-snug line-clamp-3" style="font-size:${sSize};">${escapeHtml(post.subheadline)}</p>
            </div>
          </div>
          ${footer}
        </div>
      `;
    }

    if (lt === 3) {
      return `
        <div class="w-full h-full ${pad} flex flex-col justify-between relative overflow-hidden ${fontCls} ${motionCls}" style="background:${primary};color:${surface};${motionStyle}">
          <div class="flex-1 min-h-0 flex flex-col border rounded-lg overflow-hidden relative" style="border-color:${hexToRgba(accent, 0.75)};">
            <div class="relative flex-1 min-h-0 overflow-hidden">
              <img src="${imgSrc}" alt="" class="w-full h-full object-cover m-layer-bg" />
              <div class="absolute inset-0" style="background:linear-gradient(180deg, rgba(0,0,0,0.2) 0%, rgba(0,0,0,${overlayAlpha}) 100%);"></div>
              <span class="absolute top-2 left-2 px-1.5 py-0.5 rounded text-[7.5px] font-extrabold uppercase m-layer-badge" style="background:${accent};color:${accentText};">${escapeHtml(post.badge)}</span>
            </div>
            <div class="${compact ? 'p-1.5' : 'p-2.5'} m-layer-head" style="background:${primary};">
              <h3 class="break-words font-extrabold uppercase leading-[1.08]" style="font-size:${hSize};color:${surface};">${escapeHtml(post.headline)}</h3>
              ${!compact ? `<p class="mt-1 text-white/75 line-clamp-2 leading-snug m-layer-sub" style="font-size:${sSize};">${escapeHtml(post.subheadline)}</p>` : ''}
            </div>
          </div>
          ${footer}
        </div>
      `;
    }

    if (lt === 4) {
      return `
        <div class="w-full h-full relative flex flex-col justify-between ${pad} text-white overflow-hidden ${fontCls} ${motionCls}" style="background:${primary};${motionStyle}">
          <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover m-layer-bg" />
          <div class="absolute inset-0" style="background:linear-gradient(180deg, rgba(0,0,0,0.25) 0%, rgba(0,0,0,${Math.min(0.95, Number(overlayAlpha) + 0.25)}) 100%);"></div>
          <div class="relative z-10 flex items-center justify-between gap-1 m-layer-badge">
            <span class="min-w-0 truncate text-[8px] font-extrabold uppercase tracking-widest bg-black/40 backdrop-blur-xs px-1.5 py-0.5 rounded">${escapeHtml(brandUpper)}</span>
            <span class="shrink-0 px-1.5 py-0.5 rounded text-[7.5px] font-extrabold uppercase" style="background:${accent};color:${accentText};">${escapeHtml(post.badge)}</span>
          </div>
          <div class="relative z-10 mt-auto m-layer-head">
            <h3 class="break-words font-extrabold uppercase leading-[1.05] tracking-tight drop-shadow" style="font-size:${compact ? hSize : (15.5 * scale).toFixed(1) + 'px'};color:${surface};">${escapeHtml(post.headline)}</h3>
            ${!compact ? `
              <p class="mt-1.5 text-white/90 leading-snug line-clamp-2 m-layer-sub" style="font-size:${sSize};">${escapeHtml(post.subheadline)}</p>
              <div class="mt-2 inline-block px-2.5 py-1 rounded-md text-[8px] font-extrabold uppercase m-layer-cta" style="background:${accent};color:${accentText};">${escapeHtml(post.cta)}</div>
            ` : ''}
          </div>
          ${footer}
        </div>
      `;
    }

    if (lt === 5) {
      const parts = (post.subheadline || 'Cara Lama | Cara Baru').split('|');
      const leftText = (parts[0] || 'Cara lama').trim();
      const rightText = (parts[1] || 'Standar baru').trim();
      return `
        <div class="w-full h-full relative flex flex-col justify-between ${pad} text-white overflow-hidden ${fontCls} ${motionCls}" style="background:${primary};${motionStyle}">
          <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover opacity-35 m-layer-bg" />
          <div class="absolute inset-0" style="background:${hexToRgba(primary, overlayAlpha)};"></div>
          <div class="relative z-10 flex items-center justify-between gap-1 m-layer-badge">
            <span class="shrink-0 whitespace-nowrap px-1.5 py-0.5 rounded text-[7px] font-extrabold uppercase" style="background:${accent};color:${accentText};">${escapeHtml(post.badge)}</span>
            <span class="min-w-0 truncate text-[7.5px] font-bold uppercase opacity-80">${escapeHtml(brandUpper)}</span>
          </div>
          <div class="relative z-10 text-center my-1 m-layer-head">
            <h3 class="break-words font-extrabold uppercase leading-[1.06]" style="font-size:${hSize};color:${surface};">${escapeHtml(post.headline)}</h3>
          </div>
          <div class="relative z-10 grid grid-cols-2 gap-1 flex-1 min-h-0 overflow-hidden my-0.5 m-layer-sub">
            <div class="${compact ? 'p-1' : 'p-1.5'} rounded-lg bg-black/45 border border-white/15 flex flex-col justify-center overflow-hidden">
              <span class="text-[6.5px] font-extrabold uppercase tracking-wider text-white/60 mb-0.5">BEFORE</span>
              <p class="text-white/80 leading-tight line-clamp-3" style="font-size:${sSize};">${escapeHtml(leftText)}</p>
            </div>
            <div class="${compact ? 'p-1' : 'p-1.5'} rounded-lg border flex flex-col justify-center overflow-hidden" style="background:${hexToRgba(accent, 0.16)};border-color:${accent};">
              <span class="truncate text-[6.5px] font-extrabold uppercase tracking-wider mb-0.5" style="color:${accent};">WITH US</span>
              <p class="text-white font-semibold leading-tight line-clamp-3" style="font-size:${sSize};">${escapeHtml(rightText)}</p>
            </div>
          </div>
          ${footer}
        </div>
      `;
    }

    if (lt === 6) {
      const tips = (post.subheadline || '').split('·').map((t) => t.trim()).filter(Boolean);
      return `
        <div class="w-full h-full relative flex flex-col justify-between ${pad} text-white overflow-hidden ${fontCls} ${motionCls}" style="background:${primary};${motionStyle}">
          <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover opacity-40 m-layer-bg" />
          <div class="absolute inset-0" style="background:linear-gradient(155deg, ${hexToRgba(primary, 0.9)} 0%, ${hexToRgba(primary, overlayAlpha)} 100%);"></div>
          <div class="relative z-10 flex items-center gap-2 m-layer-badge">
            <span class="w-1 h-4 rounded-full" style="background:${accent};"></span>
            <span class="text-[8px] font-extrabold uppercase tracking-widest" style="color:${accent};">${escapeHtml(post.badge)}</span>
          </div>
          <div class="relative z-10 my-1.5 m-layer-head">
            <h3 class="break-words font-extrabold uppercase leading-[1.06]" style="font-size:${hSize};color:${surface};">${escapeHtml(post.headline)}</h3>
          </div>
          <div class="relative z-10 flex-1 min-h-0 overflow-hidden flex flex-col justify-center gap-1 my-0.5 m-layer-sub">
            ${(tips.length ? tips.slice(0, 3) : [post.subheadline]).map((tip, i) => `
              <div class="${compact ? 'p-0.5' : 'px-1.5 py-1'} rounded-md bg-white/10 backdrop-blur-xs border border-white/15 flex items-center gap-1.5">
                <span class="text-[7px] font-extrabold px-1 rounded shrink-0" style="background:${accent};color:${accentText};">0${i + 1}</span>
                <span class="text-white/95 leading-tight truncate" style="font-size:${sSize};">${escapeHtml(String(tip).replace(/^0?\d[.)]\s*/, ''))}</span>
              </div>
            `).join('')}
          </div>
          ${footer}
        </div>
      `;
    }

    if (lt === 7) {
      return `
        <div class="w-full h-full relative flex flex-col justify-between ${pad} text-white overflow-hidden ${fontCls} ${motionCls}" style="background:${primary};${motionStyle}">
          <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover opacity-45 m-layer-bg" />
          <div class="absolute inset-0" style="background:radial-gradient(circle at center, ${hexToRgba(primary, overlayAlpha)} 0%, ${hexToRgba(primary, 0.94)} 100%);"></div>
          <div class="relative z-10 flex justify-center shrink-0 m-layer-badge">
            <span class="px-2 py-0.5 rounded-full text-[7px] font-extrabold uppercase tracking-wider whitespace-nowrap" style="background:${accent};color:${accentText};">${escapeHtml(post.badge)}</span>
          </div>
          <div class="relative z-10 flex-1 min-h-0 flex items-center my-1 overflow-hidden">
            <div class="w-full text-center ${compact ? 'p-1.5' : 'p-2.5'} rounded-xl border-2 backdrop-blur-sm m-layer-head" style="border-color:${accent};background:${hexToRgba(primary, 0.72)};">
              <h3 class="break-words line-clamp-2 font-extrabold uppercase leading-[1.05]" style="font-size:${compact ? hSize : (13 * scale).toFixed(1) + 'px'};color:${accent};">${escapeHtml(post.headline)}</h3>
              ${!compact ? `
                <p class="mt-1 text-white/90 leading-tight line-clamp-2 m-layer-sub" style="font-size:${sSize};">${escapeHtml(post.subheadline)}</p>
                <div class="mt-1.5 inline-block px-2.5 py-0.5 rounded-md text-[7.5px] font-extrabold uppercase m-layer-cta" style="background:${surface};color:#1C1917;">${escapeHtml(post.cta)}</div>
              ` : ''}
            </div>
          </div>
          ${footer}
        </div>
      `;
    }

    if (lt === 8) {
      return `
        <div class="w-full h-full relative flex flex-col justify-between ${pad} text-white overflow-hidden ${motionCls}" style="background:${primary};${motionStyle}">
          <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover m-layer-bg" />
          <div class="absolute inset-0" style="background:linear-gradient(180deg, ${hexToRgba(primary, 0.78)} 0%, rgba(0,0,0,0.12) 45%, ${hexToRgba(primary, Math.min(0.95, Number(overlayAlpha) + 0.25))} 100%);"></div>
          <div class="relative z-10 shrink-0 text-center border-b border-white/30 pb-1 m-layer-badge">
            <div class="truncate font-editorial font-bold tracking-[0.14em] uppercase" style="font-size:${compact ? '8px' : '11px'};color:${surface};">${escapeHtml(brandUpper)}</div>
            <div class="truncate text-[6.5px] font-semibold tracking-[0.15em] uppercase text-white/75 mt-0.5">${escapeHtml(post.badge)}</div>
          </div>
          <div class="relative z-10 mt-auto min-h-0 overflow-hidden m-layer-head">
            <h3 class="break-words line-clamp-2 font-editorial italic font-bold leading-[1.08]" style="font-size:${compact ? hSize : (12 * scale).toFixed(1) + 'px'};color:${surface};">${escapeHtml(post.headline)}</h3>
            ${!compact ? `<p class="mt-0.5 text-white/85 leading-tight line-clamp-2 font-grotesk m-layer-sub" style="font-size:${sSize};">${escapeHtml(post.subheadline)}</p>` : ''}
          </div>
          ${footer}
        </div>
      `;
    }

    // Template 9: Direct Conversion CTA
    return `
      <div class="w-full h-full relative flex flex-col justify-between ${pad} text-white overflow-hidden ${fontCls} ${motionCls}" style="background:${primary};${motionStyle}">
        <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover opacity-50 m-layer-bg" />
        <div class="absolute inset-0" style="background:${hexToRgba(primary, overlayAlpha)};"></div>
        <div class="relative z-10 shrink-0 truncate text-center text-[7px] font-extrabold uppercase tracking-widest opacity-85 m-layer-badge">${escapeHtml(brandUpper)}</div>
        <div class="relative z-10 flex-1 min-h-0 flex items-center my-1 overflow-hidden">
          <div class="w-full text-center ${compact ? 'p-1.5' : 'p-2'} rounded-xl bg-black/35 backdrop-blur-md border border-white/20 m-layer-head">
            <span class="inline-block px-1.5 py-0.5 rounded text-[6.5px] font-extrabold uppercase mb-1" style="background:${hexToRgba(accent, 0.2)};color:${accent};border:1px solid ${accent};">${escapeHtml(post.badge)}</span>
            <h3 class="break-words line-clamp-2 font-extrabold uppercase leading-[1.05]" style="font-size:${compact ? hSize : (11 * scale).toFixed(1) + 'px'};color:${surface};">${escapeHtml(post.headline)}</h3>
            ${!compact ? `
              <p class="mt-1 text-white/85 leading-tight line-clamp-1 m-layer-sub" style="font-size:${sSize};">${escapeHtml(post.subheadline)}</p>
              <div class="mt-1.5 w-full py-1 rounded-md text-[7.5px] font-extrabold uppercase tracking-wide shadow-md m-layer-cta" style="background:${accent};color:${accentText};">${escapeHtml(post.cta)}</div>
            ` : ''}
          </div>
        </div>
        ${footer}
      </div>
    `;
  }

  // -------------------------------------------------------------------------
  // CANVAS, IPHONE MOCKUP & LIVE INSPECTOR + MOTION TAB RENDERING
  // -------------------------------------------------------------------------
  function renderAllViews() {
    renderArtboardGrid();
    renderPhoneProfileAndGrid(-1);
    populateInspector();
    populateMotionTab();
    syncWysiwygToolbar();
    updateQuotaUI(state.quota);
    const summaryEl = document.getElementById('canvasBrandSummary');
    if (summaryEl) summaryEl.textContent = `${state.brand.name} · @${state.brand.handle}`;
  }

  function renderArtboardGrid() {
    const grid = document.getElementById('artboardGrid');
    if (!grid) return;
    grid.innerHTML = '';

    state.posts.forEach((post, idx) => {
      const isDone = state.completedFlags[idx];
      const isSelected = idx === state.selectedIndex;
      const pillarInfo = PILLARS[idx] || { code: `0${idx + 1}` };
      const motionBadge = post.motionPreset && post.motionPreset !== 'none' ? post.motionPreset.replace('_', ' ') : 'static';

      const wrapper = document.createElement('div');
      wrapper.className = 'flex flex-col gap-1.5';
      wrapper.id = `artboard-wrap-${idx}`;
      wrapper.innerHTML = `
        <div class="flex items-center justify-between gap-1 px-0.5">
          <span class="truncate font-mono text-[10px] font-bold tracking-wider uppercase ${isSelected ? 'text-charcoal' : 'text-charcoal-subtle'}">${pillarInfo.code}</span>
          <span id="artboard-status-${idx}" title="Motion: ${escapeHtml(motionBadge)}" class="shrink-0 font-mono text-[10px] font-semibold ${isDone ? 'text-sage' : 'text-charcoal-subtle'}">${isDone ? 'Ready' : 'Queued'}</span>
        </div>
        <div id="artboard-card-${idx}" onclick="window.selectSlide(${idx}, true)" class="artboard-card cursor-pointer relative w-full aspect-[4/5] rounded-2xl overflow-hidden bg-white border border-sand-300/90 shadow-sm ${isSelected ? 'artboard-selected' : ''}">
          ${isDone
            ? renderPosterHTML(post, false)
            : `
              <div class="w-full h-full bg-sand-100 flex flex-col items-center justify-center p-4 text-center">
                <span class="loading loading-spinner loading-sm text-charcoal mb-2 hidden" id="artboard-spinner-${idx}"></span>
                <div class="font-mono text-[10px] font-bold uppercase tracking-wider text-charcoal-subtle" id="artboard-placeholder-text-${idx}">Awaiting Render</div>
              </div>
            `}
          <div id="artboard-scan-${idx}" class="hidden absolute inset-0 z-30 pointer-events-none bg-charcoal/40 backdrop-blur-[1.5px] flex items-center justify-center">
            <div class="w-full h-14 bg-gradient-to-b from-transparent via-amber-300/45 to-transparent ai-scanline absolute top-0 left-0"></div>
            <span class="px-2.5 py-1 rounded-full bg-charcoal/90 border border-white/20 text-sand-50 text-[10px] font-bold tracking-wide ai-shimmer">Rendering Visual...</span>
          </div>
        </div>
        <div id="artboard-prompt-strip-${idx}">${buildExternalPromptStripHTML(post, idx)}</div>
      `;
      grid.appendChild(wrapper);
    });
  }

  function renderSingleArtboardDOM(idx) {
    const card = document.getElementById(`artboard-card-${idx}`);
    const status = document.getElementById(`artboard-status-${idx}`);
    const strip = document.getElementById(`artboard-prompt-strip-${idx}`);
    if (!card || !state.posts[idx]) return;
    const scanHtml = `<div id="artboard-scan-${idx}" class="hidden absolute inset-0 z-30 pointer-events-none bg-charcoal/40 backdrop-blur-[1.5px] flex items-center justify-center"><div class="w-full h-14 bg-gradient-to-b from-transparent via-amber-300/45 to-transparent ai-scanline absolute top-0 left-0"></div><span class="px-2.5 py-1 rounded-full bg-charcoal/90 border border-white/20 text-sand-50 text-[10px] font-bold tracking-wide ai-shimmer">Rendering Visual...</span></div>`;
    card.innerHTML = renderPosterHTML(state.posts[idx], false) + scanHtml;
    if (strip) {
      strip.innerHTML = buildExternalPromptStripHTML(state.posts[idx], idx);
    }
    if (status) {
      status.textContent = 'Ready';
      status.className = 'text-[10px] font-semibold text-sage';
    }
  }

  function renderPhoneProfileAndGrid(popIdx) {
    const initials = getBrandInitials(state.brand.name);
    const setTxt = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    setTxt('igHandleTop', state.brand.handle);
    setTxt('igBrandNameBio', state.brand.name);
    setTxt('igBioText', state.brand.bio);
    const avatar = document.getElementById('igAvatarCircle');
    if (avatar) {
      avatar.textContent = initials;
      avatar.style.backgroundColor = state.palette.primary;
      avatar.style.color = getContrastColor(state.palette.primary);
    }
    setTxt('igPostsCount', state.completedFlags.filter(Boolean).length);

    const phoneGrid = document.getElementById('phoneGrid');
    if (!phoneGrid) return;
    phoneGrid.innerHTML = '';

    state.posts.forEach((post, idx) => {
      const cell = document.createElement('div');
      cell.className = 'aspect-[4/5] bg-sand-100 relative overflow-hidden cursor-pointer group';
      if (state.completedFlags[idx]) {
        cell.onclick = () => window.openPhonePostDetail(idx);
        cell.innerHTML = `
          <div class="w-full h-full ${idx === popIdx ? 'tile-pop-in' : ''}">
            ${renderPosterHTML(post, true)}
          </div>
          <div class="absolute inset-0 bg-black/0 group-hover:bg-black/25 transition"></div>
        `;
      } else {
        cell.innerHTML = '<div class="w-full h-full bg-sand-100 flex items-center justify-center"><span class="w-3 h-3 rounded-full border border-sand-300"></span></div>';
      }
      phoneGrid.appendChild(cell);
    });

    if (state.detailIndex !== null) {
      updatePhoneDetailContent(state.detailIndex);
    }
  }

  window.openPhonePostDetail = function (idx) {
    state.detailIndex = idx;
    document.getElementById('phoneProfileView')?.classList.add('hidden');
    const detail = document.getElementById('phonePostDetailView');
    if (detail) {
      detail.classList.remove('hidden');
      detail.classList.add('flex');
    }
    updatePhoneDetailContent(idx);
  };

  function updatePhoneDetailContent(idx) {
    const post = state.posts[idx];
    if (!post) return;
    document.getElementById('detailPillarTag').textContent = PILLARS[idx]?.code || `0${idx + 1}`;
    document.getElementById('detailHandle').textContent = state.brand.handle;
    document.getElementById('detailCaptionAuthor').textContent = state.brand.handle;
    const miniAv = document.getElementById('detailMiniAvatar');
    if (miniAv) {
      miniAv.textContent = getBrandInitials(state.brand.name);
      miniAv.style.backgroundColor = state.palette.primary;
      miniAv.style.color = getContrastColor(state.palette.primary);
    }
    document.getElementById('detailPostArtboard').innerHTML = renderPosterHTML(post, false);
    document.getElementById('detailCaptionBody').textContent = post.caption || '';
    document.getElementById('detailHashtags').textContent = post.hashtags || '';
  }

  window.closePhonePostDetail = function () {
    state.detailIndex = null;
    const detail = document.getElementById('phonePostDetailView');
    if (detail) {
      detail.classList.add('hidden');
      detail.classList.remove('flex');
    }
    document.getElementById('phoneProfileView')?.classList.remove('hidden');
  };

  window.editCurrentDetailSlide = function () {
    if (state.detailIndex !== null) window.selectSlide(state.detailIndex, true);
  };

  window.selectSlide = function (idx, openEditorTab) {
    state.selectedIndex = idx;
    document.querySelectorAll('.artboard-card').forEach((el, i) => {
      el.classList.toggle('artboard-selected', i === idx);
    });
    populateInspector();
    populateMotionTab();
    syncWysiwygToolbar();
    if (openEditorTab) window.switchRightTab('editor');
  };

  function populateInspector() {
    const post = state.posts[state.selectedIndex];
    if (!post) return;
    const setVal = (id, v) => { const e = document.getElementById(id); if (e) e.value = v; };
    const setTxt = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    setTxt('inspSlideCode', `${PILLARS[state.selectedIndex]?.code || ''} · ${(post.pillar || '').toUpperCase()}`);
    setVal('inspLayoutSelect', String(post.layoutType || post.index || 1));
    setVal('inspImagePrompt', post.imagePrompt || '');
    setVal('inspOverlayRange', post.overlayOpacity ?? 55);
    setTxt('inspOverlayVal', `${post.overlayOpacity ?? 55}%`);
    setVal('inspScaleRange', post.fontScale ?? 100);
    setTxt('inspScaleVal', `${post.fontScale ?? 100}%`);
    setVal('inspBrightnessRange', post.imageBrightness ?? 100);
    setTxt('inspBrightnessVal', `${post.imageBrightness ?? 100}%`);
    setVal('inspContrastRange', post.imageContrast ?? 100);
    setTxt('inspContrastVal', `${post.imageContrast ?? 100}%`);
    setVal('inspBlurRange', post.imageBlur ?? 0);
    setTxt('inspBlurVal', `${post.imageBlur ?? 0}px`);
    setVal('inspZoomRange', post.imageZoom ?? 100);
    setTxt('inspZoomVal', `${post.imageZoom ?? 100}%`);
    setVal('inspImageFilter', post.imageFilter || 'none');
    setVal('inspImagePos', post.imagePosition || '50% 50%');
    setVal('inspBadge', post.badge || '');
    setVal('inspHeadline', post.headline || '');
    setVal('inspSubheadline', post.subheadline || '');
    setVal('inspCta', post.cta || '');
    setVal('inspCaption', post.caption || '');
    setVal('inspHashtags', post.hashtags || '');
  }

  function populateMotionTab() {
    const post = state.posts[state.selectedIndex];
    if (!post) return;
    const slidePreset = post.motionPreset || state.motion.preset || 'ken_burns';
    const sel = document.getElementById('motionSlidePreset');
    const dir = document.getElementById('motionDirectionInput');
    const durRange = document.getElementById('motionDurationRange');
    const durVal = document.getElementById('motionDurationVal');
    const loopChk = document.getElementById('motionLoopToggle');
    const slideTag = document.getElementById('motionSlideTag');
    const playBtn = document.getElementById('btnToggleMotionPlay');

    if (slideTag) slideTag.textContent = `SLIDE 0${state.selectedIndex + 1} · ${(post.pillar || '').toUpperCase()}`;
    if (sel) sel.value = slidePreset;
    if (dir) dir.value = post.motionDirection || '';
    if (durRange) durRange.value = state.motion.durationSec || 4.0;
    if (durVal) durVal.textContent = `${Number(state.motion.durationSec || 4.0).toFixed(1)}s`;
    if (loopChk) loopChk.checked = Boolean(state.motion.loop);
    if (playBtn) {
      playBtn.innerHTML = state.motion.playing
        ? '<i data-lucide="pause" class="h-3.5 w-3.5"></i><span>Pause Motion</span>'
        : '<i data-lucide="play" class="h-3.5 w-3.5"></i><span>Play Motion</span>';
      if (window.lucide) window.lucide.createIcons();
    }
  }

  function scheduleServerSave() {
    clearTimeout(saveDebounce);
    saveDebounce = setTimeout(() => {
      postJson('/api/v1/feed-studio/save/', {
        brand: state.brand,
        palette: state.palette,
        generationMode: state.generationMode,
        motion: state.motion,
        posts: state.posts,
      });
    }, 800);
  }

  window.saveStudioToServerNow = async function () {
    const res = await postJson('/api/v1/feed-studio/save/', {
      brand: state.brand,
      palette: state.palette,
      generationMode: state.generationMode,
      motion: state.motion,
      posts: state.posts,
    });
    if (res.ok) {
      showToast('Kustomisasi Feed & Motion tersimpan ke database.');
    } else {
      showToast(res.data?.error || 'Gagal menyimpan perubahan.', true);
    }
  };

  window.updateSelectedSlideField = function (field, value) {
    const post = state.posts[state.selectedIndex];
    if (!post) return;
    post[field] = value;
    const setTxt = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    if (field === 'overlayOpacity') setTxt('inspOverlayVal', `${value}%`);
    if (field === 'fontScale') setTxt('inspScaleVal', `${value}%`);
    if (field === 'imageBrightness') setTxt('inspBrightnessVal', `${value}%`);
    if (field === 'imageContrast') setTxt('inspContrastVal', `${value}%`);
    if (field === 'imageBlur') setTxt('inspBlurVal', `${value}px`);
    if (field === 'imageZoom') setTxt('inspZoomVal', `${value}%`);
    renderSingleArtboardDOM(state.selectedIndex);
    renderPhoneProfileAndGrid(-1);
    scheduleServerSave();
  };

  window.copySlideImagePrompt = function (idx) {
    const post = state.posts[idx];
    if (!post) return;
    const text = String(post.imagePrompt || '').trim();
    if (!text) {
      showToast('Prompt slide ini masih kosong.', true);
      return;
    }
    navigator.clipboard.writeText(text).then(
      () => showToast(`Prompt Visual Slide 0${idx + 1} disalin ke clipboard.`),
      () => showToast('Gagal menyalin prompt ke clipboard.', true)
    );
  };

  window.copyAllImagePrompts = function () {
    const lines = state.posts.map((p, i) => `Slide 0${i + 1} (${p.pillar || PILLARS[i]?.label || ''}):\n${p.imagePrompt || '-'}`);
    navigator.clipboard.writeText(lines.join('\n\n')).then(
      () => showToast('Semua 9 Prompt Visual AI disalin ke clipboard.'),
      () => showToast('Gagal menyalin semua prompt.', true)
    );
  };

  window.clearSlideImage = function (idx) {
    const post = state.posts[idx];
    if (!post) return;
    post.imageUrl = null;
    post.imageSource = 'procedural';
    renderSingleArtboardDOM(idx);
    renderPhoneProfileAndGrid(-1);
    scheduleServerSave();
    showToast(`Gambar Slide 0${idx + 1} direset — Prompt Visual AI ditampilkan di kanvas.`);
  };

  window.appendPromptStyle = function (styleText) {
    const post = state.posts[state.selectedIndex];
    if (!post) return;
    const cur = String(post.imagePrompt || '').trim();
    if (cur.toLowerCase().includes(styleText.toLowerCase().slice(0, 18))) {
      showToast('Gaya prompt tersebut sudah ada di Slide ini.');
      return;
    }
    post.imagePrompt = cur ? `${cur}, ${styleText}` : styleText;
    const el = document.getElementById('inspImagePrompt');
    if (el) el.value = post.imagePrompt;
    renderSingleArtboardDOM(state.selectedIndex);
    scheduleServerSave();
    showToast('Gaya visual ditambahkan ke Prompt AI.');
  };

  window.applyStudioThemePreset = function (primary, accent, surface) {
    pushUndoSnapshot();
    state.palette.primary = primary;
    state.palette.accent = accent;
    state.palette.surface = surface;
    renderAllViews();
    renderPhoneProfileAndGrid(-1);
    scheduleServerSave();
    showToast('Palet warna brand diterapkan ke semua 9 slide.');
  };

  window.applyVisualStyleToAllSlides = function () {
    const src = state.posts[state.selectedIndex];
    if (!src) return;
    pushUndoSnapshot();
    const styleKeys = [
      'overlayOpacity', 'fontScale', 'imageFilter', 'imageBrightness',
      'imageContrast', 'imageBlur', 'imageZoom', 'imagePosition', 'textAlign',
      'textWeight', 'textItalic', 'textUppercase', 'textColor',
    ];
    state.posts.forEach((p) => {
      styleKeys.forEach((k) => {
        if (src[k] !== undefined) p[k] = src[k];
      });
    });
    renderAllViews();
    renderPhoneProfileAndGrid(-1);
    scheduleServerSave();
    showToast('Style visual, grading & tipografi diterapkan ke semua 9 slide.');
  };

  window.resetSlideVisualStyle = function () {
    const post = state.posts[state.selectedIndex];
    if (!post) return;
    pushUndoSnapshot();
    post.overlayOpacity = 55;
    post.fontScale = 100;
    post.imageFilter = 'none';
    post.imageBrightness = 100;
    post.imageContrast = 100;
    post.imageBlur = 0;
    post.imageZoom = 100;
    post.imagePosition = '50% 50%';
    post.textAlign = 'left';
    post.textWeight = 'black';
    post.textItalic = false;
    post.textUppercase = true;
    post.textColor = '';
    post.headOffsetX = 0;
    post.headOffsetY = 0;
    populateInspector();
    renderSingleArtboardDOM(state.selectedIndex);
    renderPhoneProfileAndGrid(-1);
    syncWysiwygToolbar();
    scheduleServerSave();
    showToast(`Style visual Slide 0${state.selectedIndex + 1} dikembalikan ke standar.`);
  };

  window.openPromptGalleryModal = function () {
    renderPromptGalleryGrid();
    const modal = document.getElementById('promptGalleryModal');
    if (modal && typeof modal.showModal === 'function') modal.showModal();
  };

  function renderPromptGalleryGrid() {
    const container = document.getElementById('promptGalleryGrid');
    if (!container) return;
    container.innerHTML = '';
    state.posts.forEach((post, idx) => {
      const hasImg = hasRealGeneratedImage(post);
      const card = document.createElement('div');
      card.className = 'rounded-2xl border border-sand-300 bg-white p-3.5 shadow-xs space-y-2';
      card.innerHTML = `
        <div class="flex items-center justify-between gap-2">
          <div class="min-w-0">
            <span class="font-mono text-[10px] font-bold uppercase text-sage">Slide 0${idx + 1} · ${escapeHtml(post.pillar || PILLARS[idx]?.label || '')}</span>
            <p class="truncate text-xs font-extrabold text-charcoal">${escapeHtml(post.headline || '')}</p>
          </div>
          <span class="shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold ${hasImg ? 'bg-sage-light text-sage' : 'bg-amber-100 text-amber-800'}">
            ${hasImg ? 'Gambar AI Aktif' : 'Belum Di-Generate'}
          </span>
        </div>
        <textarea rows="3"
                  data-prompt-idx="${idx}"
                  class="textarea textarea-bordered w-full rounded-xl bg-sand-50 font-mono text-[11px] leading-snug"
                  placeholder="Prompt gambar 4:5...">${escapeHtml(post.imagePrompt || '')}</textarea>
        <div class="flex items-center justify-between gap-2">
          <button type="button" onclick="window.copySlideImagePrompt(${idx})" class="btn btn-xs rounded-lg border border-sand-300 bg-white text-charcoal hover:bg-sand-100">Copy Prompt</button>
          <button type="button" onclick="document.getElementById('promptGalleryModal').close(); window.selectSlide(${idx}, true); window.regenerateSingleSlideImage(${idx});" class="btn btn-xs btn-charcoal-luxury">Generate AI (1)</button>
        </div>
      `;
      const ta = card.querySelector('textarea');
      ta.addEventListener('input', (e) => {
        state.posts[idx].imagePrompt = e.target.value;
        if (state.selectedIndex === idx) {
          const insp = document.getElementById('inspImagePrompt');
          if (insp) insp.value = e.target.value;
        }
        renderSingleArtboardDOM(idx);
        scheduleServerSave();
      });
      container.appendChild(card);
    });
  }

  window.switchRightTab = function (tab) {
    const tabs = ['phone', 'editor', 'motion'];
    tabs.forEach((t) => {
      const panel = document.getElementById(`rightTab${t.charAt(0).toUpperCase() + t.slice(1)}`);
      const btn = document.getElementById(`tabBtn${t.charAt(0).toUpperCase() + t.slice(1)}`);
      if (!panel || !btn) return;
      const active = t === tab;
      panel.classList.toggle('hidden', !active);
      btn.className = active
        ? 'flex items-center justify-center gap-1.5 py-2 px-2 rounded-xl text-xs font-bold bg-charcoal text-sand-50 shadow-xs transition'
        : 'flex items-center justify-center gap-1.5 py-2 px-2 rounded-xl text-xs font-bold text-charcoal-muted hover:text-charcoal transition';
    });
  };

  // -------------------------------------------------------------------------
  // MOTION FEED CONTROLS + AI MOTION DIRECTION
  // -------------------------------------------------------------------------
  window.toggleMotionPlayback = function () {
    state.motion.playing = !state.motion.playing;
    renderArtboardGrid();
    renderPhoneProfileAndGrid(-1);
    populateMotionTab();
    showToast(state.motion.playing ? 'Live Motion Preview aktif.' : 'Motion Preview dijeda (Static).');
  };

  window.updateSlideMotionPreset = function (presetKey) {
    const post = state.posts[state.selectedIndex];
    if (!post) return;
    post.motionPreset = presetKey;
    const found = MOTION_PRESETS.find((m) => m.key === presetKey);
    if (found && !post.motionDirection) {
      post.motionDirection = found.default_direction;
    }
    state.motion.playing = presetKey !== 'none';
    renderSingleArtboardDOM(state.selectedIndex);
    renderPhoneProfileAndGrid(-1);
    populateMotionTab();
    scheduleServerSave();
  };

  window.applyMotionToAllSlides = function () {
    const sel = document.getElementById('motionSlidePreset')?.value || 'ken_burns';
    const found = MOTION_PRESETS.find((m) => m.key === sel);
    state.motion.preset = sel;
    state.motion.playing = sel !== 'none';
    state.posts.forEach((p) => {
      p.motionPreset = sel;
      if (found) p.motionDirection = found.default_direction;
    });
    renderArtboardGrid();
    renderPhoneProfileAndGrid(-1);
    populateMotionTab();
    scheduleServerSave();
    showToast(`Preset "${found ? found.label : sel}" diterapkan ke seluruh 9 slide.`);
  };

  window.updateMotionGlobalTiming = function (durSec, loopVal) {
    if (durSec !== null) state.motion.durationSec = Number(durSec);
    if (loopVal !== null) state.motion.loop = Boolean(loopVal);
    renderArtboardGrid();
    renderPhoneProfileAndGrid(-1);
    populateMotionTab();
    scheduleServerSave();
  };

  window.generateAIMotionDirection = async function () {
    const idx = state.selectedIndex;
    const post = state.posts[idx];
    if (!post) return;
    const presetKey = document.getElementById('motionSlidePreset')?.value || post.motionPreset || 'ken_burns';
    showToast(`Menyusun koreografi Motion Feed AI untuk Slide 0${idx + 1}...`);
    const res = await postJson('/api/v1/feed-studio/generate-motion/', {
      slideIndex: idx,
      slide: post,
      motionPreset: presetKey,
    });
    if (res.ok && res.data?.ok) {
      post.motionPreset = res.data.motionPreset;
      post.motionDirection = res.data.motionDirection;
      renderSingleArtboardDOM(idx);
      renderPhoneProfileAndGrid(-1);
      populateMotionTab();
      showToast(`Arahan Motion Slide 0${idx + 1} diperbarui (${res.data.source}).`);
    } else {
      showToast(res.data?.error || 'Gagal membuat arahan motion.', true);
    }
  };

  // -------------------------------------------------------------------------
  // MULTI-AGENT ANIMATION & SERVER-SIDE AI GENERATION (QUOTA ENFORCED)
  // -------------------------------------------------------------------------
  function setHeaderStatus(text, isBusy) {
    const txtEl = document.getElementById('headerStatusText');
    const dot = document.getElementById('headerStatusDot');
    if (txtEl) txtEl.textContent = text;
    if (dot) dot.className = isBusy ? 'w-2 h-2 rounded-full bg-amber-500 animate-ping' : 'w-2 h-2 rounded-full bg-sage';
    document.getElementById('btnSkipAnim')?.classList.toggle('hidden', !isBusy);
  }

  function moveCursorToArtboard(cursorEl, idx, offsetX, offsetY) {
    const stage = document.getElementById('canvasZoomStage');
    const card = document.getElementById(`artboard-card-${idx}`);
    if (!cursorEl || !stage || !card) return;
    const stageRect = stage.getBoundingClientRect();
    const cardRect = card.getBoundingClientRect();
    const scaleFactor = state.zoom / 100;
    cursorEl.style.left = `${((cardRect.left - stageRect.left) + cardRect.width * offsetX) / scaleFactor}px`;
    cursorEl.style.top = `${((cardRect.top - stageRect.top) + cardRect.height * offsetY) / scaleFactor}px`;
    cursorEl.style.opacity = '1';
  }

  function hideAllCursors() {
    ['cursorStrategist', 'cursorArtDirector', 'cursorAIImage', 'cursorTypographer'].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.style.opacity = '0';
    });
  }

  window.skipAnimationNow = function () {
    skipRequested = true;
    hideAllCursors();
    showToast('Melewati animasi — menyelesaikan 9 artboard...');
  };

  function waitMs(ms) {
    if (skipRequested) return Promise.resolve();
    return new Promise((r) => setTimeout(r, ms));
  }

  async function runFullGenerationPipeline() {
    if (Number(state.quota.poster_remaining || 0) < 9) {
      showToast(`Kuota poster tidak cukup (butuh 9, tersisa ${state.quota.poster_remaining}).`, true);
      window.openSetupModal(1);
      return;
    }

    const myRun = ++generationRunId;
    isGenerating = true;
    skipRequested = false;

    state.completedFlags = Array(9).fill(false);
    window.switchRightTab('phone');
    window.closePhonePostDetail();
    renderArtboardGrid();
    renderPhoneProfileAndGrid(-1);

    const cStrat = document.getElementById('cursorStrategist');
    const cArt = document.getElementById('cursorArtDirector');
    const cImg = document.getElementById('cursorAIImage');
    const cTypo = document.getElementById('cursorTypographer');

    setHeaderStatus('Strategist menyusun 9 copy & motion blueprint...', true);
    moveCursorToArtboard(cStrat, 0, 0.35, 0.3);
    moveCursorToArtboard(cArt, 1, 0.65, 0.45);

    const batchRes = await postJson('/api/v1/feed-studio/generate-batch/', {
      brand: state.brand,
      palette: state.palette,
      generationMode: state.generationMode,
      refImageBase64: state.refImageBase64 || '',
    });
    if (myRun !== generationRunId) return;

    if (!batchRes.ok || !batchRes.data?.ok) {
      isGenerating = false;
      hideAllCursors();
      state.completedFlags = Array(9).fill(true);
      renderAllViews();
      if (batchRes.data?.quota) updateQuotaUI(batchRes.data.quota);
      setHeaderStatus('Studio Ready', false);
      showToast(batchRes.data?.error || 'Gagal generate batch.', true);
      return;
    }

    if (batchRes.data.quota) updateQuotaUI(batchRes.data.quota);
    state.brand.bio = batchRes.data.bio || state.brand.bio;
    state.posts = batchRes.data.posts || state.posts;
    const batchToken = batchRes.data.batch_token || '';

    for (let i = 0; i < 9; i++) {
      if (myRun !== generationRunId) return;
      const post = state.posts[i];
      const statusEl = document.getElementById(`artboard-status-${i}`);
      const scanEl = document.getElementById(`artboard-scan-${i}`);
      const spinEl = document.getElementById(`artboard-spinner-${i}`);

      if (statusEl) { statusEl.textContent = 'Generating...'; statusEl.className = 'text-[10px] font-bold text-amber-800'; }
      if (spinEl) spinEl.classList.remove('hidden');

      if (!skipRequested) {
        setHeaderStatus(`Rendering ${i + 1}/9 · AI Photographer & Art Director...`, true);
        moveCursorToArtboard(cArt, i, 0.25, 0.22);
        moveCursorToArtboard(cImg, i, 0.72, 0.58);
        if (scanEl) scanEl.classList.remove('hidden');
      }

      let imgUrl = null;
      let imgSource = 'procedural';
      if (state.generationMode === 'full_ai') {
        const [imgRes] = await Promise.all([
          postJson('/api/v1/feed-studio/generate-image/', {
            slideIndex: i,
            imagePrompt: post.imagePrompt,
            palette: state.palette,
            batch_reserved: true,
            batch_token: batchToken,
          }),
          waitMs(240),
        ]);
        if (imgRes.ok && imgRes.data?.image_url) {
          imgUrl = imgRes.data.image_url;
          imgSource = imgRes.data.source || 'ai';
        }
      } else {
        await waitMs(180);
      }

      if (myRun !== generationRunId) return;
      post.imageUrl = imgUrl || null;
      post.imageSource = imgSource;
      state.completedFlags[i] = true;
      renderSingleArtboardDOM(i);

      if (!skipRequested) {
        setHeaderStatus(`Rendering ${i + 1}/9 · Typographer menyusun grid...`, true);
        moveCursorToArtboard(cTypo, i, 0.45, 0.75);
        await waitMs(180);
      }
      renderPhoneProfileAndGrid(i);
    }

    hideAllCursors();
    isGenerating = false;
    setHeaderStatus('Studio Ready · 9 Artboards Synced', false);
    window.selectSlide(0, false);
    scheduleServerSave();
    showToast('9 Feed + Motion Choreography berhasil di-generate!');
  }

  window.regenerateSingleSlideImage = async function (idx) {
    if (Number(state.quota.poster_remaining || 0) < 1) {
      showToast('Kuota poster habis (0 tersisa). Tidak bisa generate gambar.', true);
      return;
    }
    const post = state.posts[idx];
    if (!post) return;
    const scanEl = document.getElementById(`artboard-scan-${idx}`);
    if (scanEl) scanEl.classList.remove('hidden');
    showToast(`Generating AI Visual Slide 0${idx + 1} (memakai 1 kuota poster)...`);

    const basePrompt = String(post.imagePrompt || post.headline || '').trim();
    const requestPrompt = `${basePrompt} [variation ${Math.floor(Math.random() * 9999)}]`;
    const res = await postJson('/api/v1/feed-studio/generate-image/', {
      slideIndex: idx,
      imagePrompt: requestPrompt,
      palette: state.palette,
      batch_reserved: false,
    });

    if (scanEl) scanEl.classList.add('hidden');
    if (!res.ok) {
      if (res.data?.quota) updateQuotaUI(res.data.quota);
      showToast(res.data?.error || 'Gagal generate gambar.', true);
      return;
    }
    if (res.data.quota) updateQuotaUI(res.data.quota);
    if (res.data.image_url) {
      post.imageUrl = res.data.image_url;
      post.imageSource = res.data.source || 'ai';
    } else {
      post.imageUrl = null;
      post.imageSource = 'procedural';
    }
    renderSingleArtboardDOM(idx);
    renderPhoneProfileAndGrid(-1);
    scheduleServerSave();
    showToast(`Visual Slide 0${idx + 1} diperbarui (${res.data.source}).`);
  };

  window.uploadCustomSlidePhoto = function (event) {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (e) => {
      state.posts[state.selectedIndex].imageUrl = e.target.result;
      state.posts[state.selectedIndex].imageSource = 'upload';
      renderSingleArtboardDOM(state.selectedIndex);
      renderPhoneProfileAndGrid(-1);
      scheduleServerSave();
      showToast(`Foto kustom diterapkan ke Slide 0${state.selectedIndex + 1}.`);
    };
    reader.readAsDataURL(file);
  };

  // -------------------------------------------------------------------------
  // REFERENCE IMAGE UPLOAD & DOMINANT PALETTE EXTRACTOR
  // -------------------------------------------------------------------------
  window.handleReferenceUpload = function (event) {
    const file = event.target.files?.[0];
    if (file) loadReferenceFile(file);
  };

  function loadReferenceFile(file) {
    state.refMimeType = file.type || 'image/png';
    const fnEl = document.getElementById('refFileName');
    if (fnEl) fnEl.textContent = file.name;
    document.getElementById('btnClearRef')?.classList.remove('hidden');

    const reader = new FileReader();
    reader.onload = (e) => {
      state.refImageBase64 = e.target.result;
      const thumb = document.getElementById('refThumbImg');
      if (thumb) thumb.src = state.refImageBase64;
      document.getElementById('refPreviewCard')?.classList.remove('hidden');
      extractDominantColorsFromImage(state.refImageBase64);
    };
    reader.readAsDataURL(file);
  }

  function extractDominantColorsFromImage(dataUrl) {
    const img = new Image();
    img.onload = () => {
      const c = document.createElement('canvas');
      c.width = 48; c.height = 48;
      const ctx = c.getContext('2d');
      ctx.drawImage(img, 0, 0, 48, 48);
      const pixels = ctx.getImageData(0, 0, 48, 48).data;

      let darkBest = { r: 28, g: 25, b: 23, score: 999 };
      let vibrantBest = { r: 197, g: 155, b: 118, score: -1 };
      let lightBest = { r: 250, g: 248, b: 245, score: -1 };

      for (let i = 0; i < pixels.length; i += 16) {
        const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2];
        const max = Math.max(r, g, b), min = Math.min(r, g, b);
        const lum = 0.299 * r + 0.587 * g + 0.114 * b;
        const sat = max === 0 ? 0 : (max - min) / max;
        if (lum < darkBest.score && lum > 12) darkBest = { r, g, b, score: lum };
        const vibScore = sat * (1 - Math.abs(lum - 140) / 200);
        if (vibScore > vibrantBest.score) vibrantBest = { r, g, b, score: vibScore };
        if (lum > lightBest.score) lightBest = { r, g, b, score: lum };
      }

      const toHex = ({ r, g, b }) => '#' + [r, g, b].map((v) => v.toString(16).padStart(2, '0')).join('');
      state.extractedPalette = {
        primary: toHex(darkBest),
        accent: toHex(vibrantBest),
        surface: lightBest.score > 210 ? toHex(lightBest) : '#FAF8F5',
      };

      const sw = document.getElementById('extractedSwatches');
      if (sw) {
        sw.innerHTML = `
          <span class="w-4 h-4 rounded-full border border-black/15" style="background:${state.extractedPalette.primary}"></span>
          <span class="w-4 h-4 rounded-full border border-black/15" style="background:${state.extractedPalette.accent}"></span>
          <span class="w-4 h-4 rounded-full border border-sand-300" style="background:${state.extractedPalette.surface}"></span>
        `;
      }
    };
    img.src = dataUrl;
  }

  window.applyExtractedPalette = function () {
    if (!state.extractedPalette) return;
    window.applyPalettePreset(state.extractedPalette.primary, state.extractedPalette.accent, state.extractedPalette.surface);
    showToast('Palet hasil ekstraksi diterapkan ke pengaturan brand.');
  };

  window.clearReferenceAsset = function () {
    state.refImageBase64 = null;
    state.extractedPalette = null;
    const inp = document.getElementById('inRefUpload');
    if (inp) inp.value = '';
    const fn = document.getElementById('refFileName');
    if (fn) fn.textContent = 'Belum ada file dipilih';
    document.getElementById('btnClearRef')?.classList.add('hidden');
    document.getElementById('refPreviewCard')?.classList.add('hidden');
  };

  // -------------------------------------------------------------------------
  // CANVAS 2D HIGH-RES EXPORT (1080x1350 PNG + ZIP) & MOTION VIDEO / GIF EXPORT
  // -------------------------------------------------------------------------
  function loadImageElement(src) {
    return new Promise((resolve) => {
      const img = new Image();
      img.crossOrigin = 'anonymous';
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = src;
    });
  }

  function drawCoverImage(ctx, img, x, y, w, h, zoomFactor = 1.0, panX = 0, panY = 0) {
    if (!img) return;
    const imgRatio = img.width / img.height;
    const boxRatio = w / h;
    let sx = 0, sy = 0, sw = img.width, sh = img.height;
    if (imgRatio > boxRatio) {
      sw = img.height * boxRatio;
      sx = (img.width - sw) / 2;
    } else {
      sh = img.width / boxRatio;
      sy = (img.height - sh) / 2;
    }
    const zw = sw / zoomFactor;
    const zh = sh / zoomFactor;
    const zx = Math.max(0, Math.min(img.width - zw, sx + (sw - zw) / 2 + panX * sw));
    const zy = Math.max(0, Math.min(img.height - zh, sy + (sh - zh) / 2 + panY * sh));
    ctx.drawImage(img, zx, zy, zw, zh, x, y, w, h);
  }

  function drawRoundedRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  function wrapTextLines(ctx, text, maxWidth, maxLines = 4) {
    const words = String(text || '').split(/\s+/);
    const lines = [];
    let current = '';
    for (const word of words) {
      const test = current ? `${current} ${word}` : word;
      if (ctx.measureText(test).width > maxWidth && current) {
        lines.push(current);
        current = word;
        if (lines.length === maxLines - 1) break;
      } else {
        current = test;
      }
    }
    if (current && lines.length < maxLines) lines.push(current);
    return lines;
  }

  function drawVectorStar(ctx, cx, cy, outerR, innerR, color) {
    ctx.save();
    ctx.beginPath();
    for (let i = 0; i < 10; i++) {
      const r = i % 2 === 0 ? outerR : innerR;
      const a = (Math.PI / 5) * i - Math.PI / 2;
      const px = cx + Math.cos(a) * r;
      const py = cy + Math.sin(a) * r;
      if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }
    ctx.closePath();
    ctx.fillStyle = color;
    ctx.fill();
    ctx.restore();
  }

  // Unified high-res renderer supporting both static PNG (tNorm=1, preset='none') & animated motion frames
  function renderSlideFrameToContext(ctx, W, H, post, bgImg, presetKey, tNorm) {
    const scaleRatio = W / 1080;
    ctx.save();
    ctx.scale(scaleRatio, scaleRatio);
    const CW = 1080, CH = 1350;

    const { primary, accent, surface } = state.palette;
    const accentText = getContrastColor(accent);
    const fontFam = getFontFamilyCSS();
    const overlayAlpha = (post.overlayOpacity ?? 55) / 100;
    const scale = (post.fontScale ?? 100) / 100;
    const lt = Number(post.layoutType) || post.index || 1;
    const brandUpper = (state.brand.name || 'BRAND').toUpperCase();
    const handleStr = `@${(state.brand.handle || 'brand').replace('@', '').toUpperCase()}`;
    const pad = 72;

    // Motion offsets per Motion Feed Skill rules
    const easeOut = 1 - Math.pow(1 - Math.min(1, tNorm), 3);
    let bgZoom = 1.0, bgPanX = 0, bgPanY = 0;
    let textShiftY = 0, textAlpha = 1.0, badgeShiftX = 0, ctaScale = 1.0, wipeProgress = 1.0;

    if (presetKey === 'ken_burns') {
      bgZoom = 1.0 + 0.12 * tNorm;
      bgPanX = -0.02 + 0.04 * tNorm;
      textShiftY = (1 - easeOut) * 18;
    } else if (presetKey === 'kinetic_type') {
      bgZoom = 1.0 + 0.04 * Math.sin(tNorm * Math.PI);
      const tHead = Math.min(1, tNorm / 0.35);
      textAlpha = Math.min(1, tHead * 1.4);
      textShiftY = (1 - (1 - Math.pow(1 - tHead, 3))) * 46;
      badgeShiftX = (1 - Math.min(1, tNorm / 0.25)) * -40;
      ctaScale = tNorm > 0.4 ? (1.0 + 0.06 * Math.sin((tNorm - 0.4) * Math.PI * 3)) : 0.92;
    } else if (presetKey === 'parallax_stagger') {
      bgZoom = 1.08;
      bgPanX = 0.03 * Math.sin(tNorm * Math.PI * 2);
      textShiftY = -16 * Math.sin(tNorm * Math.PI * 2);
    } else if (presetKey === 'pulse_spotlight') {
      bgZoom = 1.03 + 0.03 * Math.sin(tNorm * Math.PI * 2);
      ctaScale = 1.0 + 0.07 * Math.sin(tNorm * Math.PI * 4);
    } else if (presetKey === 'editorial_wipe') {
      wipeProgress = Math.min(1, tNorm / 0.35);
      textAlpha = Math.min(1, Math.max(0, (tNorm - 0.12) / 0.35));
      textShiftY = (1 - textAlpha) * 28;
    }

    ctx.fillStyle = primary;
    ctx.fillRect(0, 0, CW, CH);

    const drawBadge = (text, x, y, align = 'left') => {
      ctx.save();
      ctx.globalAlpha *= textAlpha;
      ctx.font = `800 24px ${fontFam}`;
      const tw = ctx.measureText(String(text || '').toUpperCase()).width;
      const bw = tw + 38, bh = 46;
      const bx = (align === 'right' ? x - bw : (align === 'center' ? x - bw / 2 : x)) + badgeShiftX;
      drawRoundedRect(ctx, bx, y, bw, bh, 10);
      ctx.fillStyle = accent;
      ctx.fill();
      ctx.fillStyle = accentText;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(String(text || '').toUpperCase(), bx + 19, y + bh / 2 + 1);
      ctx.restore();
    };

    const drawFooter = () => {
      ctx.strokeStyle = 'rgba(255,255,255,0.22)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(pad, CH - 96);
      ctx.lineTo(CW - pad, CH - 96);
      ctx.stroke();
      ctx.font = `700 24px ${fontFam}`;
      ctx.fillStyle = 'rgba(255,255,255,0.85)';
      ctx.textBaseline = 'middle';
      ctx.textAlign = 'left';
      ctx.fillText(handleStr, pad, CH - 56);
      ctx.textAlign = 'right';
      ctx.fillText(`0${post.index} / 09`, CW - pad, CH - 56);
      ctx.textAlign = 'left';
    };

    if (lt === 1) {
      ctx.font = `800 26px ${fontFam}`;
      ctx.fillStyle = surface;
      ctx.textBaseline = 'top';
      ctx.fillText(brandUpper, pad, pad + 10);
      drawBadge(post.badge, CW - pad, pad, 'right');

      ctx.save();
      ctx.globalAlpha = textAlpha;
      const hFont = Math.round(74 * scale);
      ctx.font = `800 ${hFont}px ${fontFam}`;
      ctx.fillStyle = surface;
      const hLines = wrapTextLines(ctx, String(post.headline || '').toUpperCase(), CW - pad * 2, 3);
      let ty = pad + 88 + textShiftY;
      hLines.forEach((line) => { ctx.fillText(line, pad, ty); ty += hFont * 1.1; });
      ctx.font = `500 30px ${fontFam}`;
      ctx.fillStyle = 'rgba(255,255,255,0.84)';
      const sLines = wrapTextLines(ctx, post.subheadline, CW - pad * 2, 2);
      ty += 12;
      sLines.forEach((line) => { ctx.fillText(line, pad, ty); ty += 40; });
      ctx.restore();

      const imgY = Math.min(540, ty + 26);
      const imgH = (CH - 125) - imgY;
      ctx.save();
      drawRoundedRect(ctx, pad, imgY, CW - pad * 2, imgH, 26);
      ctx.clip();
      drawCoverImage(ctx, bgImg, pad, imgY, CW - pad * 2, imgH, bgZoom, bgPanX, bgPanY);
      const grad = ctx.createLinearGradient(0, imgY + imgH * 0.4, 0, imgY + imgH);
      grad.addColorStop(0, 'rgba(0,0,0,0)');
      grad.addColorStop(1, `rgba(0,0,0,${overlayAlpha})`);
      ctx.fillStyle = grad;
      ctx.fillRect(pad, imgY, CW - pad * 2, imgH);
      ctx.restore();
      ctx.strokeStyle = 'rgba(255,255,255,0.22)';
      ctx.lineWidth = 3;
      drawRoundedRect(ctx, pad, imgY, CW - pad * 2, imgH, 26);
      ctx.stroke();
      drawBadge(post.cta, CW - pad - 28, imgY + imgH - 74, 'right');
    } else if (lt === 2) {
      drawCoverImage(ctx, bgImg, 0, 0, CW, CH, bgZoom, bgPanX, bgPanY);
      const grad = ctx.createLinearGradient(0, 0, 0, CH);
      grad.addColorStop(0, hexToRgba(primary, 0.78));
      grad.addColorStop(0.55, hexToRgba(primary, overlayAlpha));
      grad.addColorStop(1, hexToRgba(primary, 0.94));
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, CW, CH);
      drawBadge(post.badge, pad, pad, 'left');
      ctx.font = `800 26px ${fontFam}`;
      ctx.fillStyle = surface;
      ctx.textAlign = 'right';
      ctx.textBaseline = 'top';
      ctx.fillText(brandUpper, CW - pad, pad + 10);
      ctx.textAlign = 'left';

      ctx.save();
      ctx.globalAlpha = textAlpha;
      const hFont = Math.round(70 * scale);
      ctx.font = `800 ${hFont}px ${fontFam}`;
      ctx.fillStyle = surface;
      const hLines = wrapTextLines(ctx, String(post.headline || '').toUpperCase(), CW - pad * 2, 3);
      let ty = 430 + textShiftY;
      hLines.forEach((line) => { ctx.fillText(line, pad, ty); ty += hFont * 1.12; });
      const cardY = ty + 36, cardH = 340;
      drawRoundedRect(ctx, pad, cardY, CW - pad * 2, cardH, 32);
      ctx.fillStyle = hexToRgba(surface, 0.96);
      ctx.fill();
      for (let s = 0; s < 5; s++) drawVectorStar(ctx, pad + 56 + s * 44, cardY + 62, 16, 7, accent);
      ctx.font = `700 34px ${fontFam}`;
      ctx.fillStyle = '#1C1917';
      let qy = cardY + 110;
      wrapTextLines(ctx, post.subheadline, CW - pad * 2 - 84, 4).forEach((line) => { ctx.fillText(line, pad + 42, qy); qy += 48; });
      ctx.restore();
    } else if (lt === 3) {
      const fx = pad, fy = pad, fw = CW - pad * 2, fh = CH - pad - 128;
      const splitY = fy + fh * 0.66;
      ctx.save();
      drawRoundedRect(ctx, fx, fy, fw, fh, 26);
      ctx.clip();
      drawCoverImage(ctx, bgImg, fx, fy, fw, splitY - fy, bgZoom, bgPanX, bgPanY);
      const grad = ctx.createLinearGradient(0, fy, 0, splitY);
      grad.addColorStop(0, 'rgba(0,0,0,0.18)');
      grad.addColorStop(1, `rgba(0,0,0,${overlayAlpha})`);
      ctx.fillStyle = grad;
      ctx.fillRect(fx, fy, fw, splitY - fy);
      ctx.fillStyle = primary;
      ctx.fillRect(fx, splitY, fw, fy + fh - splitY);
      ctx.restore();
      drawBadge(post.badge, fx + 34, fy + 34, 'left');
      ctx.save();
      ctx.globalAlpha = textAlpha;
      const hFont = Math.round(62 * scale);
      ctx.font = `800 ${hFont}px ${fontFam}`;
      ctx.fillStyle = surface;
      ctx.textBaseline = 'top';
      let ty = splitY + 38 + textShiftY * 0.5;
      wrapTextLines(ctx, String(post.headline || '').toUpperCase(), fw - 72, 2).forEach((line) => { ctx.fillText(line, fx + 36, ty); ty += hFont * 1.12; });
      ctx.font = `500 30px ${fontFam}`;
      ctx.fillStyle = 'rgba(255,255,255,0.78)';
      ty += 12;
      wrapTextLines(ctx, post.subheadline, fw - 72, 2).forEach((line) => { ctx.fillText(line, fx + 36, ty); ty += 42; });
      ctx.restore();
      ctx.strokeStyle = hexToRgba(accent, 0.85);
      ctx.lineWidth = 4;
      drawRoundedRect(ctx, fx, fy, fw, fh, 26);
      ctx.stroke();
    } else if (lt === 4) {
      drawCoverImage(ctx, bgImg, 0, 0, CW, CH, bgZoom, bgPanX, bgPanY);
      const grad = ctx.createLinearGradient(0, 0, 0, CH);
      grad.addColorStop(0, 'rgba(0,0,0,0.28)');
      grad.addColorStop(0.45, 'rgba(0,0,0,0.22)');
      grad.addColorStop(1, `rgba(0,0,0,${Math.min(0.95, overlayAlpha + 0.25)})`);
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, CW, CH);
      ctx.font = `800 26px ${fontFam}`;
      ctx.fillStyle = surface;
      ctx.textBaseline = 'top';
      ctx.fillText(brandUpper, pad, pad + 10);
      drawBadge(post.badge, CW - pad, pad, 'right');

      ctx.save();
      ctx.globalAlpha = textAlpha;
      const hFont = Math.round(82 * scale);
      ctx.font = `800 ${hFont}px ${fontFam}`;
      ctx.fillStyle = surface;
      let ty = 740 + textShiftY;
      wrapTextLines(ctx, String(post.headline || '').toUpperCase(), CW - pad * 2, 3).forEach((line) => { ctx.fillText(line, pad, ty); ty += hFont * 1.06; });
      ctx.font = `500 32px ${fontFam}`;
      ctx.fillStyle = 'rgba(255,255,255,0.92)';
      ty += 16;
      wrapTextLines(ctx, post.subheadline, CW - pad * 2, 2).forEach((line) => { ctx.fillText(line, pad, ty); ty += 44; });
      ctx.restore();
      drawBadge(post.cta, pad, Math.min(ty + 22, CH - 178), 'left');
    } else if (lt === 5) {
      ctx.save(); ctx.globalAlpha = 0.35; drawCoverImage(ctx, bgImg, 0, 0, CW, CH, bgZoom, bgPanX, bgPanY); ctx.restore();
      ctx.fillStyle = hexToRgba(primary, overlayAlpha);
      ctx.fillRect(0, 0, CW, CH);
      drawBadge(post.badge, pad, pad, 'left');
      ctx.font = `800 26px ${fontFam}`;
      ctx.fillStyle = surface;
      ctx.textAlign = 'right'; ctx.textBaseline = 'top';
      ctx.fillText(brandUpper, CW - pad, pad + 10);

      ctx.save();
      ctx.globalAlpha = textAlpha;
      const hFont = Math.round(68 * scale);
      ctx.font = `800 ${hFont}px ${fontFam}`;
      ctx.fillStyle = surface;
      ctx.textAlign = 'center';
      let ty = 200 + textShiftY;
      wrapTextLines(ctx, String(post.headline || '').toUpperCase(), CW - pad * 2, 2).forEach((line) => { ctx.fillText(line, CW / 2, ty); ty += hFont * 1.12; });
      ctx.textAlign = 'left';

      const parts = (post.subheadline || 'Cara Lama | Cara Baru').split('|');
      const colW = (CW - pad * 2 - 28) / 2;
      const boxY = ty + 48, boxH = 680;
      drawRoundedRect(ctx, pad, boxY, colW, boxH, 28);
      ctx.fillStyle = 'rgba(0,0,0,0.45)'; ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,0.2)'; ctx.lineWidth = 3; ctx.stroke();
      ctx.font = `800 24px ${fontFam}`; ctx.fillStyle = 'rgba(255,255,255,0.6)';
      ctx.fillText('BEFORE', pad + 36, boxY + 56);
      ctx.font = `600 34px ${fontFam}`; ctx.fillStyle = 'rgba(255,255,255,0.86)';
      wrapTextLines(ctx, (parts[0] || '').trim(), colW - 72, 6).forEach((l, li) => ctx.fillText(l, pad + 36, boxY + 120 + li * 48));

      const rx = pad + colW + 28;
      drawRoundedRect(ctx, rx, boxY, colW, boxH, 28);
      ctx.fillStyle = hexToRgba(accent, 0.16); ctx.fill();
      ctx.strokeStyle = accent; ctx.lineWidth = 4; ctx.stroke();
      ctx.font = `800 24px ${fontFam}`; ctx.fillStyle = accent;
      ctx.fillText(`WITH ${brandUpper}`, rx + 36, boxY + 56);
      ctx.font = `700 34px ${fontFam}`; ctx.fillStyle = surface;
      wrapTextLines(ctx, (parts[1] || '').trim(), colW - 72, 6).forEach((l, li) => ctx.fillText(l, rx + 36, boxY + 120 + li * 48));
      ctx.restore();
    } else if (lt === 6) {
      ctx.save(); ctx.globalAlpha = 0.4; drawCoverImage(ctx, bgImg, 0, 0, CW, CH, bgZoom, bgPanX, bgPanY); ctx.restore();
      const grad = ctx.createLinearGradient(0, 0, CW, CH);
      grad.addColorStop(0, hexToRgba(primary, 0.92));
      grad.addColorStop(1, hexToRgba(primary, overlayAlpha));
      ctx.fillStyle = grad; ctx.fillRect(0, 0, CW, CH);
      ctx.fillStyle = accent; ctx.fillRect(pad, pad, 12, 46);
      ctx.font = `800 28px ${fontFam}`; ctx.textBaseline = 'middle';
      ctx.fillText(String(post.badge || '').toUpperCase(), pad + 30, pad + 24);

      ctx.save();
      ctx.globalAlpha = textAlpha;
      const hFont = Math.round(70 * scale);
      ctx.font = `800 ${hFont}px ${fontFam}`; ctx.fillStyle = surface; ctx.textBaseline = 'top';
      let ty = pad + 88 + textShiftY;
      wrapTextLines(ctx, String(post.headline || '').toUpperCase(), CW - pad * 2, 3).forEach((line) => { ctx.fillText(line, pad, ty); ty += hFont * 1.1; });
      const tips = (post.subheadline || '').split('·').map((t) => t.trim()).filter(Boolean);
      let cardY = ty + 48;
      (tips.length ? tips.slice(0, 3) : [post.subheadline]).forEach((tip, i) => {
        drawRoundedRect(ctx, pad, cardY, CW - pad * 2, 168, 24);
        ctx.fillStyle = 'rgba(255,255,255,0.11)'; ctx.fill();
        ctx.strokeStyle = 'rgba(255,255,255,0.22)'; ctx.lineWidth = 2; ctx.stroke();
        drawRoundedRect(ctx, pad + 28, cardY + 34, 66, 52, 12);
        ctx.fillStyle = accent; ctx.fill();
        ctx.font = `800 28px ${fontFam}`; ctx.fillStyle = accentText; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.fillText(`0${i + 1}`, pad + 61, cardY + 60);
        ctx.textAlign = 'left'; ctx.textBaseline = 'top';
        ctx.font = `600 32px ${fontFam}`; ctx.fillStyle = surface;
        wrapTextLines(ctx, String(tip).replace(/^0?\d[.)]\s*/, ''), CW - pad * 2 - 140, 2).forEach((l, li) => ctx.fillText(l, pad + 118, cardY + 38 + li * 44));
        cardY += 196;
      });
      ctx.restore();
    } else if (lt === 7) {
      ctx.save(); ctx.globalAlpha = 0.45; drawCoverImage(ctx, bgImg, 0, 0, CW, CH, bgZoom, bgPanX, bgPanY); ctx.restore();
      ctx.fillStyle = hexToRgba(primary, Math.min(0.92, overlayAlpha + 0.15));
      ctx.fillRect(0, 0, CW, CH);
      drawBadge(post.badge, CW / 2, pad + 20, 'center');

      ctx.save();
      ctx.globalAlpha = textAlpha;
      const boxY = 310 + textShiftY * 0.5, boxH = 680;
      drawRoundedRect(ctx, pad, boxY, CW - pad * 2, boxH, 42);
      ctx.fillStyle = hexToRgba(primary, 0.78); ctx.fill();
      ctx.strokeStyle = accent; ctx.lineWidth = 6; ctx.stroke();
      const hFont = Math.round(86 * scale);
      ctx.font = `800 ${hFont}px ${fontFam}`; ctx.fillStyle = accent; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      let ty = boxY + 95;
      wrapTextLines(ctx, String(post.headline || '').toUpperCase(), CW - pad * 2 - 90, 3).forEach((line) => { ctx.fillText(line, CW / 2, ty); ty += hFont * 1.1; });
      ctx.font = `500 34px ${fontFam}`; ctx.fillStyle = 'rgba(255,255,255,0.92)';
      ty += 24;
      wrapTextLines(ctx, post.subheadline, CW - pad * 2 - 110, 3).forEach((line) => { ctx.fillText(line, CW / 2, ty); ty += 48; });

      const btnW = Math.round(380 * ctaScale), btnH = 74;
      drawRoundedRect(ctx, (CW - btnW) / 2, boxY + boxH - 128, btnW, btnH, 18);
      ctx.fillStyle = surface; ctx.fill();
      ctx.font = `800 26px ${fontFam}`; ctx.fillStyle = '#1C1917'; ctx.textBaseline = 'middle';
      ctx.fillText(String(post.cta || '').toUpperCase(), CW / 2, boxY + boxH - 91);
      ctx.textAlign = 'left';
      ctx.restore();
    } else if (lt === 8) {
      drawCoverImage(ctx, bgImg, 0, 0, CW, CH, bgZoom, bgPanX, bgPanY);
      const grad = ctx.createLinearGradient(0, 0, 0, CH);
      grad.addColorStop(0, hexToRgba(primary, 0.8));
      grad.addColorStop(0.45, 'rgba(0,0,0,0.12)');
      grad.addColorStop(1, hexToRgba(primary, Math.min(0.95, overlayAlpha + 0.28)));
      ctx.fillStyle = grad; ctx.fillRect(0, 0, CW, CH);
      ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      ctx.font = "700 68px 'Playfair Display', Georgia, serif"; ctx.fillStyle = surface;
      ctx.fillText(brandUpper, CW / 2, pad);
      ctx.font = `600 24px ${fontFam}`; ctx.fillStyle = 'rgba(255,255,255,0.82)';
      ctx.fillText(String(post.badge || '').toUpperCase(), CW / 2, pad + 82);
      ctx.strokeStyle = 'rgba(255,255,255,0.35)'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(pad, pad + 132); ctx.lineTo(pad + (CW - pad * 2) * wipeProgress, pad + 132); ctx.stroke();

      ctx.save();
      ctx.globalAlpha = textAlpha;
      ctx.textAlign = 'left';
      const hFont = Math.round(74 * scale);
      ctx.font = `italic 700 ${hFont}px 'Playfair Display', Georgia, serif`; ctx.fillStyle = surface;
      let ty = 840 + textShiftY;
      wrapTextLines(ctx, post.headline, CW - pad * 2, 3).forEach((line) => { ctx.fillText(line, pad, ty); ty += hFont * 1.12; });
      ctx.font = `500 32px ${fontFam}`; ctx.fillStyle = 'rgba(255,255,255,0.88)';
      wrapTextLines(ctx, post.subheadline, CW - pad * 2, 2).forEach((l, i) => ctx.fillText(l, pad, ty + 18 + i * 44));
      ctx.restore();
    } else {
      ctx.save(); ctx.globalAlpha = 0.48; drawCoverImage(ctx, bgImg, 0, 0, CW, CH, bgZoom, bgPanX, bgPanY); ctx.restore();
      ctx.fillStyle = hexToRgba(primary, overlayAlpha); ctx.fillRect(0, 0, CW, CH);
      ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      ctx.font = `800 28px ${fontFam}`; ctx.fillStyle = surface;
      ctx.fillText(brandUpper, CW / 2, pad + 12);

      ctx.save();
      ctx.globalAlpha = textAlpha;
      const cardY = 270 + textShiftY * 0.5, cardH = 760;
      drawRoundedRect(ctx, pad, cardY, CW - pad * 2, cardH, 40);
      ctx.fillStyle = 'rgba(0,0,0,0.38)'; ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,0.22)'; ctx.lineWidth = 3; ctx.stroke();
      drawBadge(post.badge, CW / 2, cardY + 70, 'center');
      const hFont = Math.round(74 * scale);
      ctx.font = `800 ${hFont}px ${fontFam}`; ctx.fillStyle = surface; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      let ty = cardY + 165;
      wrapTextLines(ctx, String(post.headline || '').toUpperCase(), CW - pad * 2 - 90, 3).forEach((line) => { ctx.fillText(line, CW / 2, ty); ty += hFont * 1.1; });
      ctx.font = `500 32px ${fontFam}`; ctx.fillStyle = 'rgba(255,255,255,0.88)';
      ty += 24;
      wrapTextLines(ctx, post.subheadline, CW - pad * 2 - 100, 3).forEach((line) => { ctx.fillText(line, CW / 2, ty); ty += 46; });

      const btnW = Math.round((CW - pad * 2 - 110) * ctaScale), btnH = 88;
      drawRoundedRect(ctx, (CW - btnW) / 2, cardY + cardH - 144, btnW, btnH, 20);
      ctx.fillStyle = accent; ctx.fill();
      ctx.font = `800 30px ${fontFam}`; ctx.fillStyle = accentText; ctx.textBaseline = 'middle';
      ctx.fillText(String(post.cta || '').toUpperCase(), CW / 2, cardY + cardH - 100);
      ctx.textAlign = 'left';
      ctx.restore();
    }

    if (presetKey === 'editorial_wipe' && wipeProgress < 1) {
      ctx.fillStyle = accent;
      ctx.fillRect(0, 0, CW * (1 - wipeProgress), CH);
    }

    drawFooter();
    ctx.restore();
  }

  async function renderSlideTo1080x1350Canvas(post) {
    // 1. True WYSIWYG DOM Capture via html-to-image (1080x1350 across all 100 styles)
    if (window.htmlToImage && typeof window.htmlToImage.toCanvas === 'function') {
      const host = document.createElement('div');
      host.style.cssText = [
        'position:fixed',
        'left:-99999px',
        'top:0',
        'width:270px',
        'height:337.5px',
        'overflow:hidden',
        'pointer-events:none',
        'z-index:-1',
        'background:#1C1917',
      ].join(';');
      host.innerHTML = renderPosterHTML(post, false, { forExport: true });
      document.body.appendChild(host);
      try {
        const imgs = Array.from(host.querySelectorAll('img'));
        await Promise.all(
          imgs.map((img) => {
            if (img.complete && img.naturalWidth > 0) return Promise.resolve();
            return new Promise((resolve) => {
              const t = setTimeout(resolve, 3000);
              img.addEventListener('load', () => { clearTimeout(t); resolve(); }, { once: true });
              img.addEventListener('error', () => { clearTimeout(t); resolve(); }, { once: true });
            });
          })
        );
        if (document.fonts && document.fonts.ready) {
          await document.fonts.ready.catch(() => {});
        }

        let captured = null;
        try {
          captured = await window.htmlToImage.toCanvas(host, {
            width: 270,
            height: 337.5,
            pixelRatio: 4,
            cacheBust: false,
          });
        } catch (_) {
          captured = await window.htmlToImage.toCanvas(host, {
            width: 270,
            height: 337.5,
            pixelRatio: 4,
            cacheBust: false,
            skipFonts: true,
          });
        }

        if (captured) {
          if (captured.width === 1080 && captured.height === 1350) {
            return captured;
          }
          const out = document.createElement('canvas');
          out.width = 1080;
          out.height = 1350;
          const octx = out.getContext('2d');
          octx.drawImage(captured, 0, 0, 1080, 1350);
          return out;
        }
      } catch (_) {
        // Fallback ke Canvas 2D renderer di bawah
      } finally {
        if (host.parentNode) host.parentNode.removeChild(host);
      }
    }

    // 2. Fallback Canvas 2D renderer
    const c = document.createElement('canvas');
    c.width = 1080;
    c.height = 1350;
    const ctx = c.getContext('2d');
    const bgImg = await loadImageElement(post.imageUrl || generateStudioProceduralVisual((post.index || 1) - 1, state.palette));
    renderSlideFrameToContext(ctx, 1080, 1350, post, bgImg, 'none', 1.0);
    return c;
  }

  window.exportSingleSlidePNG = async function (idx) {
    const post = state.posts[idx];
    if (!post) return;
    showToast(`Merender PNG 1080x1350 untuk Slide 0${idx + 1}...`);
    const canvas = await renderSlideTo1080x1350Canvas(post);
    const url = canvas.toDataURL('image/png');
    const slug = (PILLARS[idx]?.name || 'slide').toLowerCase().replace(/[^a-z0-9]+/g, '-');
    const a = document.createElement('a');
    a.href = url;
    a.download = `0${idx + 1}-${slug}.png`;
    a.click();
    showToast(`Berhasil export 0${idx + 1}-${slug}.png (1080x1350px).`);
  };

  window.exportAllAsZip = async function () {
    if (typeof JSZip === 'undefined') {
      showToast('Library JSZip belum siap. Coba sesaat lagi.', true);
      return;
    }
    showToast('Menyiapkan ZIP Pack (9 PNG 1080x1350 + Captions + Motion Brief)...');
    const zip = new JSZip();
    const slugs = ['hero', 'proof', 'showcase', 'action', 'compare', 'tips', 'offer', 'lifestyle', 'cta'];
    let captionDoc = `AI FEED STUDIO PRO — CONTENT PLAN, CAPTIONS & MOTION BRIEF\n`;
    captionDoc += `Brand: ${state.brand.name} (@${state.brand.handle})\nGoal: ${state.brand.goal}\nBio:\n${state.brand.bio}\n\n${'='.repeat(60)}\n\n`;

    for (let i = 0; i < state.posts.length; i++) {
      const post = state.posts[i];
      const canvas = await renderSlideTo1080x1350Canvas(post);
      const blob = await new Promise((res) => canvas.toBlob(res, 'image/png'));
      zip.file(`0${i + 1}-${slugs[i]}.png`, blob);

      captionDoc += `POST 0${i + 1} · ${(post.pillar || '').toUpperCase()}\n`;
      captionDoc += `Headline: ${post.headline}\nMotion Preset: ${post.motionPreset || 'ken_burns'}\nMotion Direction: ${post.motionDirection || '-'}\n`;
      captionDoc += `Caption:\n${post.caption}\nHashtags: ${post.hashtags}\n\n${'-'.repeat(45)}\n\n`;
    }
    zip.file('captions-content-plan.txt', captionDoc);
    const zipBlob = await zip.generateAsync({ type: 'blob' });
    const url = URL.createObjectURL(zipBlob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${state.brand.handle || 'brand'}-instagram-feed-pack.zip`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    showToast('ZIP Pack berhasil diunduh!');
  };

  // Downloadable Animated Export: WebM via MediaRecorder
  window.exportMotionWebM = async function (idx) {
    const post = state.posts[idx];
    if (!post) return;
    if (typeof MediaRecorder === 'undefined') {
      showToast('Browser tidak mendukung MediaRecorder WebM; gunakan Export GIF.', true);
      return window.exportMotionGIF(idx);
    }
    const W = 720, H = 900;
    const c = document.createElement('canvas');
    c.width = W; c.height = H;
    const ctx = c.getContext('2d');
    const bgImg = await loadImageElement(post.imageUrl || generateStudioProceduralVisual((post.index || 1) - 1, state.palette));
    const preset = post.motionPreset && post.motionPreset !== 'none' ? post.motionPreset : 'ken_burns';
    const durMs = Math.round((state.motion.durationSec || 4.0) * 1000);
    const fps = 24;
    const totalFrames = Math.max(24, Math.round((durMs / 1000) * fps));

    const mimeTypes = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'];
    const mime = mimeTypes.find((m) => MediaRecorder.isTypeSupported(m)) || '';
    if (!mime) {
      return window.exportMotionGIF(idx);
    }

    showToast(`Merender Motion Video WebM untuk Slide 0${idx + 1}...`);
    const stream = c.captureStream(fps);
    const recorder = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 2500000 });
    const chunks = [];
    recorder.ondataavailable = (e) => { if (e.data && e.data.size > 0) chunks.push(e.data); };

    const donePromise = new Promise((resolve) => {
      recorder.onstop = () => {
        const blob = new Blob(chunks, { type: 'video/webm' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${state.brand.handle || 'brand'}-slide-0${idx + 1}-motion.webm`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 4000);
        resolve();
      };
    });

    recorder.start();
    for (let f = 0; f <= totalFrames; f++) {
      renderSlideFrameToContext(ctx, W, H, post, bgImg, preset, f / totalFrames);
      await new Promise((r) => setTimeout(r, Math.round(1000 / fps)));
    }
    recorder.stop();
    await donePromise;
    showToast(`Export Motion WebM Slide 0${idx + 1} selesai!`);
  };

  // Pure-JS GIF89a Multi-Frame Encoder (zero external dependency, always works)
  function encodeGif89a(frames, width, height, delayCs) {
    // Build uniform 6x6x6 RGB cube + 40 grays = 256 color table
    const palette = new Uint8Array(256 * 3);
    let pi = 0;
    for (let r = 0; r < 6; r++) {
      for (let g = 0; g < 6; g++) {
        for (let b = 0; b < 6; b++) {
          palette[pi++] = r * 51;
          palette[pi++] = g * 51;
          palette[pi++] = b * 51;
        }
      }
    }
    while (pi < 256 * 3) {
      const v = Math.min(255, Math.round(((pi - 216 * 3) / 3) * 6.5));
      palette[pi++] = v; palette[pi++] = v; palette[pi++] = v;
    }

    const out = [];
    const pushStr = (s) => { for (let i = 0; i < s.length; i++) out.push(s.charCodeAt(i)); };
    const push16 = (v) => { out.push(v & 0xff, (v >> 8) & 0xff); };

    pushStr('GIF89a');
    push16(width); push16(height);
    out.push(0xF7, 0x00, 0x00); // Global color table: 256 colors (8-bit)
    for (let i = 0; i < palette.length; i++) out.push(palette[i]);

    // Netscape 2.0 infinite loop block
    out.push(0x21, 0xFF, 0x0B);
    pushStr('NETSCAPE2.0');
    out.push(0x03, 0x01, 0x00, 0x00, 0x00);

    function lzwEncode(indices) {
      const minCodeSize = 8;
      const clearCode = 256;
      const eoiCode = 257;
      const bytes = [minCodeSize];
      const stream = [];
      let bitBuf = 0, bitCount = 0;
      const writeBits = (code, bits) => {
        bitBuf |= (code << bitCount);
        bitCount += bits;
        while (bitCount >= 8) {
          stream.push(bitBuf & 0xff);
          bitBuf >>= 8;
          bitCount -= 8;
        }
      };

      let dict = new Map();
      let nextCode = 258;
      let codeSize = 9;
      const resetDict = () => {
        dict = new Map();
        nextCode = 258;
        codeSize = 9;
      };

      writeBits(clearCode, codeSize);
      let prefix = indices[0];
      for (let i = 1; i < indices.length; i++) {
        const k = indices[i];
        const key = (prefix << 8) | k;
        if (dict.has(key)) {
          prefix = dict.get(key);
        } else {
          writeBits(prefix, codeSize);
          if (nextCode < 4096) {
            dict.set(key, nextCode++);
            if (nextCode > (1 << codeSize) && codeSize < 12) codeSize++;
          } else {
            writeBits(clearCode, codeSize);
            resetDict();
          }
          prefix = k;
        }
      }
      writeBits(prefix, codeSize);
      writeBits(eoiCode, codeSize);
      if (bitCount > 0) stream.push(bitBuf & 0xff);

      for (let i = 0; i < stream.length; i += 255) {
        const chunk = stream.slice(i, i + 255);
        bytes.push(chunk.length);
        for (let j = 0; j < chunk.length; j++) bytes.push(chunk[j]);
      }
      bytes.push(0x00);
      return bytes;
    }

    frames.forEach((rgba) => {
      out.push(0x21, 0xF9, 0x04, 0x04);
      push16(delayCs);
      out.push(0x00, 0x00);
      out.push(0x2C);
      push16(0); push16(0); push16(width); push16(height);
      out.push(0x00);
      const indexed = new Uint8Array(width * height);
      for (let p = 0, q = 0; p < indexed.length; p++, q += 4) {
        const r = Math.round(rgba[q] / 51);
        const g = Math.round(rgba[q + 1] / 51);
        const b = Math.round(rgba[q + 2] / 51);
        indexed[p] = r * 36 + g * 6 + b;
      }
      const lzw = lzwEncode(indexed);
      for (let i = 0; i < lzw.length; i++) out.push(lzw[i]);
    });

    out.push(0x3B);
    return new Blob([new Uint8Array(out)], { type: 'image/gif' });
  }

  window.exportMotionGIF = async function (idx) {
    const post = state.posts[idx];
    if (!post) return;
    const W = 360, H = 450; // Fast crisp 4:5 animated GIF
    const c = document.createElement('canvas');
    c.width = W; c.height = H;
    const ctx = c.getContext('2d');
    const bgImg = await loadImageElement(post.imageUrl || generateStudioProceduralVisual((post.index || 1) - 1, state.palette));
    const preset = post.motionPreset && post.motionPreset !== 'none' ? post.motionPreset : 'ken_burns';
    const frameCount = 16;
    const delayCs = Math.max(6, Math.round(((state.motion.durationSec || 4.0) * 100) / frameCount));

    showToast(`Merender Animated GIF Motion Feed Slide 0${idx + 1}...`);
    const frames = [];
    for (let f = 0; f < frameCount; f++) {
      renderSlideFrameToContext(ctx, W, H, post, bgImg, preset, f / (frameCount - 1));
      frames.push(ctx.getImageData(0, 0, W, H).data);
    }
    const gifBlob = encodeGif89a(frames, W, H, delayCs);
    const url = URL.createObjectURL(gifBlob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${state.brand.handle || 'brand'}-slide-0${idx + 1}-motion.gif`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    showToast(`Export Animated GIF Slide 0${idx + 1} selesai!`);
  };

  // -------------------------------------------------------------------------
  // MODAL CONTROLS, ZOOM & CLIPBOARD
  // -------------------------------------------------------------------------
  window.openSetupModal = function (step = 1) {
    const setVal = (id, v) => { const e = document.getElementById(id); if (e) e.value = v; };
    setVal('inBrandName', state.brand.name);
    setVal('inHandle', state.brand.handle);
    setVal('inNiche', state.brand.niche);
    setVal('inAudience', state.brand.audience);
    setVal('inGoal', state.brand.goal);
    setVal('inTypoStyle', state.brand.typoStyle);
    setVal('inColorPrimary', state.palette.primary);
    setVal('inColorAccent', state.palette.accent);
    setVal('inColorSurface', state.palette.surface);
    window.setGenerationMode(state.generationMode);
    updateQuotaUI(state.quota);

    const modal = document.getElementById('setupModal');
    if (modal && modal.showModal) modal.showModal();
    if (step === 1) window.backToStep1();
  };

  window.closeSetupModal = function () {
    const modal = document.getElementById('setupModal');
    if (modal && modal.close) modal.close();
  };

  window.applyPalettePreset = function (primary, accent, surface) {
    const setVal = (id, v) => { const e = document.getElementById(id); if (e) e.value = v; };
    setVal('inColorPrimary', primary);
    setVal('inColorAccent', accent);
    setVal('inColorSurface', surface);
  };

  window.setGenerationMode = function (mode) {
    state.generationMode = mode;
    const bFull = document.getElementById('modeBtnFullAI');
    const bFast = document.getElementById('modeBtnFast');
    if (!bFull || !bFast) return;
    if (mode === 'full_ai') {
      bFull.className = 'px-3 py-1.5 rounded-xl text-[11px] font-bold bg-charcoal text-sand-50 shadow-xs transition';
      bFast.className = 'px-3 py-1.5 rounded-xl text-[11px] font-bold text-charcoal-muted hover:text-charcoal transition';
    } else {
      bFast.className = 'px-3 py-1.5 rounded-xl text-[11px] font-bold bg-charcoal text-sand-50 shadow-xs transition';
      bFull.className = 'px-3 py-1.5 rounded-xl text-[11px] font-bold text-charcoal-muted hover:text-charcoal transition';
    }
  };

  function readStep1IntoState() {
    const val = (id) => (document.getElementById(id)?.value || '').trim();
    state.brand.name = val('inBrandName') || state.brand.name;
    state.brand.handle = (val('inHandle') || state.brand.handle || 'brand').replace(/^@/, '');
    state.brand.niche = val('inNiche');
    state.brand.audience = val('inAudience');
    state.brand.goal = val('inGoal') || 'Brand Awareness';
    state.brand.typoStyle = val('inTypoStyle') || 'grotesk';
    state.palette = {
      primary: val('inColorPrimary') || '#1C1917',
      accent: val('inColorAccent') || '#C59B76',
      surface: val('inColorSurface') || '#FAF8F5',
    };
  }

  window.goToValidationStep = function () {
    readStep1IntoState();
    const setTxt = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    setTxt('valBrandName', state.brand.name);
    setTxt('valHandle', `@${state.brand.handle}`);
    setTxt('valGoalBadge', state.brand.goal);
    setTxt('valBriefText', `${state.brand.niche} — Target: ${state.brand.audience}`);
    setTxt('valModeLabel', state.generationMode === 'full_ai' ? 'Full AI (Copy + Images)' : 'Fast Studio Mode');
    setTxt('valRefLabel', state.refImageBase64 ? 'Attached (Vision Active)' : 'None');

    const sw = document.getElementById('valSwatches');
    if (sw) {
      sw.innerHTML = `
        <span class="w-4 h-4 rounded-full border border-black/15" style="background:${state.palette.primary}"></span>
        <span class="w-4 h-4 rounded-full border border-black/15" style="background:${state.palette.accent}"></span>
        <span class="w-4 h-4 rounded-full border border-sand-300" style="background:${state.palette.surface}"></span>
      `;
    }
    const refImg = document.getElementById('valRefImg');
    if (refImg) {
      if (state.refImageBase64) { refImg.src = state.refImageBase64; refImg.classList.remove('hidden'); }
      else refImg.classList.add('hidden');
    }

    const mat = document.getElementById('validationMatrix');
    if (mat) {
      mat.innerHTML = PILLARS.map((p) => `
        <div class="p-3 rounded-xl border border-sand-200 bg-white/80">
          <div class="flex items-center justify-between mb-1">
            <span class="font-mono text-[10px] font-extrabold text-charcoal">${escapeHtml(p.code)}</span>
            <span class="font-mono text-[9px] font-bold text-charcoal-subtle">4:5</span>
          </div>
          <div class="text-xs font-bold text-charcoal">${escapeHtml(p.name)}</div>
          <div class="text-[10px] text-charcoal-subtle mt-0.5">${escapeHtml(p.layoutName)}</div>
        </div>
      `).join('');
    }

    document.getElementById('modalStepPill').textContent = 'Step 2 of 2';
    document.getElementById('modalTitle').textContent = 'Validation Blueprint';
    document.getElementById('setupStep1').classList.add('hidden');
    document.getElementById('setupFooter1').classList.add('hidden');
    document.getElementById('setupStep2').classList.remove('hidden');
    document.getElementById('setupFooter2').classList.remove('hidden');
  };

  window.backToStep1 = function () {
    document.getElementById('modalStepPill').textContent = 'Step 1 of 2';
    document.getElementById('modalTitle').textContent = 'Brand & Creative Brief';
    document.getElementById('setupStep1').classList.remove('hidden');
    document.getElementById('setupFooter1').classList.remove('hidden');
    document.getElementById('setupStep2').classList.add('hidden');
    document.getElementById('setupFooter2').classList.add('hidden');
  };

  window.confirmAndGenerateFeed = function () {
    window.closeSetupModal();
    runFullGenerationPipeline();
  };

  window.adjustZoom = function (delta) {
    state.zoom = Math.max(50, Math.min(140, state.zoom + delta));
    applyZoom();
  };

  window.fitCanvasToScreen = function () {
    const vp = document.getElementById('canvasViewport');
    if (!vp) return;
    const availableW = Math.max(320, vp.clientWidth - 40);
    state.zoom = Math.max(50, Math.min(110, Math.floor((availableW / 828) * 100)));
    applyZoom();
  };

  function applyZoom() {
    const lbl = document.getElementById('zoomLabel');
    const stg = document.getElementById('canvasZoomStage');
    if (lbl) lbl.textContent = `${state.zoom}%`;
    if (stg) stg.style.transform = `scale(${state.zoom / 100})`;
  }

  function copyTextSafe(text, successMsg) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => showToast(successMsg)).catch(() => fallbackCopy(text, successMsg));
    } else {
      fallbackCopy(text, successMsg);
    }
  }

  function fallbackCopy(text, successMsg) {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); showToast(successMsg); } catch (_) { showToast('Gagal menyalin teks.', true); }
    document.body.removeChild(ta);
  }

  window.copyDetailCaption = function () {
    if (state.detailIndex === null) return;
    const p = state.posts[state.detailIndex];
    copyTextSafe(`${p.caption}\n\n${p.hashtags}`, 'Caption & hashtags disalin.');
  };

  window.copySelectedCaption = function () {
    const p = state.posts[state.selectedIndex];
    if (p) copyTextSafe(`${p.caption}\n\n${p.hashtags}`, 'Caption & hashtags disalin.');
  };

  window.copyAllCaptions = function () {
    const all = state.posts.map((p, i) => `0${i + 1} · ${p.pillar}\n${p.caption}\n${p.hashtags}`).join('\n\n---\n\n');
    copyTextSafe(all, 'Semua 9 caption Instagram disalin.');
  };

  let activeStyleGalleryCategory = 'all';

  function populateStyleSelect100() {
    const sel = document.getElementById('inspLayoutSelect');
    if (!sel || !Array.isArray(window.FEED_STYLE_CATALOG)) return;
    sel.innerHTML = '';
    const cats = window.FEED_STYLE_CATEGORIES || [];
    cats.forEach((cat) => {
      const grp = document.createElement('optgroup');
      grp.label = `${cat.label} (${cat.desc})`;
      window.FEED_STYLE_CATALOG.filter((s) => s.category === cat.key).forEach((s) => {
        const opt = document.createElement('option');
        opt.value = String(s.id);
        opt.textContent = `${s.code} · ${s.name}`;
        grp.appendChild(opt);
      });
      sel.appendChild(grp);
    });
  }

  window.openStyleGalleryModal = function () {
    const lbl = document.getElementById('styleGalleryTargetLabel');
    if (lbl) lbl.textContent = `Slide 0${state.selectedIndex + 1}`;
    renderStyleGalleryCategories();
    window.filterStyleGallery(activeStyleGalleryCategory);
    const modal = document.getElementById('styleGalleryModal');
    if (modal && typeof modal.showModal === 'function') modal.showModal();
  };

  function renderStyleGalleryCategories() {
    const bar = document.getElementById('styleGalleryCategoryBar');
    if (!bar || !Array.isArray(window.FEED_STYLE_CATEGORIES)) return;
    const allActive = activeStyleGalleryCategory === 'all';
    let html = `<button type="button" onclick="window.filterStyleGallery('all')" class="rounded-full px-2.5 py-1 text-[11px] font-bold transition ${allActive ? 'bg-charcoal text-sand-50' : 'border border-sand-300 bg-white text-charcoal hover:bg-sand-100'}">Semua (100)</button>`;
    window.FEED_STYLE_CATEGORIES.forEach((cat) => {
      const isAct = activeStyleGalleryCategory === cat.key;
      html += `<button type="button" onclick="window.filterStyleGallery('${cat.key}')" class="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-bold transition ${isAct ? 'bg-charcoal text-sand-50' : 'border border-sand-300 bg-white text-charcoal hover:bg-sand-100'}"><span class="h-2.5 w-2.5 rounded-full border border-black/15" style="background:${cat.swatchBg};box-shadow:inset 0 0 0 2px ${cat.swatchAccent}"></span>${escapeHtml(cat.label)}</button>`;
    });
    bar.innerHTML = html;
  }

  window.filterStyleGallery = function (catKey) {
    if (catKey !== null && catKey !== undefined) {
      activeStyleGalleryCategory = catKey;
      renderStyleGalleryCategories();
    }
    const grid = document.getElementById('styleGalleryGrid');
    const countLbl = document.getElementById('styleGalleryCountLabel');
    const searchEl = document.getElementById('styleGallerySearch');
    if (!grid || !Array.isArray(window.FEED_STYLE_CATALOG)) return;

    const q = (searchEl?.value || '').trim().toLowerCase();
    const curId = Number(state.posts[state.selectedIndex]?.layoutType || 1);
    const filtered = window.FEED_STYLE_CATALOG.filter((s) => {
      if (activeStyleGalleryCategory !== 'all' && s.category !== activeStyleGalleryCategory) return false;
      if (q && !`${s.code} ${s.name} ${s.shortName} ${s.categoryLabel} ${s.archetypeLabel}`.toLowerCase().includes(q)) return false;
      return true;
    });

    if (countLbl) countLbl.textContent = `Menampilkan ${filtered.length} dari 100 gaya desain`;
    grid.innerHTML = '';
    filtered.forEach((s) => {
      const isCurrent = s.id === curId;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.onclick = () => window.selectStyleFromGallery(s.id);
      btn.className = `group flex flex-col justify-between rounded-2xl border p-2.5 text-left transition hover:-translate-y-0.5 hover:shadow-md ${isCurrent ? 'border-charcoal bg-sand-100 ring-2 ring-charcoal/20' : 'border-sand-300 bg-white'}`;
      btn.innerHTML = `
        <div class="mb-2 flex h-14 w-full items-center justify-between overflow-hidden rounded-xl p-2" style="background:${s.swatchBg};border:${s.skin.borderCss};">
          <div class="space-y-1">
            <span class="inline-block rounded px-1.5 py-0.5 font-mono text-[8px] font-black uppercase" style="background:${s.swatchAccent};color:${getContrastColor(s.swatchAccent)};">${s.code}</span>
            <div class="h-1.5 w-14 rounded-full opacity-80" style="background:${s.skin.textColor};"></div>
            <div class="h-1 w-9 rounded-full opacity-45" style="background:${s.skin.textColor};"></div>
          </div>
          <div class="h-10 w-8 rounded-md opacity-75" style="background:${s.swatchAccent};border:1px solid rgba(255,255,255,0.25);"></div>
        </div>
        <div>
          <div class="text-[11px] font-extrabold text-charcoal leading-tight">${escapeHtml(s.shortName)}</div>
          <div class="mt-0.5 truncate text-[10px] font-semibold text-charcoal-subtle">${escapeHtml(s.categoryLabel)}</div>
        </div>
      `;
      grid.appendChild(btn);
    });
  };

  window.selectStyleFromGallery = function (styleId) {
    pushUndoSnapshot();
    window.updateSelectedSlideField('layoutType', Number(styleId));
    populateInspector();
    const modal = document.getElementById('styleGalleryModal');
    if (modal && modal.open) modal.close();
    const s = window.getFeedStyleById ? window.getFeedStyleById(styleId) : null;
    showToast(`Slide 0${state.selectedIndex + 1} diubah ke ${s ? `${s.code} · ${s.name}` : `Style #${styleId}`}.`);
  };

  window.randomizeSingleSlideStyle = function () {
    pushUndoSnapshot();
    const randomId = Math.floor(Math.random() * 100) + 1;
    window.updateSelectedSlideField('layoutType', randomId);
    populateInspector();
    const s = window.getFeedStyleById ? window.getFeedStyleById(randomId) : null;
    showToast(`Gaya Slide 0${state.selectedIndex + 1} diacak: ${s ? `${s.code} · ${s.name}` : `#${randomId}`}.`);
  };

  window.randomizeAll9Styles = function (catKey) {
    pushUndoSnapshot();
    const ids = typeof window.pickDiverseStyleIds === 'function'
      ? window.pickDiverseStyleIds(9, catKey || null)
      : [1, 12, 23, 34, 45, 56, 67, 78, 89];
    state.posts.forEach((p, idx) => {
      p.layoutType = ids[idx % ids.length];
    });
    populateInspector();
    renderAllViews();
    renderPhoneProfileAndGrid(-1);
    scheduleServerSave();
    const modal = document.getElementById('styleGalleryModal');
    if (modal && modal.open) modal.close();
    showToast('9 gaya desain unik dari katalog 100 style diterapkan ke seluruh grid 3x3!');
  };

  // -------------------------------------------------------------------------
  // FLOATING WYSIWYG FORMAT BAR + INLINE EDIT + DRAG-TO-POSITION
  // -------------------------------------------------------------------------
  function syncWysiwygToolbar() {
    const post = state.posts[state.selectedIndex];
    const lbl = document.getElementById('wysiwygActiveLabel');
    const fontPct = document.getElementById('wysiwygFontPct');
    const btnMode = document.getElementById('btnToggleWysiwygMode');
    const btnPan = document.getElementById('btnTogglePhotoPan');
    const btnUndo = document.getElementById('btnWysiwygUndo');
    const btnRedo = document.getElementById('btnWysiwygRedo');
    const btnBold = document.getElementById('btnWysiwygBold');
    const btnItalic = document.getElementById('btnWysiwygItalic');
    const btnUpper = document.getElementById('btnWysiwygUpper');
    const colorInput = document.getElementById('wysiwygColorPicker');

    const fieldLabels = {
      headline: 'Head',
      subheadline: 'Sub',
      badge: 'Badge',
      cta: 'CTA',
    };
    if (lbl) {
      lbl.textContent = `S0${state.selectedIndex + 1} · ${fieldLabels[activeWysiwygField] || 'Head'}`;
    }
    if (fontPct && post) {
      fontPct.textContent = `${post.fontScale ?? 100}%`;
    }
    if (btnUndo) btnUndo.disabled = undoStack.length === 0;
    if (btnRedo) btnRedo.disabled = redoStack.length === 0;

    if (btnMode) {
      btnMode.className = wysiwygEditMode
        ? 'btn btn-xs h-7 shrink-0 whitespace-nowrap gap-1 rounded-lg border border-amber-400/70 bg-amber-50 px-1.5 text-[10px] font-extrabold text-amber-900 hover:bg-amber-100'
        : 'btn btn-xs h-7 shrink-0 whitespace-nowrap gap-1 rounded-lg border border-sage/50 bg-sage-light px-1.5 text-[10px] font-extrabold text-sage hover:bg-sage/20';
      const span = btnMode.querySelector('span');
      if (span) span.textContent = wysiwygEditMode ? 'WYSIWYG' : 'Preview';
    }

    const viewport = document.getElementById('canvasViewport');
    if (viewport) viewport.classList.toggle('wysiwyg-pan-mode', photoPanMode);
    if (btnPan) {
      btnPan.className = photoPanMode
        ? 'btn btn-xs h-7 shrink-0 whitespace-nowrap gap-1 rounded-lg bg-charcoal px-1.5 text-[10px] font-bold text-sand-50'
        : 'btn btn-xs h-7 shrink-0 whitespace-nowrap gap-1 rounded-lg border border-sand-300 bg-white px-1.5 text-[10px] font-bold text-charcoal hover:bg-sand-100';
    }

    if (post) {
      const isBold = (post.textWeight || 'black') !== 'normal';
      const isItalic = Boolean(post.textItalic);
      const isUpper = post.textUppercase !== false;
      const align = post.textAlign || 'left';

      const setActiveBtn = (el, active) => {
        if (!el) return;
        el.classList.toggle('!bg-charcoal', active);
        el.classList.toggle('!text-sand-50', active);
      };
      setActiveBtn(btnBold, isBold);
      setActiveBtn(btnItalic, isItalic);
      setActiveBtn(btnUpper, isUpper);
      setActiveBtn(document.getElementById('btnWysiwygAlignLeft'), align === 'left');
      setActiveBtn(document.getElementById('btnWysiwygAlignCenter'), align === 'center');
      setActiveBtn(document.getElementById('btnWysiwygAlignRight'), align === 'right');

      if (colorInput && post.textColor) {
        colorInput.value = post.textColor;
      }
    }
  }

  window.toggleWysiwygToolbar = function (forceOpen) {
    const bar = document.getElementById('wysiwygFormatBar');
    const btn = document.getElementById('btnToggleFormatBar');
    const chev = document.getElementById('wysiwygToolbarChevron');
    if (!bar) return;
    const isHidden = bar.classList.contains('hidden');
    const nextOpen = typeof forceOpen === 'boolean' ? forceOpen : isHidden;
    bar.classList.toggle('hidden', !nextOpen);
    bar.classList.toggle('flex', nextOpen);
    if (chev) chev.classList.toggle('rotate-180', nextOpen);
    if (btn) {
      btn.classList.toggle('!bg-charcoal', nextOpen);
      btn.classList.toggle('!text-sand-50', nextOpen);
      btn.classList.toggle('!border-charcoal', nextOpen);
    }
  };

  window.toggleRightPanel = function (forceOpen) {
    const panel = document.getElementById('studioRightPanel');
    const btn = document.getElementById('btnToggleRightPanel');
    const stage = document.getElementById('canvasZoomStage');
    if (!panel) return;
    const isHidden = panel.classList.contains('hidden');
    const nextOpen = typeof forceOpen === 'boolean' ? forceOpen : isHidden;
    panel.classList.toggle('hidden', !nextOpen);
    if (btn) {
      btn.classList.toggle('!bg-charcoal', !nextOpen);
      btn.classList.toggle('!text-sand-50', !nextOpen);
    }
    if (stage) {
      stage.classList.toggle('max-w-[940px]', nextOpen);
      stage.classList.toggle('max-w-[1160px]', !nextOpen);
    }
  };

  window.toggleLeftSidebar = function () {
    const root = document.getElementById('studioDrawerRoot');
    const btn = document.getElementById('btnToggleSidebar');
    if (!root) return;
    const isOpen = root.classList.toggle('lg:drawer-open');
    if (btn) {
      btn.classList.toggle('!bg-charcoal', !isOpen);
      btn.classList.toggle('!text-sand-50', !isOpen);
    }
  };

  window.toggleAllInspectorFaqs = function () {
    const faqs = Array.from(document.querySelectorAll('#rightTabEditor details.studio-faq'));
    const btn = document.getElementById('btnToggleAllFaqs');
    if (!faqs.length) return;
    const anyClosed = faqs.some((d) => !d.open);
    faqs.forEach((d) => {
      d.open = anyClosed ? true : d.id === 'faqInspCopy';
    });
    if (btn) btn.textContent = anyClosed ? 'Tutup Semua' : 'Buka Semua';
  };

  window.openSlidePromptInInspector = function (idx) {
    window.toggleRightPanel(true);
    window.selectSlide(idx, true);
    const faq = document.getElementById('faqInspPrompt');
    if (faq) {
      faq.open = true;
      faq.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
    const ta = document.getElementById('inspImagePrompt');
    if (ta) setTimeout(() => ta.focus(), 120);
  };

  window.toggleWysiwygEditMode = function () {
    wysiwygEditMode = !wysiwygEditMode;
    renderAllViews();
    showToast(
      wysiwygEditMode
        ? 'Mode WYSIWYG aktif: klik teks untuk edit langsung & tarik handle untuk geser.'
        : 'Preview Bersih aktif: garis edit & prompt blueprint disembunyikan.'
    );
  };

  window.togglePhotoPanMode = function () {
    photoPanMode = !photoPanMode;
    renderAllViews();
    showToast(
      photoPanMode
        ? 'Mode Geser Foto aktif: klik & seret pada artboard untuk atur titik fokus gambar.'
        : 'Mode Geser Foto dimatikan.'
    );
  };

  window.resetSelectedSlidePosition = function () {
    const post = state.posts[state.selectedIndex];
    if (!post) return;
    pushUndoSnapshot();
    post.headOffsetX = 0;
    post.headOffsetY = 0;
    post.imagePosition = '50% 50%';
    post.imageZoom = 100;
    populateInspector();
    renderSingleArtboardDOM(state.selectedIndex);
    renderPhoneProfileAndGrid(-1);
    syncWysiwygToolbar();
    scheduleServerSave();
    showToast(`Posisi teks & fokus foto Slide 0${state.selectedIndex + 1} dikembalikan ke tengah.`);
  };

  window.wysiwygStepFont = function (delta) {
    const post = state.posts[state.selectedIndex];
    if (!post) return;
    pushUndoSnapshot();
    const next = Math.max(75, Math.min(135, Number(post.fontScale ?? 100) + delta));
    window.updateSelectedSlideField('fontScale', next);
    populateInspector();
    syncWysiwygToolbar();
  };

  window.wysiwygToggleProp = function (prop) {
    const post = state.posts[state.selectedIndex];
    if (!post) return;
    pushUndoSnapshot();
    if (prop === 'textWeight') {
      const next = (post.textWeight || 'black') === 'normal' ? 'black' : 'normal';
      window.updateSelectedSlideField('textWeight', next);
    } else if (prop === 'textItalic') {
      window.updateSelectedSlideField('textItalic', !Boolean(post.textItalic));
    } else if (prop === 'textUppercase') {
      const cur = post.textUppercase !== false;
      window.updateSelectedSlideField('textUppercase', !cur);
    }
    syncWysiwygToolbar();
  };

  window.wysiwygSetAlign = function (align) {
    pushUndoSnapshot();
    window.updateSelectedSlideField('textAlign', align);
    syncWysiwygToolbar();
  };

  window.wysiwygSetTextColor = function (hex) {
    pushUndoSnapshot();
    window.updateSelectedSlideField('textColor', hex);
    syncWysiwygToolbar();
  };

  function syncFieldToInspectorInput(field, value) {
    const map = {
      badge: 'inspBadge',
      headline: 'inspHeadline',
      subheadline: 'inspSubheadline',
      cta: 'inspCta',
    };
    const id = map[field];
    if (id) {
      const el = document.getElementById(id);
      if (el && el.value !== value) el.value = value;
    }
  }

  function bindWysiwygCanvasEvents() {
    const grid = document.getElementById('artboardGrid');
    if (!grid) return;

    // 1. Inline text selection / focus
    grid.addEventListener('focusin', (e) => {
      const ed = e.target.closest('[data-wysiwyg-field]');
      if (!ed) return;
      const idx = Number(ed.dataset.slideIdx || 0);
      const field = ed.dataset.wysiwygField || 'headline';
      if (!ed.dataset.undoCaptured) {
        pushUndoSnapshot();
        ed.dataset.undoCaptured = '1';
      }
      state.selectedIndex = idx;
      activeWysiwygField = field;
      document.querySelectorAll('.artboard-card').forEach((el, i) => {
        el.classList.toggle('artboard-selected', i === idx);
      });
      populateInspector();
      populateMotionTab();
      syncWysiwygToolbar();
      window.toggleWysiwygToolbar(true);
    });

    grid.addEventListener('focusout', (e) => {
      const ed = e.target.closest('[data-wysiwyg-field]');
      if (ed) delete ed.dataset.undoCaptured;
    });

    // 2. Live typing -> update state & Inspector WITHOUT destroying focus caret
    grid.addEventListener('input', (e) => {
      const ed = e.target.closest('[data-wysiwyg-field]');
      if (!ed) return;
      const idx = Number(ed.dataset.slideIdx || 0);
      const field = ed.dataset.wysiwygField;
      const post = state.posts[idx];
      if (!post || !field) return;

      let text = (ed.innerText || '').replace(/\r/g, '');
      if (field === 'badge' || field === 'cta') {
        text = text.replace(/\n+/g, ' ').trim();
      } else {
        text = text.replace(/\n{2,}/g, ' ').trim();
      }
      post[field] = text;
      syncFieldToInspectorInput(field, text);
      clearTimeout(phoneDebounce);
      phoneDebounce = setTimeout(() => renderPhoneProfileAndGrid(-1), 180);
      scheduleServerSave();
    });

    // 3. Keyboard & plain-text paste handling inside editable elements
    grid.addEventListener('keydown', (e) => {
      const ed = e.target.closest('[data-wysiwyg-field]');
      if (!ed) return;
      const field = ed.dataset.wysiwygField;
      if (e.key === 'Escape') {
        e.preventDefault();
        ed.blur();
      } else if (e.key === 'Enter' && (field === 'badge' || field === 'cta')) {
        e.preventDefault();
        ed.blur();
      }
    });

    grid.addEventListener('paste', (e) => {
      const ed = e.target.closest('[data-wysiwyg-field]');
      if (!ed) return;
      e.preventDefault();
      const plain = (e.clipboardData || window.clipboardData).getData('text/plain') || '';
      const cleaned = plain.replace(/\r?\n+/g, ' ');
      document.execCommand('insertText', false, cleaned);
    });

    // 4. Double-click drag handle resets text block offset
    grid.addEventListener('dblclick', (e) => {
      const handle = e.target.closest('[data-drag-head]');
      if (!handle) return;
      e.preventDefault();
      e.stopPropagation();
      const idx = Number(handle.dataset.dragHead || 0);
      const post = state.posts[idx];
      if (!post) return;
      pushUndoSnapshot();
      post.headOffsetX = 0;
      post.headOffsetY = 0;
      renderSingleArtboardDOM(idx);
      renderPhoneProfileAndGrid(-1);
      scheduleServerSave();
      showToast(`Posisi blok teks Slide 0${idx + 1} direset.`);
    });

    grid.addEventListener('click', (e) => {
      if (e.target.closest('[data-drag-head]')) {
        e.stopPropagation();
      }
    });

    // 5. Pointer drag: text block handle OR photo focal pan
    grid.addEventListener('pointerdown', (e) => {
      const handle = e.target.closest('[data-drag-head]');
      if (handle) {
        e.preventDefault();
        e.stopPropagation();
        const idx = Number(handle.dataset.dragHead || 0);
        const post = state.posts[idx];
        const headEl = handle.closest('.m-layer-head');
        if (!post || !headEl) return;

        pushUndoSnapshot();
        state.selectedIndex = idx;
        const zoomFactor = (state.zoom || 100) / 100;
        const startX = e.clientX;
        const startY = e.clientY;
        const initX = Number(post.headOffsetX || 0);
        const initY = Number(post.headOffsetY || 0);

        const onMove = (ev) => {
          const dx = (ev.clientX - startX) / zoomFactor;
          const dy = (ev.clientY - startY) / zoomFactor;
          const nx = Math.max(-70, Math.min(70, Math.round(initX + dx)));
          const ny = Math.max(-70, Math.min(70, Math.round(initY + dy)));
          post.headOffsetX = nx;
          post.headOffsetY = ny;
          headEl.style.left = `${nx}px`;
          headEl.style.top = `${ny}px`;
        };
        const onUp = () => {
          window.removeEventListener('pointermove', onMove);
          window.removeEventListener('pointerup', onUp);
          renderPhoneProfileAndGrid(-1);
          scheduleServerSave();
        };
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', onUp);
        return;
      }

      // Photo Focal Pan Mode (or Alt+Drag on artboard card)
      const card = e.target.closest('.artboard-card');
      if (card && (photoPanMode || e.altKey)) {
        const match = String(card.id || '').match(/artboard-card-(\d+)/);
        if (!match) return;
        e.preventDefault();
        const idx = Number(match[1]);
        const post = state.posts[idx];
        const bgImg = card.querySelector('.m-layer-bg');
        if (!post || !bgImg) return;

        pushUndoSnapshot();
        state.selectedIndex = idx;
        const nums = String(post.imagePosition || '50% 50%').match(/\d+/g) || ['50', '50'];
        const initPx = Number(nums[0] ?? 50);
        const initPy = Number(nums[1] ?? 50);
        const rect = card.getBoundingClientRect();
        const startX = e.clientX;
        const startY = e.clientY;

        const onMove = (ev) => {
          const dxPct = ((ev.clientX - startX) / Math.max(rect.width, 1)) * 100;
          const dyPct = ((ev.clientY - startY) / Math.max(rect.height, 1)) * 100;
          const nx = Math.max(0, Math.min(100, Math.round(initPx + dxPct)));
          const ny = Math.max(0, Math.min(100, Math.round(initPy + dyPct)));
          const posStr = `${nx}% ${ny}%`;
          post.imagePosition = posStr;
          bgImg.style.objectPosition = posStr;
        };
        const onUp = () => {
          window.removeEventListener('pointermove', onMove);
          window.removeEventListener('pointerup', onUp);
          populateInspector();
          renderPhoneProfileAndGrid(-1);
          scheduleServerSave();
        };
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', onUp);
      }
    });

    // Global keyboard Undo/Redo shortcuts when not typing in inputs
    document.addEventListener('keydown', (e) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      const active = document.activeElement;
      const inField = active && (
        active.tagName === 'INPUT' ||
        active.tagName === 'TEXTAREA' ||
        active.isContentEditable
      );
      if (inField) return;
      if (e.key.toLowerCase() === 'z' && !e.shiftKey) {
        e.preventDefault();
        window.wysiwygUndo();
      } else if (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey)) {
        e.preventDefault();
        window.wysiwygRedo();
      }
    });
  }

  // Drag & Drop Reference Asset + Initial Render
  document.addEventListener('DOMContentLoaded', () => {
    populateStyleSelect100();
    bindWysiwygCanvasEvents();
    syncWysiwygToolbar();
    const dz = document.getElementById('refDropZone');
    if (dz) {
      dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('border-charcoal', 'bg-sand-100'); });
      dz.addEventListener('dragleave', () => { dz.classList.remove('border-charcoal', 'bg-sand-100'); });
      dz.addEventListener('drop', (e) => {
        e.preventDefault();
        dz.classList.remove('border-charcoal', 'bg-sand-100');
        const file = e.dataTransfer?.files?.[0];
        if (file && file.type.startsWith('image/')) loadReferenceFile(file);
      });
    }
    state.completedFlags = Array(9).fill(true);
    renderAllViews();
    if (window.innerWidth >= 640 && window.innerWidth < 1280) window.fitCanvasToScreen();
  });
})();
