/**
 * ============================================================================
 * MUST DHIYA TECH VIRTUAL OFFICE ENGINE (v9 — 5 Architecturally Distinct
 * Division Rooms, True Seated-in-Chair Character Rendering & Animation,
 * 5 Employees per Room (25 Total), 3D Kotak Tugas Ruangan & Web Audio)
 * ============================================================================
 */
(function () {
    const canvas = document.getElementById('officeParticleCanvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');

    const stateEl = document.getElementById('mdt-office-state-data');
    let officeState = { tenant_name: 'PT MDT', spoc_name: 'Fitri Nur Andriyani', counts: {}, agents: [], tickets: [] };
    if (stateEl) {
        try {
            officeState = JSON.parse(stateEl.textContent);
        } catch (err) {
            console.warn('Could not parse mdt-office-state-data:', err);
        }
    }

    // ========================================================================
    // 1. WEB AUDIO SYNTHESIZER (Footsteps, Task Complete Fanfare, UI Clicks)
    // ========================================================================
    let audioCtx = null;
    let isSoundEnabled = true;
    let lastFootstepSoundAt = 0;

    function ensureAudioContext() {
        if (!isSoundEnabled) return null;
        const AudioContextClass = window.AudioContext || window.webkitAudioContext;
        if (!AudioContextClass) return null;
        if (!audioCtx) {
            try {
                audioCtx = new AudioContextClass();
            } catch (e) {
                return null;
            }
        }
        if (audioCtx && audioCtx.state === 'suspended') {
            audioCtx.resume().catch(function () {});
        }
        return audioCtx;
    }

    ['pointerdown', 'keydown'].forEach(function (evtName) {
        window.addEventListener(evtName, function () {
            ensureAudioContext();
        }, { passive: true });
    });

    const sfx = {
        playFootstep: function (nowMs) {
            if (!isSoundEnabled) return;
            if (nowMs - lastFootstepSoundAt < 230) return;
            const ac = ensureAudioContext();
            if (!ac || ac.state !== 'running') return;
            lastFootstepSoundAt = nowMs;

            const t = ac.currentTime;
            const osc = ac.createOscillator();
            const gain = ac.createGain();

            const isLeftFoot = Math.floor(nowMs / 230) % 2 === 0;
            osc.type = 'triangle';
            osc.frequency.setValueAtTime(isLeftFoot ? 145 : 168, t);
            osc.frequency.exponentialRampToValueAtTime(52, t + 0.045);

            gain.gain.setValueAtTime(0.08, t);
            gain.gain.exponentialRampToValueAtTime(0.001, t + 0.05);

            osc.connect(gain);
            gain.connect(ac.destination);
            osc.start(t);
            osc.stop(t + 0.055);
        },

        playTaskComplete: function () {
            if (!isSoundEnabled) return;
            const ac = ensureAudioContext();
            if (!ac) return;

            const notes = [523.25, 659.25, 783.99, 1046.50];
            notes.forEach(function (freq, idx) {
                const t = ac.currentTime + idx * 0.085;
                const osc = ac.createOscillator();
                const gain = ac.createGain();

                osc.type = 'triangle';
                osc.frequency.setValueAtTime(freq, t);

                gain.gain.setValueAtTime(0.001, t);
                gain.gain.linearRampToValueAtTime(0.15, t + 0.015);
                gain.gain.exponentialRampToValueAtTime(0.0008, t + 0.36);

                osc.connect(gain);
                gain.connect(ac.destination);
                osc.start(t);
                osc.stop(t + 0.38);
            });
        },

        playClick: function (pitchMultiplier) {
            if (!isSoundEnabled) return;
            const ac = ensureAudioContext();
            if (!ac) return;
            const mult = pitchMultiplier || 1.0;
            const t = ac.currentTime;
            const osc = ac.createOscillator();
            const gain = ac.createGain();
            osc.type = 'sine';
            osc.frequency.setValueAtTime(540 * mult, t);
            osc.frequency.exponentialRampToValueAtTime(820 * mult, t + 0.045);

            gain.gain.setValueAtTime(0.07, t);
            gain.gain.exponentialRampToValueAtTime(0.001, t + 0.05);

            osc.connect(gain);
            gain.connect(ac.destination);
            osc.start(t);
            osc.stop(t + 0.055);
        },

        playCommandDispatch: function () {
            if (!isSoundEnabled) return;
            const ac = ensureAudioContext();
            if (!ac) return;
            [440, 660].forEach(function (freq, idx) {
                const t = ac.currentTime + idx * 0.06;
                const osc = ac.createOscillator();
                const gain = ac.createGain();
                osc.type = 'sine';
                osc.frequency.setValueAtTime(freq, t);
                gain.gain.setValueAtTime(0.06, t);
                gain.gain.exponentialRampToValueAtTime(0.001, t + 0.12);
                osc.connect(gain);
                gain.connect(ac.destination);
                osc.start(t);
                osc.stop(t + 0.13);
            });
        },
    };

    // ========================================================================
    // 2. SPRITE REGISTRY (128px Isometric + 8-Frame Spin + 6-Frame 25-Agent Sheet)
    // ========================================================================
    const KIT_ISO_BASE = '/static/portal/img/assets/office_kit/isometric/png_128/';
    const KIT_SPIN_BASE = '/static/portal/img/assets/office_kit/spin/';

    const KIT_ITEMS = {
        office_desk:       'office_furniture/office_desk',
        standing_desk:     'office_furniture/standing_desk',
        office_chair:      'office_furniture/office_chair',
        filing_cabinet:    'office_furniture/filing_cabinet',
        bookshelf:         'office_furniture/bookshelf',
        whiteboard:        'office_furniture/whiteboard',
        cork_board:        'office_furniture/cork_board',
        waste_bin:         'office_furniture/waste_bin',
        coat_rack:         'office_furniture/coat_rack',
        water_cooler:      'office_furniture/water_cooler',

        office_monitor:    'office_tech/office_monitor',
        office_keyboard:   'office_tech/office_keyboard',
        desk_phone:        'office_tech/desk_phone',
        laser_printer:     'office_tech/laser_printer',
        desk_lamp:         'office_tech/desk_lamp',
        paper_shredder:    'office_tech/paper_shredder',
        projector:         'office_tech/projector',
        desk_speakerphone: 'office_tech/desk_speakerphone',
        document_scanner:  'office_tech/document_scanner',

        coffee_machine:    'break_room/coffee_machine',
        office_mug:        'break_room/office_mug',
        potted_plant:      'break_room/potted_plant',
        desk_fan:          'break_room/desk_fan',
        vending_snack:     'break_room/vending_snack',

        clipboard:         'stationery/clipboard',
        paper_ream:        'stationery/paper_ream',
        ring_binder:       'stationery/ring_binder',
        sticky_notes:      'stationery/sticky_notes',
        pen_cup:           'stationery/pen_cup',
    };

    const sprites = {};
    const spinSprites = {};

    Object.keys(KIT_ITEMS).forEach(function (key) {
        const rel = KIT_ITEMS[key];
        const isoImg = new Image();
        isoImg.src = KIT_ISO_BASE + rel + '.png';
        sprites[key] = isoImg;

        const spinImg = new Image();
        spinImg.src = KIT_SPIN_BASE + rel + '_spin.png';
        spinSprites[key] = spinImg;
    });

    const wallLeftImg = new Image();
    wallLeftImg.src = '/static/portal/img/assets/wall_mustdhiya_left.png?v=20261118_v9';
    sprites.wall_mustdhiya_left = wallLeftImg;

    const agentSheetImg = new Image();
    agentSheetImg.src = '/static/portal/img/assets/agents_pixel_sheet.png?v=20261118_v9';
    sprites.agents_pixel_sheet = agentSheetImg;

    function isSpriteReady(key) {
        const sp = sprites[key];
        return Boolean(sp && sp.complete && sp.naturalWidth > 0);
    }

    function isSpinReady(key) {
        const sp = spinSprites[key];
        return Boolean(sp && sp.complete && sp.naturalWidth >= 512);
    }

    function drawKitSpriteRotated(spriteKey, sx, sy, drawW, drawH, rotFrame) {
        const rot = ((Math.round(rotFrame || 0) % 8) + 8) % 8;
        const w = drawW;
        const h = drawH || drawW;

        ctx.save();
        ctx.imageSmoothingEnabled = false;

        if (rot === 0 && isSpriteReady(spriteKey)) {
            const sp = sprites[spriteKey];
            ctx.drawImage(sp, sx - w * 0.5, sy - h + h * 0.16, w, h);
            ctx.restore();
            return true;
        }

        if (isSpinReady(spriteKey)) {
            const spSpin = spinSprites[spriteKey];
            ctx.drawImage(
                spSpin,
                rot * 64, 0, 64, 64,
                sx - w * 0.5, sy - h + h * 0.16, w, h
            );
            ctx.restore();
            return true;
        }

        if (isSpriteReady(spriteKey)) {
            const sp = sprites[spriteKey];
            ctx.drawImage(sp, sx - w * 0.5, sy - h + h * 0.16, w, h);
            ctx.restore();
            return true;
        }

        ctx.restore();
        return false;
    }

    // ========================================================================
    // 3. 14x14 ISOMETRIC ENGINE & CAMERA
    // ========================================================================
    const GRID_SIZE = 14;
    const TILE_W = 74;
    const TILE_H = 37;

    const camera = {
        zoom: 1.0,
        panX: 0,
        panY: 20,
        isDragging: false,
        dragStartX: 0,
        dragStartY: 0,
        movedDuringDrag: false,
    };

    function getOrigin() {
        const w = canvas.clientWidth || 960;
        const h = canvas.clientHeight || 520;
        const autoScale = Math.min(w / 1080, h / 560);
        const effZoom = camera.zoom * Math.max(0.72, Math.min(1.15, autoScale));
        return {
            x: w * 0.50 + camera.panX,
            y: h * 0.17 + camera.panY,
            effZoom: effZoom,
        };
    }

    function isoToScreen(gx, gy, gz) {
        const o = getOrigin();
        const s = o.effZoom;
        const tw = TILE_W * s;
        const th = TILE_H * s;
        return {
            x: o.x + (gx - gy) * (tw * 0.5),
            y: o.y + (gx + gy) * (th * 0.5) - (gz || 0) * s,
            s: s,
        };
    }

    function screenToIso(sx, sy) {
        const o = getOrigin();
        const s = o.effZoom;
        const tw = TILE_W * s;
        const th = TILE_H * s;
        const dx = sx - o.x;
        const dy = sy - o.y;
        const gx = (dx / (tw * 0.5) + dy / (th * 0.5)) * 0.5;
        const gy = (dy / (th * 0.5) - dx / (tw * 0.5)) * 0.5;
        return { gx: gx, gy: gy };
    }

    function roundRect(targetCtx, x, y, w, h, r) {
        targetCtx.beginPath();
        targetCtx.moveTo(x + r, y);
        targetCtx.arcTo(x + w, y, x + w, y + h, r);
        targetCtx.arcTo(x + w, y + h, x, y + h, r);
        targetCtx.arcTo(x, y + h, x, y, r);
        targetCtx.arcTo(x, y, x + w, y, r);
        targetCtx.closePath();
    }

    function drawIsoPrism(gx, gy, gz, wTiles, dTiles, hPx, topColor, leftColor, rightColor, strokeColor) {
        const p00 = isoToScreen(gx, gy, gz);
        const p10 = isoToScreen(gx + wTiles, gy, gz);
        const p11 = isoToScreen(gx + wTiles, gy + dTiles, gz);
        const p01 = isoToScreen(gx, gy + dTiles, gz);
        const h = hPx * p00.s;

        ctx.fillStyle = leftColor;
        ctx.beginPath();
        ctx.moveTo(p01.x, p01.y - h);
        ctx.lineTo(p11.x, p11.y - h);
        ctx.lineTo(p11.x, p11.y);
        ctx.lineTo(p01.x, p01.y);
        ctx.closePath();
        ctx.fill();
        if (strokeColor) { ctx.strokeStyle = strokeColor; ctx.lineWidth = 1; ctx.stroke(); }

        ctx.fillStyle = rightColor;
        ctx.beginPath();
        ctx.moveTo(p11.x, p11.y - h);
        ctx.lineTo(p10.x, p10.y - h);
        ctx.lineTo(p10.x, p10.y);
        ctx.lineTo(p11.x, p11.y);
        ctx.closePath();
        ctx.fill();
        if (strokeColor) { ctx.strokeStyle = strokeColor; ctx.lineWidth = 1; ctx.stroke(); }

        ctx.fillStyle = topColor;
        ctx.beginPath();
        ctx.moveTo(p00.x, p00.y - h);
        ctx.lineTo(p10.x, p10.y - h);
        ctx.lineTo(p11.x, p11.y - h);
        ctx.lineTo(p01.x, p01.y - h);
        ctx.closePath();
        ctx.fill();
        if (strokeColor) { ctx.strokeStyle = strokeColor; ctx.lineWidth = 1; ctx.stroke(); }

        return {
            center: { x: p11.x, y: p11.y - h * 0.5 },
            top: { x: (p00.x + p11.x) * 0.5, y: (p00.y + p11.y) * 0.5 - h },
            s: p00.s,
        };
    }

    function drawIsoFloorZone(gx, gy, wTiles, dTiles, fillColor, strokeColor) {
        const p00 = isoToScreen(gx, gy, 0);
        const p10 = isoToScreen(gx + wTiles, gy, 0);
        const p11 = isoToScreen(gx + wTiles, gy + dTiles, 0);
        const p01 = isoToScreen(gx, gy + dTiles, 0);
        ctx.fillStyle = fillColor;
        ctx.beginPath();
        ctx.moveTo(p00.x, p00.y);
        ctx.lineTo(p10.x, p10.y);
        ctx.lineTo(p11.x, p11.y);
        ctx.lineTo(p01.x, p01.y);
        ctx.closePath();
        ctx.fill();
        if (strokeColor) {
            ctx.strokeStyle = strokeColor;
            ctx.lineWidth = 1.4;
            ctx.stroke();
        }
    }

    // ========================================================================
    // 4. FIVE ARCHITECTURALLY DISTINCT DIVISION ROOMS (Unique Desk Layouts!)
    // ========================================================================
    const ROOM_CONFIGS = {
        // --------------------------------------------------------------------
        // ROOM 01: CS WA & AI — Call-Center Parallel Row Formation + Live SLA Wall
        // --------------------------------------------------------------------
        CS_AI: {
            code: 'CS_AI',
            roomTitle: 'Ruang 01 · Command Center CS WhatsApp & AI RAG',
            shortTitle: 'Ruang CS WA & AI',
            accentColor: '#10B981',
            accentDark: '#047857',
            carpetColor: 'rgba(16, 185, 129, 0.14)',
            borderColor: 'rgba(16, 185, 129, 0.45)',
            badgeBg: 'rgba(6, 95, 70, 0.94)',
            floorStops: ['#DFB48B', '#CA996B', '#B68352'],
            rightWallColor: '#ECFDF5',
            wainscotColor: '#A7F3D0',
            deskProp: 'desk_phone',
            wallDisplayTitle: 'WHATSAPP AI QUEUE · SLA 1.2 MENIT · UPTIME 99.9%',
            // 3 Parallel Call-Pods in Back Row (rot=0) + 2 Supervisor/QA Desks in Front Row (rot=2)
            deskSlots: [
                { gx: 3, gy: 4,  rot: 0, approachGx: 2, approachGy: 5,  breakGx: 10, breakGy: 2 },
                { gx: 6, gy: 4,  rot: 0, approachGx: 5, approachGy: 5,  breakGx: 10, breakGy: 3 },
                { gx: 9, gy: 4,  rot: 0, approachGx: 8, approachGy: 5,  breakGx: 11, breakGy: 2 },
                { gx: 4, gy: 9,  rot: 2, approachGx: 3, approachGy: 8,  breakGx: 11, breakGy: 3 },
                { gx: 8, gy: 9,  rot: 2, approachGx: 7, approachGy: 8,  breakGx: 12, breakGy: 3 },
            ],
            members: [
                { id: 'agent-cs-ai',     name: 'Alya (Lead CS AI)',      role: 'Lead CS WhatsApp & SLA Supervisor', sheetRow: 0 },
                { id: 'cs-rag-bima',     name: 'Bima (RAG Engineer)',    role: 'Flowise RAG & Prompt Engineer',     sheetRow: 1 },
                { id: 'cs-triage-citra', name: 'Citra (Medical Triage)', role: 'Clinic Consultation & Triage AI',   sheetRow: 2 },
                { id: 'cs-book-daffa',   name: 'Daffa (Booking Spec)',   role: 'Reservation & Follow-Up Specialist',sheetRow: 3 },
                { id: 'cs-qa-elena',     name: 'Elena (QA & Audit)',     role: 'Conversation QA & Escalation Lead', sheetRow: 4 },
            ],
        },

        // --------------------------------------------------------------------
        // ROOM 02: MEDIA & KONTEN — Green-Screen Cyclorama Stage + Editing Bays
        // --------------------------------------------------------------------
        MEDIA_CONTENT: {
            code: 'MEDIA_CONTENT',
            roomTitle: 'Ruang 02 · Creative Production House & Green-Screen Studio',
            shortTitle: 'Ruang Media & Konten',
            accentColor: '#3B82F6',
            accentDark: '#1D4ED8',
            carpetColor: 'rgba(59, 130, 246, 0.14)',
            borderColor: 'rgba(59, 130, 246, 0.45)',
            badgeBg: 'rgba(30, 64, 175, 0.94)',
            floorStops: ['#E8CEA8', '#D3B087', '#BC9468'],
            rightWallColor: '#EFF6FF',
            wainscotColor: '#BFDBFE',
            deskProp: 'desk_lamp',
            wallDisplayTitle: 'CREATIVE STUDIO · GREEN-SCREEN STAGE & REELS BAY',
            // Left side (gx=1..4) is the Green-Screen Cyclorama Stage! Desks are on the Center & Right Editing Bays!
            deskSlots: [
                { gx: 5, gy: 4,  rot: 6, approachGx: 6, approachGy: 5,  breakGx: 10, breakGy: 2 },
                { gx: 5, gy: 8,  rot: 6, approachGx: 6, approachGy: 9,  breakGx: 10, breakGy: 3 },
                { gx: 9, gy: 4,  rot: 0, approachGx: 8, approachGy: 5,  breakGx: 11, breakGy: 2 },
                { gx: 9, gy: 7,  rot: 0, approachGx: 8, approachGy: 8,  breakGx: 11, breakGy: 3 },
                { gx: 9, gy: 10, rot: 0, approachGx: 8, approachGy: 11, breakGx: 12, breakGy: 3 },
            ],
            members: [
                { id: 'agent-media',       name: 'Raka (Creative Lead)',   role: 'Creative Director & Art Lead',      sheetRow: 5 },
                { id: 'media-reels-sinta', name: 'Sinta (Reels Editor)',   role: 'Short Video & Reels HTPC Producer', sheetRow: 6 },
                { id: 'media-des-taufik',  name: 'Taufik (Visual Design)', role: 'Carousel & Key Visual Designer',    sheetRow: 7 },
                { id: 'media-copy-vina',   name: 'Vina (Copywriter)',      role: 'Direct-Response Hook Copywriter',   sheetRow: 8 },
                { id: 'media-mot-yoga',    name: 'Yoga (Motion Artist)',   role: 'Motion Graphics & Color Grader',    sheetRow: 9 },
            ],
        },

        // --------------------------------------------------------------------
        // ROOM 03: WORKFLOW N8N — Cyber NOC Data Center + 4 Server Racks Vault
        // --------------------------------------------------------------------
        WORKFLOW_AUTO: {
            code: 'WORKFLOW_AUTO',
            roomTitle: 'Ruang 03 · NOC Data Center & n8n Automation Lab',
            shortTitle: 'Ruang Workflow n8n',
            accentColor: '#F59E0B',
            accentDark: '#B45309',
            carpetColor: 'rgba(245, 158, 11, 0.16)',
            borderColor: 'rgba(245, 158, 11, 0.48)',
            badgeBg: 'rgba(146, 64, 14, 0.94)',
            floorStops: ['#334155', '#1E293B', '#0F172A'],
            rightWallColor: '#1E293B',
            wainscotColor: '#0F172A',
            deskProp: 'desk_fan',
            wallDisplayTitle: 'NOC DATA CENTER · N8N + FLOWISE + PGVECTOR CLUSTER',
            // Back zone (gy=1..3) is the 4-Rack Server Vault! Desks form a tactical NOC Arc facing NE (rot=4) & SW (rot=0)!
            deskSlots: [
                { gx: 3, gy: 6,  rot: 4, approachGx: 4, approachGy: 5,  breakGx: 10, breakGy: 2 },
                { gx: 3, gy: 10, rot: 4, approachGx: 4, approachGy: 9,  breakGx: 10, breakGy: 3 },
                { gx: 6, gy: 8,  rot: 4, approachGx: 7, approachGy: 7,  breakGx: 11, breakGy: 2 },
                { gx: 9, gy: 5,  rot: 0, approachGx: 8, approachGy: 6,  breakGx: 11, breakGy: 3 },
                { gx: 9, gy: 9,  rot: 0, approachGx: 8, approachGy: 10, breakGx: 12, breakGy: 3 },
            ],
            members: [
                { id: 'agent-workflow', name: 'Dimas (n8n Architect)',  role: 'Principal n8n Workflow Architect',  sheetRow: 10 },
                { id: 'wf-crm-farah',   name: 'Farah (CRM Integrator)', role: 'CRM & Google Sheets Sync Engineer', sheetRow: 11 },
                { id: 'wf-wa-gilang',   name: 'Gilang (WA Gateway)',    role: 'WhatsApp Webhook & API Engineer',   sheetRow: 12 },
                { id: 'wf-db-hana',     name: 'Hana (Vector DBA)',      role: 'PostgreSQL pgvector & RAG DBA',     sheetRow: 13 },
                { id: 'wf-qa-indra',    name: 'Indra (Reliability)',    role: 'Webhook Latency & Error Monitor',   sheetRow: 14 },
            ],
        },

        // --------------------------------------------------------------------
        // ROOM 04: WEB & SEO — Silicon-Valley Agile Squad Pods + Demo Lounge
        // --------------------------------------------------------------------
        WEB_SEO: {
            code: 'WEB_SEO',
            roomTitle: 'Ruang 04 · Full-Stack Web Engineering & SEO War Room',
            shortTitle: 'Ruang Web & SEO',
            accentColor: '#8B5CF6',
            accentDark: '#5B21B6',
            carpetColor: 'rgba(139, 92, 246, 0.14)',
            borderColor: 'rgba(139, 92, 246, 0.45)',
            badgeBg: 'rgba(91, 33, 182, 0.94)',
            floorStops: ['#CE9A69', '#B88250', '#9F6B3B'],
            rightWallColor: '#F5F3FF',
            wainscotColor: '#DDD6FE',
            deskProp: 'desk_speakerphone',
            wallDisplayTitle: 'CORE WEB VITALS 99/100 · TECHNICAL SEO & CRO LAB',
            // Back-to-Back Agile Dev Pods + Front CRO Pod
            deskSlots: [
                { gx: 3, gy: 4,  rot: 6, approachGx: 4, approachGy: 5,  breakGx: 10, breakGy: 2 },
                { gx: 6, gy: 4,  rot: 0, approachGx: 5, approachGy: 5,  breakGx: 10, breakGy: 3 },
                { gx: 6, gy: 8,  rot: 6, approachGx: 7, approachGy: 9,  breakGx: 11, breakGy: 2 },
                { gx: 9, gy: 5,  rot: 0, approachGx: 8, approachGy: 6,  breakGx: 11, breakGy: 3 },
                { gx: 9, gy: 10, rot: 2, approachGx: 8, approachGy: 9,  breakGx: 12, breakGy: 3 },
            ],
            members: [
                { id: 'agent-web-seo', name: 'Kevin (Web Architect)',  role: 'Lead Full-Stack Web Architect',     sheetRow: 15 },
                { id: 'web-ui-laras',  name: 'Laras (UI/UX Engineer)', role: 'Frontend UI/UX & Conversion Dev',   sheetRow: 16 },
                { id: 'web-seo-miko',  name: 'Miko (SEO Strategist)',  role: 'Technical SEO & Schema Specialist', sheetRow: 17 },
                { id: 'web-spd-nadia', name: 'Nadia (Cloud DevOps)',   role: 'PageSpeed & Edge Caching Engineer', sheetRow: 18 },
                { id: 'web-cro-oscar', name: 'Oscar (CRO Analyst)',    role: 'Landing Page Funnel & CRO Analyst', sheetRow: 19 },
            ],
        },

        // --------------------------------------------------------------------
        // ROOM 05: SPOC & HQ — Executive Boardroom Table in Center + Perimeter Suite
        // --------------------------------------------------------------------
        HQ_SPOC: {
            code: 'HQ_SPOC',
            roomTitle: 'Ruang 05 · Executive Boardroom, SPOC & Kanban Hub',
            shortTitle: 'Ruang SPOC & HQ',
            accentColor: '#FBBF24',
            accentDark: '#B45309',
            carpetColor: 'rgba(217, 119, 6, 0.14)',
            borderColor: 'rgba(217, 119, 6, 0.45)',
            badgeBg: 'rgba(28, 25, 23, 0.94)',
            floorStops: ['#E3C6A2', '#CEAE86', '#B8956B'],
            rightWallColor: '#FAF3E8',
            wainscotColor: '#E8D9C3',
            deskProp: 'clipboard',
            wallDisplayTitle: 'EXECUTIVE BOARDROOM · SINGLE POINT OF CONTACT (SPOC)',
            // Perimeter Executive Desks surrounding the Central Conference Table (gx=5.5, gy=6.5)
            deskSlots: [
                { gx: 3, gy: 3,  rot: 6, approachGx: 4, approachGy: 4,  breakGx: 10, breakGy: 2 },
                { gx: 9, gy: 3,  rot: 0, approachGx: 8, approachGy: 4,  breakGx: 10, breakGy: 3 },
                { gx: 3, gy: 10, rot: 6, approachGx: 4, approachGy: 11, breakGx: 11, breakGy: 2 },
                { gx: 9, gy: 7,  rot: 0, approachGx: 8, approachGy: 8,  breakGx: 11, breakGy: 3 },
                { gx: 9, gy: 10, rot: 0, approachGx: 8, approachGy: 11, breakGx: 12, breakGy: 3 },
            ],
            members: [
                { id: 'spoc-fitri',     name: 'Fitri (Lead SPOC)',      role: 'Dedicated SPOC & Operations Lead', sheetRow: 20 },
                { id: 'hq-pm-ardian',   name: 'Ardian (Sprint PM)',     role: 'Batch Calendar & Sprint Controller',sheetRow: 21 },
                { id: 'hq-qa-bella',    name: 'Bella (SOP Auditor)',    role: 'Max 2x Revision Guardrail Auditor', sheetRow: 22 },
                { id: 'hq-tco-chandra', name: 'Chandra (TCO Analyst)',  role: 'Weekly & Monthly TCO Report Lead',  sheetRow: 23 },
                { id: 'hq-dna-dewi',    name: 'Dewi (Brand DNA Lead)',  role: 'Client Brand DNA & Onboarding',     sheetRow: 24 },
            ],
        },
    };

    let activeRoomKey = 'CS_AI';
    let sceneNodes = [];
    let nodeMap = {};
    let agentNodes = [];
    const uiLabelsQueue = [];
    let isLayoutEditMode = false;
    let isCleanMode = true;
    let selectedAgentId = 'agent-cs-ai';
    let selectedObjectNode = null;
    let hoveredNode = null;
    let hoveredTile = null;
    let highlightedDivision = null;
    const floorRipples = [];
    const dataPackets = [];
    let boxPulseTimer = 0;

    // Collision Grid & A* Pathfinding
    const collisionGrid = [];
    for (let y = 0; y < GRID_SIZE; y++) {
        collisionGrid[y] = [];
        for (let x = 0; x < GRID_SIZE; x++) {
            collisionGrid[y][x] = false;
        }
    }

    function rebuildCollisionGrid() {
        for (let y = 0; y < GRID_SIZE; y++) {
            for (let x = 0; x < GRID_SIZE; x++) {
                collisionGrid[y][x] = false;
            }
        }
        sceneNodes.forEach(function (n) {
            if (n.collision) {
                const rx = Math.round(n.gx);
                const ry = Math.round(n.gy);
                if (rx >= 0 && rx < GRID_SIZE && ry >= 0 && ry < GRID_SIZE) {
                    collisionGrid[ry][rx] = true;
                }
            }
        });
    }

    function isWalkable(gx, gy) {
        const rx = Math.round(gx);
        const ry = Math.round(gy);
        if (rx < 1 || rx >= GRID_SIZE - 1 || ry < 1 || ry >= GRID_SIZE - 1) return false;
        return !collisionGrid[ry][rx];
    }

    function isTileOccupiedByOtherAgent(gx, gy, excludeAgentId) {
        for (let i = 0; i < agentNodes.length; i++) {
            const ag = agentNodes[i];
            if (ag.id === excludeAgentId || ag.metadata.isSeated) continue;
            const m = ag.metadata;
            const dest = (m.path && m.path.length > 0) ? m.path[m.path.length - 1] : { gx: Math.round(ag.gx), gy: Math.round(ag.gy) };
            if (Math.round(dest.gx) === gx && Math.round(dest.gy) === gy) return true;
            if (Math.round(ag.gx) === gx && Math.round(ag.gy) === gy) return true;
        }
        return false;
    }

    function findNearestWalkable(targetGx, targetGy, excludeAgentId) {
        const tx = Math.max(1, Math.min(GRID_SIZE - 2, Math.round(targetGx)));
        const ty = Math.max(1, Math.min(GRID_SIZE - 2, Math.round(targetGy)));
        if (isWalkable(tx, ty) && !isTileOccupiedByOtherAgent(tx, ty, excludeAgentId)) {
            return { gx: tx, gy: ty };
        }
        for (let r = 1; r <= 5; r++) {
            for (let dy = -r; dy <= r; dy++) {
                for (let dx = -r; dx <= r; dx++) {
                    if (Math.abs(dx) + Math.abs(dy) === 0) continue;
                    const nx = tx + dx;
                    const ny = ty + dy;
                    if (isWalkable(nx, ny) && !isTileOccupiedByOtherAgent(nx, ny, excludeAgentId)) {
                        return { gx: nx, gy: ny };
                    }
                }
            }
        }
        return { gx: tx, gy: ty };
    }

    function computeAStarPath(startGx, startGy, goalGx, goalGy, agentId) {
        const s = { gx: Math.round(startGx), gy: Math.round(startGy) };
        const g = findNearestWalkable(goalGx, goalGy, agentId);
        if (s.gx === g.gx && s.gy === g.gy) return [];

        const open = [{ gx: s.gx, gy: s.gy, g: 0, f: Math.hypot(g.gx - s.gx, g.gy - s.gy), parent: null }];
        const closed = new Set();
        const neighbors = [
            { dx: 1, dy: 0, cost: 1 },
            { dx: -1, dy: 0, cost: 1 },
            { dx: 0, dy: 1, cost: 1 },
            { dx: 0, dy: -1, cost: 1 },
            { dx: 1, dy: 1, cost: 1.41 },
            { dx: -1, dy: 1, cost: 1.41 },
            { dx: 1, dy: -1, cost: 1.41 },
            { dx: -1, dy: -1, cost: 1.41 },
        ];

        let iterations = 0;
        while (open.length > 0 && iterations < 240) {
            iterations++;
            open.sort(function (a, b) { return a.f - b.f; });
            const cur = open.shift();
            const key = cur.gx + ',' + cur.gy;
            if (cur.gx === g.gx && cur.gy === g.gy) {
                const path = [];
                let node = cur;
                while (node) {
                    path.unshift({ gx: node.gx, gy: node.gy });
                    node = node.parent;
                }
                return path.length > 1 ? path.slice(1) : path;
            }
            closed.add(key);

            for (let i = 0; i < neighbors.length; i++) {
                const nb = neighbors[i];
                const nx = cur.gx + nb.dx;
                const ny = cur.gy + nb.dy;
                const nKey = nx + ',' + ny;
                if (closed.has(nKey) || !isWalkable(nx, ny)) continue;
                if (nb.dx !== 0 && nb.dy !== 0) {
                    if (!isWalkable(cur.gx + nb.dx, cur.gy) || !isWalkable(cur.gx, cur.gy + nb.dy)) continue;
                }
                const gScore = cur.g + nb.cost;
                const existing = open.find(function (o) { return o.gx === nx && o.gy === ny; });
                if (!existing) {
                    open.push({
                        gx: nx,
                        gy: ny,
                        g: gScore,
                        f: gScore + Math.hypot(g.gx - nx, g.gy - ny),
                        parent: cur,
                    });
                } else if (gScore < existing.g) {
                    existing.g = gScore;
                    existing.f = gScore + Math.hypot(g.gx - nx, g.gy - ny);
                    existing.parent = cur;
                }
            }
        }
        return [{ gx: g.gx, gy: g.gy }];
    }

    function registerNode(spec) {
        const node = {
            id: spec.id,
            type: spec.type || 'furniture-node',
            name: spec.name || spec.id,
            shortLabel: spec.shortLabel || spec.name || spec.id,
            zone: spec.zone || activeRoomKey,
            gx: spec.gx || 0,
            gy: spec.gy || 0,
            gz: spec.gz || 0,
            rot: spec.rot !== undefined ? spec.rot : 0,
            movable: spec.movable !== false && spec.type !== 'room-node' && spec.type !== 'agent-node',
            rotatable: spec.rotatable !== false && spec.type !== 'room-node' && spec.type !== 'agent-node',
            sprite: spec.sprite || null,
            animation: spec.animation || 'idle',
            state: spec.state || 'active',
            interactive: Boolean(spec.interactive),
            clickable: Boolean(spec.clickable !== false && spec.interactive),
            hoverable: Boolean(spec.hoverable !== false),
            collision: Boolean(spec.collision),
            approachGx: spec.approachGx !== undefined ? spec.approachGx : spec.gx,
            approachGy: spec.approachGy !== undefined ? spec.approachGy : spec.gy + 1,
            metadata: spec.metadata || {},
            hitBox: { x: 0, y: 0, w: 0, h: 0 },
            render: spec.render || null,
        };
        sceneNodes.push(node);
        nodeMap[node.id] = node;
        return node;
    }

    function registerKitSpriteNode(spec) {
        return registerNode({
            id: spec.id,
            type: spec.type || 'furniture-node',
            name: spec.name,
            shortLabel: spec.shortLabel || spec.name,
            zone: spec.zone || activeRoomKey,
            gx: spec.gx,
            gy: spec.gy,
            gz: spec.gz || 0,
            rot: spec.rot || 0,
            sprite: spec.sprite,
            interactive: Boolean(spec.interactive),
            hoverable: spec.hoverable !== false,
            collision: Boolean(spec.collision),
            approachGx: spec.approachGx !== undefined ? spec.approachGx : spec.gx,
            approachGy: spec.approachGy !== undefined ? spec.approachGy : spec.gy + 1,
            metadata: spec.metadata || {},
            render: function (node) {
                const pos = isoToScreen(node.gx + 0.5, node.gy + 0.5, node.gz || 0);
                const size = (spec.size || 64) * pos.s;
                drawKitSpriteRotated(spec.sprite, pos.x, pos.y, size, size, node.rot);
                node.hitBox = { x: pos.x - size * 0.36, y: pos.y - size * 0.78, w: size * 0.72, h: size * 0.8 };
            },
        });
    }

    function getDivisionTicketStats(roomKey) {
        const allTickets = officeState.tickets || [];
        const filtered = (roomKey === 'HQ_SPOC')
            ? allTickets
            : allTickets.filter(function (t) { return t.division === roomKey; });
        const doneList = filtered.filter(function (t) { return t.status === 'DONE'; });
        const pendingList = filtered.filter(function (t) { return t.status !== 'DONE'; });
        return {
            total: filtered.length,
            done: doneList.length,
            pending: pendingList.length,
            pendingList: pendingList,
            allList: filtered,
        };
    }

    // ========================================================================
    // 5. SEATED CHARACTER RENDERING HELPER (Renders Employee Directly ON Chair!)
    // ========================================================================
    function drawSeatedEmployeeOnChair(agNode, chairSx, chairSy, scale, now) {
        if (!agNode) return;
        const m = agNode.metadata;
        const isSelected = (selectedAgentId === agNode.id);
        const isHovered = (hoveredNode && hoveredNode.id === agNode.id);

        if (isSelected || isHovered) {
            ctx.save();
            ctx.strokeStyle = isSelected ? '#FBBF24' : '#34D399';
            ctx.lineWidth = 2;
            ctx.beginPath();
            ctx.ellipse(chairSx, chairSy + 10 * scale, 16 * scale, 8 * scale, 0, 0, Math.PI * 2);
            ctx.stroke();
            ctx.fillStyle = isSelected ? 'rgba(251, 191, 36, 0.22)' : 'rgba(52, 211, 153, 0.16)';
            ctx.fill();
            ctx.restore();
        }

        // Alternate between Seated Typing Frame 4 and Frame 5!
        const frameCol = (Math.floor((now + m.walkPhase * 220) / 280) % 2 === 0) ? 4 : 5;
        const drawW = 42 * scale;
        const drawH = 52.5 * scale;

        if (isSpriteReady('agents_pixel_sheet')) {
            const rowIdx = m.sheetRow !== undefined ? m.sheetRow : 0;
            ctx.save();
            ctx.imageSmoothingEnabled = false;
            ctx.drawImage(
                sprites.agents_pixel_sheet,
                frameCol * 32, rowIdx * 40, 32, 40,
                chairSx - drawW * 0.5, chairSy - drawH + 14 * scale, drawW, drawH
            );
            ctx.restore();
        }

        agNode.hitBox = { x: chairSx - 18 * scale, y: chairSy - 34 * scale, w: 36 * scale, h: 48 * scale };

        const dotColor = m.pendingCount > 0 ? '#FBBF24' : '#34D399';
        ctx.fillStyle = dotColor;
        ctx.beginPath();
        ctx.arc(chairSx, chairSy - 32 * scale, 3.0 * scale, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = '#0F172A';
        ctx.lineWidth = 1;
        ctx.stroke();

        m.ctaBox = null;
        if (m.pendingCount > 0 && m.nextTicketId && (m.isLead || isSelected) && activeRoomKey !== 'HQ_SPOC') {
            uiLabelsQueue.push({
                x: chairSx,
                y: chairSy - 44 * scale,
                text: '[KLIK SELESAI] ' + m.nextTicketNumber,
                bg: '#10B981',
                fg: '#062E22',
                border: '#ECFDF5',
                isCta: true,
                agentNode: agNode,
                priority: 3,
            });
        }

        const showNameTag = !isCleanMode || isSelected || isHovered;
        if (showNameTag) {
            uiLabelsQueue.push({
                x: chairSx,
                y: chairSy + 18 * scale,
                text: m.shortName + ' (Duduk)',
                bg: isSelected ? 'rgba(251, 191, 36, 0.95)' : 'rgba(15, 23, 42, 0.90)',
                fg: isSelected ? '#0F172A' : '#F8FAFC',
                border: isSelected ? '#FEF08A' : 'rgba(248, 250, 252, 0.35)',
                priority: 2,
            });
        }
    }

    // ========================================================================
    // 6. BUILD ROOM SCENE (5 Completely Distinct Division Room Layouts!)
    // ========================================================================
    function buildRoomScene(roomKey) {
        activeRoomKey = ROOM_CONFIGS[roomKey] ? roomKey : 'CS_AI';
        const cfg = ROOM_CONFIGS[activeRoomKey];
        const stats = getDivisionTicketStats(activeRoomKey);

        sceneNodes = [];
        nodeMap = {};
        agentNodes = [];
        dataPackets.length = 0;

        // 1. Left Wall Center Feature (Varies by Division Room!)
        registerNode({
            id: 'wall-mustdhiya-brand',
            type: 'room-node',
            name: 'Must Dhiya Technology Official Brand Wall (NIB: 1609260063203)',
            shortLabel: 'Must Dhiya Brand Wall',
            gx: 0.02,
            gy: 6.8,
            movable: false,
            rotatable: false,
            interactive: true,
            hoverable: true,
            collision: false,
            approachGx: 2,
            approachGy: 7,
            render: function (node) {
                const pBottomLeft = isoToScreen(0, 9.4, 0);
                const pTopRight = isoToScreen(0, 3.8, 0);
                const drawW = pTopRight.x - pBottomLeft.x;
                const drawH = drawW * (893 / 850);
                const drawX = pBottomLeft.x;
                const drawY = pBottomLeft.y - drawH * 0.985;

                if (isSpriteReady('wall_mustdhiya_left')) {
                    ctx.save();
                    ctx.imageSmoothingEnabled = true;
                    ctx.imageSmoothingQuality = 'high';
                    ctx.drawImage(sprites.wall_mustdhiya_left, drawX, drawY, drawW, drawH);
                    ctx.restore();
                }
                node.hitBox = { x: drawX, y: drawY, w: drawW, h: drawH };
            },
        });

        // 2. Left Wall Division Status Board
        registerNode({
            id: 'decor-motto-board',
            type: 'decoration-node',
            name: cfg.roomTitle,
            gx: 0.05,
            gy: 11.6,
            movable: false,
            rotatable: false,
            interactive: false,
            hoverable: true,
            collision: false,
            render: function (node) {
                const pTopRight = isoToScreen(0, 10.2, 16);
                const s = pTopRight.s;
                const boardW = 2.8 * (TILE_W * 0.5) * s;
                const boardH = 56 * s;

                ctx.save();
                const pLeftEnd = isoToScreen(0, 13.0, 16);
                ctx.translate(pLeftEnd.x, pLeftEnd.y - boardH);
                ctx.transform(1, -0.5, 0, 1, 0, 0);

                ctx.fillStyle = '#1E2230';
                roundRect(ctx, 0, 0, boardW, boardH, 4 * s);
                ctx.fill();
                ctx.strokeStyle = cfg.accentColor;
                ctx.lineWidth = 1.8 * s;
                ctx.stroke();

                ctx.fillStyle = cfg.accentColor;
                ctx.fillRect(6 * s, -3 * s, boardW - 12 * s, 2.5 * s);

                ctx.font = '800 ' + Math.max(8, Math.round(9.5 * s)) + 'px "Plus Jakarta Sans", sans-serif';
                ctx.fillStyle = '#F8FAFC';
                ctx.textAlign = 'center';
                ctx.fillText(cfg.shortTitle, boardW * 0.5, 19 * s);
                ctx.fillStyle = '#FBBF24';
                ctx.fillText('5 Personel Aktif', boardW * 0.5, 34 * s);
                ctx.fillStyle = '#94A3B8';
                ctx.fillText('Klik Kursi = Duduk', boardW * 0.5, 47 * s);
                ctx.restore();

                node.hitBox = { x: pLeftEnd.x, y: pTopRight.y - boardH, w: boardW, h: boardH + 24 * s };
            },
        });

        // 3. Right Wall Entrance Door
        registerNode({
            id: 'door-main-entrance',
            type: 'interactive-node',
            name: 'Pintu Masuk ' + cfg.shortTitle,
            shortLabel: 'Entrance Door',
            gx: 8.6,
            gy: 0.05,
            movable: false,
            rotatable: false,
            interactive: true,
            hoverable: true,
            collision: false,
            approachGx: 9,
            approachGy: 2,
            render: function (node) {
                const pStart = isoToScreen(8.5, 0, 0);
                const s = pStart.s;
                const doorW = 1.5 * (TILE_W * 0.5) * s;
                const doorH = 94 * s;

                ctx.save();
                ctx.translate(pStart.x, pStart.y - doorH);
                ctx.transform(1, 0.5, 0, 1, 0, 0);

                ctx.fillStyle = '#8C5830';
                ctx.fillRect(0, 0, doorW, doorH);
                ctx.strokeStyle = '#4A2C14';
                ctx.lineWidth = 1.5 * s;
                ctx.strokeRect(0, 0, doorW, doorH);

                const glassGrad = ctx.createLinearGradient(0, 0, doorW, doorH);
                glassGrad.addColorStop(0, '#BAE6FD');
                glassGrad.addColorStop(0.5, '#E0F2FE');
                glassGrad.addColorStop(1, '#93C5FD');
                ctx.fillStyle = glassGrad;
                ctx.fillRect(5 * s, 6 * s, doorW - 10 * s, doorH - 10 * s);

                ctx.fillStyle = '#8C5830';
                ctx.fillRect(4 * s, doorH * 0.52, doorW - 8 * s, 5 * s);
                ctx.restore();

                node.hitBox = { x: pStart.x, y: pStart.y - doorH, w: doorW, h: doorH + 24 * s };
            },
        });

        // 4. 3D KOTAK TUGAS RUANGAN (Division Task Inbox Drop-Box)
        registerNode({
            id: 'room-task-inbox',
            type: 'interactive-node',
            name: 'Kotak Tugas ' + cfg.shortTitle + ' (Tempat Masuk Tugas Divisi)',
            shortLabel: 'Kotak Tugas',
            gx: 7.0,
            gy: 0.35,
            movable: false,
            rotatable: false,
            interactive: true,
            hoverable: true,
            collision: true,
            approachGx: 7,
            approachGy: 2,
            render: function (node, now) {
                const s = isoToScreen(node.gx, node.gy, 0).s;
                const pulse = boxPulseTimer > 0 ? Math.sin(now * 0.025) * 3 * s : 0;

                const pBase = isoToScreen(node.gx + 0.45, node.gy + 0.45, 0);
                ctx.save();
                ctx.strokeStyle = boxPulseTimer > 0 ? '#FBBF24' : cfg.accentColor;
                ctx.lineWidth = boxPulseTimer > 0 ? 2.5 : 1.5;
                ctx.beginPath();
                ctx.ellipse(pBase.x, pBase.y + 4 * s, (22 + (boxPulseTimer > 0 ? 6 : 0)) * s, 11 * s, 0, 0, Math.PI * 2);
                ctx.stroke();
                ctx.restore();

                const box = drawIsoPrism(
                    node.gx, node.gy, 0,
                    0.85, 0.75, 24 + (pulse > 0 ? 2 : 0),
                    cfg.accentColor,
                    cfg.accentDark,
                    '#1E293B',
                    '#F8FAFC'
                );
                drawKitSpriteRotated('clipboard', box.top.x, box.top.y + 6 * s, 22 * s, 22 * s, 0);

                const curStats = getDivisionTicketStats(activeRoomKey);
                uiLabelsQueue.push({
                    x: box.top.x,
                    y: box.top.y - 16 * s,
                    text: 'KOTAK TUGAS: ' + curStats.pending + ' AKTIF / ' + curStats.done + ' SELESAI',
                    bg: boxPulseTimer > 0 ? '#F59E0B' : cfg.badgeBg,
                    fg: '#FFFFFF',
                    border: '#FDE68A',
                    priority: 3,
                });

                node.hitBox = { x: pBase.x - 28 * s, y: box.top.y - 24 * s, w: 56 * s, h: 56 * s };
            },
        });

        // 5. UNIQUE ARCHITECTURAL ZONE PER DIVISION ROOM!
        if (activeRoomKey === 'MEDIA_CONTENT') {
            // MEDIA STUDIO: Green-Screen Cyclorama Stage on the Left Floor (gx=1.2..3.6, gy=4.0..9.2)
            registerNode({
                id: 'media-greenscreen-stage',
                type: 'interactive-node',
                name: 'Green-Screen Cyclorama Stage & Shooting Rig (Reels & Foto Produk)',
                shortLabel: 'Green-Screen Stage',
                gx: 1.5,
                gy: 6.2,
                movable: false,
                rotatable: false,
                interactive: true,
                hoverable: true,
                collision: true,
                approachGx: 4,
                approachGy: 6,
                render: function (node) {
                    const s = isoToScreen(node.gx, node.gy, 0).s;
                    // Chroma-key green cyclorama floor mat
                    drawIsoFloorZone(1.2, 4.2, 2.2, 4.8, 'rgba(16, 185, 129, 0.42)', '#10B981');
                    // Chroma-key green backdrop wall panel along left side
                    drawIsoPrism(1.2, 4.2, 0, 0.25, 4.8, 36, '#34D399', '#10B981', '#059669', '#047857');
                    // Camera & Projector rig facing the green screen
                    const pCam = isoToScreen(3.1, 6.6, 0);
                    drawIsoPrism(2.8, 6.3, 0, 0.55, 0.55, 16, '#334155', '#1E293B', '#0F172A', '#64748B');
                    drawKitSpriteRotated('projector', pCam.x, pCam.y - 12 * s, 28 * s, 28 * s, 2);
                    // Studio lighting lamps at both ends of green screen
                    const pLamp1 = isoToScreen(2.2, 4.5, 0);
                    const pLamp2 = isoToScreen(2.2, 8.6, 0);
                    drawKitSpriteRotated('desk_lamp', pLamp1.x, pLamp1.y, 34 * s, 34 * s, 6);
                    drawKitSpriteRotated('desk_lamp', pLamp2.x, pLamp2.y, 34 * s, 34 * s, 6);
                    node.hitBox = { x: pCam.x - 48 * s, y: pCam.y - 45 * s, w: 80 * s, h: 75 * s };
                },
            });
            registerKitSpriteNode({ id: 'media-cork-1', name: 'Storyboard Reels Corkboard', gx: 2.2, gy: 0.25, rot: 0, sprite: 'cork_board', size: 68, interactive: true, collision: true });
            registerKitSpriteNode({ id: 'media-cork-2', name: 'Visual Moodboard Corkboard', gx: 3.8, gy: 0.25, rot: 0, sprite: 'cork_board', size: 68, interactive: true, collision: true });
            registerNode({
                id: 'media-scanner-table',
                type: 'interactive-node',
                name: 'Color-Grading & Flatbed Scanner Station',
                gx: 5.2,
                gy: 0.35,
                interactive: true,
                collision: true,
                approachGx: 5,
                approachGy: 2,
                render: function (node) {
                    const pos = isoToScreen(node.gx + 0.5, node.gy + 0.5, 0);
                    const s = pos.s;
                    drawIsoPrism(node.gx, node.gy, 0, 0.9, 0.75, 18, '#E2E8F0', '#CBD5E1', '#94A3B8', '#475569');
                    drawKitSpriteRotated('document_scanner', pos.x, pos.y - 13 * s, 34 * s, 34 * s, 0);
                    node.hitBox = { x: pos.x - 26 * s, y: pos.y - 32 * s, w: 52 * s, h: 46 * s };
                },
            });
        } else if (activeRoomKey === 'WORKFLOW_AUTO') {
            // WORKFLOW NOC LAB: 4 High-Density Blinking AI RAG Server Racks along the Back Vault (gx=1.5..6.0, gy=1.4)
            [1.6, 3.0, 4.4, 5.8].forEach(function (gxPos, rIdx) {
                registerNode({
                    id: 'server-rack-' + rIdx,
                    type: 'interactive-node',
                    name: 'Server Cluster #' + (rIdx + 1) + ' (' + ['n8n Core', 'Flowise AI', 'pgvector DB', 'Redis Queue'][rIdx] + ')',
                    gx: gxPos,
                    gy: 1.2,
                    interactive: true,
                    collision: true,
                    approachGx: Math.round(gxPos),
                    approachGy: 3,
                    render: function (node, now) {
                        const rack = drawIsoPrism(node.gx, node.gy, 0, 0.80, 0.80, 48, '#334155', '#1E293B', '#0F172A', '#F59E0B');
                        const rp = rack.center;
                        const s = rack.s;
                        for (let i = 0; i < 4; i++) {
                            const blink = Math.sin(now * 0.009 + i * 1.4 + rIdx) > 0;
                            ctx.fillStyle = blink ? '#F59E0B' : '#38BDF8';
                            ctx.fillRect(rp.x - 8 * s, rp.y - 14 * s + i * 6 * s, 15 * s, 2.5 * s);
                        }
                        node.hitBox = { x: rp.x - 22 * s, y: rp.y - 30 * s, w: 44 * s, h: 54 * s };
                    },
                });
            });
        } else if (activeRoomKey === 'WEB_SEO') {
            // WEB & SEO LOFT: Architecture Whiteboards + Front-Left Client Demo & Speed Audit Lounge
            registerKitSpriteNode({ id: 'web-whiteboard-1', name: 'System Architecture Whiteboard', gx: 2.2, gy: 0.25, rot: 0, sprite: 'whiteboard', size: 76, interactive: true, collision: true });
            registerKitSpriteNode({ id: 'web-whiteboard-2', name: 'Technical SEO Keyword Board', gx: 4.2, gy: 0.25, rot: 0, sprite: 'cork_board', size: 68, interactive: true, collision: true });
            registerNode({
                id: 'web-demo-lounge',
                type: 'interactive-node',
                name: 'Website Speed & Conversion Demo Table',
                gx: 2.5,
                gy: 9.8,
                interactive: true,
                collision: true,
                approachGx: 4,
                approachGy: 10,
                render: function (node) {
                    const pos = isoToScreen(node.gx + 0.6, node.gy + 0.6, 0);
                    const s = pos.s;
                    drawIsoFloorZone(node.gx - 0.3, node.gy - 0.3, 1.8, 1.8, 'rgba(139, 92, 246, 0.18)', '#8B5CF6');
                    drawIsoPrism(node.gx, node.gy, 0, 1.2, 1.1, 16, '#DDD6FE', '#C4B5FD', '#A78BFA', '#5B21B6');
                    drawKitSpriteRotated('projector', pos.x - 4 * s, pos.y - 12 * s, 30 * s, 30 * s, 0);
                    drawKitSpriteRotated('desk_speakerphone', pos.x + 12 * s, pos.y - 10 * s, 22 * s, 22 * s, 0);
                    node.hitBox = { x: pos.x - 32 * s, y: pos.y - 30 * s, w: 64 * s, h: 50 * s };
                },
            });
        } else if (activeRoomKey === 'HQ_SPOC') {
            // SPOC & HQ: Large Executive Boardroom Table right in the Center of the Room (gx=5.2, gy=6.2)!
            registerKitSpriteNode({ id: 'hq-bookshelf', name: 'SOP & Master Contract Library', gx: 1.0, gy: 0.25, rot: 0, sprite: 'bookshelf', size: 74, interactive: true, collision: true });
            registerKitSpriteNode({ id: 'hq-kanban', name: 'Master Kanban Sprint Whiteboard', gx: 3.2, gy: 0.25, rot: 0, sprite: 'whiteboard', size: 78, interactive: true, collision: true });
            registerKitSpriteNode({ id: 'hq-cork', name: 'Batch Approval Calendar Board', gx: 5.0, gy: 0.25, rot: 0, sprite: 'cork_board', size: 68, interactive: true, collision: true });
            registerNode({
                id: 'hq-executive-board-table',
                type: 'interactive-node',
                name: 'Meja Rapat Utama SPOC & Batch Approval Klien',
                shortLabel: 'Boardroom Table',
                gx: 5.4,
                gy: 6.2,
                movable: false,
                rotatable: false,
                interactive: true,
                hoverable: true,
                collision: true,
                approachGx: 5,
                approachGy: 8,
                render: function (node) {
                    const pos = isoToScreen(node.gx + 1.0, node.gy + 0.8, 0);
                    const s = pos.s;
                    drawIsoFloorZone(node.gx - 0.4, node.gy - 0.4, 2.6, 2.2, 'rgba(251, 191, 36, 0.16)', '#F59E0B');
                    drawIsoPrism(node.gx, node.gy, 0, 1.8, 1.4, 18, '#8C5830', '#6E4220', '#523015', '#38200D');
                    drawKitSpriteRotated('desk_speakerphone', pos.x - 8 * s, pos.y - 14 * s, 26 * s, 26 * s, 0);
                    drawKitSpriteRotated('clipboard', pos.x + 12 * s, pos.y - 12 * s, 22 * s, 22 * s, 0);
                    node.hitBox = { x: pos.x - 48 * s, y: pos.y - 34 * s, w: 96 * s, h: 60 * s };
                },
            });
        } else {
            // CS_AI: Bookshelves, Filing Cabinet, Water Cooler & Live Triage Hub
            registerKitSpriteNode({ id: 'furniture-bookshelf-01', name: 'Knowledge Base RAG Bookshelf', gx: 1.0, gy: 0.25, rot: 0, sprite: 'bookshelf', size: 74, interactive: true, collision: true });
            registerKitSpriteNode({ id: 'furniture-filing-01', name: 'Rekam Medis & SOP Filing Cabinet', gx: 2.3, gy: 0.25, rot: 0, sprite: 'filing_cabinet', size: 62, interactive: true, collision: true });
            registerKitSpriteNode({ id: 'interactive-water-cooler', name: 'Office Water Cooler Dispenser', gx: 3.6, gy: 0.25, rot: 0, sprite: 'water_cooler', size: 62, interactive: true, collision: true });
            registerKitSpriteNode({ id: 'interactive-kanban-board', name: 'CS SLA & Escalation Whiteboard', gx: 5.2, gy: 0.25, rot: 0, sprite: 'whiteboard', size: 76, interactive: true, collision: true });
        }

        // 6. Shared Seamless Espresso Coffee & Printer Credenza in Every Room
        registerNode({
            id: 'interactive-espresso',
            type: 'interactive-node',
            name: 'Espresso Coffee Bar & Laser Printer Credenza',
            shortLabel: 'Coffee & Print Bar',
            gx: 10.6,
            gy: 0.35,
            rot: 0,
            interactive: true,
            hoverable: true,
            collision: true,
            approachGx: 11,
            approachGy: 2,
            render: function (node, now) {
                const s = isoToScreen(node.gx, node.gy, 0).s;
                drawIsoPrism(node.gx, node.gy, 0, 2.2, 0.75, 20, '#D9AB7E', '#B68352', '#8C5830', '#4A2C14');

                const pCoffee = isoToScreen(node.gx + 0.55, node.gy + 0.38, 20);
                drawKitSpriteRotated('coffee_machine', pCoffee.x - 4 * s, pCoffee.y + 4 * s, 42 * s, 42 * s, node.rot);
                drawKitSpriteRotated('office_mug', pCoffee.x + 14 * s, pCoffee.y + 6 * s, 12 * s, 12 * s, node.rot);

                const steamY = (now * 0.015) % 8;
                ctx.fillStyle = 'rgba(255, 255, 255, 0.60)';
                ctx.beginPath();
                ctx.arc(pCoffee.x - 4 * s, pCoffee.y - 22 * s - steamY * s, 2.2 * s, 0, Math.PI * 2);
                ctx.fill();

                const pPrinter = isoToScreen(node.gx + 1.65, node.gy + 0.38, 20);
                drawKitSpriteRotated('laser_printer', pPrinter.x - 2 * s, pPrinter.y + 5 * s, 44 * s, 44 * s, node.rot);
                drawKitSpriteRotated('paper_ream', pPrinter.x + 16 * s, pPrinter.y + 7 * s, 16 * s, 16 * s, node.rot);

                node.hitBox = { x: pCoffee.x - 28 * s, y: pCoffee.y - 32 * s, w: (pPrinter.x - pCoffee.x) + 56 * s, h: 64 * s };
            },
        });

        // Corner Tropical Plants
        [
            { id: 'decor-plant-01', gx: 1, gy: 2.5, name: 'Corner Tropical Plant #1' },
            { id: 'decor-plant-02', gx: 1, gy: 12.2, name: 'Corner Tropical Plant #2' },
            { id: 'decor-plant-05', gx: 12.2, gy: 12.2, name: 'Corner Tropical Plant #3' },
        ].forEach(function (pl) {
            registerKitSpriteNode({
                id: pl.id,
                type: 'decoration-node',
                name: pl.name,
                gx: pl.gx,
                gy: pl.gy,
                rot: 0,
                sprite: 'potted_plant',
                size: 54,
                interactive: false,
                collision: true,
            });
        });

        // 7. 5 Workstations + 5 Employees (With True Seated-in-Chair Rendering!)
        cfg.members.forEach(function (mem, idx) {
            const slot = cfg.deskSlots[idx];
            const deskId = 'desk-' + activeRoomKey.toLowerCase() + '-' + idx;

            const assignedTicket = stats.pendingList[idx % Math.max(1, stats.pendingList.length)] || stats.allList[0] || null;
            const hasActiveWork = stats.pending > 0 || activeRoomKey === 'HQ_SPOC';

            // Create the Employee node first so the Desk node can reference it for seated rendering
            const agNode = registerNode({
                id: mem.id,
                type: 'agent-node',
                name: mem.id + ' · ' + mem.name,
                shortLabel: mem.name,
                zone: activeRoomKey,
                gx: hasActiveWork ? slot.approachGx : slot.breakGx,
                gy: hasActiveWork ? slot.approachGy : slot.breakGy,
                gz: 0,
                movable: false,
                rotatable: false,
                interactive: true,
                clickable: true,
                hoverable: true,
                collision: false,
                animation: hasActiveWork ? 'seated' : 'coffee',
                state: hasActiveWork ? 'SEATED · WORKING' : 'STANDBY',
                metadata: {
                    division: activeRoomKey,
                    shortName: mem.name,
                    role: mem.role,
                    sheetRow: mem.sheetRow,
                    deskNodeId: deskId,
                    homeGx: slot.approachGx,
                    homeGy: slot.approachGy,
                    breakGx: slot.breakGx,
                    breakGy: slot.breakGy,
                    shirtColor: cfg.accentColor,
                    pendingCount: stats.pending,
                    doneCount: stats.done,
                    totalCount: stats.total,
                    isLead: idx === 0,
                    // Employees with active work start SEATED right in their personal chair!
                    isSeated: hasActiveWork,
                    nextTicketId: assignedTicket ? assignedTicket.id : null,
                    nextTicketNumber: assignedTicket ? assignedTicket.ticket_number : '',
                    nextTicketTitle: assignedTicket ? assignedTicket.title : 'Semua tugas di Kotak Ruangan ini selesai',
                    path: [],
                    walkPhase: idx * 1.3,
                    celebrateTimer: 0,
                    ctaBox: null,
                },
            });
            agentNodes.push(agNode);

            registerNode({
                id: deskId,
                type: 'furniture-node',
                name: 'Kursi & Meja Pribadi · ' + mem.name + ' (Klik untuk langsung duduk)',
                shortLabel: mem.name,
                gx: slot.gx,
                gy: slot.gy,
                rot: slot.rot,
                movable: true,
                rotatable: true,
                interactive: true,
                hoverable: true,
                collision: true,
                approachGx: slot.approachGx,
                approachGy: slot.approachGy,
                metadata: {
                    division: activeRoomKey,
                    agentId: mem.id,
                    badgeBg: cfg.badgeBg,
                },
                render: function (node, now) {
                    const pos = isoToScreen(node.gx + 0.5, node.gy + 0.5, 0);
                    const s = pos.s;
                    const r = ((Math.round(node.rot || 0) % 8) + 8) % 8;
                    const ownerAg = nodeMap[mem.id];
                    const isOwnerSeatedHere = Boolean(ownerAg && ownerAg.metadata.isSeated && (!ownerAg.metadata.path || ownerAg.metadata.path.length === 0));

                    const c00 = isoToScreen(node.gx - 0.35, node.gy - 0.35, 0);
                    const c10 = isoToScreen(node.gx + 1.45, node.gy - 0.35, 0);
                    const c11 = isoToScreen(node.gx + 1.45, node.gy + 1.45, 0);
                    const c01 = isoToScreen(node.gx - 0.35, node.gy + 1.45, 0);
                    ctx.fillStyle = cfg.carpetColor;
                    ctx.beginPath();
                    ctx.moveTo(c00.x, c00.y);
                    ctx.lineTo(c10.x, c10.y);
                    ctx.lineTo(c11.x, c11.y);
                    ctx.lineTo(c01.x, c01.y);
                    ctx.closePath();
                    ctx.fill();
                    ctx.strokeStyle = (selectedObjectNode && selectedObjectNode.id === node.id) ? '#FBBF24' : cfg.borderColor;
                    ctx.lineWidth = (selectedObjectNode && selectedObjectNode.id === node.id) ? 2.2 : 1.2;
                    ctx.stroke();

                    if (r === 6) {
                        // Facing Bottom-Right (SE): Desk -> Tabletop Props -> Chair -> Seated Employee on Chair Cushion!
                        drawKitSpriteRotated('office_desk', pos.x, pos.y + 2 * s, 94 * s, 94 * s, 6);
                        drawKitSpriteRotated('office_monitor', pos.x - 10 * s, pos.y - 42 * s, 40 * s, 40 * s, 6);
                        drawKitSpriteRotated(cfg.deskProp, pos.x + 16 * s, pos.y - 45 * s, 21 * s, 21 * s, 6);
                        drawKitSpriteRotated('office_keyboard', pos.x + 4 * s, pos.y - 31 * s, 25 * s, 25 * s, 6);
                        drawKitSpriteRotated('office_chair', pos.x + 18 * s, pos.y + 12 * s, 50 * s, 50 * s, 2);
                        if (isOwnerSeatedHere) {
                            drawSeatedEmployeeOnChair(ownerAg, pos.x + 16 * s, pos.y + 2 * s, s, now);
                        }
                    } else if (r === 2) {
                        // Facing Top-Left (NW): Chair is behind desk, so Chair -> Seated Employee -> Desk -> Tabletop Props!
                        drawKitSpriteRotated('office_chair', pos.x - 16 * s, pos.y - 8 * s, 50 * s, 50 * s, 6);
                        if (isOwnerSeatedHere) {
                            drawSeatedEmployeeOnChair(ownerAg, pos.x - 14 * s, pos.y - 16 * s, s, now);
                        }
                        drawKitSpriteRotated('office_desk', pos.x, pos.y + 4 * s, 94 * s, 94 * s, 2);
                        drawKitSpriteRotated('office_keyboard', pos.x - 5 * s, pos.y - 38 * s, 25 * s, 25 * s, 2);
                        drawKitSpriteRotated('office_monitor', pos.x + 8 * s, pos.y - 34 * s, 40 * s, 40 * s, 2);
                    } else if (r === 4) {
                        // Facing Top-Right (NE): Chair is behind desk, so Chair -> Seated Employee -> Desk -> Tabletop Props!
                        drawKitSpriteRotated('office_chair', pos.x + 16 * s, pos.y - 8 * s, 50 * s, 50 * s, 0);
                        if (isOwnerSeatedHere) {
                            drawSeatedEmployeeOnChair(ownerAg, pos.x + 14 * s, pos.y - 16 * s, s, now);
                        }
                        drawKitSpriteRotated('office_desk', pos.x, pos.y + 4 * s, 94 * s, 94 * s, 4);
                        drawKitSpriteRotated('office_keyboard', pos.x + 5 * s, pos.y - 38 * s, 25 * s, 25 * s, 4);
                        drawKitSpriteRotated('office_monitor', pos.x - 8 * s, pos.y - 34 * s, 40 * s, 40 * s, 4);
                    } else {
                        // Default r === 0: Facing Bottom-Left (SW): Desk -> Tabletop Props -> Chair -> Seated Employee on Chair Cushion!
                        drawKitSpriteRotated('office_desk', pos.x, pos.y + 2 * s, 94 * s, 94 * s, 0);
                        drawKitSpriteRotated('office_monitor', pos.x + 10 * s, pos.y - 42 * s, 40 * s, 40 * s, 0);
                        drawKitSpriteRotated(cfg.deskProp, pos.x - 16 * s, pos.y - 45 * s, 21 * s, 21 * s, 0);
                        drawKitSpriteRotated('office_keyboard', pos.x - 4 * s, pos.y - 31 * s, 25 * s, 25 * s, 0);
                        drawKitSpriteRotated('office_chair', pos.x - 18 * s, pos.y + 12 * s, 50 * s, 50 * s, 4);
                        if (isOwnerSeatedHere) {
                            drawSeatedEmployeeOnChair(ownerAg, pos.x - 16 * s, pos.y + 2 * s, s, now);
                        }
                    }

                    node.hitBox = { x: pos.x - 44 * s, y: pos.y - 68 * s, w: 88 * s, h: 86 * s };

                    const isFocused = !isCleanMode ||
                        (hoveredNode && (hoveredNode.id === node.id || hoveredNode.id === mem.id)) ||
                        (selectedAgentId === mem.id);

                    if (isFocused && !isOwnerSeatedHere) {
                        uiLabelsQueue.push({
                            x: pos.x,
                            y: pos.y - 72 * s,
                            text: mem.name,
                            bg: cfg.badgeBg,
                            fg: '#FFFFFF',
                            border: 'rgba(255,255,255,0.8)',
                            priority: 1,
                        });
                    }
                },
            });
        });

        rebuildCollisionGrid();
        selectedAgentId = agentNodes[0].id;
        selectedObjectNode = null;
        updateInspectorPanel(agentNodes[0]);
        spawnTaskPacketIntoRoomBox();
    }

    function spawnTaskPacketIntoRoomBox() {
        const cfg = ROOM_CONFIGS[activeRoomKey];
        const stats = getDivisionTicketStats(activeRoomKey);
        const inboxNode = nodeMap['room-task-inbox'];
        if (!inboxNode) return;

        dataPackets.push({
            fromGx: 8.8,
            fromGy: 0.1,
            fromGz: 88,
            toGx: inboxNode.gx + 0.4,
            toGy: inboxNode.gy + 0.4,
            toGz: 24,
            progress: 0,
            color: cfg.accentColor,
            label: stats.pending > 0 && stats.pendingList[0] ? stats.pendingList[0].ticket_number : cfg.shortTitle,
            onArrive: function () {
                boxPulseTimer = 1.1;
                if (agentNodes.length > 0 && stats.pending > 0) {
                    const targetAg = agentNodes[Math.floor(Math.random() * agentNodes.length)];
                    const desk = nodeMap[targetAg.metadata.deskNodeId];
                    dataPackets.push({
                        fromGx: inboxNode.gx + 0.4,
                        fromGy: inboxNode.gy + 0.4,
                        fromGz: 24,
                        toGx: desk ? desk.gx + 0.5 : targetAg.gx + 0.5,
                        toGy: desk ? desk.gy + 0.5 : targetAg.gy + 0.5,
                        toGz: 26,
                        progress: 0,
                        color: '#FBBF24',
                        label: '',
                    });
                }
            },
        });
    }

    setInterval(function () {
        spawnTaskPacketIntoRoomBox();
    }, 3600);

    // ========================================================================
    // 7. STANDING / WALKING PIXEL-ART CHARACTER RENDERER
    // ========================================================================
    function drawPixelCharacterSprite(targetCtx, agNode, sx, sy, scale, now, includeUiOverlays) {
        const m = agNode.metadata;
        const anim = agNode.animation;
        const isWalking = anim === 'walking';
        const isWorking = anim === 'working' || anim === 'reviewing' || anim === 'seated';
        const isCelebrating = anim === 'celebrating' || m.celebrateTimer > 0;

        let frameCol = 0;
        let jumpY = 0;
        if (isWalking) {
            frameCol = (Math.floor(now / 180) % 2 === 0) ? 1 : 2;
        } else if (isCelebrating) {
            frameCol = (Math.floor(now / 140) % 2 === 0) ? 1 : 2;
            jumpY = -Math.abs(Math.sin(now * 0.018)) * 6.5 * scale;
        } else if (isWorking) {
            frameCol = (Math.floor((now + m.walkPhase * 200) / 320) % 2 === 0) ? 0 : 3;
        } else {
            frameCol = 0;
        }

        const isSelected = (selectedAgentId === agNode.id);
        const isHovered = (hoveredNode && hoveredNode.id === agNode.id);

        if (includeUiOverlays && (isSelected || isHovered)) {
            targetCtx.save();
            targetCtx.strokeStyle = isSelected ? '#FBBF24' : '#34D399';
            targetCtx.lineWidth = 2;
            targetCtx.beginPath();
            targetCtx.ellipse(sx, sy + 10 * scale, 16 * scale, 8 * scale, 0, 0, Math.PI * 2);
            targetCtx.stroke();
            targetCtx.fillStyle = isSelected ? 'rgba(251, 191, 36, 0.22)' : 'rgba(52, 211, 153, 0.16)';
            targetCtx.fill();
            targetCtx.restore();
        }

        const cy = sy + jumpY;
        const drawW = 42 * scale;
        const drawH = 52.5 * scale;

        if (isSpriteReady('agents_pixel_sheet')) {
            const rowIdx = m.sheetRow !== undefined ? m.sheetRow : 0;
            targetCtx.save();
            targetCtx.imageSmoothingEnabled = false;
            targetCtx.drawImage(
                sprites.agents_pixel_sheet,
                frameCol * 32, rowIdx * 40, 32, 40,
                sx - drawW * 0.5, cy - drawH + 14 * scale, drawW, drawH
            );
            targetCtx.restore();
        }

        if (!includeUiOverlays) return;

        agNode.hitBox = { x: sx - 18 * scale, y: cy - 34 * scale, w: 36 * scale, h: 48 * scale };

        const dotColor = m.pendingCount > 0 ? '#FBBF24' : '#34D399';
        targetCtx.fillStyle = dotColor;
        targetCtx.beginPath();
        targetCtx.arc(sx, cy - 36 * scale, 3.0 * scale, 0, Math.PI * 2);
        targetCtx.fill();
        targetCtx.strokeStyle = '#0F172A';
        targetCtx.lineWidth = 1;
        targetCtx.stroke();

        m.ctaBox = null;
        if (m.pendingCount > 0 && m.nextTicketId && (m.isLead || isSelected) && activeRoomKey !== 'HQ_SPOC') {
            uiLabelsQueue.push({
                x: sx,
                y: cy - 48 * scale,
                text: '[KLIK SELESAI] ' + m.nextTicketNumber,
                bg: '#10B981',
                fg: '#062E22',
                border: '#ECFDF5',
                isCta: true,
                agentNode: agNode,
                priority: 3,
            });
        }

        const showNameTag = !isCleanMode || isSelected || isHovered || m.celebrateTimer > 0;
        if (showNameTag) {
            uiLabelsQueue.push({
                x: sx,
                y: sy + 18 * scale,
                text: m.shortName,
                bg: isSelected ? 'rgba(251, 191, 36, 0.95)' : 'rgba(15, 23, 42, 0.90)',
                fg: isSelected ? '#0F172A' : '#F8FAFC',
                border: isSelected ? '#FEF08A' : 'rgba(248, 250, 252, 0.35)',
                priority: 2,
            });
        }
    }

    // ========================================================================
    // 8. SCREEN-SPACE LABEL DE-OVERLAPPING ENGINE
    // ========================================================================
    function renderDeoverlappedLabels() {
        ctx.font = '700 10px "JetBrains Mono", monospace';
        const boxes = uiLabelsQueue.map(function (lbl) {
            const w = ctx.measureText(lbl.text).width + 16;
            const h = 19;
            return {
                lbl: lbl,
                x: lbl.x - w * 0.5,
                y: lbl.y - h * 0.5,
                w: w,
                h: h,
            };
        });

        boxes.sort(function (a, b) { return (b.lbl.priority || 1) - (a.lbl.priority || 1); });

        for (let iter = 0; iter < 5; iter++) {
            for (let i = 0; i < boxes.length; i++) {
                for (let j = i + 1; j < boxes.length; j++) {
                    const a = boxes[i];
                    const b = boxes[j];
                    const overlapX = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
                    const overlapY = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
                    if (overlapX > -4 && overlapY > -3) {
                        const pushY = (overlapY + 4) * 0.55;
                        if (a.y <= b.y) {
                            a.y -= pushY;
                            b.y += pushY;
                        } else {
                            a.y += pushY;
                            b.y -= pushY;
                        }
                    }
                }
            }
        }

        boxes.forEach(function (box) {
            const lbl = box.lbl;
            ctx.save();
            ctx.fillStyle = lbl.bg;
            roundRect(ctx, box.x, box.y, box.w, box.h, 6);
            ctx.fill();
            ctx.strokeStyle = lbl.border;
            ctx.lineWidth = 1.2;
            ctx.stroke();

            ctx.font = '700 10px "JetBrains Mono", monospace';
            ctx.fillStyle = lbl.fg;
            ctx.textAlign = 'center';
            ctx.fillText(lbl.text, box.x + box.w * 0.5, box.y + 13);
            ctx.restore();

            if (lbl.isCta && lbl.agentNode) {
                lbl.agentNode.metadata.ctaBox = { x: box.x, y: box.y, w: box.w, h: box.h };
            }
        });
    }

    // ========================================================================
    // 9. MAIN 60-FPS RENDER LOOP
    // ========================================================================
    let lastTime = performance.now();

    function resizeCanvas() {
        const rect = canvas.parentElement.getBoundingClientRect();
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = rect.width * dpr;
        canvas.height = rect.height * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    window.addEventListener('resize', resizeCanvas);
    resizeCanvas();

    function renderFrame(now) {
        const dt = Math.min((now - lastTime) / 1000, 0.1);
        lastTime = now;
        if (boxPulseTimer > 0) boxPulseTimer = Math.max(0, boxPulseTimer - dt);

        const cfg = ROOM_CONFIGS[activeRoomKey];
        const w = canvas.clientWidth;
        const h = canvas.clientHeight;
        ctx.clearRect(0, 0, w, h);
        uiLabelsQueue.length = 0;

        const pTop = isoToScreen(0, 0, 0);
        const pRight = isoToScreen(GRID_SIZE, 0, 0);
        const pBottom = isoToScreen(GRID_SIZE, GRID_SIZE, 0);
        const pLeft = isoToScreen(0, GRID_SIZE, 0);
        const s = pTop.s;

        const wallH = 122 * s;

        // 1. Left Wall
        const leftGrad = ctx.createLinearGradient(pTop.x, pTop.y - wallH, pLeft.x, pLeft.y);
        if (activeRoomKey === 'WORKFLOW_AUTO') {
            leftGrad.addColorStop(0, '#0F172A');
            leftGrad.addColorStop(0.5, '#1E293B');
            leftGrad.addColorStop(1, '#0F172A');
        } else {
            leftGrad.addColorStop(0, '#93C5FD');
            leftGrad.addColorStop(0.28, '#FDBA74');
            leftGrad.addColorStop(0.68, '#FB923C');
            leftGrad.addColorStop(0.76, '#1E293B');
            leftGrad.addColorStop(1, '#0F172A');
        }
        ctx.fillStyle = leftGrad;
        ctx.beginPath();
        ctx.moveTo(pLeft.x, pLeft.y);
        ctx.lineTo(pTop.x, pTop.y);
        ctx.lineTo(pTop.x, pTop.y - wallH);
        ctx.lineTo(pLeft.x, pLeft.y - wallH);
        ctx.closePath();
        ctx.fill();

        ctx.save();
        const pWinStart = isoToScreen(0, 9.6, 0);
        const winSpanW = 9.6 * (TILE_W * 0.5) * s;
        ctx.translate(pWinStart.x, pWinStart.y - wallH);
        ctx.transform(1, -0.5, 0, 1, 0, 0);
        ctx.fillStyle = 'rgba(71, 85, 105, 0.45)';
        [0.06, 0.18, 0.72, 0.85].forEach(function (t, idx) {
            const bw = (18 + (idx % 3) * 6) * s;
            const bh = (40 + (idx % 4) * 14) * s;
            ctx.fillRect(winSpanW * t, wallH - bh, bw, bh);
        });
        ctx.restore();

        ctx.strokeStyle = '#1E293B';
        ctx.lineWidth = 2.5 * s;
        [0, 2, 3.8, 9.4, 10].forEach(function (gy) {
            const wp = isoToScreen(0, gy, 0);
            ctx.beginPath();
            ctx.moveTo(wp.x, wp.y);
            ctx.lineTo(wp.x, wp.y - wallH);
            ctx.stroke();
        });

        // 2. Right Wall
        ctx.fillStyle = cfg.rightWallColor;
        ctx.beginPath();
        ctx.moveTo(pTop.x, pTop.y);
        ctx.lineTo(pRight.x, pRight.y);
        ctx.lineTo(pRight.x, pRight.y - wallH);
        ctx.lineTo(pTop.x, pTop.y - wallH);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = cfg.wainscotColor;
        ctx.beginPath();
        ctx.moveTo(pTop.x, pTop.y);
        ctx.lineTo(pRight.x, pRight.y);
        ctx.lineTo(pRight.x, pRight.y - 18 * s);
        ctx.lineTo(pTop.x, pTop.y - 18 * s);
        ctx.closePath();
        ctx.fill();

        // Division LED Wall Header Display
        ctx.save();
        const pBannerStart = isoToScreen(1.2, 0, 78);
        const bannerW = 6.8 * (TILE_W * 0.5) * s;
        const bannerH = 20 * s;
        ctx.translate(pBannerStart.x, pBannerStart.y - bannerH);
        ctx.transform(1, 0.5, 0, 1, 0, 0);
        ctx.fillStyle = 'rgba(15, 23, 42, 0.90)';
        roundRect(ctx, 0, 0, bannerW, bannerH, 4 * s);
        ctx.fill();
        ctx.strokeStyle = cfg.accentColor;
        ctx.lineWidth = 1.4 * s;
        ctx.stroke();
        ctx.font = '700 ' + Math.max(7, Math.round(8.5 * s)) + 'px "JetBrains Mono", monospace';
        ctx.fillStyle = '#F8FAFC';
        ctx.textAlign = 'center';
        ctx.fillText(cfg.wallDisplayTitle, bannerW * 0.5, 13 * s);
        ctx.restore();

        ctx.strokeStyle = cfg.accentColor;
        ctx.lineWidth = 3.5 * s;
        ctx.beginPath();
        ctx.moveTo(pLeft.x, pLeft.y - wallH);
        ctx.lineTo(pTop.x, pTop.y - wallH);
        ctx.lineTo(pRight.x, pRight.y - wallH);
        ctx.stroke();

        // 3. Floor
        const floorGrad = ctx.createLinearGradient(pTop.x, pTop.y, pBottom.x, pBottom.y);
        floorGrad.addColorStop(0, cfg.floorStops[0]);
        floorGrad.addColorStop(0.5, cfg.floorStops[1]);
        floorGrad.addColorStop(1, cfg.floorStops[2]);
        ctx.fillStyle = floorGrad;
        ctx.beginPath();
        ctx.moveTo(pTop.x, pTop.y);
        ctx.lineTo(pRight.x, pRight.y);
        ctx.lineTo(pBottom.x, pBottom.y);
        ctx.lineTo(pLeft.x, pLeft.y);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = '#9C7A58';
        ctx.beginPath();
        ctx.moveTo(pLeft.x, pLeft.y);
        ctx.lineTo(pBottom.x, pBottom.y);
        ctx.lineTo(pBottom.x, pBottom.y + 9 * s);
        ctx.lineTo(pLeft.x, pLeft.y + 9 * s);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = '#7D6043';
        ctx.beginPath();
        ctx.moveTo(pBottom.x, pBottom.y);
        ctx.lineTo(pRight.x, pRight.y);
        ctx.lineTo(pRight.x, pRight.y + 9 * s);
        ctx.lineTo(pBottom.x, pBottom.y + 9 * s);
        ctx.closePath();
        ctx.fill();

        ctx.strokeStyle = isLayoutEditMode ? 'rgba(251, 191, 36, 0.30)' : (activeRoomKey === 'WORKFLOW_AUTO' ? 'rgba(56, 189, 248, 0.16)' : 'rgba(92, 64, 38, 0.12)');
        ctx.lineWidth = isLayoutEditMode ? 1.0 : 0.7;
        for (let i = 1; i < GRID_SIZE; i++) {
            const a1 = isoToScreen(i, 0, 0);
            const a2 = isoToScreen(i, GRID_SIZE, 0);
            ctx.beginPath();
            ctx.moveTo(a1.x, a1.y);
            ctx.lineTo(a2.x, a2.y);
            ctx.stroke();

            const b1 = isoToScreen(0, i, 0);
            const b2 = isoToScreen(GRID_SIZE, i, 0);
            ctx.beginPath();
            ctx.moveTo(b1.x, b1.y);
            ctx.lineTo(b2.x, b2.y);
            ctx.stroke();
        }

        if (hoveredTile && (!hoveredNode || isLayoutEditMode)) {
            const h00 = isoToScreen(hoveredTile.gx, hoveredTile.gy, 0);
            const h10 = isoToScreen(hoveredTile.gx + 1, hoveredTile.gy, 0);
            const h11 = isoToScreen(hoveredTile.gx + 1, hoveredTile.gy + 1, 0);
            const h01 = isoToScreen(hoveredTile.gx, hoveredTile.gy + 1, 0);
            const walkable = isWalkable(hoveredTile.gx, hoveredTile.gy);
            ctx.fillStyle = walkable ? 'rgba(52, 211, 153, 0.25)' : 'rgba(239, 68, 68, 0.20)';
            ctx.beginPath();
            ctx.moveTo(h00.x, h00.y);
            ctx.lineTo(h10.x, h10.y);
            ctx.lineTo(h11.x, h11.y);
            ctx.lineTo(h01.x, h01.y);
            ctx.closePath();
            ctx.fill();
        }

        for (let i = floorRipples.length - 1; i >= 0; i--) {
            const rp = floorRipples[i];
            rp.r += 28 * dt;
            rp.alpha -= 1.4 * dt;
            if (rp.alpha <= 0) {
                floorRipples.splice(i, 1);
                continue;
            }
            const pos = isoToScreen(rp.gx + 0.5, rp.gy + 0.5, 0);
            ctx.strokeStyle = 'rgba(251, 191, 36, ' + rp.alpha + ')';
            ctx.lineWidth = 2;
            ctx.beginPath();
            ctx.ellipse(pos.x, pos.y, rp.r * s, rp.r * 0.5 * s, 0, 0, Math.PI * 2);
            ctx.stroke();
        }

        // 4. Update Movement & Seated State Transitions
        let anyAgentWalking = false;
        agentNodes.forEach(function (ag) {
            const m = ag.metadata;
            if (m.path && m.path.length > 0) {
                anyAgentWalking = true;
                m.isSeated = false;
                const nextWp = m.path[0];
                const dx = nextWp.gx - ag.gx;
                const dy = nextWp.gy - ag.gy;
                const dist = Math.hypot(dx, dy);
                const step = 3.2 * dt;
                if (dist <= step) {
                    ag.gx = nextWp.gx;
                    ag.gy = nextWp.gy;
                    m.path.shift();
                    if (m.path.length === 0) {
                        if (m.seatOnArrival) {
                            m.isSeated = true;
                            m.seatOnArrival = false;
                            ag.animation = 'seated';
                            ag.state = 'SEATED · WORKING';
                            updateInspectorPanel(ag);
                        } else {
                            ag.animation = m.postWalkAnim || 'idle';
                        }
                    }
                } else {
                    ag.gx += (dx / dist) * step;
                    ag.gy += (dy / dist) * step;
                    ag.animation = 'walking';
                }
            }
            if (m.celebrateTimer > 0) {
                m.celebrateTimer -= dt;
                if (m.celebrateTimer <= 0 && m.pendingCount === 0) {
                    m.isSeated = false;
                    sendAgentToGrid(ag, m.breakGx || 10, m.breakGy || 2, 'coffee', 'COFFEE BREAK', false);
                }
            }
        });

        if (anyAgentWalking) {
            sfx.playFootstep(now);
        }

        sceneNodes.forEach(function (node) {
            if (node.type === 'room-node' || node.id === 'door-main-entrance' || node.id === 'decor-motto-board') {
                node.depthKey = -100 + (node.gx + node.gy);
            } else if (node.type === 'agent-node') {
                node.depthKey = (node.gx + node.gy) + 0.35;
            } else {
                node.depthKey = (node.gx + node.gy) + 0.5;
            }
        });

        const sortedNodes = sceneNodes.slice().sort(function (a, b) {
            return a.depthKey - b.depthKey;
        });

        sortedNodes.forEach(function (node) {
            if (node.type === 'agent-node') {
                // Skip floor rendering if the employee is currently SEATED in their personal chair (rendered inside desk node!)
                if (node.metadata.isSeated && (!node.metadata.path || node.metadata.path.length === 0)) {
                    return;
                }
                const pos = isoToScreen(node.gx + 0.5, node.gy + 0.5, 0);
                drawPixelCharacterSprite(ctx, node, pos.x, pos.y, s, now, true);
            } else if (typeof node.render === 'function') {
                node.render(node, now);
            }
        });

        // 5. Render Thrown Task Envelopes Landing into the Room's "Kotak Tugas Ruangan"
        for (let i = dataPackets.length - 1; i >= 0; i--) {
            const pkt = dataPackets[i];
            pkt.progress += 0.72 * dt;
            if (pkt.progress >= 1) {
                if (typeof pkt.onArrive === 'function') pkt.onArrive();
                dataPackets.splice(i, 1);
                continue;
            }
            const p1 = isoToScreen(pkt.fromGx, pkt.fromGy, pkt.fromGz || 22);
            const p2 = isoToScreen(pkt.toGx, pkt.toGy, pkt.toGz || 22);
            const t = pkt.progress;
            const cx = (p1.x + p2.x) * 0.5;
            const cy = Math.min(p1.y, p2.y) - 52 * s;
            const x = (1 - t) * (1 - t) * p1.x + 2 * (1 - t) * t * cx + t * t * p2.x;
            const y = (1 - t) * (1 - t) * p1.y + 2 * (1 - t) * t * cy + t * t * p2.y;

            ctx.save();
            ctx.fillStyle = pkt.color || '#FBBF24';
            roundRect(ctx, x - 7 * s, y - 5 * s, 14 * s, 10 * s, 2 * s);
            ctx.fill();
            ctx.strokeStyle = '#FFFFFF';
            ctx.lineWidth = 1.3;
            ctx.stroke();
            if (pkt.label) {
                ctx.font = '700 8px "JetBrains Mono", monospace';
                ctx.fillStyle = '#FEF08A';
                ctx.textAlign = 'center';
                ctx.fillText(pkt.label, x, y - 8 * s);
            }
            ctx.restore();
        }

        // 6. Render De-Overlapped Screen-Space Labels
        renderDeoverlappedLabels();

        // 7. Hover Tooltip at Cursor
        if (hoveredNode && hoveredNode.name) {
            const hb = hoveredNode.hitBox;
            const tx = hb.x + hb.w * 0.5;
            const ty = Math.max(26, hb.y - 22);
            const tipText = (hoveredNode.movable && isLayoutEditMode)
                ? hoveredNode.name + ' (Klik lantai untuk pindah · Tekan R untuk putar)'
                : hoveredNode.name;
            ctx.save();
            ctx.font = '600 10px "Plus Jakarta Sans", sans-serif';
            const tw = ctx.measureText(tipText).width + 16;
            ctx.fillStyle = 'rgba(15, 23, 42, 0.94)';
            roundRect(ctx, tx - tw * 0.5, ty - 18, tw, 19, 6);
            ctx.fill();
            ctx.strokeStyle = 'rgba(251, 191, 36, 0.65)';
            ctx.lineWidth = 1;
            ctx.stroke();
            ctx.fillStyle = '#FDE68A';
            ctx.textAlign = 'center';
            ctx.fillText(tipText, tx, ty - 5);
            ctx.restore();
        }

        requestAnimationFrame(renderFrame);
    }

    // ========================================================================
    // 10. POINTER, KEYBOARD & DIRECT SEAT-ON-CHAIR INTERACTION
    // ========================================================================
    function getCanvasMouse(e) {
        const rect = canvas.getBoundingClientRect();
        return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    }

    function hitTestBox(mx, my, box) {
        return box && mx >= box.x && mx <= box.x + box.w && my >= box.y && my <= box.y + box.h;
    }

    function findNodeAtScreen(mx, my) {
        for (let i = 0; i < agentNodes.length; i++) {
            const ag = agentNodes[i];
            if (hitTestBox(mx, my, ag.metadata.ctaBox)) {
                return { type: 'cta', node: ag };
            }
        }
        const reversed = sceneNodes.slice().sort(function (a, b) { return (b.depthKey || 0) - (a.depthKey || 0); });
        for (let i = 0; i < reversed.length; i++) {
            const n = reversed[i];
            if ((n.interactive || n.hoverable) && hitTestBox(mx, my, n.hitBox)) {
                return { type: 'node', node: n };
            }
        }
        return null;
    }

    canvas.addEventListener('mousedown', function (e) {
        ensureAudioContext();
        const pt = getCanvasMouse(e);
        camera.isDragging = true;
        camera.dragStartX = pt.x - camera.panX;
        camera.dragStartY = pt.y - camera.panY;
        camera.movedDuringDrag = false;
        canvas.style.cursor = 'grabbing';
    });

    window.addEventListener('mouseup', function () {
        if (camera.isDragging) {
            camera.isDragging = false;
            canvas.style.cursor = hoveredNode ? 'pointer' : 'grab';
        }
    });

    canvas.addEventListener('mousemove', function (e) {
        const pt = getCanvasMouse(e);
        if (camera.isDragging) {
            const dx = (pt.x - camera.dragStartX) - camera.panX;
            const dy = (pt.y - camera.dragStartY) - camera.panY;
            if (Math.hypot(dx, dy) > 4) {
                camera.movedDuringDrag = true;
                camera.panX = Math.max(-280, Math.min(280, pt.x - camera.dragStartX));
                camera.panY = Math.max(-180, Math.min(220, pt.y - camera.dragStartY));
            }
            return;
        }

        const hit = findNodeAtScreen(pt.x, pt.y);
        hoveredNode = hit ? hit.node : null;
        const iso = screenToIso(pt.x, pt.y);
        const rx = Math.floor(iso.gx);
        const ry = Math.floor(iso.gy);
        if (rx >= 1 && rx < GRID_SIZE - 1 && ry >= 1 && ry < GRID_SIZE - 1) {
            hoveredTile = { gx: rx, gy: ry };
        } else {
            hoveredTile = null;
        }
        canvas.style.cursor = hit ? 'pointer' : (hoveredTile ? 'crosshair' : 'grab');
    });

    canvas.addEventListener('wheel', function (e) {
        e.preventDefault();
        const delta = e.deltaY < 0 ? 0.1 : -0.1;
        camera.zoom = Math.max(0.65, Math.min(1.65, camera.zoom + delta));
    }, { passive: false });

    function sendAgentToGrid(agNode, targetGx, targetGy, postWalkAnim, statusLabel, seatWhenDone) {
        agNode.metadata.isSeated = false;
        agNode.metadata.seatOnArrival = Boolean(seatWhenDone);
        const dest = findNearestWalkable(targetGx, targetGy, agNode.id);
        const path = computeAStarPath(agNode.gx, agNode.gy, dest.gx, dest.gy, agNode.id);
        agNode.metadata.path = path;
        agNode.metadata.postWalkAnim = postWalkAnim || 'working';
        if (statusLabel) {
            agNode.state = statusLabel;
        }
        if (path.length === 0 && seatWhenDone) {
            agNode.metadata.isSeated = true;
            agNode.metadata.seatOnArrival = false;
            agNode.animation = 'seated';
            agNode.state = 'SEATED · WORKING';
        }
        floorRipples.push({ gx: dest.gx, gy: dest.gy, r: 2, alpha: 0.95 });
    }

    // Directly seat an employee onto their personal chair!
    function seatEmployeeAtPersonalChair(agNode, deskNode) {
        if (!agNode || !deskNode) return;
        agNode.metadata.path = [];
        agNode.metadata.seatOnArrival = false;
        agNode.metadata.isSeated = true;
        agNode.gx = deskNode.approachGx;
        agNode.gy = deskNode.approachGy;
        agNode.animation = 'seated';
        agNode.state = 'SEATED · WORKING';
        floorRipples.push({ gx: deskNode.gx, gy: deskNode.gy, r: 3, alpha: 1.0 });
        updateInspectorPanel(agNode, deskNode);
        setLiveLog(agNode.metadata.shortName + ' langsung duduk di kursi kerja pribadinya & melanjutkan tugas.');
    }

    window.addEventListener('keydown', function (e) {
        if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.tagName === 'SELECT')) return;
        if (e.key === 'r' || e.key === 'R') {
            window.rotateSelectedOfficeNode();
        }
    });

    canvas.addEventListener('click', function (e) {
        if (camera.movedDuringDrag) return;
        const pt = getCanvasMouse(e);
        const hit = findNodeAtScreen(pt.x, pt.y);

        if (hit && hit.type === 'cta') {
            const ag = hit.node;
            if (ag.metadata.nextTicketId) {
                completeTaskById(ag.metadata.nextTicketId);
            }
            return;
        }

        if (hit && hit.type === 'node') {
            const n = hit.node;
            sfx.playClick(1.1);
            if (n.id === 'room-task-inbox') {
                spawnTaskPacketIntoRoomBox();
                setLiveLog('Kotak Tugas ' + ROOM_CONFIGS[activeRoomKey].shortTitle + ' mendistribusikan tugas ke 5 anggota tim di ruangan ini.');
                return;
            }
            if (n.type === 'agent-node') {
                selectedAgentId = n.id;
                selectedObjectNode = null;
                updateInspectorPanel(n);
                setLiveLog('Memilih ' + n.metadata.shortName + ' (' + n.metadata.role + '). Klik lantai untuk berdiri & berjalan, atau klik kursinya untuk duduk.');
                return;
            }
            if (n.movable) {
                selectedObjectNode = n;
            }
            // If the user clicked a personal Desk & Chair node, immediately seat its owner right into the chair!
            if (n.metadata && n.metadata.agentId && nodeMap[n.metadata.agentId] && !isLayoutEditMode) {
                const ownerAg = nodeMap[n.metadata.agentId];
                selectedAgentId = ownerAg.id;
                seatEmployeeAtPersonalChair(ownerAg, n);
                return;
            }

            const activeAg = nodeMap[selectedAgentId] || agentNodes[0];
            if (activeAg && !isLayoutEditMode) {
                sendAgentToGrid(activeAg, n.approachGx, n.approachGy, 'working', 'AT ' + (n.shortLabel || n.name).toUpperCase(), false);
                updateInspectorPanel(activeAg, n);
                setLiveLog(activeAg.metadata.shortName + ' berdiri dari kursi & menuju ' + n.name + '.');
            } else if (activeAg) {
                updateInspectorPanel(activeAg, n);
                setLiveLog('Objek dipilih: ' + n.name + '. Klik lantai untuk pindah posisi atau klik Putar 90°.');
            }
            return;
        }

        const iso = screenToIso(pt.x, pt.y);
        const rx = Math.floor(iso.gx);
        const ry = Math.floor(iso.gy);

        if (isLayoutEditMode && selectedObjectNode && selectedObjectNode.movable) {
            if (rx >= 1 && rx < GRID_SIZE - 1 && ry >= 1 && ry < GRID_SIZE - 1 && isWalkable(rx, ry)) {
                selectedObjectNode.gx = rx;
                selectedObjectNode.gy = ry;
                selectedObjectNode.approachGx = rx;
                selectedObjectNode.approachGy = Math.min(GRID_SIZE - 2, ry + 1);
                rebuildCollisionGrid();
                sfx.playCommandDispatch();
                floorRipples.push({ gx: rx, gy: ry, r: 3, alpha: 1.0 });
                setLiveLog(selectedObjectNode.name + ' dipindahkan ke tile (' + rx + ', ' + ry + ').');
                return;
            }
        }

        if (isWalkable(rx, ry)) {
            const activeAg = nodeMap[selectedAgentId] || agentNodes[0];
            if (activeAg) {
                sfx.playClick(0.9);
                sendAgentToGrid(activeAg, rx, ry, 'idle', 'MOVING', false);
                setLiveLog(activeAg.metadata.shortName + ' berdiri & berjalan menuju tile (' + rx + ', ' + ry + ').');
            }
        }
    });

    // ========================================================================
    // 11. INSPECTOR PANEL, ROOM SWITCHER & REAL-TIME AJAX COMPLETION
    // ========================================================================
    const avatarCanvas = document.getElementById('inspectorAvatarCanvas');
    const avatarCtx = avatarCanvas ? avatarCanvas.getContext('2d') : null;

    function setLiveLog(text) {
        const el = document.getElementById('officeLiveLogText');
        if (el) el.textContent = text;
    }

    function updateInspectorPanel(agNode, focusObjectNode) {
        if (!agNode) return;
        const m = agNode.metadata;
        const obj = focusObjectNode || selectedObjectNode || (m.deskNodeId ? nodeMap[m.deskNodeId] : null);
        if (obj && obj.movable) {
            selectedObjectNode = obj;
        }

        const nameEl = document.getElementById('inspectorAgentName');
        const statusEl = document.getElementById('inspectorAgentStatus');
        const roleEl = document.getElementById('inspectorAgentRole');
        const statsEl = document.getElementById('inspectorAgentStats');
        const titleEl = document.getElementById('inspectorTaskTitle');
        const progEl = document.getElementById('inspectorProgressBar');
        const btnEl = document.getElementById('inspectorCompleteBtn');

        if (nameEl) nameEl.textContent = m.shortName;
        if (statusEl) {
            statusEl.textContent = agNode.state;
            statusEl.className = 'badge badge-xs border-0 font-mono py-2 px-2 ' +
                (m.pendingCount > 0 ? 'bg-amber-400/20 text-amber-300' : 'bg-emerald-400/20 text-emerald-300');
        }
        if (roleEl) {
            roleEl.textContent = m.role;
        }
        if (statsEl) {
            statsEl.textContent = 'Kotak Ruangan: ' + m.doneCount + ' selesai / ' + m.totalCount + ' tugas (' + m.pendingCount + ' aktif)';
        }
        if (titleEl) {
            if (m.pendingCount > 0 && m.nextTicketNumber) {
                titleEl.textContent = '[' + m.nextTicketNumber + '] ' + m.nextTicketTitle;
            } else {
                titleEl.textContent = m.nextTicketTitle;
            }
        }
        if (progEl) {
            const pct = m.totalCount > 0 ? Math.round((m.doneCount / m.totalCount) * 100) : 100;
            progEl.value = m.pendingCount > 0 ? Math.max(35, pct) : 100;
        }
        if (btnEl) {
            if (m.pendingCount > 0 && m.nextTicketId && activeRoomKey !== 'HQ_SPOC') {
                btnEl.classList.remove('hidden');
                btnEl.disabled = false;
                btnEl.innerHTML = '<i data-lucide="check-circle-2" class="h-3.5 w-3.5"></i><span>Selesai ' + m.nextTicketNumber + ' (Potong Kuota)</span>';
            } else {
                btnEl.classList.add('hidden');
            }
        }
        if (avatarCtx && avatarCanvas) {
            avatarCtx.clearRect(0, 0, avatarCanvas.width, avatarCanvas.height);
            drawPixelCharacterSprite(avatarCtx, agNode, 22, 33, 1.0, performance.now(), false);
        }
        if (window.lucide) window.lucide.createIcons();
    }

    window.rotateSelectedOfficeNode = function () {
        const activeAg = nodeMap[selectedAgentId] || agentNodes[0];
        const targetObj = selectedObjectNode || (activeAg && activeAg.metadata.deskNodeId ? nodeMap[activeAg.metadata.deskNodeId] : null);
        if (!targetObj || !targetObj.rotatable) {
            setLiveLog('Pilih meja kerja atau objek furnitur terlebih dahulu untuk diputar.');
            return;
        }
        targetObj.rot = ((Math.round(targetObj.rot || 0) + 2) % 8);
        sfx.playClick(1.25);
        floorRipples.push({ gx: targetObj.gx, gy: targetObj.gy, r: 3, alpha: 0.95 });
        const dirNames = { 0: 'Barat Daya (SW)', 2: 'Barat Laut (NW)', 4: 'Timur Laut (NE)', 6: 'Tenggara (SE)' };
        setLiveLog(targetObj.name + ' diputar menghadap ' + (dirNames[targetObj.rot] || ('Frame ' + targetObj.rot)) + '.');
    };

    window.toggleOfficeLayoutMode = function (btnEl) {
        isLayoutEditMode = !isLayoutEditMode;
        sfx.playClick(isLayoutEditMode ? 1.3 : 0.85);
        const label = document.getElementById('layoutModeBtnLabel');
        if (label) {
            label.textContent = isLayoutEditMode ? 'Tata Ruang: ON' : 'Tata Ruang: OFF';
        }
        if (btnEl) {
            btnEl.classList.toggle('border-amber-400', isLayoutEditMode);
            btnEl.classList.toggle('bg-amber-500/20', isLayoutEditMode);
        }
        setLiveLog(isLayoutEditMode
            ? 'Mode Tata Ruang ON: Klik meja/objek lalu klik lantai untuk pindah posisi, atau tekan R untuk putar 90°.'
            : 'Mode Tata Ruang OFF.');
    };

    window.toggleOfficeSound = function (btnEl) {
        isSoundEnabled = !isSoundEnabled;
        if (isSoundEnabled) {
            ensureAudioContext();
            sfx.playClick(1.2);
        }
        const label = document.getElementById('soundModeBtnLabel');
        if (label) {
            label.textContent = isSoundEnabled ? 'Suara: ON' : 'Suara: OFF';
        }
        if (btnEl) {
            btnEl.classList.toggle('border-amber-300', isSoundEnabled);
            btnEl.classList.toggle('opacity-60', !isSoundEnabled);
        }
    };

    window.toggleOfficeCleanMode = function (btnEl) {
        isCleanMode = !isCleanMode;
        sfx.playClick(isCleanMode ? 1.15 : 0.85);
        const label = document.getElementById('cleanModeBtnLabel');
        if (label) {
            label.textContent = isCleanMode ? 'Mode Bersih: ON' : 'Mode Bersih: OFF';
        }
        if (btnEl) {
            btnEl.classList.toggle('border-emerald-400', isCleanMode);
        }
    };

    window.zoomOfficeCanvas = function (delta) {
        sfx.playClick(delta >= 0 ? 1.1 : 0.9);
        if (delta === 0) {
            camera.zoom = 1.0;
            camera.panX = 0;
            camera.panY = 20;
        } else {
            camera.zoom = Math.max(0.65, Math.min(1.65, camera.zoom + delta));
        }
    };

    window.commandSelectedAgentMove = function (targetType) {
        const ag = nodeMap[selectedAgentId] || agentNodes[0];
        if (!ag) return;
        sfx.playCommandDispatch();
        if (targetType === 'HOME') {
            const desk = nodeMap[ag.metadata.deskNodeId];
            if (desk) {
                seatEmployeeAtPersonalChair(ag, desk);
            }
        } else if (targetType === 'KANBAN') {
            sendAgentToGrid(ag, 7, 2, 'reviewing', 'AT INBOX', false);
            setLiveLog(ag.metadata.shortName + ' berdiri & memeriksa Kotak Tugas Ruangan.');
        } else if (targetType === 'WORKFLOW_AUTO') {
            sendAgentToGrid(ag, 11, 4, 'working', 'CHECK STATION', false);
            setLiveLog(ag.metadata.shortName + ' berdiri & memeriksa fasilitas teknis ruangan.');
        } else if (targetType === 'COFFEE') {
            sendAgentToGrid(ag, ag.metadata.breakGx || 10, ag.metadata.breakGy || 2, 'coffee', 'COFFEE BREAK', false);
            setLiveLog(ag.metadata.shortName + ' berdiri & menuju Espresso Coffee Bar.');
        }
        updateInspectorPanel(ag);
    };

    window.switchOfficeRoom = function (roomCode, btnEl) {
        sfx.playCommandDispatch();
        const targetRoom = ROOM_CONFIGS[roomCode] ? roomCode : 'CS_AI';
        buildRoomScene(targetRoom);

        document.querySelectorAll('[data-room-box]').forEach(function (b) {
            b.classList.toggle('active', b.getAttribute('data-room-box') === targetRoom);
        });

        const divFilter = targetRoom === 'HQ_SPOC' ? 'ALL' : targetRoom;
        document.querySelectorAll('.office-div-pill').forEach(function (pill) {
            const isMatch = pill.getAttribute('data-div-pill') === divFilter;
            pill.classList.toggle('btn-charcoal-luxury', isMatch);
            pill.classList.toggle('text-sand-50', isMatch);
            pill.classList.toggle('bg-white', !isMatch);
            pill.classList.toggle('text-charcoal', !isMatch);
        });
        document.querySelectorAll('.office-dock-card').forEach(function (card) {
            const cardDiv = card.getAttribute('data-task-division');
            card.style.display = (divFilter === 'ALL' || cardDiv === divFilter) ? '' : 'none';
        });

        const cfg = ROOM_CONFIGS[targetRoom];
        const st = getDivisionTicketStats(targetRoom);
        setLiveLog('Memasuki ' + cfg.roomTitle + ' (Klik kursi/meja pribadi karyawan agar langsung duduk).');
    };

    window.filterOfficeDivision = function (divCode) {
        const targetRoom = (divCode === 'ALL' || !ROOM_CONFIGS[divCode]) ? 'HQ_SPOC' : divCode;
        const roomBtn = document.querySelector('[data-room-box="' + targetRoom + '"]');
        window.switchOfficeRoom(targetRoom, roomBtn);
    };

    window.highlightAgentFromDock = function (divCode) {
        highlightedDivision = divCode;
    };

    function getCsrfToken() {
        const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (input) return input.value;
        const match = document.cookie.match(/csrftoken=([^;]+)/);
        return match ? match[1] : '';
    }

    const inFlightTicketIds = new Set();

    function completeTaskById(ticketId) {
        if (!ticketId || inFlightTicketIds.has(ticketId)) return;
        inFlightTicketIds.add(ticketId);

        const dockCard = document.querySelector('[data-dock-ticket-id="' + ticketId + '"]');
        const submitBtn = dockCard ? dockCard.querySelector('button[type="submit"]') : null;
        if (submitBtn) {
            submitBtn.disabled = true;
            submitBtn.innerHTML = '<span class="loading loading-spinner loading-xs"></span>';
        }

        fetch('/api/v1/tickets/' + ticketId + '/transition/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCsrfToken(),
            },
            body: JSON.stringify({ status: 'DONE' }),
        })
            .then(function (res) {
                if (!res.ok) throw new Error('HTTP ' + res.status);
                return res.json();
            })
            .then(function (data) {
                applyTicketCompletionToScene(ticketId, data);
            })
            .catch(function () {
                const form = dockCard ? dockCard.querySelector('form') : null;
                if (form) form.submit();
            });
    }

    function applyTicketCompletionToScene(ticketId, apiData) {
        sfx.playTaskComplete();
        boxPulseTimer = 1.4;

        const ticketObj = (officeState.tickets || []).find(function (t) { return t.id === ticketId; });
        if (ticketObj) {
            ticketObj.status = 'DONE';
            ticketObj.status_display = 'Done';
        }

        const dockCard = document.querySelector('[data-dock-ticket-id="' + ticketId + '"]');
        if (dockCard) {
            dockCard.classList.remove('border-sand-300/80', 'bg-white/90');
            dockCard.classList.add('border-sage/30', 'bg-sage-light/40');
            const badge = dockCard.querySelector('.dock-status-badge');
            if (badge) {
                badge.className = 'dock-status-badge badge badge-sm whitespace-nowrap border-0 font-medium bg-sage-light text-sage';
                badge.textContent = 'Done';
            }
            const actionWrap = dockCard.querySelector('.dock-action-wrap');
            if (actionWrap) {
                actionWrap.innerHTML =
                    '<button type="button" onclick="document.getElementById(\'ticket-modal-' + ticketId + '\').showModal()" ' +
                    'class="btn btn-xs sm:btn-sm btn-ghost rounded-full text-sage gap-1 px-2.5 font-mono">' +
                    '<i data-lucide="check-circle-2" class="h-3.5 w-3.5"></i><span>Done</span></button>';
            }
        }

        ['CS_AI', 'MEDIA_CONTENT', 'WORKFLOW_AUTO', 'WEB_SEO', 'HQ_SPOC'].forEach(function (rKey) {
            const st = getDivisionTicketStats(rKey);
            const pillCount = document.querySelector('[data-div-pill-count="' + rKey + '"]');
            if (pillCount) {
                pillCount.textContent = '(' + st.done + '/' + st.total + ')';
            }
            const boxCount = document.querySelector('[data-room-box-count="' + rKey + '"]');
            if (boxCount) {
                boxCount.textContent = (rKey === 'HQ_SPOC' ? 'Semua: ' : 'Kotak: ') + st.pending + ' aktif / ' + st.done + ' selesai';
            }
        });

        const curStats = getDivisionTicketStats(activeRoomKey);
        agentNodes.forEach(function (ag, idx) {
            ag.metadata.totalCount = curStats.total;
            ag.metadata.doneCount = curStats.done;
            ag.metadata.pendingCount = curStats.pending;

            const nextT = curStats.pendingList[idx % Math.max(1, curStats.pendingList.length)] || null;
            ag.metadata.nextTicketId = nextT ? nextT.id : null;
            ag.metadata.nextTicketNumber = nextT ? nextT.ticket_number : '';
            ag.metadata.nextTicketTitle = nextT ? nextT.title : 'Semua tugas di Kotak Ruangan ini selesai · Coffee Break';

            if (curStats.pending === 0) {
                ag.metadata.isSeated = false;
                ag.animation = 'celebrating';
                ag.metadata.celebrateTimer = 1.6;
                ag.state = 'STANDBY';
            } else {
                ag.state = 'SEATED · WORKING';
            }
        });

        setLiveLog('Tugas [' + (ticketObj ? ticketObj.ticket_number : '#' + ticketId) + '] selesai! Kuota otomatis terpotong.');

        const allStats = getDivisionTicketStats('HQ_SPOC');
        const hudActive = document.getElementById('hudActiveTasksCount');
        const hudDone = document.getElementById('hudDoneTasksCount');
        const dockSub = document.getElementById('dockSummarySubtext');
        if (hudActive) hudActive.textContent = allStats.pending;
        if (hudDone) hudDone.textContent = allStats.done;
        if (dockSub) {
            dockSub.textContent = allStats.pending + ' dikerjakan · ' + allStats.done + ' selesai (klik tombol selesai untuk potong kuota otomatis)';
        }

        if (apiData && apiData.updated_quota) {
            const q = apiData.updated_quota;
            const posterTxt = document.getElementById('quotaPosterText');
            const posterBar = document.getElementById('quotaPosterBar');
            const videoTxt = document.getElementById('quotaVideoText');
            const videoBar = document.getElementById('quotaVideoBar');
            const autoTxt = document.getElementById('quotaAutoText');
            const autoBar = document.getElementById('quotaAutoBar');

            if (posterTxt) posterTxt.innerHTML = q.poster_remaining + '<span class="text-charcoal-subtle">/' + q.poster_total + '</span>';
            if (posterBar) posterBar.value = q.poster_remaining_percent;
            if (videoTxt) videoTxt.innerHTML = q.video_remaining + '<span class="text-charcoal-subtle">/' + q.video_total + '</span>';
            if (videoBar) videoBar.value = q.video_remaining_percent;
            if (autoTxt) autoTxt.innerHTML = q.automation_remaining + '<span class="text-charcoal-subtle">/' + q.automation_total + '</span>';
            if (autoBar) autoBar.value = q.automation_remaining_percent;
        }

        updateInspectorPanel(nodeMap[selectedAgentId] || agentNodes[0]);
        if (window.lucide) window.lucide.createIcons();
    }

    window.completeTicketViaAjax = function (evt, formEl, ticketId) {
        if (evt) evt.preventDefault();
        completeTaskById(ticketId);
        return false;
    };

    window.completeInspectorActiveTicket = function () {
        const ag = nodeMap[selectedAgentId] || agentNodes[0];
        if (ag && ag.metadata.nextTicketId) {
            completeTaskById(ag.metadata.nextTicketId);
        }
    };

    const firstActiveRoom = ['MEDIA_CONTENT', 'WORKFLOW_AUTO', 'WEB_SEO', 'CS_AI'].find(function (rk) {
        return getDivisionTicketStats(rk).pending > 0;
    }) || 'CS_AI';
    const initialRoomBtn = document.querySelector('[data-room-box="' + firstActiveRoom + '"]');
    window.switchOfficeRoom(firstActiveRoom, initialRoomBtn);

    requestAnimationFrame(renderFrame);
})();
