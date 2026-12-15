/**
 * PT Mustdhiya Teknologi Indonesia (MDT) — AI Feed Studio Pro
 * 100-Style Editorial Design System (10 Structural Archetypes x 10 Aesthetic Skins = 100 Unique Styles)
 *
 * Exposes on `window`:
 *   - FEED_STYLE_CATEGORIES (10 categories)
 *   - FEED_STYLE_CATALOG (100 style definitions: id 1..100)
 *   - getFeedStyleById(id)
 *   - pickDiverseStyleIds(count, categoryKey)
 *   - renderStyledPosterInnerHTML(post, state, compact, helpers)
 */
(function () {
  'use strict';

  const SKINS = [
    {
      key: 'vogue',
      label: 'Editorial Vogue',
      desc: 'Serif high-fashion, hairline frame, spacing majalah',
      fontClass: 'font-serif',
      bgMode: 'dark',
      bgColor: null, // uses state.palette.primary
      accentColor: null, // uses state.palette.accent
      surfaceColor: null, // uses state.palette.surface
      textColor: '#FAF8F5',
      borderCss: '1px solid rgba(255,255,255,0.22)',
      cardBg: 'rgba(15,15,18,0.68)',
      shadowCss: 'none',
      badgeRadius: '2px',
      ornament: 'hairline',
    },
    {
      key: 'swiss',
      label: 'Swiss Modernist',
      desc: 'Grid ketat, tipografi bold geometris, garis arsitektur',
      fontClass: 'font-sans',
      bgMode: 'light',
      bgColor: '#F5F3EE',
      accentColor: '#E11D48',
      surfaceColor: '#111111',
      textColor: '#111111',
      borderCss: '1.5px solid #111111',
      cardBg: 'rgba(255,255,255,0.92)',
      shadowCss: 'none',
      badgeRadius: '0px',
      ornament: 'grid',
    },
    {
      key: 'alabaster',
      label: 'Alabaster Glass',
      desc: 'Kaca buram hangat, aksen champagne & beige mewah',
      fontClass: 'font-sans',
      bgMode: 'light',
      bgColor: '#FAF6F0',
      accentColor: '#C59B76',
      surfaceColor: '#1C1917',
      textColor: '#1C1917',
      borderCss: '1px solid rgba(197,155,118,0.45)',
      cardBg: 'rgba(255,252,247,0.82)',
      shadowCss: '0 8px 24px rgba(28,25,23,0.10)',
      badgeRadius: '999px',
      ornament: 'glass',
    },
    {
      key: 'noir',
      label: 'Noir Cinema',
      desc: 'Gelap dramatis, vignette film, highlight emas hangat',
      fontClass: 'font-sans',
      bgMode: 'dark',
      bgColor: '#0D0E12',
      accentColor: '#F59E0B',
      surfaceColor: '#F8FAFC',
      textColor: '#F8FAFC',
      borderCss: '1px solid rgba(245,158,11,0.32)',
      cardBg: 'rgba(13,14,18,0.78)',
      shadowCss: '0 10px 28px rgba(0,0,0,0.45)',
      badgeRadius: '4px',
      ornament: 'film',
    },
    {
      key: 'brutalist',
      label: 'Neo-Brutalist Zine',
      desc: 'Border tegas 2px, offset shadow keras, energi poster zine',
      fontClass: 'font-mono',
      bgMode: 'light',
      bgColor: '#FEF9C3',
      accentColor: '#111827',
      surfaceColor: '#111827',
      textColor: '#111827',
      borderCss: '2px solid #111827',
      cardBg: '#FFFFFF',
      shadowCss: '3px 3px 0px #111827',
      badgeRadius: '2px',
      ornament: 'brutal',
    },
    {
      key: 'clinical',
      label: 'Pastel Clinical',
      desc: 'Bersih, cerah, pill lembut — ideal kesehatan & kampus',
      fontClass: 'font-sans',
      bgMode: 'light',
      bgColor: '#F0F6FC',
      accentColor: '#154C9B',
      surfaceColor: '#0B1F3A',
      textColor: '#0B1F3A',
      borderCss: '1px solid rgba(21,76,155,0.22)',
      cardBg: 'rgba(255,255,255,0.92)',
      shadowCss: '0 6px 20px rgba(21,76,155,0.08)',
      badgeRadius: '999px',
      ornament: 'pill',
    },
    {
      key: 'cyber',
      label: 'Tech Telemetry',
      desc: 'Slate gelap, aksen cyan/emerald, metadata monospace',
      fontClass: 'font-mono',
      bgMode: 'dark',
      bgColor: '#0B1120',
      accentColor: '#38BDF8',
      surfaceColor: '#F1F5F9',
      textColor: '#F1F5F9',
      borderCss: '1px solid rgba(56,189,248,0.38)',
      cardBg: 'rgba(15,23,42,0.82)',
      shadowCss: '0 0 18px rgba(56,189,248,0.12)',
      badgeRadius: '4px',
      ornament: 'hud',
    },
    {
      key: 'terracotta',
      label: 'Terracotta Craft',
      desc: 'Hangat organik, clay & pasir, bentuk melengkung elegan',
      fontClass: 'font-serif',
      bgMode: 'dark',
      bgColor: '#3B1E16',
      accentColor: '#EAB308',
      surfaceColor: '#FFF8F0',
      textColor: '#FFF8F0',
      borderCss: '1px solid rgba(234,179,8,0.35)',
      cardBg: 'rgba(59,30,22,0.78)',
      shadowCss: '0 8px 20px rgba(59,30,22,0.30)',
      badgeRadius: '10px',
      ornament: 'organic',
    },
    {
      key: 'royal',
      label: 'Royal Institutional',
      desc: 'Navy mendalam + aksen emas berwibawa untuk institusi',
      fontClass: 'font-serif',
      bgMode: 'dark',
      bgColor: '#0B1F3A',
      accentColor: '#FACC15',
      surfaceColor: '#FFFFFF',
      textColor: '#FFFFFF',
      borderCss: '1.5px solid rgba(250,204,21,0.45)',
      cardBg: 'rgba(11,31,58,0.82)',
      shadowCss: '0 8px 24px rgba(0,0,0,0.35)',
      badgeRadius: '4px',
      ornament: 'crest',
    },
    {
      key: 'mono',
      label: 'Minimalist Mono',
      desc: 'Kontras monokrom tajam, ruang negatif luas & tenang',
      fontClass: 'font-sans',
      bgMode: 'dark',
      bgColor: '#18181B',
      accentColor: '#E4E4E7',
      surfaceColor: '#FAFAFA',
      textColor: '#FAFAFA',
      borderCss: '1px solid rgba(255,255,255,0.18)',
      cardBg: 'rgba(24,24,27,0.82)',
      shadowCss: 'none',
      badgeRadius: '999px',
      ornament: 'minimal',
    },
  ];

  const ARCHETYPES = [
    { key: 'magazine', label: 'Magazine Cover', short: 'Cover Majalah' },
    { key: 'polaroid', label: 'Polaroid Gallery', short: 'Bingkai Galeri' },
    { key: 'split_h', label: 'Asymmetric Split', short: 'Split 60/40' },
    { key: 'swiss_num', label: 'Typographic Grid', short: 'Grid Angka Besar' },
    { key: 'glass_float', label: 'Glassmorphic Float', short: 'Kartu Kaca Melayang' },
    { key: 'poster_stamp', label: 'Headline Poster', short: 'Poster Stempel' },
    { key: 'cinema', label: 'Cinema Letterbox', short: 'Bingkai Film 21:9' },
    { key: 'proof_card', label: 'Proof & Metric Card', short: 'Kartu Bukti / Duel' },
    { key: 'arch_portal', label: 'Arch Window Frame', short: 'Jendela Lengkung' },
    { key: 'lookbook', label: 'Luxury Lookbook', short: 'Lookbook Minimalis' },
  ];

  const CATALOG = [];
  let counter = 1;
  SKINS.forEach((skin) => {
    ARCHETYPES.forEach((arch) => {
      const code = `S${String(counter).padStart(3, '0')}`;
      CATALOG.push({
        id: counter,
        code,
        name: `${skin.label} · ${arch.label}`,
        shortName: arch.short,
        category: skin.key,
        categoryLabel: skin.label,
        archetype: arch.key,
        archetypeLabel: arch.label,
        skin,
        swatchBg: skin.bgColor || '#1C1917',
        swatchAccent: skin.accentColor || '#C59B76',
      });
      counter += 1;
    });
  });

  function getFeedStyleById(id) {
    const num = Number(id) || 1;
    const clamped = ((num - 1) % CATALOG.length + CATALOG.length) % CATALOG.length;
    return CATALOG[clamped];
  }

  function pickDiverseStyleIds(count, categoryKey) {
    const n = count || 9;
    const picked = [];
    if (categoryKey && categoryKey !== 'all') {
      const pool = CATALOG.filter((s) => s.category === categoryKey);
      const shuffled = pool.slice().sort(() => Math.random() - 0.5);
      for (let i = 0; i < n; i++) {
        picked.push(shuffled[i % shuffled.length].id);
      }
      return picked;
    }
    // Mix 9 different archetypes AND 9 different skins so every slide looks distinct!
    const skinOrder = SKINS.map((_, i) => i).sort(() => Math.random() - 0.5);
    const archOrder = ARCHETYPES.map((_, i) => i).sort(() => Math.random() - 0.5);
    for (let i = 0; i < n; i++) {
      const sIdx = skinOrder[i % skinOrder.length];
      const aIdx = archOrder[i % archOrder.length];
      picked.push(sIdx * ARCHETYPES.length + aIdx + 1);
    }
    return picked;
  }

  function renderStyledPosterInnerHTML(post, state, compact, helpers) {
    const { escapeHtml, getContrastColor, hexToRgba, motionClassAttr, imgSrc, wysiwyg = false } = helpers;
    const styleDef = getFeedStyleById(post.layoutType || post.index || 1);
    const skin = styleDef.skin;
    const arch = styleDef.archetype;

    // Resolve palette: use brand palette for 'vogue' or blend with skin for strong variety
    const bg = skin.bgColor || state.palette.primary || '#1C1917';
    const accent = skin.accentColor || state.palette.accent || '#C59B76';
    const fg = skin.textColor || (skin.bgMode === 'light' ? '#1C1917' : '#FAF8F5');
    const accentText = getContrastColor(accent);
    const mutedFg = skin.bgMode === 'light' ? 'rgba(28,25,23,0.72)' : 'rgba(255,255,255,0.78)';
    const subtleBorder = skin.bgMode === 'light' ? 'rgba(28,25,23,0.16)' : 'rgba(255,255,255,0.18)';

    const overlayAlpha = ((post.overlayOpacity ?? 55) / 100).toFixed(2);
    const scale = (post.fontScale ?? 100) / 100;
    const handleStr = `@${(state.brand.handle || 'brand').replace('@', '').toUpperCase()}`;
    const rawBrand = String(state.brand.name || 'BRAND').trim();
    const brandUpper = rawBrand.toUpperCase();
    const brandShortRaw = rawBrand.length > 22
      ? rawBrand.split(/\s+[-–—|(]\s*/)[0].trim() || rawBrand
      : rawBrand;
    const brandShort = brandShortRaw.toUpperCase();
    const slideIdx = Math.max(0, (Number(post.index) || 1) - 1);
    const slideNum = `0${slideIdx + 1}`;
    const motionCls = motionClassAttr(post, compact);
    const dur = `${Number(state.motion.durationSec || 4.0).toFixed(1)}s`;
    const iter = state.motion.loop ? 'infinite' : '1';
    const motionStyle = `--motion-dur:${dur};--motion-iter:${iter};`;

    const hSize = compact ? `${(8.0 * scale).toFixed(1)}px` : `${(11.4 * scale).toFixed(1)}px`;
    const hBig = compact ? `${(9.0 * scale).toFixed(1)}px` : `${(13.4 * scale).toFixed(1)}px`;
    const sSize = compact ? '6px' : '8.2px';
    const pad = compact ? 'p-1.5' : 'p-2.5';
    const fontCls = skin.fontClass;

    // WYSIWYG inline typography & drag offsets
    const ox = Number(post.headOffsetX || 0);
    const oy = Number(post.headOffsetY || 0);
    const headParts = [];
    if (ox || oy) headParts.push(`left:${ox}px;top:${oy}px`);
    if (post.textAlign === 'left' || post.textAlign === 'center' || post.textAlign === 'right') {
      headParts.push(`text-align:${post.textAlign}`);
    }
    const headExtra = headParts.length ? `${headParts.join(';')};` : '';

    const hExtraStyles = [];
    if (post.textItalic) hExtraStyles.push('font-style:italic');
    if (post.textWeight === 'normal') hExtraStyles.push('font-weight:600');
    else if (post.textWeight === 'black') hExtraStyles.push('font-weight:900');
    if (post.textUppercase === false) hExtraStyles.push('text-transform:none');
    if (post.textColor) hExtraStyles.push(`color:${post.textColor}`);
    const hOverride = hExtraStyles.length ? `${hExtraStyles.join(';')};` : '';
    const subColorOverride = post.textColor ? `color:${post.textColor};opacity:0.88;` : '';

    const canEdit = Boolean(wysiwyg && !compact);
    const edAttr = (field) =>
      canEdit
        ? `contenteditable="true" spellcheck="false" data-wysiwyg-field="${field}" data-slide-idx="${slideIdx}"`
        : '';
    const edCls = canEdit ? 'wysiwyg-editable' : '';
    const dragHandle = canEdit
      ? `<span class="wysiwyg-drag-handle" data-drag-head="${slideIdx}" title="Tarik untuk geser blok teks · Double-click reset">Geser</span>`
      : '';

    const badgePill = `<span ${edAttr('badge')} class="inline-block shrink-0 px-1.5 py-0.5 text-[7px] font-extrabold uppercase tracking-wider ${edCls}" style="background:${accent};color:${accentText};border-radius:${skin.badgeRadius};box-shadow:${skin.shadowCss};">${escapeHtml(post.badge || styleDef.code)}</span>`;
    const ctaPill = !compact
      ? `<span ${edAttr('cta')} class="inline-block px-2 py-0.5 text-[7.5px] font-extrabold uppercase tracking-wider m-layer-cta ${edCls}" style="background:${accent};color:${accentText};border-radius:${skin.badgeRadius};box-shadow:${skin.shadowCss};">${escapeHtml(post.cta || 'Selengkapnya')}</span>`
      : '';
    const footer = compact
      ? ''
      : `<div class="pt-1 mt-1 flex items-center justify-between gap-1 text-[7px] font-bold tracking-wider uppercase z-10 shrink-0 m-layer-footer" style="border-top:1px solid ${subtleBorder};color:${mutedFg};">
           <span class="min-w-0 truncate">${escapeHtml(handleStr)}</span>
           <span class="shrink-0 font-mono opacity-80">${styleDef.code} · ${slideNum}/09</span>
         </div>`;

    // ARCHETYPE 1: MAGAZINE COVER
    if (arch === 'magazine') {
      const magScrim = skin.bgMode === 'light'
        ? `background:linear-gradient(180deg, rgba(15,23,42,0.72) 0%, rgba(15,23,42,0.28) 45%, rgba(15,23,42,0.88) 100%);`
        : `background:linear-gradient(180deg, ${hexToRgba(bg, 0.78)} 0%, ${hexToRgba(bg, Number(overlayAlpha) * 0.45)} 45%, ${hexToRgba(bg, Math.min(0.95, Number(overlayAlpha) + 0.3))} 100%);`;
      return `
        <div class="w-full h-full relative flex flex-col justify-between ${pad} overflow-hidden ${fontCls} ${motionCls}" style="background:${bg};color:#FFFFFF;${motionStyle}">
          <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover m-layer-bg" />
          <div class="absolute inset-0" style="${magScrim}"></div>
          <div class="relative z-10 text-center pb-1 m-layer-badge" style="border-bottom:${skin.borderCss};">
            <div class="text-[6.5px] font-mono tracking-[0.25em] uppercase opacity-80">${escapeHtml(styleDef.categoryLabel)} · ISSUE ${slideNum}</div>
            <div class="truncate text-[10px] font-black tracking-[0.18em] uppercase">${escapeHtml(brandShort)}</div>
          </div>
          <div class="relative z-10 mt-auto space-y-1 m-layer-head" style="${headExtra}">
            ${dragHandle}
            ${badgePill}
            <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-black uppercase leading-[1.08] tracking-tight drop-shadow ${edCls}" style="font-size:${hBig};${hOverride}">${escapeHtml(post.headline)}</h3>
            ${!compact ? `<p ${edAttr('subheadline')} class="line-clamp-2 leading-snug text-white/85 m-layer-sub ${edCls}" style="font-size:${sSize};${subColorOverride}">${escapeHtml(post.subheadline)}</p>` : ''}
            ${!compact ? `<div class="pt-0.5">${ctaPill}</div>` : ''}
          </div>
          ${footer}
        </div>
      `;
    }

    // ARCHETYPE 2: POLAROID GALLERY FRAME
    if (arch === 'polaroid') {
      return `
        <div class="w-full h-full ${pad} flex flex-col justify-between overflow-hidden ${fontCls} ${motionCls}" style="background:${bg};color:${fg};${motionStyle}">
          <div class="flex items-center justify-between gap-1 z-10 shrink-0 m-layer-badge">
            <span class="min-w-0 truncate text-[7px] font-extrabold tracking-widest uppercase" style="color:${mutedFg};">${escapeHtml(brandShort)}</span>
            ${badgePill}
          </div>
          <div class="my-1 flex-1 min-h-0 flex flex-col rounded-lg p-1.5" style="background:${skin.cardBg};border:${skin.borderCss};box-shadow:${skin.shadowCss};">
            <div class="relative flex-1 min-h-[46px] overflow-hidden rounded">
              <img src="${imgSrc}" alt="" class="w-full h-full object-cover m-layer-bg" />
              <div class="absolute inset-0" style="background:linear-gradient(180deg, transparent 45%, rgba(0,0,0,${(Number(overlayAlpha) * 0.6).toFixed(2)}) 100%);"></div>
            </div>
            <div class="relative pt-1.5 m-layer-head" style="color:${skin.bgMode === 'light' ? '#1C1917' : '#FFFFFF'};${headExtra}">
              ${dragHandle}
              <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-extrabold uppercase leading-[1.08] ${edCls}" style="font-size:${hSize};${hOverride}">${escapeHtml(post.headline)}</h3>
              ${!compact ? `<p ${edAttr('subheadline')} class="mt-0.5 line-clamp-1 leading-tight opacity-80 m-layer-sub ${edCls}" style="font-size:${sSize};${subColorOverride}">${escapeHtml(post.subheadline)}</p>` : ''}
            </div>
          </div>
          ${footer}
        </div>
      `;
    }

    // ARCHETYPE 3: ASYMMETRIC SPLIT (60/40)
    if (arch === 'split_h') {
      return `
        <div class="w-full h-full flex flex-col overflow-hidden ${fontCls} ${motionCls}" style="background:${bg};color:${fg};${motionStyle}">
          <div class="relative h-[54%] w-full overflow-hidden shrink-0" style="border-bottom:2px solid ${accent};">
            <img src="${imgSrc}" alt="" class="w-full h-full object-cover m-layer-bg" />
            <div class="absolute inset-0" style="background:linear-gradient(180deg, rgba(0,0,0,0.18) 0%, rgba(0,0,0,${(Number(overlayAlpha) * 0.7).toFixed(2)}) 100%);"></div>
            <div class="absolute top-2 left-2 z-10 m-layer-badge">${badgePill}</div>
          </div>
          <div class="flex-1 min-h-0 flex flex-col justify-between ${pad}">
            <div class="relative space-y-1 m-layer-head" style="${headExtra}">
              ${dragHandle}
              <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-black uppercase leading-[1.08] ${edCls}" style="font-size:${hSize};color:${fg};${hOverride}">${escapeHtml(post.headline)}</h3>
              ${!compact ? `<p ${edAttr('subheadline')} class="line-clamp-2 leading-snug m-layer-sub ${edCls}" style="font-size:${sSize};color:${mutedFg};${subColorOverride}">${escapeHtml(post.subheadline)}</p>` : ''}
            </div>
            <div class="flex items-center justify-between gap-1 pt-1">
              ${ctaPill}
              ${!compact ? `<span class="font-mono text-[7px] font-bold opacity-75">${styleDef.code}</span>` : ''}
            </div>
          </div>
        </div>
      `;
    }

    // ARCHETYPE 4: SWISS TYPOGRAPHIC GRID (Giant Numeral + Inset Photo)
    if (arch === 'swiss_num') {
      return `
        <div class="w-full h-full ${pad} flex flex-col justify-between overflow-hidden ${fontCls} ${motionCls}" style="background:${bg};color:${fg};${motionStyle}">
          <div class="flex items-start justify-between gap-1 pb-1 m-layer-badge" style="border-bottom:${skin.borderCss};">
            <span class="font-mono text-[18px] font-black leading-none" style="color:${accent};">${slideNum}</span>
            <div class="text-right min-w-0">
              <div class="truncate text-[6.5px] font-mono uppercase tracking-widest" style="color:${mutedFg};">${escapeHtml(brandShort)}</div>
              ${badgePill}
            </div>
          </div>
          <div class="my-1 grid flex-1 min-h-0 grid-cols-12 gap-1.5 items-stretch">
            <div class="relative col-span-7 flex flex-col justify-center pr-1 m-layer-head" style="border-right:1px solid ${subtleBorder};${headExtra}">
              ${dragHandle}
              <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-black uppercase leading-[1.08] ${edCls}" style="font-size:${hSize};color:${fg};${hOverride}">${escapeHtml(post.headline)}</h3>
              ${!compact ? `<p ${edAttr('subheadline')} class="mt-1 line-clamp-2 leading-snug m-layer-sub ${edCls}" style="font-size:${sSize};color:${mutedFg};${subColorOverride}">${escapeHtml(post.subheadline)}</p>` : ''}
            </div>
            <div class="col-span-5 relative overflow-hidden rounded" style="border:${skin.borderCss};">
              <img src="${imgSrc}" alt="" class="w-full h-full object-cover m-layer-bg" />
            </div>
          </div>
          ${footer}
        </div>
      `;
    }

    // ARCHETYPE 5: GLASSMORPHIC FLOATING CARD
    if (arch === 'glass_float') {
      return `
        <div class="w-full h-full relative flex flex-col justify-between ${pad} overflow-hidden ${fontCls} ${motionCls}" style="background:${bg};${motionStyle}">
          <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover m-layer-bg" />
          <div class="absolute inset-0" style="background:rgba(0,0,0,${(Number(overlayAlpha) * 0.55).toFixed(2)});"></div>
          <div class="relative z-10 flex items-center justify-between gap-1 m-layer-badge">
            <span class="truncate rounded-full bg-black/45 px-2 py-0.5 text-[7px] font-bold uppercase text-white backdrop-blur-sm">${escapeHtml(brandShort)}</span>
            ${badgePill}
          </div>
          <div class="relative z-10 my-auto rounded-2xl p-2.5 backdrop-blur-md m-layer-head" style="background:${skin.cardBg};border:${skin.borderCss};box-shadow:${skin.shadowCss};color:${skin.bgMode === 'light' ? '#1C1917' : '#FFFFFF'};${headExtra}">
            ${dragHandle}
            <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-black uppercase leading-[1.08] ${edCls}" style="font-size:${hSize};${hOverride}">${escapeHtml(post.headline)}</h3>
            ${!compact ? `<p ${edAttr('subheadline')} class="mt-1 line-clamp-2 leading-snug opacity-85 m-layer-sub ${edCls}" style="font-size:${sSize};${subColorOverride}">${escapeHtml(post.subheadline)}</p>` : ''}
            ${!compact ? `<div class="mt-2">${ctaPill}</div>` : ''}
          </div>
          ${footer}
        </div>
      `;
    }

    // ARCHETYPE 6: HEADLINE POSTER / STAMP ZINE
    if (arch === 'poster_stamp') {
      return `
        <div class="w-full h-full ${pad} flex flex-col justify-between overflow-hidden ${fontCls} ${motionCls}" style="background:${bg};color:${fg};${motionStyle}">
          <div class="flex-1 min-h-0 flex flex-col justify-between p-2" style="border:${skin.borderCss};box-shadow:${skin.shadowCss};background:${skin.cardBg};color:${skin.bgMode === 'light' ? '#111827' : '#FFFFFF'};">
            <div class="flex items-center justify-between gap-1 m-layer-badge">
              <span class="font-mono text-[7px] font-black uppercase tracking-widest">${styleDef.code}</span>
              <span ${edAttr('badge')} class="inline-block -rotate-2 px-1.5 py-0.5 text-[7px] font-black uppercase ${edCls}" style="background:${accent};color:${accentText};">${escapeHtml(post.badge || 'HOT')}</span>
            </div>
            <div class="relative my-1 m-layer-head" style="${headExtra}">
              ${dragHandle}
              <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-black uppercase leading-[1.08] tracking-tight ${edCls}" style="font-size:${hBig};${hOverride}">${escapeHtml(post.headline)}</h3>
            </div>
            <div class="relative h-[44%] min-h-[38px] overflow-hidden" style="border:${skin.borderCss};">
              <img src="${imgSrc}" alt="" class="w-full h-full object-cover m-layer-bg" />
            </div>
            ${!compact ? `<div class="mt-1 flex items-center justify-between gap-1"><p ${edAttr('subheadline')} class="min-w-0 flex-1 truncate text-[7.5px] opacity-80 m-layer-sub ${edCls}" style="${subColorOverride}">${escapeHtml(post.subheadline)}</p>${ctaPill}</div>` : ''}
          </div>
        </div>
      `;
    }

    // ARCHETYPE 7: CINEMA LETTERBOX (Film Still)
    if (arch === 'cinema') {
      return `
        <div class="w-full h-full flex flex-col justify-between overflow-hidden ${fontCls} ${motionCls}" style="background:#070709;color:#F8FAFC;${motionStyle}">
          <div class="flex items-center justify-between px-2.5 py-1.5 text-[6.5px] font-mono uppercase tracking-widest text-white/75 m-layer-badge">
            <span class="inline-flex items-center gap-1"><span class="h-1.5 w-1.5 rounded-full bg-red-500"></span>REC · ${slideNum}</span>
            <span class="truncate">${escapeHtml(brandShort)}</span>
          </div>
          <div class="relative flex-1 min-h-0 overflow-hidden" style="border-top:1px solid ${accent};border-bottom:1px solid ${accent};">
            <img src="${imgSrc}" alt="" class="w-full h-full object-cover m-layer-bg" />
            <div class="absolute inset-0" style="background:linear-gradient(180deg, rgba(0,0,0,0.2) 0%, rgba(0,0,0,${Math.min(0.92, Number(overlayAlpha) + 0.2)}) 100%);"></div>
            <div class="relative inset-x-2 bottom-2.5 text-center m-layer-head" style="position:absolute;${headExtra}">
              ${dragHandle}
              <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-extrabold uppercase leading-[1.08] text-white drop-shadow ${edCls}" style="font-size:${hSize};${hOverride}">${escapeHtml(post.headline)}</h3>
              ${!compact ? `<p ${edAttr('subheadline')} class="mt-0.5 line-clamp-1 text-amber-200/95 m-layer-sub ${edCls}" style="font-size:${sSize};${subColorOverride}">${escapeHtml(post.subheadline)}</p>` : ''}
            </div>
          </div>
          <div class="flex items-center justify-between px-2.5 py-1.5 text-[6.5px] font-mono uppercase text-white/70">
            <span>${escapeHtml(handleStr)}</span>
            <span ${edAttr('cta')} class="${edCls}" style="color:${accent};">${escapeHtml(post.cta || styleDef.code)}</span>
          </div>
        </div>
      `;
    }

    // ARCHETYPE 8: PROOF & METRIC / COMPARISON CARD
    if (arch === 'proof_card') {
      const chunks = String(post.subheadline || 'Standar Lama | Solusi Unggul').split('|');
      const isDuel = chunks.length >= 2;
      return `
        <div class="w-full h-full relative flex flex-col justify-between ${pad} overflow-hidden ${fontCls} ${motionCls}" style="background:${bg};color:${fg};${motionStyle}">
          <img src="${imgSrc}" alt="" class="absolute inset-0 w-full h-full object-cover opacity-25 m-layer-bg" />
          <div class="relative z-10 flex items-center justify-between gap-1 m-layer-badge">
            ${badgePill}
            <span class="truncate font-mono text-[7px] font-bold uppercase" style="color:${mutedFg};">${escapeHtml(brandShort)}</span>
          </div>
          <div class="relative z-10 my-auto space-y-1.5 m-layer-head" style="${headExtra}">
            ${dragHandle}
            <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-black uppercase leading-[1.08] ${edCls}" style="font-size:${hSize};color:${fg};${hOverride}">${escapeHtml(post.headline)}</h3>
            ${isDuel
              ? `<div class="grid grid-cols-2 gap-1.5 text-[7.5px]">
                   <div class="rounded-lg p-1.5" style="background:${skin.cardBg};border:${skin.borderCss};color:${skin.bgMode === 'light' ? '#1C1917' : '#E2E8F0'};"><div class="font-mono text-[6.5px] font-bold uppercase opacity-60">SEBELUM</div><p class="mt-0.5 line-clamp-2 font-semibold">${escapeHtml(chunks[0].trim())}</p></div>
                   <div class="rounded-lg p-1.5" style="background:${accent};color:${accentText};"><div class="font-mono text-[6.5px] font-black uppercase opacity-80">SESUDAH</div><p class="mt-0.5 line-clamp-2 font-extrabold">${escapeHtml(chunks[1].trim())}</p></div>
                 </div>`
              : `<div class="rounded-xl p-2" style="background:${skin.cardBg};border:${skin.borderCss};box-shadow:${skin.shadowCss};color:${skin.bgMode === 'light' ? '#1C1917' : '#FFFFFF'};">
                   <div class="mb-0.5 font-mono text-[7px] font-extrabold uppercase" style="color:${accent};">VERIFIED INSIGHT · ${slideNum}</div>
                   <p ${edAttr('subheadline')} class="line-clamp-3 leading-snug font-semibold m-layer-sub ${edCls}" style="font-size:${sSize};${subColorOverride}">${escapeHtml(post.subheadline)}</p>
                 </div>`
            }
          </div>
          ${footer}
        </div>
      `;
    }

    // ARCHETYPE 9: ARCH WINDOW PORTAL
    if (arch === 'arch_portal') {
      return `
        <div class="w-full h-full ${pad} flex flex-col justify-between text-center overflow-hidden ${fontCls} ${motionCls}" style="background:${bg};color:${fg};${motionStyle}">
          <div class="relative space-y-1 z-10 shrink-0 m-layer-head" style="${headExtra}">
            ${dragHandle}
            <div class="flex justify-center m-layer-badge">${badgePill}</div>
            <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-black uppercase leading-[1.08] ${edCls}" style="font-size:${hSize};color:${fg};${hOverride}">${escapeHtml(post.headline)}</h3>
          </div>
          <div class="mx-auto my-1 w-[82%] flex-1 min-h-[50px] relative overflow-hidden" style="border-radius:999px 999px 10px 10px;border:1.5px solid ${accent};">
            <img src="${imgSrc}" alt="" class="w-full h-full object-cover m-layer-bg" />
            <div class="absolute inset-0" style="background:linear-gradient(180deg, transparent 50%, rgba(0,0,0,${(Number(overlayAlpha) * 0.65).toFixed(2)}) 100%);"></div>
            ${!compact ? `<div class="absolute inset-x-0 bottom-1.5 flex justify-center">${ctaPill}</div>` : ''}
          </div>
          ${footer}
        </div>
      `;
    }

    // ARCHETYPE 10: LUXURY LOOKBOOK (Minimalist Negative Space)
    return `
      <div class="w-full h-full ${pad} flex flex-col justify-between overflow-hidden ${fontCls} ${motionCls}" style="background:${bg};color:${fg};${motionStyle}">
        <div class="flex-1 min-h-0 flex flex-col justify-between p-2" style="border:${skin.borderCss};">
          <div class="flex items-center justify-between gap-1 text-[6.5px] font-mono uppercase tracking-[0.2em] m-layer-badge" style="color:${mutedFg};">
            <span class="truncate">${escapeHtml(brandShort)}</span>
            <span class="shrink-0">NO. ${slideNum}</span>
          </div>
          <div class="relative mx-auto my-1.5 w-[88%] flex-1 min-h-[48px] overflow-hidden">
            <img src="${imgSrc}" alt="" class="w-full h-full object-cover m-layer-bg" />
          </div>
          <div class="relative space-y-0.5 m-layer-head" style="${headExtra}">
            ${dragHandle}
            <h3 ${edAttr('headline')} class="break-words line-clamp-3 font-bold uppercase tracking-wide leading-[1.08] ${edCls}" style="font-size:${hSize};color:${fg};${hOverride}">${escapeHtml(post.headline)}</h3>
            ${!compact ? `<div class="flex items-center justify-between gap-1 pt-0.5"><p ${edAttr('subheadline')} class="min-w-0 flex-1 truncate opacity-75 m-layer-sub ${edCls}" style="font-size:${sSize};${subColorOverride}">${escapeHtml(post.subheadline)}</p><span ${edAttr('cta')} class="shrink-0 font-mono text-[7px] font-bold uppercase ${edCls}" style="color:${accent};">${escapeHtml(post.cta || 'VIEW')}</span></div>` : ''}
          </div>
        </div>
      </div>
    `;
  }

  window.FEED_STYLE_CATEGORIES = SKINS.map((s) => ({
    key: s.key,
    label: s.label,
    desc: s.desc,
    swatchBg: s.bgColor || '#1C1917',
    swatchAccent: s.accentColor || '#C59B76',
  }));
  window.FEED_STYLE_CATALOG = CATALOG;
  window.getFeedStyleById = getFeedStyleById;
  window.pickDiverseStyleIds = pickDiverseStyleIds;
  window.renderStyledPosterInnerHTML = renderStyledPosterInnerHTML;
})();
