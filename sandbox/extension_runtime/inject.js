(function() {
    console.log("Injecting Zeus Awareness HUD...");
    const ZEUS_RUNTIME_KEY = '__ZEUS_SLITHER_RUNTIME__';
    const BEHAVIOR_MODE_STORAGE_KEY = 'zeus_behavior_mode';
    const ZEUS_RUNTIME_VERSION = '2026-06-01-recording-v2';
    const ZEUS_RECORDING_PROTOCOL_VERSION = 2;

    if (window[ZEUS_RUNTIME_KEY] && typeof window[ZEUS_RUNTIME_KEY].dispose === 'function') {
        window[ZEUS_RUNTIME_KEY].dispose();
    }

    const runtime = {
        disposed: false,
        intervals: [],
        timeouts: [],
        listeners: [],
        botWs: null,
        dispose() {
            this.disposed = true;
            this.listeners.forEach(({target, type, handler, options}) => {
                target.removeEventListener(type, handler, options);
            });
            this.listeners = [];
            this.intervals.forEach((id) => clearInterval(id));
            this.intervals = [];
            this.timeouts.forEach((id) => clearTimeout(id));
            this.timeouts = [];
            if (this.botWs && this.botWs.readyState !== WebSocket.CLOSED) {
                this.botWs.close();
            }
            this.botWs = null;
        },
    };
    window[ZEUS_RUNTIME_KEY] = runtime;

    function addRuntimeListener(target, type, handler, options) {
        target.addEventListener(type, handler, options);
        runtime.listeners.push({target, type, handler, options});
    }

    function trackInterval(id) {
        runtime.intervals.push(id);
        return id;
    }

    function trackTimeout(id) {
        runtime.timeouts.push(id);
        return id;
    }

    function loadBehaviorMode() {
        try {
            const storedMode = localStorage.getItem(BEHAVIOR_MODE_STORAGE_KEY);
            return storedMode === 'shadow' || storedMode === 'normal' ? storedMode : 'normal';
        } catch (e) {
            return 'normal';
        }
    }

    function finiteNumberOrNull(value) {
        return Number.isFinite(value) ? value : null;
    }

    function wrappedAngleDelta(fromAngle, toAngle) {
        if (!Number.isFinite(fromAngle) || !Number.isFinite(toAngle)) return null;
        let delta = (toAngle - fromAngle + Math.PI) % (Math.PI * 2);
        if (delta < 0) delta += Math.PI * 2;
        return delta - Math.PI;
    }

    function snakeRenderDiagnostics(snake) {
        const logicX = snake ? finiteNumberOrNull(snake.xx) : null;
        const logicY = snake ? finiteNumberOrNull(snake.yy) : null;
        const fx = snake ? finiteNumberOrNull(snake.fx) : null;
        const fy = snake ? finiteNumberOrNull(snake.fy) : null;
        const renderX = logicX !== null && fx !== null ? logicX + fx : null;
        const renderY = logicY !== null && fy !== null ? logicY + fy : null;
        const renderOffsetX = renderX !== null && logicX !== null ? renderX - logicX : null;
        const renderOffsetY = renderY !== null && logicY !== null ? renderY - logicY : null;
        const renderOffsetDistance = renderOffsetX !== null && renderOffsetY !== null
            ? Math.sqrt(renderOffsetX * renderOffsetX + renderOffsetY * renderOffsetY)
            : null;
        const speed = snake ? finiteNumberOrNull(snake.sp) : null;
        const ssp = snake ? finiteNumberOrNull(snake.ssp) : null;
        const fsp = snake ? finiteNumberOrNull(snake.fsp) : null;
        const msp = snake ? finiteNumberOrNull(snake.msp) : null;
        const tsp = snake ? finiteNumberOrNull(snake.tsp) : null;
        const scang = snake ? finiteNumberOrNull(snake.scang) : null;
        const spang = snake ? finiteNumberOrNull(snake.spang) : null;
        const angle = snake ? finiteNumberOrNull(snake.ang) : null;
        const wang = snake ? finiteNumberOrNull(snake.wang) : null;
        const ehang = snake ? finiteNumberOrNull(snake.ehang) : null;
        const wehang = snake ? finiteNumberOrNull(snake.wehang) : null;
        return {
            render_x: renderX,
            render_y: renderY,
            render_offset_x: renderOffsetX,
            render_offset_y: renderOffsetY,
            render_offset_distance: renderOffsetDistance,
            fx: fx,
            fy: fy,
            ehang: ehang,
            wehang: wehang,
            ssp: ssp,
            fsp: fsp,
            msp: msp,
            tsp: tsp,
            scang: scang,
            spang: spang,
            boost_ratio_sp_to_fsp: speed !== null && fsp !== null && fsp > 0 ? speed / fsp : null,
            boost_ratio_tsp_to_fsp: tsp !== null && fsp !== null && fsp > 0 ? tsp / fsp : null,
            speed_band_available: fsp !== null && (msp !== null || ssp !== null),
            turn_physics_available: scang !== null && spang !== null,
            turn_physics_scale_product: scang !== null && spang !== null ? scang * spang : null,
            angle_to_ehang_delta: wrappedAngleDelta(angle, ehang),
            wang_to_wehang_delta: wrappedAngleDelta(wang, wehang),
            ehang_available: ehang !== null,
            wehang_available: wehang !== null,
        };
    }

    function rawSnakeVisibilityDiagnostics() {
        const player = window.slither || null;
        const playerX = player ? finiteNumberOrNull(player.xx) : null;
        const playerY = player ? finiteNumberOrNull(player.yy) : null;
        const playerRender = snakeRenderDiagnostics(player);
        const playerRenderX = finiteNumberOrNull(playerRender.render_x);
        const playerRenderY = finiteNumberOrNull(playerRender.render_y);
        const rawSnakes = Array.isArray(window.slithers) ? window.slithers.filter(s => !!s) : [];
        let rawEnemySnakeCount = 0;
        let rawSnakeWithTrailCount = 0;
        let rawEnemyTrailPointCount = 0;
        let rawEnemyHeadCount = 0;
        let rawEnemyWithRenderPositionCount = 0;
        let rawEnemyWithScaleCount = 0;
        let rawEnemyWithSpeedCount = 0;
        let nearestHeadDistance = null;
        let nearestHeadRenderDistance = null;
        let nearestHeadId = null;
        let nearestBodyDistance = null;
        let nearestBodyRenderDistance = null;
        let nearestBodyId = null;
        let nearestBodyPointCount = null;
        let nearestBodyDistanceSource = null;

        for (let i = 0; i < rawSnakes.length; i++) {
            const s = rawSnakes[i];
            const isEnemy = s !== player;
            const trail = Array.isArray(s.pts) ? s.pts : [];
            if (trail.length > 0) rawSnakeWithTrailCount += 1;
            if (!isEnemy) continue;
            rawEnemySnakeCount += 1;
            rawEnemyTrailPointCount += trail.length;

            const headX = finiteNumberOrNull(s.xx);
            const headY = finiteNumberOrNull(s.yy);
            if (headX !== null && headY !== null) {
                rawEnemyHeadCount += 1;
                if (playerX !== null && playerY !== null) {
                    const dist = Math.hypot(headX - playerX, headY - playerY);
                    if (nearestHeadDistance === null || dist < nearestHeadDistance) {
                        nearestHeadDistance = dist;
                        nearestHeadId = s.id !== undefined ? s.id : null;
                    }
                }
            }

            const render = snakeRenderDiagnostics(s);
            const renderX = finiteNumberOrNull(render.render_x);
            const renderY = finiteNumberOrNull(render.render_y);
            if (renderX !== null && renderY !== null) {
                rawEnemyWithRenderPositionCount += 1;
                if (playerRenderX !== null && playerRenderY !== null) {
                    const dist = Math.hypot(renderX - playerRenderX, renderY - playerRenderY);
                    if (nearestHeadRenderDistance === null || dist < nearestHeadRenderDistance) {
                        nearestHeadRenderDistance = dist;
                    }
                }
            }
            if (finiteNumberOrNull(s.sc) !== null) rawEnemyWithScaleCount += 1;
            if (finiteNumberOrNull(s.sp) !== null) rawEnemyWithSpeedCount += 1;

            for (let j = 0; j < trail.length; j++) {
                const p = trail[j];
                const bodyX = finiteNumberOrNull(p.xx);
                const bodyY = finiteNumberOrNull(p.yy);
                if (bodyX !== null && bodyY !== null && playerX !== null && playerY !== null) {
                    const dist = Math.hypot(bodyX - playerX, bodyY - playerY);
                    if (nearestBodyDistance === null || dist < nearestBodyDistance) {
                        nearestBodyDistance = dist;
                        nearestBodyId = s.id !== undefined ? s.id : null;
                        nearestBodyPointCount = trail.length;
                        nearestBodyDistanceSource = 'logic_trail';
                    }
                }
                const bodyFx = finiteNumberOrNull(p.fx);
                const bodyFy = finiteNumberOrNull(p.fy);
                if (
                    bodyX !== null && bodyY !== null &&
                    bodyFx !== null && bodyFy !== null &&
                    playerRenderX !== null && playerRenderY !== null
                ) {
                    const dist = Math.hypot((bodyX + bodyFx) - playerRenderX, (bodyY + bodyFy) - playerRenderY);
                    if (nearestBodyRenderDistance === null || dist < nearestBodyRenderDistance) {
                        nearestBodyRenderDistance = dist;
                    }
                }
            }
        }

        return {
            browser_raw_snake_count: rawSnakes.length,
            browser_raw_enemy_snake_count: rawEnemySnakeCount,
            browser_raw_snake_with_trail_count: rawSnakeWithTrailCount,
            browser_raw_enemy_trail_point_count: rawEnemyTrailPointCount,
            browser_raw_enemy_head_count: rawEnemyHeadCount,
            browser_raw_enemy_with_render_position_count: rawEnemyWithRenderPositionCount,
            browser_raw_enemy_with_scale_count: rawEnemyWithScaleCount,
            browser_raw_enemy_with_speed_count: rawEnemyWithSpeedCount,
            browser_nearest_raw_enemy_head_distance: nearestHeadDistance,
            browser_nearest_raw_enemy_body_distance: nearestBodyDistance,
            browser_nearest_raw_enemy_id: nearestHeadId,
            browser_nearest_raw_enemy_body_id: nearestBodyId,
            browser_nearest_raw_enemy_body_point_count: nearestBodyPointCount,
            browser_nearest_raw_enemy_body_distance_source: nearestBodyDistanceSource,
            browser_nearest_raw_enemy_head_render_distance: nearestHeadRenderDistance,
            browser_nearest_raw_enemy_body_render_distance: nearestBodyRenderDistance,
        };
    }

    function browserRenderFacts() {
        const gsc = finiteNumberOrNull(window.true_gsc || window.gsc);
        const viewX = finiteNumberOrNull(window.view_xx);
        const viewY = finiteNumberOrNull(window.view_yy);
        const csc = finiteNumberOrNull(window.csc) || 1;
        const renderScale = gsc !== null ? gsc * csc : null;
        const centerX = window.innerWidth / 2;
        const centerY = window.innerHeight / 2;
        const boundsAvailable = renderScale !== null && renderScale > 0 && viewX !== null && viewY !== null;
        return {
            browser_gsc: gsc,
            browser_view_xx: viewX,
            browser_view_yy: viewY,
            browser_view_render_available: boundsAvailable,
            browser_visible_min_x: boundsAvailable ? viewX - centerX / renderScale : null,
            browser_visible_max_x: boundsAvailable ? viewX + centerX / renderScale : null,
            browser_visible_min_y: boundsAvailable ? viewY - centerY / renderScale : null,
            browser_visible_max_y: boundsAvailable ? viewY + centerY / renderScale : null,
        };
    }

    // ==========================================
    // 1. Unlocked Zoom (oef Hook)
    // ==========================================
    let customZoom = 1.0;
    let isManualZoom = false;

    // Slither.io calculates zoom (gsc) and interpolates it every frame in the `oef` function.
    // By wrapping `window.oef`, we can force `gsc` to our custom zoomed value exactly once per engine frame.
    // This totally eliminates rubberbanding, slipping, or mathematical caps!
    let original_oef = null;
    let hookInterval = trackInterval(setInterval(() => {
        if (runtime.disposed) return;
        if (window.oef && !original_oef) {
            original_oef = window.oef;
            window.oef = function() {
                // Force our zoom level right before the engine calculates physics and drawing
                // The user requested absolute manual zoom, so we completely ignore the engine's
                // dynamic scaling based on mass (sct), and exclusively use customZoom.
                if (window.slither && isManualZoom) {
                    window.gsc = customZoom;
                }
                // The engine resets gsc to 1.15 at the very end of the frame to draw its minimap.
                // We MUST save the true rendering gsc so our HUD aligns with the world!
                window.true_gsc = window.gsc;

                original_oef.apply(this, arguments);
            };
            clearInterval(hookInterval);
        }
    }, 100));

    function onWheel(e) {
        if (!isManualZoom) {
            isManualZoom = true;
            customZoom = window.gsc || 0.9;
        }

        // Zoom in = positive delta, Zoom out = negative delta
        customZoom *= (e.deltaY > 0 ? 0.9 : 1.1);

        // Clamp the zoom levels
        if (customZoom < 0.1) customZoom = 0.1;
        if (customZoom > 5.0) customZoom = 5.0;

        e.preventDefault();
    }
    addRuntimeListener(window, 'wheel', onWheel, {passive: false});

    // ==========================================
    // 2. UI Creation
    // ==========================================
    let zeusPanel;
    let decisionHud;
    let isHudActive = true;
    let isBotEnabled = true;
    let isRecordingEnabled = false;
    let currentBehaviorMode = loadBehaviorMode();
    let latestBotDecision = null;
    let lastRecordingPath = null;
    let lastKnownSnake = null;
    let pendingRecordingControl = null;

    function attachDraggable(element, handle) {
        if (!element) return;
        const dragHandle = handle || element;
        let dragging = false;
        let offsetX = 0;
        let offsetY = 0;

        function onPointerMove(e) {
            if (!dragging) return;
            const maxLeft = Math.max(0, window.innerWidth - element.offsetWidth);
            const maxTop = Math.max(0, window.innerHeight - element.offsetHeight);
            const nextLeft = Math.min(Math.max(0, e.clientX - offsetX), maxLeft);
            const nextTop = Math.min(Math.max(0, e.clientY - offsetY), maxTop);
            element.style.left = `${nextLeft}px`;
            element.style.top = `${nextTop}px`;
            element.style.right = 'auto';
            element.style.bottom = 'auto';
        }

        function stopDragging() {
            dragging = false;
            document.removeEventListener('pointermove', onPointerMove);
            document.removeEventListener('pointerup', stopDragging);
            document.removeEventListener('pointercancel', stopDragging);
        }

        dragHandle.addEventListener('pointerdown', (e) => {
            if (e.button !== 0) return;
            dragging = true;
            const rect = element.getBoundingClientRect();
            offsetX = e.clientX - rect.left;
            offsetY = e.clientY - rect.top;
            document.addEventListener('pointermove', onPointerMove);
            document.addEventListener('pointerup', stopDragging);
            document.addEventListener('pointercancel', stopDragging);
            e.preventDefault();
        });
    }

    function decisionHudState(decision) {
        if (!decision || typeof decision !== 'object') {
            return {label: 'SAFE', color: '#44ff44'};
        }

        const strategyMode = typeof decision.strategy_mode === 'string' ? decision.strategy_mode : '';
        const defensiveReason = typeof decision.defensive_reason === 'string' ? decision.defensive_reason : '';
        const gateReason = typeof decision.safety_gate_reason === 'string' ? decision.safety_gate_reason : 'none';
        const overridden = decision.safety_gate_overridden === true || decision.was_overridden === true;
        const activeThreatCount = Number.isFinite(decision.active_threat_count) ? decision.active_threat_count : 0;
        const closingThreatCount = Number.isFinite(decision.closing_threat_count) ? decision.closing_threat_count : 0;

        if (overridden || gateReason === 'projected_collision' || gateReason === 'enemy_head_intercept' || gateReason === 'boundary_too_close' || gateReason === 'tactical_lookahead_collision') {
            return {label: 'OVERRIDE', color: '#ff4d4d'};
        }

        if (
            strategyMode === 'avoid_threat' ||
            strategyMode === 'recover_after_pressure' ||
            defensiveReason === 'Recover after pressure' ||
            activeThreatCount > 0 ||
            closingThreatCount > 0 ||
            gateReason !== 'none'
        ) {
            return {label: 'CAUTION', color: '#ffd84d'};
        }

        return {label: 'SAFE', color: '#44ff44'};
    }

    function createZeusPanel() {
        zeusPanel = document.createElement('div');
        zeusPanel.style.position = 'fixed';
        zeusPanel.style.top = '10px';
        zeusPanel.style.left = '10px';
        zeusPanel.style.backgroundColor = 'rgba(0, 0, 0, 0.8)';
        zeusPanel.style.border = '2px solid #00ffcc';
        zeusPanel.style.padding = '15px';
        zeusPanel.style.color = '#00ffcc';
        zeusPanel.style.fontFamily = 'monospace';
        zeusPanel.style.zIndex = '999999';
        zeusPanel.style.borderRadius = '8px';
        zeusPanel.style.minWidth = '240px';
        zeusPanel.style.userSelect = 'none';

        zeusPanel.innerHTML = `
            <h3 id="zeus-panel-title" style="margin: 0 0 10px 0; border-bottom: 1px solid #00ffcc; padding-bottom: 5px; cursor: move;">
                Zeus Awareness HUD
            </h3>
            <div id="zeus-server-ip" style="margin-bottom: 10px; font-weight: bold; color: #ff00ff;">
                Server IP: Waiting...
            </div>
            <div style="margin-bottom: 10px;">
                <button id="zeus-hud-toggle" style="background: #44ff44; color: black; border: none; border-radius: 4px; padding: 5px 10px; cursor: pointer; width: 100%; margin-bottom: 5px;">
                    Disable HUD Overlays
                </button>
                <button id="zeus-bot-toggle" style="background: #44ff44; color: black; border: none; border-radius: 4px; padding: 5px 10px; cursor: pointer; width: 100%; margin-bottom: 5px;">
                    Bot Control: ON
                </button>
                <button id="zeus-record-toggle" style="background: #444; color: white; border: none; border-radius: 4px; padding: 5px 10px; cursor: pointer; width: 100%; margin-bottom: 5px;">
                    Recording: OFF
                </button>
            </div>
            <div id="zeus-runtime-status" style="font-size: 11px; color: #aaa; margin-bottom: 8px;">
                Bridge: Connecting...
            </div>
            <div id="zeus-behavior-status" style="font-size: 11px; color: #aaa; margin-bottom: 8px;">
                Behavior: NORMAL
            </div>
            <div id="zeus-shadow-status" style="font-size: 11px; color: #aaa; margin-bottom: 8px; line-height: 1.35;">
                Shadow: OFF
            </div>
            <div id="zeus-recording-status" style="font-size: 11px; color: #aaa; margin-bottom: 10px;">
                Session Recording: Idle
            </div>
            <div style="font-size: 11px; color: #aaa;">
                - Scroll wheel: Unlock Camera Zoom<br>
                - Purple Targets: Top 10 Leaderboard
            </div>
        `;
        document.body.appendChild(zeusPanel);

        document.getElementById('zeus-hud-toggle').onclick = (e) => {
            isHudActive = !isHudActive;
            e.target.innerText = isHudActive ? "Disable HUD Overlays" : "Enable HUD Overlays";
            e.target.style.backgroundColor = isHudActive ? "#44ff44" : "#ff4444";
            e.target.style.color = isHudActive ? "black" : "white";
        };
        document.getElementById('zeus-bot-toggle').onclick = () => {
            isBotEnabled = !isBotEnabled;
            if (!isBotEnabled) {
                latestBotDecision = null;
            }
            updateControlStatus();
            updateDecisionHud();
        };
        document.getElementById('zeus-record-toggle').onclick = () => toggleRecording();

        attachDraggable(zeusPanel, document.getElementById('zeus-panel-title'));
        updateControlStatus();
    }

    let controlEventSequence = 0;

    function clientRuntimeMetadata() {
        return {
            name: 'zeus_slither_runtime',
            runtime_version: ZEUS_RUNTIME_VERSION,
            recording_protocol_version: ZEUS_RECORDING_PROTOCOL_VERSION,
        };
    }

    function controlPayload() {
        return {
            bot_enabled: isBotEnabled,
            recording_enabled: isRecordingEnabled,
            behavior_mode: currentBehaviorMode,
        };
    }

    function sendControlState(controlEvent) {
        if (botConnected && botWs && botWs.readyState === WebSocket.OPEN) {
            const message = Object.assign({
                client_runtime: clientRuntimeMetadata(),
                control: controlPayload(),
            }, browserSessionFacts(null));
            if (controlEvent) {
                message.control_event = controlEvent;
                message.control_event_id = ++controlEventSequence;
                message.control_event_timestamp_ms = Date.now();
            }
            botWs.send(JSON.stringify(message));
            return message.control_event_id || null;
        }
        return null;
    }

    function toggleRecording() {
        isRecordingEnabled = !isRecordingEnabled;
        if (!isRecordingEnabled) {
            lastRecordingPath = null;
        }
        const expectedRecordingEnabled = isRecordingEnabled;
        updateControlStatus();
        const controlEventId = sendControlState('manual_recording_toggle');
        pendingRecordingControl = {
            eventId: controlEventId,
            recordingEnabled: expectedRecordingEnabled,
        };
    }

    function isPlayerAlive() {
        return !!(
            window.slither &&
            window.slither.dead !== true &&
            window.slither.alive !== false &&
            window.slither.playing !== false &&
            window.playing !== false &&
            !(typeof window.dead_mtm === 'number' && window.dead_mtm >= 0)
        );
    }

    function elementLooksVisible(element) {
        if (!element) return false;
        const style = window.getComputedStyle ? window.getComputedStyle(element) : element.style;
        const opacity = style && style.opacity !== undefined ? parseFloat(style.opacity) : 1;
        return (
            style.display !== 'none' &&
            style.visibility !== 'hidden' &&
            opacity > 0.05 &&
            element.offsetWidth > 0 &&
            element.offsetHeight > 0
        );
    }

    function browserStartScreenFacts() {
        const login = document.getElementById('login');
        const playHolder = document.getElementById('playh');
        const lastScore = document.getElementById('lastscore');
        const loginVisible = elementLooksVisible(login);
        const playVisible = elementLooksVisible(playHolder);
        const lastScoreVisible = elementLooksVisible(lastScore);
        const playOrLastScoreVisible = playVisible || lastScoreVisible;
        return {
            login_visible: loginVisible,
            play_visible: playVisible,
            lastscore_visible: lastScoreVisible,
            start_screen_visible: loginVisible || playVisible || lastScoreVisible,
            browser_ui_login_visible: loginVisible,
            browser_ui_play_visible: playVisible,
            browser_ui_lastscore_visible: lastScoreVisible,
            browser_ui_start_screen_visible: loginVisible || playVisible || lastScoreVisible,
            browser_ui_play_or_lastscore_visible: playOrLastScoreVisible,
        };
    }

    function browserGameSessionFacts() {
        const player = window.slither || null;
        const slitherRender = player ? snakeRenderDiagnostics(player) : {};
        const slitherSct = player ? finiteNumberOrNull(player.sct) : null;
        const slitherMass = slitherSct === null ? null : slitherSct * 15;
        const gameTime = finiteNumberOrNull(window.gtime);
        const frameTime = finiteNumberOrNull(window.fpsls);
        const lastUpdateTime = finiteNumberOrNull(window.ltm);
        return {
            browser_game_time: gameTime,
            browser_game_frame_time: frameTime,
            browser_game_last_update_time: lastUpdateTime,
            browser_game_connected: typeof window.connected === 'boolean' ? window.connected : null,
            browser_game_socket_ready_state: (
                window.ws && typeof window.ws.readyState === 'number'
            ) ? window.ws.readyState : null,
            browser_game_want_play: typeof window.want_play === 'boolean' ? window.want_play : null,
            browser_game_dead_mtm: finiteNumberOrNull(window.dead_mtm),
            browser_game_dead_mtm_active: typeof window.dead_mtm === 'number' ? window.dead_mtm >= 0 : null,
            browser_slither_exists: !!player,
            browser_slither_id: player && player.id !== undefined ? player.id : null,
            browser_slither_x: player ? finiteNumberOrNull(player.xx) : null,
            browser_slither_y: player ? finiteNumberOrNull(player.yy) : null,
            browser_slither_render_x: player ? slitherRender.render_x : null,
            browser_slither_render_y: player ? slitherRender.render_y : null,
            browser_slither_mass: slitherMass,
            browser_slither_alive_amt: player ? finiteNumberOrNull(player.alive_amt) : null,
            browser_slither_dead_amt: player ? finiteNumberOrNull(player.dead_amt) : null,
            browser_slither_dir: player ? finiteNumberOrNull(player.dir) : null,
            browser_slither_ang: player ? finiteNumberOrNull(player.ang) : null,
            browser_slither_wang: player ? finiteNumberOrNull(player.wang) : null,
            browser_slither_sp: player ? finiteNumberOrNull(player.sp) : null,
            browser_slither_tsp: player ? finiteNumberOrNull(player.tsp) : null,
            browser_slither_ehang: player ? slitherRender.ehang : null,
            browser_slither_wehang: player ? slitherRender.wehang : null,
            game_connected: typeof window.connected === 'boolean' ? window.connected : null,
            game_want_play: typeof window.want_play === 'boolean' ? window.want_play : null,
            game_dead_mtm: finiteNumberOrNull(window.dead_mtm),
            game_dead_mtm_active: typeof window.dead_mtm === 'number' ? window.dead_mtm >= 0 : null,
            game_login_fr: finiteNumberOrNull(window.login_fr),
            game_login_iv: finiteNumberOrNull(window.login_iv),
            game_lb_fr: finiteNumberOrNull(window.lb_fr),
            game_socket_ready_state: (
                window.ws && typeof window.ws.readyState === 'number'
            ) ? window.ws.readyState : null,
            slither_dead_amt: player ? finiteNumberOrNull(player.dead_amt) : null,
            slither_alive_amt: player ? finiteNumberOrNull(player.alive_amt) : null,
        };
    }

    function browserSessionFacts(sessionEventType, sessionStateReason) {
        const player = window.slither || null;
        const startScreen = browserStartScreenFacts();
        const gameSession = browserGameSessionFacts();
        let inferredSessionEventType = sessionEventType;
        if (inferredSessionEventType === undefined || inferredSessionEventType === null) {
            if (gameSession.game_dead_mtm_active === true) {
                inferredSessionEventType = 'death';
            } else if (startScreen.start_screen_visible) {
                inferredSessionEventType = 'start_screen';
            }
        }
        let alive = null;
        if (player && typeof player.alive === 'boolean') {
            alive = player.alive;
        }
        return {
            playing: typeof window.playing === 'boolean'
                ? window.playing
                : (player && typeof player.playing === 'boolean' ? player.playing : null),
            alive: alive,
            dead: player ? player.dead === true : null,
            my_snake_present: !!player,
            my_snake_id: player && player.id !== undefined ? player.id : null,
            session_event_type: inferredSessionEventType === undefined ? null : inferredSessionEventType,
            session_state_reason: sessionStateReason === undefined ? null : sessionStateReason,
            start_screen_visible: startScreen.start_screen_visible,
            login_visible: startScreen.login_visible,
            play_visible: startScreen.play_visible,
            lastscore_visible: startScreen.lastscore_visible,
            browser_ui_login_visible: startScreen.browser_ui_login_visible,
            browser_ui_play_visible: startScreen.browser_ui_play_visible,
            browser_ui_lastscore_visible: startScreen.browser_ui_lastscore_visible,
            browser_ui_start_screen_visible: startScreen.browser_ui_start_screen_visible,
            browser_ui_play_or_lastscore_visible: startScreen.browser_ui_play_or_lastscore_visible,
            browser_game_time: gameSession.browser_game_time,
            browser_game_frame_time: gameSession.browser_game_frame_time,
            browser_game_last_update_time: gameSession.browser_game_last_update_time,
            browser_game_connected: gameSession.browser_game_connected,
            browser_game_socket_ready_state: gameSession.browser_game_socket_ready_state,
            browser_game_want_play: gameSession.browser_game_want_play,
            browser_game_dead_mtm: gameSession.browser_game_dead_mtm,
            browser_game_dead_mtm_active: gameSession.browser_game_dead_mtm_active,
            browser_slither_exists: gameSession.browser_slither_exists,
            browser_slither_id: gameSession.browser_slither_id,
            browser_slither_x: gameSession.browser_slither_x,
            browser_slither_y: gameSession.browser_slither_y,
            browser_slither_render_x: gameSession.browser_slither_render_x,
            browser_slither_render_y: gameSession.browser_slither_render_y,
            browser_slither_mass: gameSession.browser_slither_mass,
            browser_slither_alive_amt: gameSession.browser_slither_alive_amt,
            browser_slither_dead_amt: gameSession.browser_slither_dead_amt,
            browser_slither_dir: gameSession.browser_slither_dir,
            browser_slither_ang: gameSession.browser_slither_ang,
            browser_slither_wang: gameSession.browser_slither_wang,
            browser_slither_sp: gameSession.browser_slither_sp,
            browser_slither_tsp: gameSession.browser_slither_tsp,
            browser_slither_ehang: gameSession.browser_slither_ehang,
            browser_slither_wehang: gameSession.browser_slither_wehang,
            game_connected: gameSession.game_connected,
            game_want_play: gameSession.game_want_play,
            game_dead_mtm: gameSession.game_dead_mtm,
            game_dead_mtm_active: gameSession.game_dead_mtm_active,
            game_login_fr: gameSession.game_login_fr,
            game_login_iv: gameSession.game_login_iv,
            game_lb_fr: gameSession.game_lb_fr,
            game_socket_ready_state: gameSession.game_socket_ready_state,
            slither_dead_amt: gameSession.slither_dead_amt,
            slither_alive_amt: gameSession.slither_alive_amt,
            recording_protocol_version: ZEUS_RECORDING_PROTOCOL_VERSION,
        };
    }

    function toggleBehaviorMode() {
        currentBehaviorMode = currentBehaviorMode === 'shadow' ? 'normal' : 'shadow';
        try {
            localStorage.setItem(BEHAVIOR_MODE_STORAGE_KEY, currentBehaviorMode);
        } catch (e) {
            // Ignore storage failures in private or restricted browser contexts.
        }
        updateControlStatus();
        sendControlState('behavior_mode_toggle');
    }

    function onKeyDown(e) {
        if (e.__zeusRuntimeHandled) return;
        if (e.key === 'F2') {
            if (e.repeat) return;
            e.__zeusRuntimeHandled = true;
            toggleBehaviorMode();
            e.preventDefault();
            e.stopPropagation();
            if (typeof e.stopImmediatePropagation === 'function') e.stopImmediatePropagation();
        }
        if (e.key === 'F3') {
            if (e.repeat) return;
            e.__zeusRuntimeHandled = true;
            toggleRecording();
            e.preventDefault();
            e.stopPropagation();
            if (typeof e.stopImmediatePropagation === 'function') e.stopImmediatePropagation();
        }
    }
    addRuntimeListener(window, 'keydown', onKeyDown, true);
    addRuntimeListener(document, 'keydown', onKeyDown, true);

    function createDecisionHud() {
        decisionHud = document.createElement('div');
        decisionHud.id = 'zeus-decision-hud';
        decisionHud.style.position = 'fixed';
        decisionHud.style.top = '10px';
        decisionHud.style.right = '10px';
        decisionHud.style.display = 'flex';
        decisionHud.style.alignItems = 'center';
        decisionHud.style.gap = '8px';
        decisionHud.style.padding = '6px 10px';
        decisionHud.style.backgroundColor = 'rgba(0, 0, 0, 0.72)';
        decisionHud.style.border = '1px solid rgba(255, 255, 255, 0.18)';
        decisionHud.style.borderRadius = '6px';
        decisionHud.style.color = '#44ff44';
        decisionHud.style.fontFamily = 'Arial, sans-serif';
        decisionHud.style.fontSize = '12px';
        decisionHud.style.fontWeight = '700';
        decisionHud.style.letterSpacing = '0';
        decisionHud.style.pointerEvents = 'auto';
        decisionHud.style.cursor = 'move';
        decisionHud.style.zIndex = '999999';
        decisionHud.style.userSelect = 'none';
        decisionHud.innerHTML = '<span id="zeus-decision-dot" style="width: 8px; height: 8px; border-radius: 999px; background: #44ff44; display: inline-block;"></span><span id="zeus-decision-label">SAFE</span>';
        document.body.appendChild(decisionHud);
        attachDraggable(decisionHud);
    }

    function shadowStatusHtml() {
        if (currentBehaviorMode !== 'shadow') {
            return 'Shadow: OFF';
        }
        const decision = latestBotDecision && typeof latestBotDecision === 'object' ? latestBotDecision : {};
        const targetId = decision.shadow_target_id;
        if (targetId === undefined || targetId === null) {
            return 'Shadow: NO TARGET';
        }
        const offset = Number.isFinite(decision.shadow_distance_error) ? Math.round(decision.shadow_distance_error) : '&mdash;';
        const boost = decision.shadow_target_boosting === true || decision.requested_boost === true ? 'MATCH' : 'HOLD';
        const gate = typeof decision.safety_gate_reason === 'string' ? decision.safety_gate_reason : 'none';
        return `Shadow: TARGET ${targetId}<br>Lock: LOCK<br>Offset: ${offset === '&mdash;' ? offset : `${offset >= 0 ? '+' : ''}${offset}`}<br>Boost: ${boost}<br>Gate: ${gate}`;
    }

    function updateDecisionHud() {
        if (!decisionHud) return;
        const state = decisionHudState(latestBotDecision);
        const label = decisionHud.querySelector('#zeus-decision-label');
        const dot = decisionHud.querySelector('#zeus-decision-dot');
        if (label) label.textContent = state.label;
        if (dot) dot.style.backgroundColor = state.color;
        decisionHud.style.color = state.color;
        decisionHud.style.opacity = isHudActive ? '1' : '0.45';
    }

    function updateControlStatus() {
        const botButton = document.getElementById('zeus-bot-toggle');
        const recordButton = document.getElementById('zeus-record-toggle');
        const runtimeStatus = document.getElementById('zeus-runtime-status');
        const behaviorStatus = document.getElementById('zeus-behavior-status');
        const shadowStatus = document.getElementById('zeus-shadow-status');
        const recordingStatus = document.getElementById('zeus-recording-status');

        if (botButton) {
            botButton.textContent = isBotEnabled ? 'Bot Control: ON' : 'Bot Control: OFF';
            botButton.style.backgroundColor = isBotEnabled ? '#44ff44' : '#666';
            botButton.style.color = isBotEnabled ? 'black' : 'white';
        }
        if (recordButton) {
            recordButton.textContent = isRecordingEnabled ? 'Recording: ON' : 'Recording: OFF';
            recordButton.style.backgroundColor = isRecordingEnabled ? '#ff4444' : '#444';
            recordButton.style.color = 'white';
        }
        if (runtimeStatus) {
            runtimeStatus.textContent = `Bridge: ${botConnected ? 'Connected' : 'Disconnected'} | Bot: ${isBotEnabled ? 'ON' : 'OFF'}`;
            runtimeStatus.style.color = botConnected ? '#9dff9d' : '#aaa';
        }
        if (behaviorStatus) {
            behaviorStatus.textContent = `Behavior: ${currentBehaviorMode === 'shadow' ? 'SHADOW' : 'NORMAL'}`;
            behaviorStatus.style.color = currentBehaviorMode === 'shadow' ? '#ffd84d' : '#aaa';
        }
        if (shadowStatus) {
            shadowStatus.innerHTML = shadowStatusHtml();
            shadowStatus.style.color = currentBehaviorMode === 'shadow' ? '#ffd84d' : '#aaa';
        }
        if (recordingStatus) {
            if (isRecordingEnabled) {
                recordingStatus.textContent = 'Session Recording: Active';
                recordingStatus.style.color = '#ff9d9d';
            } else if (lastRecordingPath) {
                const parts = lastRecordingPath.split(/[/\\\\]/);
                recordingStatus.textContent = `Session Recording: Saved ${parts[parts.length - 1]}`;
                recordingStatus.style.color = '#9dff9d';
            } else {
                recordingStatus.textContent = 'Session Recording: Idle';
                recordingStatus.style.color = '#aaa';
            }
        }
    }

    // ==========================================
    // 3. Leaderboard Parsing
    // ==========================================
    function getTopPlayers() {
        let players = [];
        if (window.lbn && window.lbn.innerText) {
            let lines = window.lbn.innerText.split('\n');
            for(let i=0; i<lines.length; i++) {
                // Remove the "#1" prefix if it gets caught in innerText
                let name = lines[i].replace(/^[0-9#\s]+/, '').trim();
                if (name.length > 0) players.push(name);
            }
        }
        return players;
    }

    // ==========================================
    // 4. Fullscreen Overlay & Radar
    // ==========================================
    let hudCanvas;
    let hudCtx;

    function createHUD() {
        hudCanvas = document.createElement('canvas');
        hudCanvas.style.position = 'absolute';
        hudCanvas.style.top = '0';
        hudCanvas.style.left = '0';
        hudCanvas.style.pointerEvents = 'none';
        hudCanvas.style.zIndex = '999998';
        document.body.appendChild(hudCanvas);
        hudCtx = hudCanvas.getContext('2d');

        function onResize() {
            hudCanvas.width = window.innerWidth;
            hudCanvas.height = window.innerHeight;
        }
        addRuntimeListener(window, 'resize', onResize);
        hudCanvas.width = window.innerWidth;
        hudCanvas.height = window.innerHeight;
    }

    function updateHUD() {
        if (!hudCtx) return;
        hudCtx.clearRect(0, 0, hudCanvas.width, hudCanvas.height);

        // Update Server IP
        if (window.bso && window.bso.ip) {
            let ipElement = document.getElementById('zeus-server-ip');
            if (ipElement) ipElement.innerText = "Server IP: " + window.bso.ip;
        }

        if (!isHudActive || !window.slither) return;

        const player = window.slither;
        const csc = window.csc || 1;
        const screenCenterX = window.innerWidth / 2;
        const screenCenterY = window.innerHeight / 2;
        const gsc = (window.true_gsc || window.gsc) * csc;
        const view_xx = window.view_xx;
        const view_yy = window.view_yy;

        let topPlayers = getTopPlayers();
        let hvtApproaching = false;

        // Draw Snakes
        if (window.slithers) {
            for (let i = 0; i < window.slithers.length; i++) {
                let s = window.slithers[i];
                if (!s || s.dead) continue;

                let isMe = (s === player);
                let sName = s.nk || "Unnamed";
                let isHVT = topPlayers.includes(sName);

                if (isMe) continue; // Don't draw screen overlays for self

                // --- World Overlay (Screen Space) ---
                let sx = (s.xx + (s.fx || 0) - view_xx) * gsc + screenCenterX;
                let sy = (s.yy + (s.fy || 0) - view_yy) * gsc + screenCenterY;

                // Only draw text/overlays if snake head is on-screen
                if (sx > -100 && sx < window.innerWidth + 100 && sy > -100 && sy < window.innerHeight + 100) {

                    // High-Value Target Reticle and Trajectory
                    if (isHVT) {
                        hvtApproaching = true;

                        // Reticle
                        hudCtx.beginPath();
                        hudCtx.arc(sx, sy, 45 * gsc, 0, Math.PI * 2);
                        hudCtx.strokeStyle = 'rgba(255, 0, 255, 0.8)';
                        hudCtx.lineWidth = 3;
                        hudCtx.setLineDash([10, 5]);
                        hudCtx.stroke();
                        hudCtx.setLineDash([]);

                        // Trajectory Cone (2 second prediction)
                        let speed = s.sp || 5.79;
                        let tx = s.xx + Math.cos(s.ang) * speed * 60; // 60 frames = 2 seconds
                        let ty = s.yy + Math.sin(s.ang) * speed * 60;
                        let sx2 = (tx - view_xx) * gsc + screenCenterX;
                        let sy2 = (ty - view_yy) * gsc + screenCenterY;

                        hudCtx.beginPath();
                        hudCtx.moveTo(sx, sy);
                        hudCtx.lineTo(sx2 - Math.cos(s.ang - 0.2) * 20, sy2 - Math.sin(s.ang - 0.2) * 20);
                        hudCtx.lineTo(sx2 - Math.cos(s.ang + 0.2) * 20, sy2 - Math.sin(s.ang + 0.2) * 20);
                        hudCtx.closePath();
                        hudCtx.fillStyle = 'rgba(255, 0, 255, 0.2)';
                        hudCtx.fill();
                    }
                }

                // 2 & 3. Tactical Mass Display & Proximity Warning System
                let danger = false;
                if (s.pts) {
                    for (let j = 0; j < s.pts.length; j += 3) { // Sample every 3rd point for performance
                        let p = s.pts[j];
                        if (p && !p.dying) {
                            let dx = player.xx - p.xx;
                            let dy = player.yy - p.yy;
                            let dist = Math.sqrt(dx*dx + dy*dy);

                            // Threat threshold based on player size and their speed
                            if (dist < 400) {
                                danger = true;
                                let px = (p.xx + (p.fx || 0) - view_xx) * gsc + screenCenterX;
                                let py = (p.yy + (p.fy || 0) - view_yy) * gsc + screenCenterY;

                                // Draw Threat Tether
                                hudCtx.beginPath();
                                hudCtx.moveTo(screenCenterX, screenCenterY); // Player center
                                hudCtx.lineTo(px, py);
                                hudCtx.strokeStyle = 'rgba(255, 0, 0, 0.6)';
                                hudCtx.lineWidth = 2;
                                hudCtx.setLineDash([5, 5]);
                                hudCtx.stroke();
                                hudCtx.setLineDash([]);
                            }
                        }
                    }
                }

                // Draw FOV Ring (Red if dangerous)
                if (sx > -100 && sx < window.innerWidth + 100 && sy > -100 && sy < window.innerHeight + 100) {
                    let their_dgsc = 0.64285 + 0.514285714 / Math.max(1, ((s.sct || 0) + 16) / 36);
                    let base_fov_radius = 800 / their_dgsc;

                    hudCtx.beginPath();
                    hudCtx.arc(sx, sy, base_fov_radius * gsc, 0, Math.PI * 2);
                    if (danger) {
                        hudCtx.strokeStyle = 'rgba(255, 0, 0, 0.9)';
                        hudCtx.lineWidth = 3;
                    } else {
                        hudCtx.strokeStyle = isHVT ? 'rgba(255, 0, 255, 0.4)' : 'rgba(255, 255, 255, 0.2)';
                        hudCtx.lineWidth = 1;
                    }
                    hudCtx.stroke();

                    // Tactical Mass Display
                    if (window.fpsls && window.fmlts && s.sct !== undefined) {
                        let mass = Math.floor(15 * (window.fpsls[s.sct] + s.fam / window.fmlts[s.sct] - 1) - 5);
                        if (mass > 0) {
                            hudCtx.font = "bold 14px Arial";
                            hudCtx.fillStyle = isHVT ? '#FF00FF' : (danger ? '#FF0000' : '#FFFFFF');
                            hudCtx.textAlign = 'center';
                            hudCtx.fillText(`Mass: ${mass}`, sx, sy - 30);
                        }
                    }
                }
            }
        }

        // 1. Titan Tracker (High-Value Food Beacons)
        if (window.foods && window.foods_c) {
            for (let i = 0; i < window.foods_c; i++) {
                let f = window.foods[i];
                if (f && f.sz > 30) { // Only track massive food drops
                    let fx = (f.xx - view_xx) * gsc + screenCenterX;
                    let fy = (f.yy - view_yy) * gsc + screenCenterY;

                    // If food is on screen, draw a beacon over it
                    if (fx > -50 && fx < window.innerWidth + 50 && fy > -50 && fy < window.innerHeight + 50) {
                        hudCtx.beginPath();
                        hudCtx.arc(fx, fy, f.sz * gsc * 1.5, 0, Math.PI * 2);
                        hudCtx.strokeStyle = 'rgba(0, 255, 0, 0.8)';
                        hudCtx.lineWidth = 2;
                        hudCtx.stroke();

                        hudCtx.beginPath();
                        hudCtx.arc(fx, fy, f.sz * gsc * 0.5, 0, Math.PI * 2);
                        hudCtx.fillStyle = 'rgba(0, 255, 0, 0.3)';
                        hudCtx.fill();
                    } else {
                        // If food is off screen, draw an arrow at the edge pointing to it
                        let dx = fx - screenCenterX;
                        let dy = fy - screenCenterY;
                        let dist = Math.sqrt(dx*dx + dy*dy);
                        let nx = dx / dist;
                        let ny = dy / dist;

                        // Push arrow inside the screen edge
                        let edgeDist = Math.min(window.innerWidth / 2 - 50, window.innerHeight / 2 - 50);
                        let ax = screenCenterX + nx * edgeDist;
                        let ay = screenCenterY + ny * edgeDist;

                        // Draw green arrow
                        hudCtx.beginPath();
                        hudCtx.moveTo(ax, ay);
                        hudCtx.lineTo(ax - nx * 15 - ny * 10, ay - ny * 15 + nx * 10);
                        hudCtx.lineTo(ax - nx * 15 + ny * 10, ay - ny * 15 - nx * 10);
                        hudCtx.closePath();
                        hudCtx.fillStyle = 'rgba(0, 255, 0, 0.8)';
                        hudCtx.fill();
                    }
                }
            }
        }

        // --- Screen-Edge Threat Warning ---
        if (hvtApproaching) {
            hudCtx.strokeStyle = 'rgba(255, 0, 255, 0.4)';
            hudCtx.lineWidth = 15;
            hudCtx.strokeRect(0, 0, hudCanvas.width, hudCanvas.height);
        }
    }

    // ==========================================
    // 5. Startup Hook
    // ==========================================
    trackTimeout(setTimeout(() => {
        if (runtime.disposed) return;
        try {
            createZeusPanel();
            createHUD();
            createDecisionHud();
            console.log("Zeus Awareness HUD initialized.");

            // Render loop at ~30 FPS
            trackInterval(setInterval(() => {
                if (runtime.disposed) return;
                updateHUD();
                updateDecisionHud();
                if (typeof sendBotData === 'function') sendBotData();
            }, 30));
        } catch(e) {
            console.error("Failed to initialize Zeus panel:", e);
        }
    }, 1500));

    // ==========================================
    // 6. Bot Bridge Connection
    // ==========================================
    let botWs = null;
    let botConnected = false;

    function connectBot() {
        if (runtime.disposed) return;
        botWs = new WebSocket('ws://localhost:8765');
        runtime.botWs = botWs;
        botWs.onopen = () => {
            if (runtime.disposed || runtime.botWs !== botWs) return;
            console.log("Connected to Live Bot AI!");
            botConnected = true;
            let ipElement = document.getElementById('zeus-server-ip');
            if (ipElement) ipElement.innerText += " [BOT ACTIVE]";
            updateControlStatus();
            sendControlState('connect');
        };
        botWs.onclose = () => {
            if (runtime.disposed || runtime.botWs !== botWs) return;
            botConnected = false;
            latestBotDecision = null;
            updateControlStatus();
            trackTimeout(setTimeout(connectBot, 2000));
        };
        botWs.onmessage = (msg) => {
            if (runtime.disposed || runtime.botWs !== botWs) return;
            let data = JSON.parse(msg.data);
            latestBotDecision = (data && typeof data.decision === 'object') ? data.decision : null;
            if (typeof data.recording_enabled === 'boolean') {
                if (pendingRecordingControl) {
                    const eventMatches = (
                        pendingRecordingControl.eventId !== null &&
                        data.control_event_id === pendingRecordingControl.eventId
                    );
                    const stateMatches = data.recording_enabled === pendingRecordingControl.recordingEnabled;
                    if (eventMatches || stateMatches) {
                        isRecordingEnabled = data.recording_enabled;
                        pendingRecordingControl = null;
                    }
                } else {
                    isRecordingEnabled = data.recording_enabled;
                }
            }
            if (typeof data.recording_path === 'string') {
                lastRecordingPath = data.recording_path;
            }
            if (data.behavior_mode === 'shadow' || data.behavior_mode === 'normal') {
                currentBehaviorMode = data.behavior_mode;
            }
            if (typeof data.recording_error === 'string') {
                lastRecordingPath = data.recording_error;
            }
            if (data.target_x !== undefined && data.target_y !== undefined && window.slither && isBotEnabled) {
                // Override mouse controls for the engine
                window.xm = data.target_x - window.slither.xx;
                window.ym = data.target_y - window.slither.yy;

                // Force boost if requested
                if (data.boost) {
                    window.setAcceleration(1);
                } else {
                    window.setAcceleration(0);
                }
            }
            updateControlStatus();
            updateDecisionHud();
        };
    }

    function sendBotData() {
        if (runtime.disposed || !botConnected || !botWs || botWs.readyState !== WebSocket.OPEN) return;

        const shouldStreamState = isBotEnabled || isRecordingEnabled;
        if (!isPlayerAlive()) {
            if (shouldStreamState && isRecordingEnabled && lastKnownSnake) {
                const deathFacts = Object.assign(browserSessionFacts('death', 'player_not_alive'), {
                    alive: false,
                    dead: true,
                    my_snake_present: false,
                    my_snake_id: lastKnownSnake.id,
                });
                botWs.send(JSON.stringify(Object.assign({
                    client_runtime: clientRuntimeMetadata(),
                    my_snake: null,
                    snakes: [],
                    foods: [],
                    map_radius: window.grd || 40000,
                    control: controlPayload(),
                    session_event: {
                        type: 'death',
                        snake_id: lastKnownSnake.id,
                        mass: lastKnownSnake.mass,
                        runtime_version: ZEUS_RUNTIME_VERSION,
                        recording_protocol_version: ZEUS_RECORDING_PROTOCOL_VERSION,
                    },
                }, deathFacts)));
                lastKnownSnake = null;
                updateControlStatus();
            }
            return;
        }

        lastKnownSnake = {
            id: window.slither.id,
            mass: window.slither.sct ? window.slither.sct * 15 : 15,
        };
        if (!shouldStreamState) return;

        let state = Object.assign({
            client_runtime: clientRuntimeMetadata(),
            my_snake: Object.assign({
                id: window.slither.id,
                x: window.slither.xx,
                y: window.slither.yy,
                angle: window.slither.ang,
                wang: window.slither.wang,
                speed: window.slither.sp,
                sc: finiteNumberOrNull(window.slither.sc),
                sct: finiteNumberOrNull(window.slither.sct),
                fam: finiteNumberOrNull(window.slither.fam),
                dead: window.slither.dead === true,
                alive: typeof window.slither.alive === 'boolean' ? window.slither.alive : null,
                playing: typeof window.playing === 'boolean' ? window.playing : null,
                control_x: window.xm,
                control_y: window.ym,
                control_heading: Math.atan2(window.ym || 0, window.xm || 0),
                inferred_boosting: !!(window.slither.sp && window.slither.sp > 6.5),
                mass: window.slither.sct ? window.slither.sct * 15 : 15,
            }, snakeRenderDiagnostics(window.slither), {
                trail: window.slither.pts ? window.slither.pts.map(p => ({x: p.xx, y: p.yy})) : []
            }),
            snakes: [],
            foods: [],
            map_radius: window.grd || 40000,
            control: controlPayload()
        }, browserSessionFacts(null), browserRenderFacts(), rawSnakeVisibilityDiagnostics());

        if (window.slithers) {
            for (let i=0; i<window.slithers.length; i++) {
                let s = window.slithers[i];
                if (!s || s === window.slither) continue;
                state.snakes.push(Object.assign({
                    id: s.id,
                    x: s.xx,
                    y: s.yy,
                    angle: s.ang,
                    wang: s.wang,
                    speed: s.sp,
                    sc: finiteNumberOrNull(s.sc),
                    sct: finiteNumberOrNull(s.sct),
                    fam: finiteNumberOrNull(s.fam),
                    mass: s.sct ? s.sct * 15 : 15,
                    dead: s.dead,
                }, snakeRenderDiagnostics(s), {
                    trail: s.pts ? s.pts.map(p => ({x: p.xx, y: p.yy})) : []
                }));
            }
        }

        // foods and preys
        if (window.foods) {
            for(let i=0; i<window.foods_c; i++) {
                let f = window.foods[i];
                if (f) state.foods.push({x: f.xx, y: f.yy, value: f.sz, source_type: 'food'});
            }
        }

        if (window.preys) {
            for(let i=0; i<window.preys.length; i++) {
                let p = window.preys[i];
                if (p) {
                    state.foods.push({
                        x: p.xx,
                        y: p.yy,
                        value: p.sz || 5,
                        ang: finiteNumberOrNull(p.ang),
                        wang: finiteNumberOrNull(p.wang),
                        speed: finiteNumberOrNull(p.sp),
                        source_type: 'prey',
                        is_prey: true
                    });
                }
            }
        }

        botWs.send(JSON.stringify(state));
    }

    // Attempt connection immediately
    connectBot();

})();
