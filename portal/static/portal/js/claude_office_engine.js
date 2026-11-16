/**
 * ============================================================================
 * MUST DHIYA TECH — NODE-BASED ISOMETRIC VIRTUAL OFFICE ENGINE
 * ============================================================================
 * Architecture:
 * 1. IsometricEngine & CameraController (world <-> screen, pan, zoom-to-cursor)
 * 2. CollisionManager & AStarPathfinder (12x12 walkable grid, furniture avoidance)
 * 3. NodeRegistry & SceneGraph (room-node, furniture-node, equipment-node,
 *    agent-node, decoration-node, interactive-node, effect-node, ui-node)
 * 4. PixelCharacterRenderer (5 distinct human pixel-art agents, 10 animation states,
 *    blinking, typing, coffee mug, headset, hijab/glasses, 4-direction facing)
 * 5. ParticleAndPacketEngine (Kanban-to-desk curved data packets, ripples, confetti)
 * 6. TaskAndQuotaSync (Single-source-of-truth AJAX completion lock, rollback on error)
 */
(function () {
    'use strict';

    const stateEl = document.getElementById('mdt-office-state-data');
    const canvas = document.getElementById('officeParticleCanvas');
    if (!stateEl || !canvas) return;

    let officeData = {};
    try {
        officeData = JSON.parse(stateEl.textContent || '{}');
    } catch (err) {
        console.error('Failed to parse office state JSON:', err);
        return;
    }

    const ctx = canvas.getContext('2d');
    const avatarCanvas = document.getElementById('inspectorAvatarCanvas');
    const avatarCtx = avatarCanvas ? avatarCanvas.getContext('2d') : null;

    // ========================================================================
    // 1. ASSET LOADER (Loads modular isometric sprites with procedural fallback)
    // ========================================================================
    const ASSET_PATHS = {
        floorWood: '/static/portal/img/assets/tile_floor_wood.png',
        wallMustDhiya: '/static/portal/img/assets/wall_mustdhiya_logo.png',
        windowSunset: '/static/portal/img/assets/window_sunset.png',
        doorOffice: '/static/portal/img/assets/door_office.png',
        cubicles: '/static/portal/img/assets/workstation_cubicles.png',
    };
    const loadedSprites = {};
    Object.keys(ASSET_PATHS).forEach(function (key) {
        const img = new Image();
        img.src = ASSET_PATHS[key];
        loadedSprites[key] = img;
    });

    // ========================================================================
    // 2. ISOMETRIC ENGINE & CAMERA CONTROLLER
    // ========================================================================
    const GRID_SIZE = 12; // 12x12 isometric tile grid (0..11, 0..11)
    const TILE_W = 64;
    const TILE_H = 32;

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
        const w = canvas.clientWidth || 900;
        const h = canvas.clientHeight || 500;
        return {
            x: w * 0.50 + camera.panX,
            y: h * 0.17 + camera.panY,
        };
    }

    // Convert isometric grid (gx, gy, gz) to screen pixel coordinates
    function isoToScreen(gx, gy, gz) {
        const origin = getOrigin();
        const z = gz || 0;
        const sx = (gx - gy) * (TILE_W * 0.5) * camera.zoom + origin.x;
        const sy = ((gx + gy) * (TILE_H * 0.5) - z) * camera.zoom + origin.y;
        return { x: sx, y: sy };
    }

    // Convert screen pixel coordinates (sx, sy) to isometric grid (gx, gy)
    function screenToIso(sx, sy) {
        const origin = getOrigin();
        const dx = (sx - origin.x) / camera.zoom;
        const dy = (sy - origin.y) / camera.zoom;
        const gx = (dx / (TILE_W * 0.5) + dy / (TILE_H * 0.5)) * 0.5;
        const gy = (dy / (TILE_H * 0.5) - dx / (TILE_W * 0.5)) * 0.5;
        return { gx: gx, gy: gy };
    }

    function resizeCanvas() {
        const rect = canvas.parentElement.getBoundingClientRect();
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.max(rect.width * dpr, 320);
        canvas.height = Math.max(rect.height * dpr, 260);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    resizeCanvas();
    window.addEventListener('resize', resizeCanvas);

    // ========================================================================
    // 3. COLLISION MANAGER & A* PATHFINDING ENGINE
    // ========================================================================
    const collisionGrid = Array.from({ length: GRID_SIZE }, function () {
        return Array(GRID_SIZE).fill(false);
    });

    function setBlocked(gx, gy, blocked) {
        const ix = Math.round(gx);
        const iy = Math.round(gy);
        if (ix >= 0 && ix < GRID_SIZE && iy >= 0 && iy < GRID_SIZE) {
            collisionGrid[iy][ix] = Boolean(blocked);
        }
    }

    function isWalkable(gx, gy) {
        const ix = Math.round(gx);
        const iy = Math.round(gy);
        if (ix < 1 || ix >= GRID_SIZE - 1 || iy < 1 || iy >= GRID_SIZE - 1) return false;
        return !collisionGrid[iy][ix];
    }

    function findNearestWalkable(targetGx, targetGy) {
        const tx = Math.max(1, Math.min(GRID_SIZE - 2, Math.round(targetGx)));
        const ty = Math.max(1, Math.min(GRID_SIZE - 2, Math.round(targetGy)));
        if (isWalkable(tx, ty)) return { gx: tx, gy: ty };
        const dirs = [
            [0, 1], [1, 0], [0, -1], [-1, 0],
            [1, 1], [-1, 1], [1, -1], [-1, -1],
            [0, 2], [2, 0], [0, -2], [-2, 0],
        ];
        for (let i = 0; i < dirs.length; i++) {
            const nx = tx + dirs[i][0];
            const ny = ty + dirs[i][1];
            if (isWalkable(nx, ny)) return { gx: nx, gy: ny };
        }
        return { gx: 5, gy: 5 };
    }

    // A* Pathfinding on the 12x12 Isometric Grid (8-directional with corner-cut guard)
    function computeAStarPath(startGx, startGy, goalGx, goalGy) {
        const s = { gx: Math.round(startGx), gy: Math.round(startGy) };
        const g = findNearestWalkable(goalGx, goalGy);
        if (s.gx === g.gx && s.gy === g.gy) return [{ gx: g.gx, gy: g.gy }];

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
        while (open.length > 0 && iterations < 200) {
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
                // Prevent cutting corners through diagonal obstacles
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

    // ========================================================================
    // 4. NODE-BASED SCENE GRAPH & OBJECT REGISTRY
    // ========================================================================
    const sceneNodes = [];
    const nodeMap = {};

    function registerNode(spec) {
        const node = {
            id: spec.id,
            type: spec.type || 'furniture-node',
            name: spec.name || spec.id,
            zone: spec.zone || 'SHARED',
            gx: spec.gx || 0,
            gy: spec.gy || 0,
            gz: spec.gz || 0,
            x: 0,
            y: 0,
            zIndex: spec.zIndex || 0,
            width: spec.width || 48,
            height: spec.height || 48,
            sprite: spec.sprite || null,
            animation: spec.animation || 'idle',
            state: spec.state || 'active',
            interactive: Boolean(spec.interactive),
            clickable: Boolean(spec.clickable !== false && spec.interactive),
            hoverable: Boolean(spec.hoverable !== false),
            draggable: Boolean(spec.draggable),
            collision: Boolean(spec.collision),
            approachGx: spec.approachGx !== undefined ? spec.approachGx : spec.gx,
            approachGy: spec.approachGy !== undefined ? spec.approachGy : spec.gy + 1,
            parent: spec.parent || null,
            metadata: spec.metadata || {},
            hitBox: { x: 0, y: 0, w: 0, h: 0 },
            onClick: spec.onClick || null,
            onHover: spec.onHover || null,
            onInteract: spec.onInteract || null,
            render: spec.render || null,
        };
        if (node.collision) {
            setBlocked(node.gx, node.gy, true);
        }
        sceneNodes.push(node);
        nodeMap[node.id] = node;
        return node;
    }

    // Helper: Draw an isometric 3D box (used for desks, servers, counters, monitors, cabinets)
    function drawIsoPrism(gx, gy, gz, wTiles, dTiles, hPx, topColor, leftColor, rightColor, strokeColor) {
        const s = camera.zoom;
        const p00 = isoToScreen(gx, gy, gz);
        const p10 = isoToScreen(gx + wTiles, gy, gz);
        const p11 = isoToScreen(gx + wTiles, gy + dTiles, gz);
        const p01 = isoToScreen(gx, gy + dTiles, gz);
        const h = hPx * s;

        // Left face
        ctx.fillStyle = leftColor;
        ctx.beginPath();
        ctx.moveTo(p01.x, p01.y - h);
        ctx.lineTo(p11.x, p11.y - h);
        ctx.lineTo(p11.x, p11.y);
        ctx.lineTo(p01.x, p01.y);
        ctx.closePath();
        ctx.fill();
        if (strokeColor) { ctx.strokeStyle = strokeColor; ctx.lineWidth = 1; ctx.stroke(); }

        // Right face
        ctx.fillStyle = rightColor;
        ctx.beginPath();
        ctx.moveTo(p11.x, p11.y - h);
        ctx.lineTo(p10.x, p10.y - h);
        ctx.lineTo(p10.x, p10.y);
        ctx.lineTo(p11.x, p11.y);
        ctx.closePath();
        ctx.fill();
        if (strokeColor) { ctx.strokeStyle = strokeColor; ctx.lineWidth = 1; ctx.stroke(); }

        // Top face
        ctx.fillStyle = topColor;
        ctx.beginPath();
        ctx.moveTo(p00.x, p00.y - h);
        ctx.lineTo(p10.x, p10.y - h);
        ctx.lineTo(p11.x, p11.y - h);
        ctx.lineTo(p01.x, p01.y - h);
        ctx.closePath();
        ctx.fill();
        if (strokeColor) { ctx.strokeStyle = strokeColor; ctx.lineWidth = 1; ctx.stroke(); }

        return { center: { x: p11.x, y: p11.y - h * 0.5 }, top: { x: (p00.x + p11.x) * 0.5, y: (p00.y + p11.y) * 0.5 - h } };
    }

    function roundRect(ctx, x, y, w, h, r) {
        ctx.beginPath();
        ctx.moveTo(x + r, y);
        ctx.arcTo(x + w, y, x + w, y + h, r);
        ctx.arcTo(x + w, y + h, x, y + h, r);
        ctx.arcTo(x, y + h, x, y, r);
        ctx.arcTo(x, y, x + w, y, r);
        ctx.closePath();
    }

    // ------------------------------------------------------------------------
    // REGISTER ROOM NODES (Walls, Windows, Brand Wall, Entrance Door)
    // ------------------------------------------------------------------------
    // Sunset Windows along Left Wall (gy = 1..9, gx = 0)
    [2.2, 5.0, 7.8].forEach(function (gyPos, idx) {
        registerNode({
            id: 'window-sunset-0' + (idx + 1),
            type: 'room-node',
            name: 'Sunset Panorama Window #' + (idx + 1),
            zone: 'SHARED',
            gx: 0.2,
            gy: gyPos,
            zIndex: -20,
            interactive: false,
            hoverable: true,
            collision: false,
            metadata: { description: 'Jendela kaca panorama menghadap skyline kota saat senja.' },
            render: function (node) {
                const pos = isoToScreen(node.gx, node.gy, 0);
                const s = camera.zoom;
                const sp = loadedSprites.windowSunset;
                if (sp && sp.complete && sp.naturalWidth > 0) {
                    const w = 88 * s;
                    const h = 132 * s;
                    ctx.drawImage(sp, pos.x - w * 0.5, pos.y - h + 18 * s, w, h);
                    node.hitBox = { x: pos.x - w * 0.35, y: pos.y - h + 24 * s, w: w * 0.7, h: h * 0.75 };
                }
            },
        });
    });

    // Must Dhiya Technology Official Brand Wall on Right Wall
    registerNode({
        id: 'wall-mustdhiya-brand',
        type: 'room-node',
        name: 'Must Dhiya Technology Brand Wall',
        zone: 'SHARED',
        gx: 8.5,
        gy: 0.3,
        zIndex: -15,
        interactive: true,
        hoverable: true,
        collision: false,
        approachGx: 8,
        approachGy: 2,
        metadata: {
            description: 'Dinding identitas resmi PT Mustdhiya Teknologi Indonesia (DDaaS & AI Automation).',
            badge: 'NIB: 1609260063203',
        },
        render: function (node) {
            const pos = isoToScreen(node.gx, node.gy, 0);
            const s = camera.zoom;
            const sp = loadedSprites.wallMustDhiya;
            if (sp && sp.complete && sp.naturalWidth > 0) {
                const w = 230 * s;
                const h = 185 * s;
                ctx.drawImage(sp, pos.x - w * 0.48, pos.y - h * 0.72, w, h);
                node.hitBox = { x: pos.x - w * 0.4, y: pos.y - h * 0.65, w: w * 0.8, h: h * 0.65 };
            }
        },
    });

    // Main Entrance Glass Door on Back-Right Wall
    registerNode({
        id: 'door-main-entrance',
        type: 'interactive-node',
        name: 'Main Office Entrance Door',
        zone: 'SHARED',
        gx: 5.5,
        gy: 0.4,
        zIndex: -14,
        interactive: true,
        hoverable: true,
        collision: false,
        approachGx: 5,
        approachGy: 2,
        metadata: { description: 'Pintu akses utama kantor operasional Must Dhiya Technology.' },
        render: function (node) {
            const pos = isoToScreen(node.gx, node.gy, 0);
            const s = camera.zoom;
            const sp = loadedSprites.doorOffice;
            if (sp && sp.complete && sp.naturalWidth > 0) {
                const w = 68 * s;
                const h = 112 * s;
                ctx.drawImage(sp, pos.x - w * 0.5, pos.y - h + 16 * s, w, h);
                node.hitBox = { x: pos.x - w * 0.4, y: pos.y - h + 20 * s, w: w * 0.8, h: h * 0.8 };
            }
        },
    });

    // ------------------------------------------------------------------------
    // REGISTER WORKSTATION NODES FOR ALL 5 ZONES
    // ------------------------------------------------------------------------
    function createWorkstationZone(spec) {
        registerNode({
            id: spec.id,
            type: 'furniture-node',
            name: spec.name,
            zone: spec.zone,
            gx: spec.gx,
            gy: spec.gy,
            zIndex: 0,
            interactive: true,
            hoverable: true,
            collision: true,
            approachGx: spec.approachGx,
            approachGy: spec.approachGy,
            metadata: {
                division: spec.division,
                agentId: spec.agentId,
                description: spec.description,
                equipment: spec.equipmentList,
            },
            render: function (node, now) {
                const s = camera.zoom;
                // Zone Carpet Pad under Desk
                const c00 = isoToScreen(node.gx - 0.3, node.gy - 0.3, 0);
                const c10 = isoToScreen(node.gx + 1.4, node.gy - 0.3, 0);
                const c11 = isoToScreen(node.gx + 1.4, node.gy + 1.3, 0);
                const c01 = isoToScreen(node.gx - 0.3, node.gy + 1.3, 0);
                ctx.fillStyle = spec.carpetColor;
                ctx.beginPath();
                ctx.moveTo(c00.x, c00.y);
                ctx.lineTo(c10.x, c10.y);
                ctx.lineTo(c11.x, c11.y);
                ctx.lineTo(c01.x, c01.y);
                ctx.closePath();
                ctx.fill();

                // Isometric Desk Table (Warm Wood & Cream Cabinet)
                const desk = drawIsoPrism(
                    node.gx, node.gy, 0,
                    1.05, 0.75, 18,
                    '#F5EFE6', '#D6C7B2', '#BFA98E', '#5C4936'
                );

                // Dual Monitors on Desk (equipment-node visual)
                const monPos = desk.top;
                ctx.fillStyle = '#1E293B';
                roundRect(ctx, monPos.x - 22 * s, monPos.y - 18 * s, 20 * s, 13 * s, 2 * s);
                ctx.fill();
                roundRect(ctx, monPos.x + 1 * s, monPos.y - 18 * s, 20 * s, 13 * s, 2 * s);
                ctx.fill();

                // Animated Screen Code / Analytics Glow
                const pulse = 0.65 + 0.35 * Math.sin(now * 0.005 + spec.gx);
                ctx.fillStyle = spec.screenColor;
                ctx.globalAlpha = pulse;
                ctx.fillRect(monPos.x - 20 * s, monPos.y - 16 * s, 16 * s, 3 * s);
                ctx.fillRect(monPos.x - 20 * s, monPos.y - 11 * s, 11 * s, 2.5 * s);
                ctx.fillRect(monPos.x + 3 * s, monPos.y - 16 * s, 15 * s, 5 * s);
                ctx.fillRect(monPos.x + 3 * s, monPos.y - 9 * s, 12 * s, 2 * s);
                ctx.globalAlpha = 1;

                // Monitor Stands & Keyboard
                ctx.fillStyle = '#475569';
                ctx.fillRect(monPos.x - 13 * s, monPos.y - 5 * s, 3 * s, 4 * s);
                ctx.fillRect(monPos.x + 9 * s, monPos.y - 5 * s, 3 * s, 4 * s);

                // Zone Floating Badge Pill
                ctx.font = '700 ' + Math.round(9.5 * s) + 'px "Plus Jakarta Sans", sans-serif';
                const label = spec.zoneBadge;
                const lw = ctx.measureText(label).width + 14 * s;
                const lh = 16 * s;
                const lx = monPos.x - lw * 0.5;
                const ly = monPos.y - 36 * s;
                ctx.fillStyle = spec.badgeBg;
                roundRect(ctx, lx, ly, lw, lh, 8 * s);
                ctx.fill();
                ctx.strokeStyle = 'rgba(255,255,255,0.65)';
                ctx.lineWidth = 1;
                ctx.stroke();
                ctx.fillStyle = '#FFFFFF';
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                ctx.fillText(label, monPos.x, ly + lh * 0.5);

                node.hitBox = { x: monPos.x - 34 * s, y: ly, w: 68 * s, h: 58 * s };
            },
        });
    }

    // ZONE 01 — Customer Service & AI
    createWorkstationZone({
        id: 'desk-cs-01',
        name: 'ZONE 01 · CS WhatsApp & AI Workstation',
        zone: 'ZONE_01_CS_AI',
        zoneBadge: 'Zone 01 · CS & AI',
        division: 'CS_AI',
        agentId: 'agent-cs-ai',
        gx: 2,
        gy: 7,
        approachGx: 3,
        approachGy: 7,
        carpetColor: 'rgba(16, 185, 129, 0.14)',
        screenColor: '#34D399',
        badgeBg: 'rgba(16, 124, 91, 0.90)',
        description: 'Dual monitor CS WhatsApp AI <1,2m SLA, headset, & live RAG notification.',
        equipmentList: 'Dual Monitor, Headset, WA SLA Indicator',
    });

    // ZONE 02 — Media & Creative
    createWorkstationZone({
        id: 'desk-media-01',
        name: 'ZONE 02 · Media & Creative Studio Desk',
        zone: 'ZONE_02_MEDIA',
        zoneBadge: 'Zone 02 · Media & Konten',
        division: 'MEDIA_CONTENT',
        agentId: 'agent-media',
        gx: 2,
        gy: 3,
        approachGx: 3,
        approachGy: 3,
        carpetColor: 'rgba(59, 130, 246, 0.14)',
        screenColor: '#60A5FA',
        badgeBg: 'rgba(37, 99, 235, 0.90)',
        description: 'Workstation desain poster/carousel, editing Reels HTPC, & kamera produksi.',
        equipmentList: 'Ultrawide Design Monitor, Editing Deck, Camera Rig',
    });

    // ZONE 03 — Workflow & Automation
    createWorkstationZone({
        id: 'desk-workflow-01',
        name: 'ZONE 03 · Workflow & n8n Automation Desk',
        zone: 'ZONE_03_WORKFLOW',
        zoneBadge: 'Zone 03 · Workflow n8n',
        division: 'WORKFLOW_AUTO',
        agentId: 'agent-workflow',
        gx: 5,
        gy: 5,
        approachGx: 5,
        approachGy: 6,
        carpetColor: 'rgba(245, 158, 11, 0.14)',
        screenColor: '#FBBF24',
        badgeBg: 'rgba(180, 83, 9, 0.90)',
        description: 'Workstation integrasi webhook n8n, Flowise RAG, & sinkronisasi CRM.',
        equipmentList: 'Triple Monitor n8n Node Graph, Webhook Bridge',
    });

    // ZONE 04 — Web Development & SEO
    createWorkstationZone({
        id: 'desk-web-01',
        name: 'ZONE 04 · Web Development & SEO Desk',
        zone: 'ZONE_04_WEB_SEO',
        zoneBadge: 'Zone 04 · Web & SEO',
        division: 'WEB_SEO',
        agentId: 'agent-web-seo',
        gx: 7,
        gy: 7,
        approachGx: 7,
        approachGy: 8,
        carpetColor: 'rgba(139, 92, 246, 0.14)',
        screenColor: '#A78BFA',
        badgeBg: 'rgba(109, 40, 217, 0.90)',
        description: 'Workstation pengembangan aplikasi web, landing page, & analitik SEO.',
        equipmentList: 'Coding Monitor, Web Preview Display, SEO Console',
    });

    // ZONE 05 — Management & Project Control (Kanban Whiteboard + Meeting Table)
    registerNode({
        id: 'interactive-kanban-board',
        type: 'interactive-node',
        name: 'ZONE 05 · SPOC Kanban Board & Management Control',
        zone: 'ZONE_05_MANAGEMENT',
        gx: 3,
        gy: 1,
        zIndex: -8,
        interactive: true,
        hoverable: true,
        collision: true,
        approachGx: 3,
        approachGy: 2,
        metadata: {
            division: 'ALL',
            agentId: 'spoc-fitri',
            description: 'Papan kontrol Kanban SPOC Fitri Nur Andriyani & layar status batch bulanan.',
        },
        render: function (node) {
            const s = camera.zoom;
            const board = drawIsoPrism(
                node.gx, node.gy, 10,
                1.5, 0.25, 36,
                '#F8FAFC', '#E2E8F0', '#CBD5E1', '#334155'
            );
            const bp = board.center;
            // Sticky notes on Kanban board
            const colors = ['#FBBF24', '#34D399', '#60A5FA', '#F87171'];
            for (let i = 0; i < 4; i++) {
                ctx.fillStyle = colors[i];
                ctx.fillRect(bp.x - 18 * s + i * 9 * s, bp.y - 6 * s, 6 * s, 6 * s);
            }
            ctx.font = '700 ' + Math.round(9.5 * s) + 'px "Plus Jakarta Sans", sans-serif';
            const lbl = 'Zone 05 · Kanban & SPOC';
            const lw = ctx.measureText(lbl).width + 12 * s;
            ctx.fillStyle = 'rgba(28, 25, 23, 0.90)';
            roundRect(ctx, bp.x - lw * 0.5, bp.y - 30 * s, lw, 15 * s, 7 * s);
            ctx.fill();
            ctx.fillStyle = '#FDE68A';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(lbl, bp.x, bp.y - 22.5 * s);
            node.hitBox = { x: bp.x - 36 * s, y: bp.y - 32 * s, w: 72 * s, h: 48 * s };
        },
    });

    // ------------------------------------------------------------------------
    // REGISTER SHARED FACILITY NODES (Server Rack, Espresso, Water Cooler, Lounge, Plants)
    // ------------------------------------------------------------------------
    // Central Server Rack (n8n + PostgreSQL pgvector)
    registerNode({
        id: 'interactive-server-rack',
        type: 'interactive-node',
        name: 'Self-Hosted AI RAG Server Rack (n8n + pgvector)',
        zone: 'SHARED',
        gx: 6,
        gy: 3,
        zIndex: 0,
        interactive: true,
        hoverable: true,
        collision: true,
        approachGx: 6,
        approachGy: 4,
        metadata: {
            description: 'Server Rack untuk workflow n8n, Flowise AI Copilot, & database PostgreSQL pgvector (Uptime 99.9%).',
        },
        render: function (node, now) {
            const s = camera.zoom;
            const rack = drawIsoPrism(
                node.gx, node.gy, 0,
                0.7, 0.7, 44,
                '#334155', '#1E293B', '#0F172A', '#475569'
            );
            const rp = rack.center;
            // Blinking Server LEDs
            for (let i = 0; i < 4; i++) {
                const blink = Math.sin(now * 0.008 + i * 1.5) > 0;
                ctx.fillStyle = blink ? '#10B981' : '#38BDF8';
                ctx.fillRect(rp.x - 8 * s, rp.y - 12 * s + i * 6 * s, 14 * s, 2.5 * s);
            }
            node.hitBox = { x: rp.x - 22 * s, y: rp.y - 28 * s, w: 44 * s, h: 52 * s };
        },
    });

    // Espresso Machine & Coffee Counter
    registerNode({
        id: 'interactive-espresso',
        type: 'interactive-node',
        name: 'Espresso Machine & Coffee Break Bar',
        zone: 'SHARED',
        gx: 9,
        gy: 3,
        zIndex: 0,
        interactive: true,
        hoverable: true,
        collision: true,
        approachGx: 9,
        approachGy: 4,
        metadata: {
            description: 'Mesin kopi espresso tempat agen merayakan tugas yang selesai (Coffee Break).',
        },
        render: function (node, now) {
            const s = camera.zoom;
            const counter = drawIsoPrism(
                node.gx, node.gy, 0,
                1.1, 0.65, 20,
                '#E7DAC7', '#C8B69E', '#A8947A', '#5C4936'
            );
            // Espresso Machine on top of counter
            drawIsoPrism(
                node.gx + 0.2, node.gy + 0.1, 20,
                0.45, 0.4, 14,
                '#475569', '#334155', '#1E293B', '#0F172A'
            );
            // Rising steam particle
            const steamY = (now * 0.015) % 10;
            ctx.fillStyle = 'rgba(255, 255, 255, 0.55)';
            ctx.beginPath();
            ctx.arc(counter.top.x, counter.top.y - 16 * s - steamY * s, 3 * s, 0, Math.PI * 2);
            ctx.fill();

            node.hitBox = { x: counter.top.x - 28 * s, y: counter.top.y - 26 * s, w: 56 * s, h: 46 * s };
        },
    });

    // Water Cooler Dispenser
    registerNode({
        id: 'interactive-water-cooler',
        type: 'interactive-node',
        name: 'Office Water Cooler Dispenser',
        zone: 'SHARED',
        gx: 7,
        gy: 2,
        zIndex: 0,
        interactive: true,
        hoverable: true,
        collision: true,
        approachGx: 7,
        approachGy: 3,
        metadata: { description: 'Dispenser air minum kantor untuk penyegaran agen.' },
        render: function (node) {
            const s = camera.zoom;
            drawIsoPrism(node.gx, node.gy, 0, 0.45, 0.45, 22, '#F8FAFC', '#E2E8F0', '#CBD5E1', '#64748B');
            const jug = drawIsoPrism(node.gx + 0.05, node.gy + 0.05, 22, 0.35, 0.35, 14, '#7DD3FC', '#38BDF8', '#0284C7', '#0369A1');
            node.hitBox = { x: jug.center.x - 16 * s, y: jug.center.y - 16 * s, w: 32 * s, h: 42 * s };
        },
    });

    // Front Collaboration Lounge Sofa
    registerNode({
        id: 'furniture-lounge-sofa',
        type: 'furniture-node',
        name: 'Discussion & Collaboration Lounge',
        zone: 'SHARED',
        gx: 4,
        gy: 9,
        zIndex: 0,
        interactive: true,
        hoverable: true,
        collision: true,
        approachGx: 5,
        approachGy: 9,
        metadata: { description: 'Area sofa diskusi santai & kolaborasi tim.' },
        render: function (node) {
            const s = camera.zoom;
            const sofa = drawIsoPrism(
                node.gx, node.gy, 0,
                1.3, 0.75, 14,
                '#9A8C98', '#7A6C78', '#5E505C', '#3D343B'
            );
            node.hitBox = { x: sofa.center.x - 32 * s, y: sofa.center.y - 18 * s, w: 64 * s, h: 36 * s };
        },
    });

    // Indoor Potted Plants (decoration-node)
    [
        { id: 'decor-plant-01', gx: 1, gy: 1, name: 'Monstera Office Plant' },
        { id: 'decor-plant-02', gx: 1, gy: 9, name: 'Ficus Corner Plant' },
        { id: 'decor-plant-03', gx: 10, gy: 5, name: 'Palm Indoor Plant' },
        { id: 'decor-plant-04', gx: 9, gy: 9, name: 'Rubber Fig Plant' },
    ].forEach(function (pl) {
        registerNode({
            id: pl.id,
            type: 'decoration-node',
            name: pl.name,
            zone: 'SHARED',
            gx: pl.gx,
            gy: pl.gy,
            zIndex: 0,
            interactive: false,
            hoverable: true,
            collision: true,
            metadata: { description: 'Tanaman hijau dekorasi ruangan kantor.' },
            render: function (node) {
                const s = camera.zoom;
                const pot = drawIsoPrism(node.gx, node.gy, 0, 0.4, 0.4, 12, '#FAF8F5', '#E2D9CB', '#C8B69E', '#7D6349');
                ctx.fillStyle = '#15803D';
                ctx.beginPath();
                ctx.arc(pot.top.x, pot.top.y - 8 * s, 9 * s, 0, Math.PI * 2);
                ctx.fill();
                ctx.fillStyle = '#22C55E';
                ctx.beginPath();
                ctx.arc(pot.top.x - 4 * s, pot.top.y - 11 * s, 6 * s, 0, Math.PI * 2);
                ctx.arc(pot.top.x + 5 * s, pot.top.y - 10 * s, 6 * s, 0, Math.PI * 2);
                ctx.fill();
                node.hitBox = { x: pot.top.x - 14 * s, y: pot.top.y - 18 * s, w: 28 * s, h: 30 * s };
            },
        });
    });

    // ========================================================================
    // 5. PIXEL-ART CHARACTER ENGINE (5 Agents, 10 States, A* Movement)
    // ========================================================================
    const AGENT_CONFIGS = {
        'agent-cs-ai': {
            homeNodeId: 'desk-cs-01',
            gx: 3, gy: 7,
            shirtColor: '#10B981',
            hairColor: '#0F172A',
            skinColor: '#FDE68A',
            accessory: 'headset',
        },
        'agent-media': {
            homeNodeId: 'desk-media-01',
            gx: 3, gy: 3,
            shirtColor: '#3B82F6',
            hairColor: '#92400E',
            skinColor: '#FDE68A',
            accessory: 'hijab',
        },
        'agent-workflow': {
            homeNodeId: 'desk-workflow-01',
            gx: 5, gy: 6,
            shirtColor: '#F59E0B',
            hairColor: '#1E1B4B',
            skinColor: '#FDE68A',
            accessory: 'glasses',
        },
        'agent-web-seo': {
            homeNodeId: 'desk-web-01',
            gx: 7, gy: 8,
            shirtColor: '#8B5CF6',
            hairColor: '#1C1917',
            skinColor: '#FDE68A',
            accessory: 'glasses',
        },
        'spoc-fitri': {
            homeNodeId: 'interactive-kanban-board',
            gx: 3, gy: 2,
            shirtColor: '#D97706',
            hairColor: '#78350F',
            skinColor: '#FDE68A',
            accessory: 'hijab',
        },
    };

    const agentNodes = [];
    (officeData.agents || []).forEach(function (a, idx) {
        const cfg = AGENT_CONFIGS[a.agent_id] || { homeNodeId: 'desk-cs-01', gx: 4, gy: 6, shirtColor: '#3B82F6', hairColor: '#1E293B', accessory: 'none' };
        const isIdle = a.pending_count === 0;
        const startGx = isIdle ? 8 : cfg.gx;
        const startGy = isIdle ? (3 + idx) : cfg.gy;
        const initialAnim = a.approval_count > 0 ? 'waiting' : (a.pending_count > 0 ? 'working' : 'sleeping');

        const agNode = registerNode({
            id: a.agent_id,
            type: 'agent-node',
            name: a.name,
            zone: a.division_code,
            gx: startGx,
            gy: startGy,
            interactive: true,
            clickable: true,
            hoverable: true,
            collision: false,
            animation: initialAnim,
            state: a.pending_count > 0 ? 'WORKING' : 'IDLE',
            metadata: {
                division: a.division_code,
                roleTitle: a.role_title || a.name,
                shirtColor: cfg.shirtColor,
                hairColor: cfg.hairColor,
                accessory: cfg.accessory,
                homeNodeId: cfg.homeNodeId,
                homeGx: cfg.gx,
                homeGy: cfg.gy,
                path: [],
                facing: 'SW',
                walkPhase: idx * 1.3,
                celebrateTimer: 0,
                totalCount: a.total_count || 0,
                doneCount: a.done_count || 0,
                pendingCount: a.pending_count || 0,
                approvalCount: a.approval_count || 0,
                nextTicketId: a.next_ticket_id || null,
                nextTicketNumber: a.next_ticket_number || '',
                nextTicketTitle: a.next_ticket_title || 'Menunggu instruksi baru',
                progressPercent: a.pending_count > 0 ? 68 : 100,
                ctaBox: null,
            },
        });
        agentNodes.push(agNode);
    });

    // Register SPOC Fitri character node
    const spocCfg = AGENT_CONFIGS['spoc-fitri'];
    const totalAll = (officeData.counts && officeData.counts.total) || 0;
    const doneAll = (officeData.counts && officeData.counts.done) || 0;
    const spocNode = registerNode({
        id: 'spoc-fitri',
        type: 'agent-node',
        name: 'Fitri Nur Andriyani (SPOC)',
        zone: 'ZONE_05_MANAGEMENT',
        gx: spocCfg.gx,
        gy: spocCfg.gy,
        interactive: true,
        clickable: true,
        hoverable: true,
        collision: false,
        animation: 'interacting',
        state: 'WORKING',
        metadata: {
            division: 'ALL',
            roleTitle: 'Dedicated SPOC & Project Control Lead',
            shirtColor: spocCfg.shirtColor,
            hairColor: spocCfg.hairColor,
            accessory: spocCfg.accessory,
            homeNodeId: spocCfg.homeNodeId,
            homeGx: spocCfg.gx,
            homeGy: spocCfg.gy,
            path: [],
            facing: 'SE',
            walkPhase: 0,
            celebrateTimer: 0,
            totalCount: totalAll,
            doneCount: doneAll,
            pendingCount: Math.max(0, totalAll - doneAll),
            approvalCount: (officeData.counts && officeData.counts.client_approval) || 0,
            nextTicketId: null,
            nextTicketNumber: 'KANBAN',
            nextTicketTitle: 'Orkestrasi & distribusi seluruh tiket instruksi Owner',
            progressPercent: totalAll > 0 ? Math.round((doneAll / totalAll) * 100) : 100,
            ctaBox: null,
        },
    });
    agentNodes.push(spocNode);

    let selectedAgentId = agentNodes[0] ? agentNodes[0].id : 'agent-cs-ai';
    let hoveredNode = null;
    let highlightedDivision = null;

    // Command an agent to walk along an A* path to (destGx, destGy) and enter targetAnim
    function sendAgentToGrid(agentNode, destGx, destGy, targetAnim, targetStateLabel) {
        if (!agentNode) return;
        const path = computeAStarPath(agentNode.gx, agentNode.gy, destGx, destGy);
        agentNode.metadata.path = path;
        agentNode.metadata.postWalkAnim = targetAnim || (agentNode.metadata.pendingCount > 0 ? 'working' : 'idle');
        if (path.length > 0) {
            agentNode.animation = 'walking';
        } else {
            agentNode.animation = agentNode.metadata.postWalkAnim;
        }
        if (targetStateLabel) {
            agentNode.state = targetStateLabel;
        }
    }

    // Draw a pixel-art character sprite onto any 2D context (used on main canvas AND Inspector Avatar)
    function drawPixelCharacterSprite(targetCtx, agNode, sx, sy, scale, now, includeUiOverlays) {
        const m = agNode.metadata;
        const anim = agNode.animation;
        const isSelected = agNode.id === selectedAgentId;
        const isHovered = (hoveredNode && hoveredNode.id === agNode.id) || (highlightedDivision && m.division === highlightedDivision);

        let bobY = 0;
        let legOffset = 0;
        let armLeftY = 0;
        let armRightY = 0;

        if (anim === 'walking') {
            bobY = Math.abs(Math.sin(now * 0.015 + m.walkPhase)) * -4.5 * scale;
            legOffset = Math.sin(now * 0.02 + m.walkPhase) * 4 * scale;
            armLeftY = -legOffset * 0.6;
            armRightY = legOffset * 0.6;
        } else if (anim === 'working' || anim === 'waiting') {
            bobY = Math.sin(now * 0.008 + m.walkPhase) * 1 * scale;
            armLeftY = Math.sin(now * 0.03 + m.walkPhase) * 2.2 * scale;
            armRightY = -armLeftY;
        } else if (anim === 'celebrating') {
            bobY = Math.abs(Math.sin(now * 0.025)) * -9 * scale;
            armLeftY = -7 * scale;
            armRightY = -7 * scale;
        } else {
            bobY = Math.sin(now * 0.004 + m.walkPhase) * 1.5 * scale;
        }

        // 1. Golden Selection Ring or Hover Glow under feet
        if (includeUiOverlays && (isSelected || isHovered)) {
            targetCtx.save();
            targetCtx.strokeStyle = isSelected ? '#FBBF24' : '#34D399';
            targetCtx.lineWidth = isSelected ? 2.5 : 1.8;
            targetCtx.beginPath();
            targetCtx.ellipse(sx, sy + 11 * scale, 18 * scale, 9 * scale, 0, 0, Math.PI * 2);
            targetCtx.stroke();
            targetCtx.fillStyle = isSelected ? 'rgba(251, 191, 36, 0.22)' : 'rgba(52, 211, 153, 0.16)';
            targetCtx.fill();
            targetCtx.restore();
        }

        // 2. Ground Shadow
        targetCtx.fillStyle = 'rgba(15, 23, 42, 0.40)';
        targetCtx.beginPath();
        targetCtx.ellipse(sx, sy + 10 * scale, 11 * scale, 5.5 * scale, 0, 0, Math.PI * 2);
        targetCtx.fill();

        const cy = sy + bobY;

        // 3. Pixel Legs & Shoes
        targetCtx.fillStyle = '#1E293B';
        targetCtx.fillRect(sx - 5 * scale, cy + 1 * scale + legOffset, 4 * scale, 8 * scale);
        targetCtx.fillRect(sx + 1 * scale, cy + 1 * scale - legOffset, 4 * scale, 8 * scale);
        targetCtx.fillStyle = '#0F172A';
        targetCtx.fillRect(sx - 6 * scale, cy + 8.5 * scale + legOffset, 5 * scale, 2.5 * scale);
        targetCtx.fillRect(sx + 1 * scale, cy + 8.5 * scale - legOffset, 5 * scale, 2.5 * scale);

        // 4. Pixel Torso (Outfit)
        targetCtx.fillStyle = m.shirtColor;
        roundRect(targetCtx, sx - 7.5 * scale, cy - 11 * scale, 15 * scale, 13 * scale, 3 * scale);
        targetCtx.fill();
        targetCtx.strokeStyle = '#0F172A';
        targetCtx.lineWidth = 1.1;
        targetCtx.stroke();

        // Collar / Lanyard ID badge
        targetCtx.fillStyle = '#F8FAFC';
        targetCtx.fillRect(sx - 2 * scale, cy - 10.5 * scale, 4 * scale, 3 * scale);
        targetCtx.fillStyle = '#E2E8F0';
        targetCtx.fillRect(sx - 1.5 * scale, cy - 5 * scale, 3 * scale, 4 * scale);

        // 5. Pixel Arms
        targetCtx.fillStyle = m.shirtColor;
        targetCtx.fillRect(sx - 10.5 * scale, cy - 9 * scale + armLeftY, 3 * scale, 8 * scale);
        targetCtx.fillRect(sx + 7.5 * scale, cy - 9 * scale + armRightY, 3 * scale, 8 * scale);

        // Coffee Mug when in 'coffee' state
        if (anim === 'coffee') {
            targetCtx.fillStyle = '#FEF3C7';
            targetCtx.fillRect(sx + 9.5 * scale, cy - 6 * scale, 4.5 * scale, 5 * scale);
            targetCtx.strokeStyle = '#92400E';
            targetCtx.strokeRect(sx + 9.5 * scale, cy - 6 * scale, 4.5 * scale, 5 * scale);
        }

        // 6. Pixel Head & Hair/Hijab/Glasses/Headset
        targetCtx.fillStyle = m.skinColor || '#FDE68A';
        roundRect(targetCtx, sx - 6.5 * scale, cy - 23 * scale, 13 * scale, 12 * scale, 3 * scale);
        targetCtx.fill();
        targetCtx.strokeStyle = '#0F172A';
        targetCtx.lineWidth = 1.1;
        targetCtx.stroke();

        // Hair or Hijab
        targetCtx.fillStyle = m.hairColor;
        roundRect(targetCtx, sx - 7 * scale, cy - 25 * scale, 14 * scale, 5 * scale, 2 * scale);
        targetCtx.fill();
        if (m.accessory === 'hijab') {
            targetCtx.fillRect(sx - 7.5 * scale, cy - 22 * scale, 2 * scale, 10 * scale);
            targetCtx.fillRect(sx + 5.5 * scale, cy - 22 * scale, 2 * scale, 10 * scale);
        }

        // Blinking Eyes
        const isBlinking = (anim === 'sleeping') || Math.sin(now * 0.0032 + m.walkPhase) > 0.96;
        targetCtx.fillStyle = '#0F172A';
        if (!isBlinking) {
            targetCtx.fillRect(sx - 3.5 * scale, cy - 18 * scale, 2 * scale, 2.5 * scale);
            targetCtx.fillRect(sx + 1.5 * scale, cy - 18 * scale, 2 * scale, 2.5 * scale);
        } else {
            targetCtx.fillRect(sx - 4 * scale, cy - 17 * scale, 2.5 * scale, 1 * scale);
            targetCtx.fillRect(sx + 1.5 * scale, cy - 17 * scale, 2.5 * scale, 1 * scale);
        }

        // Glasses or Headset
        if (m.accessory === 'glasses') {
            targetCtx.strokeStyle = '#1E293B';
            targetCtx.lineWidth = 1;
            targetCtx.strokeRect(sx - 4.5 * scale, cy - 19 * scale, 4 * scale, 3.5 * scale);
            targetCtx.strokeRect(sx + 0.5 * scale, cy - 19 * scale, 4 * scale, 3.5 * scale);
        } else if (m.accessory === 'headset') {
            targetCtx.strokeStyle = '#047857';
            targetCtx.lineWidth = 1.5;
            targetCtx.beginPath();
            targetCtx.arc(sx, cy - 19 * scale, 7.5 * scale, Math.PI, 0);
            targetCtx.stroke();
            targetCtx.fillStyle = '#10B981';
            targetCtx.fillRect(sx - 8.5 * scale, cy - 19 * scale, 2.5 * scale, 4 * scale);
        }

        if (!includeUiOverlays) return;

        // 7. UI Node: Nameplate Pill Below Character
        targetCtx.font = '700 ' + Math.round(10 * scale) + 'px "JetBrains Mono", monospace';
        const tagText = agNode.id + (m.totalCount > 0 ? ' [' + m.doneCount + '/' + m.totalCount + ']' : '');
        const tagW = targetCtx.measureText(tagText).width + 14 * scale;
        const tagH = 16 * scale;
        const tagX = sx - tagW * 0.5;
        const tagY = sy + 14 * scale;

        targetCtx.fillStyle = isSelected ? 'rgba(28, 25, 23, 0.96)' : 'rgba(20, 22, 30, 0.88)';
        roundRect(targetCtx, tagX, tagY, tagW, tagH, 5 * scale);
        targetCtx.fill();
        targetCtx.strokeStyle = isSelected ? '#FBBF24' : 'rgba(255, 232, 196, 0.45)';
        targetCtx.lineWidth = isSelected ? 1.5 : 1;
        targetCtx.stroke();

        targetCtx.fillStyle = m.pendingCount > 0 ? '#FBBF24' : '#34D399';
        targetCtx.beginPath();
        targetCtx.arc(tagX + 6 * scale, tagY + tagH * 0.5, 2.5 * scale, 0, Math.PI * 2);
        targetCtx.fill();

        targetCtx.fillStyle = '#F7EFE2';
        targetCtx.textAlign = 'left';
        targetCtx.textBaseline = 'middle';
        targetCtx.fillText(tagText, tagX + 11 * scale, tagY + tagH * 0.5 + 0.5);

        // 8. UI Node: Action Bubble & Progress Bar Above Head
        m.ctaBox = null;
        if (m.pendingCount > 0 && agNode.id !== 'spoc-fitri') {
            const ctaText = '[KLIK SELESAI] ' + m.nextTicketNumber;
            targetCtx.font = '700 ' + Math.round(10 * scale) + 'px "JetBrains Mono", monospace';
            const bw = targetCtx.measureText(ctaText).width + 16 * scale;
            const bh = 19 * scale;
            const bx = sx - bw * 0.5;
            const by = cy - 46 * scale;

            targetCtx.fillStyle = (isHovered || isSelected) ? '#10B981' : 'rgba(16, 185, 129, 0.92)';
            roundRect(targetCtx, bx, by, bw, bh, 9 * scale);
            targetCtx.fill();
            targetCtx.strokeStyle = '#ECFDF5';
            targetCtx.lineWidth = 1.2;
            targetCtx.stroke();

            targetCtx.fillStyle = '#062E22';
            targetCtx.textAlign = 'center';
            targetCtx.textBaseline = 'middle';
            targetCtx.fillText(ctaText, sx, by + bh * 0.5 + 0.5);

            // Progress bar under bubble
            const pw = 36 * scale;
            const px = sx - pw * 0.5;
            const py = by + bh + 2.5 * scale;
            targetCtx.fillStyle = 'rgba(15, 23, 42, 0.78)';
            targetCtx.fillRect(px, py, pw, 3.5 * scale);
            targetCtx.fillStyle = '#FBBF24';
            targetCtx.fillRect(px, py, pw * (m.progressPercent / 100), 3.5 * scale);

            m.ctaBox = { x: bx, y: by, w: bw, h: bh };
        } else if (agNode.id !== 'spoc-fitri') {
            const idleLabel = anim === 'coffee' ? 'COFFEE BREAK' : (anim === 'meeting' ? 'MEETING' : 'zZZ · STANDBY');
            targetCtx.font = '700 ' + Math.round(9.5 * scale) + 'px "JetBrains Mono", monospace';
            const iw = targetCtx.measureText(idleLabel).width + 12 * scale;
            const ih = 16 * scale;
            const ix = sx - iw * 0.5;
            const iy = cy - 42 * scale;
            targetCtx.fillStyle = 'rgba(15, 23, 42, 0.84)';
            roundRect(targetCtx, ix, iy, iw, ih, 7 * scale);
            targetCtx.fill();
            targetCtx.fillStyle = '#7DD3FC';
            targetCtx.textAlign = 'center';
            targetCtx.textBaseline = 'middle';
            targetCtx.fillText(idleLabel, sx, iy + ih * 0.5);
        }

        agNode.hitBox = { x: sx - 20 * scale, y: cy - 28 * scale, w: 40 * scale, h: 48 * scale };
    }

    // ========================================================================
    // 6. REAL-TIME DATA PACKETS, RIPPLES & CELEBRATION PARTICLES
    // ========================================================================
    const dataPackets = [];
    const floorRipples = [];
    const particles = [];
    const floatingTexts = [];
    let hoveredTile = null;

    function spawnTaskDispatchPacket(targetAgentNode, label) {
        if (!targetAgentNode || !spocNode) return;
        dataPackets.push({
            fromGx: spocNode.gx,
            fromGy: spocNode.gy,
            toNode: targetAgentNode,
            progress: 0,
            color: targetAgentNode.metadata.shirtColor || '#34D399',
            label: label || targetAgentNode.metadata.nextTicketNumber || 'TASK',
            trail: [],
        });
    }

    function spawnCelebrationEffect(gx, gy, text) {
        const pos = isoToScreen(gx, gy, 18);
        for (let i = 0; i < 28; i++) {
            const angle = (Math.PI * 2 * i) / 28;
            const speed = 1.6 + Math.random() * 2.6;
            particles.push({
                x: pos.x,
                y: pos.y,
                vx: Math.cos(angle) * speed,
                vy: Math.sin(angle) * speed - 1.5,
                life: 1.0,
                color: i % 2 === 0 ? '#10B981' : '#FBBF24',
                size: 3 + (i % 3),
            });
        }
        floatingTexts.push({
            x: pos.x,
            y: pos.y - 16,
            text: text || '+1 SELESAI!',
            life: 1.0,
        });
    }

    // Periodic task dispatch animation from SPOC Fitri to active working agents
    setInterval(function () {
        const activeAgents = agentNodes.filter(function (a) {
            return a.id !== 'spoc-fitri' && a.metadata.pendingCount > 0;
        });
        if (activeAgents.length > 0) {
            const target = activeAgents[Math.floor(Math.random() * activeAgents.length)];
            spawnTaskDispatchPacket(target, target.metadata.nextTicketNumber);
        }
    }, 3600);

    // ========================================================================
    // 7. MAIN SCENE RENDER LOOP (Depth-Sorted Isometric Scene Graph)
    // ========================================================================
    let lastTime = performance.now();

    function renderScene(now) {
        const dt = Math.min((now - lastTime) / 1000, 0.1);
        lastTime = now;

        const w = canvas.clientWidth || 900;
        const h = canvas.clientHeight || 500;
        ctx.clearRect(0, 0, w, h);

        // 1. Draw Isometric Room Floor & Walls (Procedural + Sprite Tiles)
        const s = camera.zoom;
        const pTop = isoToScreen(0, 0, 0);
        const pRight = isoToScreen(GRID_SIZE, 0, 0);
        const pBottom = isoToScreen(GRID_SIZE, GRID_SIZE, 0);
        const pLeft = isoToScreen(0, GRID_SIZE, 0);

        // Left & Right Back Walls
        const wallH = 115 * s;
        ctx.fillStyle = '#2B3040';
        ctx.beginPath();
        ctx.moveTo(pLeft.x, pLeft.y);
        ctx.lineTo(pTop.x, pTop.y);
        ctx.lineTo(pTop.x, pTop.y - wallH);
        ctx.lineTo(pLeft.x, pLeft.y - wallH);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = '#F2E8DC';
        ctx.beginPath();
        ctx.moveTo(pTop.x, pTop.y);
        ctx.lineTo(pRight.x, pRight.y);
        ctx.lineTo(pRight.x, pRight.y - wallH);
        ctx.lineTo(pTop.x, pTop.y - wallH);
        ctx.closePath();
        ctx.fill();

        // Warm Wood Parquet Floor Base
        ctx.fillStyle = '#C89B6E';
        ctx.beginPath();
        ctx.moveTo(pTop.x, pTop.y);
        ctx.lineTo(pRight.x, pRight.y);
        ctx.lineTo(pBottom.x, pBottom.y);
        ctx.lineTo(pLeft.x, pLeft.y);
        ctx.closePath();
        ctx.fill();

        // Floor Bevel Edge
        ctx.fillStyle = '#8C6239';
        ctx.beginPath();
        ctx.moveTo(pLeft.x, pLeft.y);
        ctx.lineTo(pBottom.x, pBottom.y);
        ctx.lineTo(pBottom.x, pBottom.y + 8 * s);
        ctx.lineTo(pLeft.x, pLeft.y + 8 * s);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = '#734F2C';
        ctx.beginPath();
        ctx.moveTo(pBottom.x, pBottom.y);
        ctx.lineTo(pRight.x, pRight.y);
        ctx.lineTo(pRight.x, pRight.y + 8 * s);
        ctx.lineTo(pBottom.x, pBottom.y + 8 * s);
        ctx.closePath();
        ctx.fill();

        // Isometric Grid Tile Lines & Walkable Highlight
        for (let gx = 0; gx < GRID_SIZE; gx++) {
            for (let gy = 0; gy < GRID_SIZE; gy++) {
                const t00 = isoToScreen(gx, gy, 0);
                const t10 = isoToScreen(gx + 1, gy, 0);
                const t11 = isoToScreen(gx + 1, gy + 1, 0);
                const t01 = isoToScreen(gx, gy + 1, 0);

                ctx.fillStyle = (gx + gy) % 2 === 0 ? 'rgba(255, 244, 228, 0.12)' : 'rgba(120, 78, 40, 0.08)';
                ctx.beginPath();
                ctx.moveTo(t00.x, t00.y);
                ctx.lineTo(t10.x, t10.y);
                ctx.lineTo(t11.x, t11.y);
                ctx.lineTo(t01.x, t01.y);
                ctx.closePath();
                ctx.fill();
                ctx.strokeStyle = 'rgba(92, 64, 38, 0.16)';
                ctx.lineWidth = 0.8;
                ctx.stroke();
            }
        }

        // Hovered Floor Tile Highlight
        if (hoveredTile && !hoveredNode) {
            const h00 = isoToScreen(hoveredTile.gx, hoveredTile.gy, 0);
            const h10 = isoToScreen(hoveredTile.gx + 1, hoveredTile.gy, 0);
            const h11 = isoToScreen(hoveredTile.gx + 1, hoveredTile.gy + 1, 0);
            const h01 = isoToScreen(hoveredTile.gx, hoveredTile.gy + 1, 0);
            const walkable = isWalkable(hoveredTile.gx, hoveredTile.gy);
            ctx.fillStyle = walkable ? 'rgba(52, 211, 153, 0.28)' : 'rgba(239, 68, 68, 0.25)';
            ctx.beginPath();
            ctx.moveTo(h00.x, h00.y);
            ctx.lineTo(h10.x, h10.y);
            ctx.lineTo(h11.x, h11.y);
            ctx.lineTo(h01.x, h01.y);
            ctx.closePath();
            ctx.fill();
        }

        // 2. Floor Click Target Ripples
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

        // 3. Update Agent Movement along A* Paths & Compute Dynamic Isometric zIndex
        agentNodes.forEach(function (ag) {
            const m = ag.metadata;
            if (m.path && m.path.length > 0) {
                const nextWp = m.path[0];
                const dx = nextWp.gx - ag.gx;
                const dy = nextWp.gy - ag.gy;
                const dist = Math.hypot(dx, dy);
                const step = 2.6 * dt;
                if (dist <= step) {
                    ag.gx = nextWp.gx;
                    ag.gy = nextWp.gy;
                    m.path.shift();
                    if (m.path.length === 0) {
                        ag.animation = m.postWalkAnim || (m.pendingCount > 0 ? 'working' : 'idle');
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
                    // Walk to Espresso Machine after celebrating!
                    const esp = nodeMap['interactive-espresso'];
                    if (esp) sendAgentToGrid(ag, esp.approachGx, esp.approachGy, 'coffee', 'COFFEE BREAK');
                }
            }
        });

        // Compute dynamic isometric depth zIndex for every scene node
        sceneNodes.forEach(function (node) {
            if (node.type === 'room-node' || node.id === 'door-main-entrance') {
                node.depthKey = -100 + (node.gx + node.gy);
            } else if (node.type === 'agent-node') {
                node.depthKey = (node.gx + node.gy) + 0.35;
            } else {
                node.depthKey = (node.gx + node.gy) + 0.5;
            }
        });

        // Sort nodes back-to-front so characters walk behind and in front of furniture naturally
        const sortedNodes = sceneNodes.slice().sort(function (a, b) {
            return a.depthKey - b.depthKey;
        });

        sortedNodes.forEach(function (node) {
            if (node.type === 'agent-node') {
                const pos = isoToScreen(node.gx + 0.5, node.gy + 0.5, 0);
                drawPixelCharacterSprite(ctx, node, pos.x, pos.y, s, now, true);
            } else if (typeof node.render === 'function') {
                node.render(node, now);
            }
        });

        // 4. Connection Line when Hovering a Task Card in Dashboard Dock
        if (highlightedDivision) {
            const targetAg = agentNodes.find(function (a) { return a.metadata.division === highlightedDivision; });
            if (targetAg && spocNode) {
                const p1 = isoToScreen(spocNode.gx + 0.5, spocNode.gy + 0.5, 20);
                const p2 = isoToScreen(targetAg.gx + 0.5, targetAg.gy + 0.5, 20);
                ctx.save();
                ctx.strokeStyle = '#10B981';
                ctx.lineWidth = 2.2;
                ctx.setLineDash([6, 4]);
                ctx.beginPath();
                ctx.moveTo(p1.x, p1.y);
                ctx.quadraticCurveTo((p1.x + p2.x) * 0.5, Math.min(p1.y, p2.y) - 45 * s, p2.x, p2.y);
                ctx.stroke();
                ctx.restore();
            }
        }

        // 5. Render Real-Time Task Dispatch Data Packets
        for (let i = dataPackets.length - 1; i >= 0; i--) {
            const pkt = dataPackets[i];
            pkt.progress += 0.65 * dt;
            if (pkt.progress >= 1) {
                dataPackets.splice(i, 1);
                continue;
            }
            const fromP = isoToScreen(pkt.fromGx + 0.5, pkt.fromGy + 0.5, 22);
            const toP = isoToScreen(pkt.toNode.gx + 0.5, pkt.toNode.gy + 0.5, 22);
            const t = pkt.progress;
            const arc = -48 * s * Math.sin(Math.PI * t);
            const px = fromP.x + (toP.x - fromP.x) * t;
            const py = fromP.y + (toP.y - fromP.y) * t + arc;

            pkt.trail.push({ x: px, y: py });
            if (pkt.trail.length > 8) pkt.trail.shift();

            for (let j = 0; j < pkt.trail.length; j++) {
                const tr = pkt.trail[j];
                ctx.fillStyle = pkt.color;
                ctx.globalAlpha = ((j + 1) / pkt.trail.length) * 0.45;
                ctx.beginPath();
                ctx.arc(tr.x, tr.y, 3 * s, 0, Math.PI * 2);
                ctx.fill();
            }
            ctx.globalAlpha = 1;
            ctx.fillStyle = pkt.color;
            ctx.beginPath();
            ctx.arc(px, py, 5 * s, 0, Math.PI * 2);
            ctx.fill();
            ctx.strokeStyle = '#FFFFFF';
            ctx.lineWidth = 1.5;
            ctx.stroke();
        }

        // 6. Confetti Particles & Floating Text
        for (let i = particles.length - 1; i >= 0; i--) {
            const pt = particles[i];
            pt.x += pt.vx;
            pt.y += pt.vy;
            pt.vy += 0.08;
            pt.life -= 1.2 * dt;
            if (pt.life <= 0) {
                particles.splice(i, 1);
                continue;
            }
            ctx.fillStyle = pt.color;
            ctx.globalAlpha = Math.max(0, pt.life);
            ctx.fillRect(pt.x, pt.y, pt.size, pt.size);
            ctx.globalAlpha = 1;
        }

        for (let i = floatingTexts.length - 1; i >= 0; i--) {
            const ft = floatingTexts[i];
            ft.y -= 35 * dt;
            ft.life -= 0.9 * dt;
            if (ft.life <= 0) {
                floatingTexts.splice(i, 1);
                continue;
            }
            ctx.save();
            ctx.globalAlpha = Math.max(0, ft.life);
            ctx.font = '800 12px "JetBrains Mono", monospace';
            ctx.fillStyle = '#34D399';
            ctx.strokeStyle = '#0F172A';
            ctx.lineWidth = 3;
            ctx.textAlign = 'center';
            ctx.strokeText(ft.text, ft.x, ft.y);
            ctx.fillText(ft.text, ft.x, ft.y);
            ctx.restore();
        }

        // 7. Contextual Node Tooltip on Hover
        if (hoveredNode && hoveredNode.type !== 'agent-node') {
            const hb = hoveredNode.hitBox;
            const tipX = hb.x + hb.w * 0.5;
            const tipY = Math.max(24, hb.y - 10);
            ctx.font = '700 10px "Plus Jakarta Sans", sans-serif';
            const txt = hoveredNode.name;
            const tw = ctx.measureText(txt).width + 16;
            ctx.fillStyle = 'rgba(15, 23, 42, 0.92)';
            roundRect(ctx, tipX - tw * 0.5, tipY - 20, tw, 20, 6);
            ctx.fill();
            ctx.strokeStyle = '#FBBF24';
            ctx.lineWidth = 1;
            ctx.stroke();
            ctx.fillStyle = '#F8FAFC';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(txt, tipX, tipY - 10);
        }

        // 8. Render Selected Agent Pixel Avatar inside Inspector Panel
        if (avatarCtx && avatarCanvas) {
            avatarCtx.clearRect(0, 0, avatarCanvas.width, avatarCanvas.height);
            const selAg = nodeMap[selectedAgentId] || agentNodes[0];
            if (selAg) {
                drawPixelCharacterSprite(avatarCtx, selAg, avatarCanvas.width * 0.5, avatarCanvas.height * 0.72, 1.15, now, false);
            }
        }

        requestAnimationFrame(renderScene);
    }

    // ========================================================================
    // 8. INSPECTOR PANEL & DASHBOARD SYNCHRONIZATION
    // ========================================================================
    function pushOfficeLog(msg) {
        const el = document.getElementById('officeLiveLogText');
        if (el) el.textContent = msg;
    }

    function updateInspectorPanel() {
        const ag = nodeMap[selectedAgentId] || agentNodes[0];
        if (!ag) return;
        const m = ag.metadata;

        const nameEl = document.getElementById('inspectorAgentName');
        const roleEl = document.getElementById('inspectorAgentRole');
        const statusEl = document.getElementById('inspectorAgentStatus');
        const taskTitleEl = document.getElementById('inspectorTaskTitle');
        const statsEl = document.getElementById('inspectorAgentStats');
        const progBarEl = document.getElementById('inspectorProgressBar');
        const completeBtn = document.getElementById('inspectorCompleteBtn');

        if (nameEl) nameEl.textContent = ag.id + ' · ' + ag.name;
        if (roleEl) roleEl.textContent = m.roleTitle;
        if (statsEl) statsEl.textContent = m.doneCount + ' selesai / ' + m.totalCount + ' diberikan (' + m.pendingCount + ' aktif)';
        if (progBarEl) progBarEl.value = m.progressPercent || 0;

        if (m.pendingCount > 0 && m.nextTicketId) {
            if (statusEl) {
                statusEl.textContent = ag.state === 'MEETING' ? 'MEETING' : 'WORKING';
                statusEl.className = 'badge badge-xs border-0 bg-amber-400/20 text-amber-300 font-mono py-2 px-2';
            }
            if (taskTitleEl) taskTitleEl.textContent = '[' + m.nextTicketNumber + '] ' + m.nextTicketTitle;
            if (completeBtn) {
                completeBtn.classList.remove('hidden');
                completeBtn.setAttribute('data-ticket-id', m.nextTicketId);
                completeBtn.setAttribute('data-agent-id', ag.id);
            }
        } else {
            if (statusEl) {
                const stText = ag.animation === 'coffee' ? 'COFFEE BREAK' : (ag.animation === 'meeting' ? 'MEETING' : 'IDLE / COMPLETED');
                statusEl.textContent = stText;
                statusEl.className = 'badge badge-xs border-0 bg-emerald-400/20 text-emerald-300 font-mono py-2 px-2';
            }
            if (taskTitleEl) taskTitleEl.textContent = m.nextTicketTitle;
            if (completeBtn) completeBtn.classList.add('hidden');
        }
    }

    // ========================================================================
    // 9. SINGLE-SOURCE-OF-TRUTH TASK COMPLETION HANDLER (Duplicate-Safe Lock)
    // ========================================================================
    const inFlightTicketIds = new Set();

    function completeTaskById(ticketId, agentId, fallbackFormEl) {
        const numericId = parseInt(ticketId, 10);
        if (!numericId || inFlightTicketIds.has(numericId)) return;

        // Check if already DONE in local source of truth
        const allTickets = officeData.tickets || [];
        const ticketRecord = allTickets.find(function (t) { return t.id === numericId; });
        if (ticketRecord && ticketRecord.status === 'DONE') {
            pushOfficeLog('Tiket ' + ticketRecord.ticket_number + ' sudah berstatus Done.');
            return;
        }

        inFlightTicketIds.add(numericId);
        const csrfInput = document.querySelector('input[name="csrfmiddlewaretoken"]');
        const csrfToken = csrfInput ? csrfInput.value : '';

        fetch('/api/v1/tickets/' + numericId + '/transition/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken,
            },
            body: JSON.stringify({ status: 'DONE' }),
        })
        .then(function (res) {
            if (!res.ok) throw new Error('Gagal mengubah status tiket (HTTP ' + res.status + ')');
            return res.json();
        })
        .then(function (data) {
            inFlightTicketIds.delete(numericId);
            const t = data.ticket || {};
            if (ticketRecord) ticketRecord.status = 'DONE';

            // 1. Update Agent Node State & Trigger Celebration -> Walk to Espresso Machine
            const ag = agentNodes.find(function (a) {
                return a.id === agentId || a.metadata.division === t.division;
            });
            if (ag) {
                const m = ag.metadata;
                m.doneCount += 1;
                m.pendingCount = Math.max(0, m.pendingCount - 1);
                ag.animation = 'celebrating';
                ag.state = 'COMPLETED';
                m.celebrateTimer = 2.2;
                spawnCelebrationEffect(ag.gx, ag.gy, '+1 SELESAI! (' + (t.ticket_number || 'DONE') + ')');

                // Find next pending ticket for this division
                const nextPending = allTickets.find(function (item) {
                    return item.division === m.division && item.status !== 'DONE';
                });
                if (nextPending) {
                    m.nextTicketId = nextPending.id;
                    m.nextTicketNumber = nextPending.ticket_number;
                    m.nextTicketTitle = nextPending.title;
                    m.progressPercent = 65;
                } else {
                    m.nextTicketId = null;
                    m.nextTicketNumber = '';
                    m.nextTicketTitle = 'Semua tugas divisi ini selesai · Coffee Break';
                    m.progressPercent = 100;
                }

                const pillCountEl = document.querySelector('[data-div-pill-count="' + m.division + '"]');
                if (pillCountEl) {
                    pillCountEl.textContent = '(' + m.doneCount + '/' + m.totalCount + ')';
                }
            }

            // 2. Update SPOC Fitri global counters
            if (spocNode && officeData.counts) {
                officeData.counts.done = (officeData.counts.done || 0) + 1;
                const activeNow = Math.max(0, (officeData.counts.total || 0) - officeData.counts.done);
                spocNode.metadata.doneCount = officeData.counts.done;
                spocNode.metadata.pendingCount = activeNow;

                const activeCountEl = document.getElementById('hudActiveTasksCount');
                const doneCountEl = document.getElementById('hudDoneTasksCount');
                const dockSummaryEl = document.getElementById('dockSummarySubtext');
                if (activeCountEl) activeCountEl.textContent = activeNow;
                if (doneCountEl) doneCountEl.textContent = officeData.counts.done;
                if (dockSummaryEl) {
                    dockSummaryEl.textContent = activeNow + ' dikerjakan · ' + officeData.counts.done + ' selesai (klik tombol selesai untuk potong kuota otomatis)';
                }
            }

            // 3. Synchronize Task Card in Dashboard Dock & Ticket Table Row
            const dockCard = document.querySelector('[data-dock-ticket-id="' + numericId + '"]');
            if (dockCard) {
                dockCard.classList.remove('border-sand-300/80', 'bg-white/90');
                dockCard.classList.add('border-sage/30', 'bg-sage-light/40');
                const badgeEl = dockCard.querySelector('.dock-status-badge');
                if (badgeEl) {
                    badgeEl.textContent = 'Done';
                    badgeEl.className = 'dock-status-badge badge badge-sm whitespace-nowrap border-0 font-medium bg-sage-light text-sage';
                }
                const actionWrap = dockCard.querySelector('.dock-action-wrap');
                if (actionWrap) {
                    actionWrap.innerHTML = '<span class="btn btn-xs sm:btn-sm btn-ghost rounded-full text-sage gap-1 px-2.5 font-mono">Done</span>';
                }
            }

            // 4. Synchronize Quota Progress Bars from Backend Response
            if (data.updated_quota) {
                const q = data.updated_quota;
                const pText = document.getElementById('quotaPosterText');
                const pBar = document.getElementById('quotaPosterBar');
                const vText = document.getElementById('quotaVideoText');
                const vBar = document.getElementById('quotaVideoBar');
                const aText = document.getElementById('quotaAutoText');
                const aBar = document.getElementById('quotaAutoBar');
                if (pText) pText.innerHTML = q.poster_remaining + '<span class="text-charcoal-subtle">/' + q.poster_total + '</span>';
                if (pBar) pBar.value = q.poster_remaining_percent;
                if (vText) vText.innerHTML = q.video_remaining + '<span class="text-charcoal-subtle">/' + q.video_total + '</span>';
                if (vBar) vBar.value = q.video_remaining_percent;
                if (aText) aText.innerHTML = q.automation_remaining + '<span class="text-charcoal-subtle">/' + q.automation_total + '</span>';
                if (aBar) aBar.value = q.automation_remaining_percent;
            }

            pushOfficeLog('Tugas [' + (t.ticket_number || numericId) + '] selesai! Agen merayakan & berjalan ke Espresso Machine.');
            updateInspectorPanel();
        })
        .catch(function (err) {
            inFlightTicketIds.delete(numericId);
            pushOfficeLog('Gagal menyelesaikan tiket: ' + err.message);
        });
    }

    // ========================================================================
    // 10. CANVAS POINTER, HOVER, DRAG-PAN & WHEEL-ZOOM EVENTS
    // ========================================================================
    function getPointerPos(evt) {
        const rect = canvas.getBoundingClientRect();
        const clientX = evt.touches ? evt.touches[0].clientX : evt.clientX;
        const clientY = evt.touches ? evt.touches[0].clientY : evt.clientY;
        return { x: clientX - rect.left, y: clientY - rect.top };
    }

    function hitTestSceneNodes(px, py) {
        // 1. Check Agent CTA Bubbles first
        for (let i = agentNodes.length - 1; i >= 0; i--) {
            const ag = agentNodes[i];
            const b = ag.metadata.ctaBox;
            if (b && px >= b.x && px <= b.x + b.w && py >= b.y && py <= b.y + b.h) {
                return { type: 'cta-bubble', node: ag };
            }
        }
        // 2. Check Nodes front-to-back
        const sorted = sceneNodes.slice().sort(function (a, b) { return b.depthKey - a.depthKey; });
        for (let i = 0; i < sorted.length; i++) {
            const n = sorted[i];
            if (!n.hoverable) continue;
            const hb = n.hitBox;
            if (hb && px >= hb.x && px <= hb.x + hb.w && py >= hb.y && py <= hb.y + hb.h) {
                return { type: 'node', node: n };
            }
        }
        return null;
    }

    canvas.addEventListener('mousemove', function (evt) {
        const pos = getPointerPos(evt);
        if (camera.isDragging) {
            const dx = pos.x - camera.dragStartX;
            const dy = pos.y - camera.dragStartY;
            if (Math.hypot(dx, dy) > 4) camera.movedDuringDrag = true;
            camera.panX += dx;
            camera.panY += dy;
            camera.dragStartX = pos.x;
            camera.dragStartY = pos.y;
            return;
        }

        const hit = hitTestSceneNodes(pos.x, pos.y);
        hoveredNode = hit ? hit.node : null;

        const iso = screenToIso(pos.x, pos.y);
        const gx = Math.floor(iso.gx);
        const gy = Math.floor(iso.gy);
        if (gx >= 0 && gx < GRID_SIZE && gy >= 0 && gy < GRID_SIZE) {
            hoveredTile = { gx: gx, gy: gy };
        } else {
            hoveredTile = null;
        }
        canvas.style.cursor = hit ? 'pointer' : 'grab';
    });

    canvas.addEventListener('mousedown', function (evt) {
        const pos = getPointerPos(evt);
        camera.isDragging = true;
        camera.movedDuringDrag = false;
        camera.dragStartX = pos.x;
        camera.dragStartY = pos.y;
        canvas.style.cursor = 'grabbing';
    });

    window.addEventListener('mouseup', function () {
        camera.isDragging = false;
        canvas.style.cursor = hoveredNode ? 'pointer' : 'grab';
    });

    // Mouse wheel zoom toward cursor
    canvas.addEventListener('wheel', function (evt) {
        evt.preventDefault();
        const pos = getPointerPos(evt);
        const prevZoom = camera.zoom;
        const delta = evt.deltaY < 0 ? 0.12 : -0.12;
        const nextZoom = Math.max(0.75, Math.min(1.65, prevZoom + delta));
        if (nextZoom !== prevZoom) {
            const scaleChange = nextZoom / prevZoom;
            const w = canvas.clientWidth || 900;
            const h = canvas.clientHeight || 500;
            const ox = w * 0.50 + camera.panX;
            const oy = h * 0.17 + camera.panY;
            camera.panX -= (pos.x - ox) * (scaleChange - 1);
            camera.panY -= (pos.y - oy) * (scaleChange - 1);
            camera.zoom = nextZoom;
        }
    }, { passive: false });

    canvas.addEventListener('click', function (evt) {
        if (camera.movedDuringDrag) return;
        const pos = getPointerPos(evt);
        const hit = hitTestSceneNodes(pos.x, pos.y);

        // A. Clicked `[KLIK SELESAI]` bubble above an agent
        if (hit && hit.type === 'cta-bubble' && hit.node.metadata.nextTicketId) {
            selectedAgentId = hit.node.id;
            updateInspectorPanel();
            completeTaskById(hit.node.metadata.nextTicketId, hit.node.id, null);
            return;
        }

        // B. Clicked an Agent character node
        if (hit && hit.node.type === 'agent-node') {
            selectedAgentId = hit.node.id;
            updateInspectorPanel();
            window.filterOfficeDivision(hit.node.metadata.division, hit.node.id);
            pushOfficeLog('Agen terpilih: ' + hit.node.id + ' (' + hit.node.name + '). Klik lantai atau objek untuk bergerak.');
            return;
        }

        // C. Clicked an Interactive Furniture / Equipment Node (Workstation, Server, Espresso, Kanban, Water Cooler)
        if (hit && hit.node.interactive) {
            const obj = hit.node;
            if (obj.metadata && obj.metadata.agentId) {
                selectedAgentId = obj.metadata.agentId;
            }
            const selAg = nodeMap[selectedAgentId] || agentNodes[0];
            if (selAg) {
                let targetAnim = 'interacting';
                let targetState = 'INTERACTING';
                if (obj.id === 'interactive-espresso' || obj.id === 'interactive-water-cooler') {
                    targetAnim = 'coffee';
                    targetState = 'COFFEE BREAK';
                } else if (obj.id === 'interactive-kanban-board') {
                    targetAnim = 'meeting';
                    targetState = 'MEETING';
                } else if (obj.id.indexOf('desk-') === 0) {
                    targetAnim = 'working';
                    targetState = 'WORKING';
                }
                sendAgentToGrid(selAg, obj.approachGx, obj.approachGy, targetAnim, targetState);
                floorRipples.push({ gx: obj.approachGx, gy: obj.approachGy, r: 4, alpha: 0.9 });
                pushOfficeLog(selAg.id + ' berinteraksi dengan ' + obj.name + '.');
                updateInspectorPanel();
            }
            return;
        }

        // D. Clicked Floor Tile -> Walk Selected Agent along A* Path avoiding obstacles
        const iso = screenToIso(pos.x, pos.y);
        const gx = Math.floor(iso.gx);
        const gy = Math.floor(iso.gy);
        if (gx >= 1 && gx < GRID_SIZE - 1 && gy >= 1 && gy < GRID_SIZE - 1) {
            const selAg = nodeMap[selectedAgentId] || agentNodes[0];
            if (selAg) {
                const dest = findNearestWalkable(gx, gy);
                sendAgentToGrid(selAg, dest.gx, dest.gy, 'idle', 'IDLE');
                floorRipples.push({ gx: dest.gx, gy: dest.gy, r: 4, alpha: 0.95 });
                pushOfficeLog(selAg.id + ' berjalan menuju tile (' + dest.gx + ', ' + dest.gy + ').');
                updateInspectorPanel();
            }
        }
    });

    // ========================================================================
    // 11. GLOBAL COMMAND HANDLERS (Room Switcher, Quick Actions, Dock Sync)
    // ========================================================================
    window.filterOfficeDivision = function (divCode, agentId) {
        if (agentId && agentId !== 'all' && nodeMap[agentId]) {
            selectedAgentId = agentId;
            updateInspectorPanel();
        }
        document.querySelectorAll('.office-dock-card').forEach(function (card) {
            const cardDiv = card.getAttribute('data-task-division');
            card.style.display = (divCode === 'ALL' || cardDiv === divCode) ? '' : 'none';
        });
        document.querySelectorAll('.office-div-pill').forEach(function (pill) {
            const isMatch = pill.getAttribute('data-div-pill') === divCode;
            pill.classList.toggle('btn-charcoal-luxury', isMatch);
            pill.classList.toggle('bg-white', !isMatch);
        });
    };

    window.switchOfficeRoom = function (roomName, btnEl) {
        document.querySelectorAll('.office-room-btn').forEach(function (b) { b.classList.remove('active'); });
        if (btnEl) btnEl.classList.add('active');

        if (roomName === 'Meeting') {
            const spots = [
                { gx: 2, gy: 2 },
                { gx: 3, gy: 2 },
                { gx: 4, gy: 2 },
                { gx: 4, gy: 3 },
                { gx: 2, gy: 1 },
            ];
            agentNodes.forEach(function (ag, idx) {
                const sp = spots[idx % spots.length];
                sendAgentToGrid(ag, sp.gx, sp.gy, 'meeting', 'MEETING');
            });
            pushOfficeLog('Room Switcher [MEETING]: Seluruh agen berkumpul di depan Kanban Whiteboard bersama SPOC Fitri.');
        } else if (roomName === 'Server') {
            const srvSpots = [
                { gx: 6, gy: 4 },
                { gx: 5, gy: 3 },
                { gx: 7, gy: 4 },
                { gx: 5, gy: 4 },
            ];
            agentNodes.forEach(function (ag, idx) {
                if (ag.id !== 'spoc-fitri') {
                    const sp = srvSpots[idx % srvSpots.length];
                    sendAgentToGrid(ag, sp.gx, sp.gy, 'interacting', 'WORKING');
                }
            });
            pushOfficeLog('Room Switcher [SERVER]: Pemeriksaan sistem n8n & PostgreSQL pgvector di Server Rack Tengah.');
        } else if (roomName === 'Lunch') {
            const breakSpots = [
                { gx: 9, gy: 4 },
                { gx: 8, gy: 4 },
                { gx: 7, gy: 3 },
                { gx: 8, gy: 3 },
                { gx: 9, gy: 5 },
            ];
            agentNodes.forEach(function (ag, idx) {
                const sp = breakSpots[idx % breakSpots.length];
                sendAgentToGrid(ag, sp.gx, sp.gy, 'coffee', 'COFFEE BREAK');
            });
            pushOfficeLog('Room Switcher [LUNCH]: Seluruh agen beristirahat di Espresso Machine & Water Cooler.');
        } else {
            // Office: return all agents to their respective workstation desks
            agentNodes.forEach(function (ag) {
                const m = ag.metadata;
                sendAgentToGrid(ag, m.homeGx, m.homeGy, m.pendingCount > 0 ? 'working' : 'idle', m.pendingCount > 0 ? 'WORKING' : 'IDLE');
            });
            pushOfficeLog('Room Switcher [OFFICE]: Seluruh agen kembali ke workstation divisi masing-masing.');
        }
        updateInspectorPanel();
    };

    window.commandSelectedAgentMove = function (stationKey) {
        const ag = nodeMap[selectedAgentId] || agentNodes[0];
        if (!ag) return;
        const m = ag.metadata;
        if (stationKey === 'HOME') {
            sendAgentToGrid(ag, m.homeGx, m.homeGy, m.pendingCount > 0 ? 'working' : 'idle', 'WORKING');
            pushOfficeLog(ag.id + ' kembali ke workstation divisinya.');
        } else if (stationKey === 'KANBAN') {
            const kb = nodeMap['interactive-kanban-board'];
            if (kb) sendAgentToGrid(ag, kb.approachGx, kb.approachGy, 'meeting', 'MEETING');
            pushOfficeLog(ag.id + ' menuju Kanban Whiteboard.');
        } else if (stationKey === 'WORKFLOW_AUTO') {
            const srv = nodeMap['interactive-server-rack'];
            if (srv) sendAgentToGrid(ag, srv.approachGx, srv.approachGy, 'interacting', 'WORKING');
            pushOfficeLog(ag.id + ' menuju Server Rack n8n & pgvector.');
        } else if (stationKey === 'COFFEE') {
            const esp = nodeMap['interactive-espresso'];
            if (esp) sendAgentToGrid(ag, esp.approachGx, esp.approachGy, 'coffee', 'COFFEE BREAK');
            pushOfficeLog(ag.id + ' menuju Espresso Machine untuk Coffee Break.');
        }
        updateInspectorPanel();
    };

    window.zoomOfficeCanvas = function (delta) {
        if (delta === 0) {
            camera.zoom = 1.0;
            camera.panX = 0;
            camera.panY = 20;
        } else {
            camera.zoom = Math.max(0.75, Math.min(1.65, camera.zoom + delta));
        }
    };

    window.highlightAgentFromDock = function (divCode) {
        highlightedDivision = divCode || null;
        if (divCode) {
            const ag = agentNodes.find(function (a) { return a.metadata.division === divCode; });
            if (ag) {
                floorRipples.push({ gx: ag.gx, gy: ag.gy, r: 4, alpha: 0.85 });
            }
        }
    };

    window.completeTicketViaAjax = function (evt, formEl, ticketId, agentId) {
        if (evt) evt.preventDefault();
        completeTaskById(ticketId, agentId, formEl);
        return false;
    };

    window.completeInspectorActiveTicket = function () {
        const btn = document.getElementById('inspectorCompleteBtn');
        if (!btn) return;
        const tid = parseInt(btn.getAttribute('data-ticket-id'), 10);
        const aid = btn.getAttribute('data-agent-id');
        if (tid) completeTaskById(tid, aid, null);
    };

    updateInspectorPanel();
    requestAnimationFrame(renderScene);
})();
