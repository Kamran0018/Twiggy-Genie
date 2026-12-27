(() => {
    const ORDER_STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'];

    function setConnectionBadge(el, state, text) {
        if (!el) return;
        el.className = `live-pill live-${state}`;
        el.textContent = text;
    }

    function formatCountdown(seconds) {
        const s = Math.max(0, Math.floor(seconds));
        const mins = Math.floor(s / 60);
        const rem = s % 60;
        return mins > 0 ? `${mins}m ${String(rem).padStart(2, '0')}s` : `${rem}s`;
    }

    function initSingleOrderTracking(root) {
        const orderId = root.dataset.orderId;
        const streamUrl = `/api/orders/${encodeURIComponent(orderId)}/stream`;
        const connBadge = document.getElementById('live-conn-badge');
        const statusBadge = document.getElementById('order-status-badge');
        const etaCountdown = document.getElementById('eta-countdown');
        const timelineList = document.getElementById('status-timeline');
        const cancelForm = document.getElementById('cancel-order-form');
        const progressBar = document.getElementById('stepper-progress');

        let etaTargetMs = root.dataset.etaTarget ? Date.parse(root.dataset.etaTarget) : null;
        if ((!etaTargetMs || Number.isNaN(etaTargetMs)) && root.dataset.createdAt && root.dataset.etaMinutes) {
            const cMs = Date.parse(root.dataset.createdAt);
            const eMin = Number(root.dataset.etaMinutes);
            if (!Number.isNaN(cMs) && Number.isFinite(eMin)) {
                etaTargetMs = cMs + eMin * 60 * 1000;
            }
        }
        let currentStatus = root.dataset.status || 'PLACED';
        let isTerminal = currentStatus === 'DELIVERED' || currentStatus === 'CANCELLED';
        let source = null;
        let countdownTimer = null;

        function updateStepper(status) {
            const idx = ORDER_STEPS.indexOf(status);
            root.querySelectorAll('.step[data-step]').forEach((stepEl) => {
                const sIdx = ORDER_STEPS.indexOf(stepEl.dataset.step);
                stepEl.classList.remove('active', 'completed', 'current');
                if (idx >= 0 && sIdx < idx) {
                    stepEl.classList.add('active', 'completed');
                } else if (idx >= 0 && sIdx === idx) {
                    stepEl.classList.add('active', status === 'DELIVERED' ? 'completed' : 'current');
                }
            });
            if (progressBar) {
                const pct = idx < 0 ? 0 : Math.round((idx / (ORDER_STEPS.length - 1)) * 100);
                progressBar.style.width = `${pct}%`;
            }
        }

        function updateStatusBadge(status) {
            if (!statusBadge) return;
            statusBadge.textContent = status;
            statusBadge.className = 'badge';
            if (status === 'DELIVERED') statusBadge.classList.add('badge-open');
            else if (status === 'CANCELLED') statusBadge.classList.add('badge-closed');
        }

        function updateTimeline(history) {
            if (!timelineList || !Array.isArray(history)) return;
            timelineList.innerHTML = '';
            history.forEach((ev) => {
                const li = document.createElement('li');
                li.className = 'timeline-item';
                const st = document.createElement('strong');
                st.textContent = ev.status || '';
                const msg = document.createElement('span');
                msg.textContent = ` — ${ev.message || ''}`;
                const at = document.createElement('small');
                at.className = 'meta';
                at.textContent = ev.at ? ` (${new Date(ev.at).toLocaleTimeString()})` : '';
                li.appendChild(st);
                li.appendChild(msg);
                li.appendChild(at);
                timelineList.appendChild(li);
            });
        }

        function tickCountdown() {
            if (!etaCountdown) return;
            if (currentStatus === 'DELIVERED') {
                etaCountdown.textContent = 'Delivered';
                return;
            }
            if (currentStatus === 'CANCELLED') {
                etaCountdown.textContent = 'Cancelled';
                return;
            }
            if (!etaTargetMs || Number.isNaN(etaTargetMs)) {
                etaCountdown.textContent = 'Calculating...';
                return;
            }
            const remaining = Math.floor((etaTargetMs - Date.now()) / 1000);
            etaCountdown.textContent = remaining > 0 ? `${formatCountdown(remaining)} left` : 'Arriving shortly';
        }

        function applyOrder(data) {
            currentStatus = data.status || currentStatus;
            isTerminal = Boolean(data.is_terminal) || currentStatus === 'DELIVERED' || currentStatus === 'CANCELLED';
            if (data.eta_target_at) {
                etaTargetMs = Date.parse(data.eta_target_at);
            } else if (data.remaining_seconds != null && !isTerminal) {
                etaTargetMs = Date.now() + Number(data.remaining_seconds) * 1000;
            }
            updateStatusBadge(currentStatus);
            updateStepper(currentStatus);
            updateTimeline(data.status_history || []);
            if (cancelForm) {
                cancelForm.classList.toggle('hidden', !data.can_cancel);
            }
            tickCountdown();
            if (isTerminal) {
                setConnectionBadge(
                    connBadge,
                    currentStatus === 'DELIVERED' ? 'done' : 'offline',
                    currentStatus === 'DELIVERED' ? 'Completed' : 'Cancelled',
                );
                if (source) {
                    source.close();
                    source = null;
                }
                if (countdownTimer) {
                    clearInterval(countdownTimer);
                    countdownTimer = null;
                }
            }
        }

        updateStepper(currentStatus);
        tickCountdown();

        if (!isTerminal) {
            countdownTimer = setInterval(tickCountdown, 1000);
            if ('EventSource' in window) {
                source = new EventSource(streamUrl);
                source.onopen = () => setConnectionBadge(connBadge, 'connected', 'Live');
                source.addEventListener('status', (e) => {
                    try {
                        applyOrder(JSON.parse(e.data));
                    } catch {
                        // Ignore malformed frames
                    }
                });
                source.addEventListener('complete', () => {
                    if (source) {
                        source.close();
                        source = null;
                    }
                });
                source.addEventListener('error', () => {
                    if (!isTerminal) {
                        setConnectionBadge(connBadge, 'reconnecting', 'Reconnecting...');
                    }
                });
            } else {
                setConnectionBadge(connBadge, 'offline', 'Live stream unsupported');
            }
        } else {
            setConnectionBadge(
                connBadge,
                currentStatus === 'DELIVERED' ? 'done' : 'offline',
                currentStatus === 'DELIVERED' ? 'Completed' : 'Cancelled',
            );
        }

        window.addEventListener('beforeunload', () => {
            if (source) source.close();
            if (countdownTimer) clearInterval(countdownTimer);
        });
    }

    function initMultiOrderTracking(root) {
        const connBadge = document.getElementById('orders-live-badge');
        if (!('EventSource' in window)) {
            setConnectionBadge(connBadge, 'offline', 'Refresh for updates');
            return;
        }
        const source = new EventSource('/api/orders/stream');
        source.onopen = () => setConnectionBadge(connBadge, 'connected', 'Live');
        source.addEventListener('orders', (e) => {
            try {
                const payload = JSON.parse(e.data);
                (payload.orders || []).forEach((order) => {
                    const row = root.querySelector(`[data-order-row="${order.order_id}"]`);
                    if (!row) return;
                    const badge = row.querySelector('[data-order-status]');
                    if (badge) {
                        badge.textContent = order.status;
                        badge.className = 'badge';
                        if (order.status === 'DELIVERED') badge.classList.add('badge-open');
                        else if (order.status === 'CANCELLED') badge.classList.add('badge-closed');
                    }
                });
            } catch {
                // Ignore malformed frames
            }
        });
        source.addEventListener('complete', () => {
            setConnectionBadge(connBadge, 'done', 'All complete');
            source.close();
        });
        source.addEventListener('error', () => {
            setConnectionBadge(connBadge, 'reconnecting', 'Reconnecting...');
        });
        window.addEventListener('beforeunload', () => source.close());
    }

    const detailRoot = document.getElementById('live-order-tracker');
    if (detailRoot) initSingleOrderTracking(detailRoot);
    const listRoot = document.getElementById('live-orders-list');
    if (listRoot) initMultiOrderTracking(listRoot);
})();
