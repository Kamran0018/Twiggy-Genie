(() => {
    function getCookie(name) {
        const value = `; ${document.cookie}`;
        const parts = value.split(`; ${name}=`);
        if (parts.length === 2) return parts.pop().split(';').shift();
        return '';
    }

    const csrftoken = getCookie('csrftoken');
    const jsonHeaders = {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrftoken,
    };

    let currentConversationId = null;
    let lastFailedMessage = null;
    let isSending = false;
    let isApproving = false;

    const convListEl = document.getElementById('conversation-list');
    const convCountEl = document.getElementById('conv-count');
    const messagesEl = document.getElementById('chat-messages');
    const initialWelcomeHTML = messagesEl.innerHTML;
    const formEl = document.getElementById('chat-form');
    const inputEl = document.getElementById('chat-input');
    const sendBtn = document.getElementById('send-btn');
    const approvalBox = document.getElementById('approval-box');
    const errorBox = document.getElementById('chat-error');
    const errorText = document.getElementById('chat-error-text');
    const retryBtn = document.getElementById('retry-btn');
    const cartBody = document.getElementById('cart-panel-body');
    const cartFooter = document.getElementById('cart-panel-footer');
    const dashCartCount = document.getElementById('dash-cart-count');
    const cartPanelCount = document.getElementById('cart-panel-count');
    const sidebarEl = document.getElementById('chat-sidebar');
    const cartEl = document.getElementById('chat-cart');
    const backdropEl = document.getElementById('chat-backdrop');

    function showError(msg) {
        errorText.textContent = sanitizeText(msg);
        errorBox.classList.remove('hidden');
    }

    function clearError() {
        errorBox.classList.add('hidden');
    }

    function scrollBottom() {
        messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function closeDrawers() {
        sidebarEl.classList.remove('open');
        cartEl.classList.remove('open');
        if (backdropEl) backdropEl.classList.add('hidden');
    }

    function toggleDrawer(target) {
        const isOpen = target.classList.contains('open');
        closeDrawers();
        if (!isOpen) {
            target.classList.add('open');
            if (backdropEl) backdropEl.classList.remove('hidden');
        }
    }

    function autoResizeInput() {
        inputEl.style.height = 'auto';
        inputEl.style.height = `${Math.min(inputEl.scrollHeight, 120)}px`;
    }

    function sanitizeText(text) {
        if (text == null) return '';
        return String(text)
            .replace(/&#xA0;|&#xa0;|&#160;|&nbsp;/g, ' ')
            .replace(/\u00a0/g, ' ');
    }

    function escapeText(text) {
        const div = document.createElement('div');
        div.textContent = sanitizeText(text);
        return div.innerHTML;
    }

    function bindPromptChips(root) {
        root.querySelectorAll('.chip[data-prompt]').forEach((chip) => {
            chip.addEventListener('click', () => {
                closeDrawers();
                sendMessage(chip.dataset.prompt);
            });
        });
    }

    function createDishCard(d) {
        const card = document.createElement('div');
        card.className = 'chat-dish-card';
        card.dataset.dishId = d.id || '';
        card.dataset.restaurantId = d.restaurant_id || '';

        const top = document.createElement('div');
        top.className = 'chat-dish-top';

        const titleWrap = document.createElement('div');
        titleWrap.className = 'dish-title-wrap';
        if (d.veg_type) {
            const dot = document.createElement('span');
            const vt = String(d.veg_type).toLowerCase();
            dot.className = `diet-dot ${vt === 'nonveg' ? 'nonveg' : vt === 'egg' ? 'egg' : ''}`;
            dot.title = vt;
            titleWrap.appendChild(dot);
        }
        const nameEl = document.createElement('span');
        nameEl.textContent = sanitizeText(d.name);
        titleWrap.appendChild(nameEl);

        const priceEl = document.createElement('span');
        priceEl.className = 'chat-dish-price';
        priceEl.textContent = d.price != null ? `₹${d.price}` : '';

        top.appendChild(titleWrap);
        top.appendChild(priceEl);
        card.appendChild(top);

        if (d.restaurant_name) {
            const restEl = document.createElement('div');
            restEl.className = 'meta';
            restEl.textContent = sanitizeText(d.restaurant_name);
            card.appendChild(restEl);
        }

        const pills = document.createElement('div');
        pills.className = 'card-pills';
        if (d.cuisine) {
            const p = document.createElement('span');
            p.className = 'info-pill';
            p.textContent = sanitizeText(d.cuisine);
            pills.appendChild(p);
        }
        if (d.jain_friendly) {
            const p = document.createElement('span');
            p.className = 'info-pill pill-jain';
            p.textContent = 'Jain';
            pills.appendChild(p);
        }
        if (d.rating) {
            const p = document.createElement('span');
            p.className = 'info-pill';
            p.textContent = `★ ${Number(d.rating).toFixed(1)}`;
            pills.appendChild(p);
        }
        if (d.eta_minutes != null) {
            const p = document.createElement('span');
            p.className = 'info-pill';
            p.textContent = `~${d.eta_minutes} min`;
            pills.appendChild(p);
        }
        if (pills.childNodes.length) card.appendChild(pills);

        if (Array.isArray(d.allergens) && d.allergens.length) {
            const al = document.createElement('div');
            al.className = 'meta allergen-note';
            al.textContent = `Contains: ${d.allergens.map((a) => sanitizeText(a)).join(', ')}`;
            card.appendChild(al);
        }
        if (d.reason) {
            const rs = document.createElement('div');
            rs.className = 'meta reason-note';
            rs.textContent = sanitizeText(d.reason);
            card.appendChild(rs);
        }

        if (d.id) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'card-btn card-btn-primary';
            btn.dataset.dishId = d.id;
            btn.dataset.restaurantId = d.restaurant_id || '';
            btn.textContent = '+ Add to Cart';
            btn.addEventListener('click', async () => {
                btn.disabled = true;
                try {
                    const r = await fetch('/api/cart/items', {
                        method: 'POST',
                        headers: jsonHeaders,
                        body: JSON.stringify({ dish_id: btn.dataset.dishId, quantity: 1 }),
                    });
                    const resData = await r.json();
                    if (!r.ok) {
                        showError(sanitizeText(resData.message || 'Could not add dish.'));
                    } else {
                        btn.textContent = 'Added ✓';
                        btn.classList.add('added');
                        loadCart();
                    }
                } finally {
                    btn.disabled = false;
                }
            });
            card.appendChild(btn);
        }
        return card;
    }

    function renderCards(cards) {
        if (!cards) return;
        const container = document.createElement('div');
        container.className = 'chat-cards';

        if (cards.mode === 'restaurants' && Array.isArray(cards.restaurants) && cards.restaurants.length) {
            cards.restaurants.slice(0, 5).forEach((r) => {
                const rCard = document.createElement('div');
                rCard.className = 'chat-restaurant-card';
                rCard.dataset.restaurantId = r.id || '';

                const top = document.createElement('div');
                top.className = 'chat-restaurant-top';
                const rName = document.createElement('span');
                rName.textContent = sanitizeText(r.name);
                const badge = document.createElement('span');
                badge.className = r.is_open === false ? 'badge badge-closed' : 'badge badge-open';
                badge.textContent = r.is_open === false ? 'Closed' : 'Open';
                top.appendChild(rName);
                top.appendChild(badge);
                rCard.appendChild(top);

                const pills = document.createElement('div');
                pills.className = 'card-pills';
                if (r.cuisine) {
                    const p = document.createElement('span');
                    p.className = 'info-pill';
                    p.textContent = sanitizeText(r.cuisine);
                    pills.appendChild(p);
                }
                if (r.rating != null) {
                    const p = document.createElement('span');
                    p.className = 'info-pill';
                    p.textContent = `★ ${Number(r.rating).toFixed(1)}`;
                    pills.appendChild(p);
                }
                if (r.distance_km != null) {
                    const p = document.createElement('span');
                    p.className = 'info-pill';
                    p.textContent = `${r.distance_km} km`;
                    pills.appendChild(p);
                }
                if (pills.childNodes.length) rCard.appendChild(pills);

                const firstDish = (r.matched_dishes || [])[0];
                if (firstDish && firstDish.id) {
                    const sample = document.createElement('div');
                    sample.className = 'meta';
                    sample.textContent = `Popular: ${sanitizeText(firstDish.name)} (₹${firstDish.price})`;
                    rCard.appendChild(sample);
                }

                const menuBtn = document.createElement('button');
                menuBtn.type = 'button';
                menuBtn.className = 'card-btn card-btn-outline';
                menuBtn.textContent = 'View Menu';
                menuBtn.addEventListener('click', () => {
                    sendMessage(`Show menu of ${r.id}`);
                });
                rCard.appendChild(menuBtn);

                container.appendChild(rCard);
            });
            messagesEl.appendChild(container);
            scrollBottom();
            return;
        }

        const dishes = [];
        if (Array.isArray(cards.dishes) && cards.dishes.length) {
            cards.dishes.slice(0, 6).forEach((d) => {
                dishes.push({
                    ...d,
                    restaurant_id: d.restaurant_id || cards.restaurant_id || '',
                    restaurant_name: d.restaurant_name || cards.restaurant_name || '',
                });
            });
        } else if (Array.isArray(cards.restaurants)) {
            cards.restaurants.forEach((r) => {
                (r.matched_dishes || []).slice(0, 2).forEach((d) => {
                    dishes.push({
                        ...d,
                        restaurant_id: d.restaurant_id || r.id || '',
                        restaurant_name: r.name || '',
                    });
                });
            });
        }
        if (!dishes.length) return;

        dishes.slice(0, 6).forEach((d) => container.appendChild(createDishCard(d)));
        messagesEl.appendChild(container);
        scrollBottom();
    }

    function appendMessage(role, content, trace = [], cards = null) {
        const welcome = messagesEl.querySelector('.msg-welcome');
        if (welcome) welcome.remove();

        const row = document.createElement('div');
        row.className = `msg-row ${role}`;

        if (role === 'assistant') {
            const avatar = document.createElement('div');
            avatar.className = 'msg-avatar';
            avatar.setAttribute('aria-hidden', 'true');
            avatar.textContent = '✦';
            row.appendChild(avatar);
        }

        const contentWrap = document.createElement('div');
        contentWrap.className = 'msg-content';

        const bubble = document.createElement('div');
        bubble.className = 'msg-bubble';
        bubble.textContent = sanitizeText(content);
        contentWrap.appendChild(bubble);

        if (role === 'assistant' && Array.isArray(trace) && trace.length > 0) {
            const traceRow = document.createElement('div');
            traceRow.className = 'msg-trace-row';
            trace.forEach((x) => {
                const chip = document.createElement('span');
                const ok = x.status === 'success';
                chip.className = `trace-chip ${ok ? 'ok' : 'err'}`;
                chip.textContent = `${sanitizeText(x.tool)} ${ok ? '✓' : '✕'}`;
                traceRow.appendChild(chip);
            });
            contentWrap.appendChild(traceRow);
        }

        row.appendChild(contentWrap);
        messagesEl.appendChild(row);
        if (role === 'assistant' && cards) renderCards(cards);
        scrollBottom();
    }

    function renderApproval(pending) {
        if (!pending) {
            approvalBox.classList.add('hidden');
            approvalBox.innerHTML = '';
            return;
        }
        approvalBox.classList.remove('hidden');
        approvalBox.innerHTML = `
            <div class="approval-head">🛡️ Confirmation Required</div>
            <div class="approval-summary">${escapeText(pending.summary)}</div>
            <div class="card-pills">
                <span class="trace-chip">${escapeText(pending.tool_name)}</span>
            </div>
            <div class="approval-actions">
                <button type="button" class="btn-primary-sm" data-decision="approve">Approve & Proceed</button>
                <button type="button" class="ghost-btn-xs" data-decision="reject">Decline</button>
            </div>
        `;
        approvalBox.querySelectorAll('button[data-decision]').forEach((btn) => {
            btn.addEventListener('click', () => handleApproval(pending.approval_id, btn.dataset.decision));
        });
        approvalBox.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    async function handleApproval(approvalId, decision) {
        if (isApproving) return;
        isApproving = true;
        approvalBox.querySelectorAll('button').forEach((b) => { b.disabled = true; });
        clearError();
        try {
            const res = await fetch('/api/agent/approve', {
                method: 'POST',
                headers: jsonHeaders,
                body: JSON.stringify({ approval_id: approvalId, decision }),
            });
            const data = await res.json();
            if (!res.ok) {
                showError(data.message || 'Approval request failed.');
                return;
            }
            renderApproval(null);
            appendMessage(
                'assistant',
                data.response || (decision === 'approve' ? 'Action completed.' : 'Action rejected.'),
                data.tool_trace || [],
            );
            loadCart();
        } catch {
            showError('Network error while submitting approval.');
        } finally {
            isApproving = false;
            approvalBox.querySelectorAll('button').forEach((b) => { b.disabled = false; });
        }
    }

    async function loadConversations() {
        try {
            const res = await fetch('/api/agent/conversations');
            if (!res.ok) return;
            const data = await res.json();
            const convs = data.conversations || [];
            if (convCountEl) convCountEl.textContent = String(convs.length);
            if (!convs.length) {
                convListEl.innerHTML = '<div class="sidebar-empty">No past chats yet.</div>';
                return;
            }
            convListEl.innerHTML = convs.map((c) => `
                <div class="conv-item ${c.conversation_id === currentConversationId ? 'active' : ''}" data-id="${escapeText(c.conversation_id)}">
                    <span class="conv-title">${escapeText(c.title)}</span>
                    <button type="button" class="conv-del" data-del="${escapeText(c.conversation_id)}" title="Delete">✕</button>
                </div>
            `).join('');

            convListEl.querySelectorAll('.conv-item').forEach((item) => {
                item.addEventListener('click', (e) => {
                    if (e.target.dataset.del) return;
                    closeDrawers();
                    openConversation(item.dataset.id);
                });
            });
            convListEl.querySelectorAll('.conv-del').forEach((btn) => {
                btn.addEventListener('click', async () => {
                    await fetch(`/api/agent/conversations/${btn.dataset.del}`, {
                        method: 'DELETE',
                        headers: { 'X-CSRFToken': csrftoken },
                    });
                    if (currentConversationId === btn.dataset.del) startNewChat();
                    loadConversations();
                });
            });
        } catch {
            convListEl.innerHTML = '<div class="sidebar-empty">Failed to load chats.</div>';
        }
    }

    async function openConversation(id) {
        clearError();
        renderApproval(null);
        const res = await fetch(`/api/agent/conversations/${id}`);
        if (!res.ok) {
            showError('Could not load conversation.');
            return;
        }
        const data = await res.json();
        currentConversationId = data.conversation_id;
        messagesEl.innerHTML = '';
        const msgs = data.messages || [];
        if (!msgs.length) {
            messagesEl.innerHTML = initialWelcomeHTML;
            bindPromptChips(messagesEl);
        } else {
            msgs.forEach((m) => appendMessage(m.role, m.content, m.tool_trace || []));
        }
        loadConversations();
    }

    function startNewChat() {
        currentConversationId = null;
        renderApproval(null);
        clearError();
        messagesEl.innerHTML = initialWelcomeHTML;
        bindPromptChips(messagesEl);
        closeDrawers();
        loadConversations();
    }

    function createStreamingAssistantRow() {
        const welcome = messagesEl.querySelector('.msg-welcome');
        if (welcome) welcome.remove();

        const row = document.createElement('div');
        row.className = 'msg-row assistant';

        const avatar = document.createElement('div');
        avatar.className = 'msg-avatar';
        avatar.setAttribute('aria-hidden', 'true');
        avatar.textContent = '✦';
        row.appendChild(avatar);

        const contentWrap = document.createElement('div');
        contentWrap.className = 'msg-content';

        const statusLine = document.createElement('div');
        statusLine.className = 'stream-status-line';
        statusLine.textContent = 'Thinking...';
        contentWrap.appendChild(statusLine);

        const bubble = document.createElement('div');
        bubble.className = 'msg-bubble';
        bubble.innerHTML = '<div class="typing-dots" aria-label="Genie is thinking"><span></span><span></span><span></span></div>';
        contentWrap.appendChild(bubble);

        const traceRow = document.createElement('div');
        traceRow.className = 'msg-trace-row';
        contentWrap.appendChild(traceRow);

        row.appendChild(contentWrap);
        messagesEl.appendChild(row);
        scrollBottom();
        return { row, statusLine, bubble, traceRow };
    }

    async function fallbackSendMessage(msg) {
        const payload = { message: msg };
        if (currentConversationId) payload.conversation_id = currentConversationId;
        const res = await fetch('/api/agent/chat', {
            method: 'POST',
            headers: jsonHeaders,
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
            lastFailedMessage = msg;
            showError(data.message || 'Unable to process message.');
            return;
        }
        currentConversationId = data.conversation_id;
        appendMessage('assistant', data.response || 'Done.', data.tool_trace || [], data.cards || null);
        renderApproval(data.pending_approval || null);
        loadConversations();
        loadCart();
    }

    async function sendMessage(text) {
        const msg = sanitizeText(text).trim();
        if (!msg || isSending) return;
        isSending = true;
        clearError();
        lastFailedMessage = null;
        appendMessage('user', msg);
        inputEl.value = '';
        autoResizeInput();
        sendBtn.disabled = true;

        const streamUi = createStreamingAssistantRow();
        let receivedText = '';
        let completed = false;
        let sawError = false;
        const traceEntries = [];

        try {
            const payload = { message: msg };
            if (currentConversationId) payload.conversation_id = currentConversationId;
            const res = await fetch('/api/agent/chat/stream', {
                method: 'POST',
                headers: { ...jsonHeaders, Accept: 'text/event-stream' },
                body: JSON.stringify(payload),
            });

            if (!res.ok) {
                streamUi.row.remove();
                if (res.status === 400 || res.status === 401 || res.status === 403 || res.status === 429) {
                    let errData = {};
                    try { errData = await res.json(); } catch {}
                    lastFailedMessage = msg;
                    showError(sanitizeText(errData.message || `Request failed (${res.status}).`));
                    return;
                }
                await fallbackSendMessage(msg);
                return;
            }
            if (!res.body) {
                streamUi.row.remove();
                await fallbackSendMessage(msg);
                return;
            }

            const reader = res.body.getReader();
            const decoder = new TextDecoder('utf-8');
            let buffer = '';

            while (true) {
                const { value, done } = await reader.read();
                if (done) break;
                buffer += decoder.decode(value, { stream: true });
                const parts = buffer.split('\n\n');
                buffer = parts.pop() || '';

                for (const block of parts) {
                    let eventName = 'message';
                    const dataLines = [];
                    for (const line of block.split('\n')) {
                        if (line.startsWith('event:')) eventName = line.slice(6).trim();
                        else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim());
                    }
                    if (!dataLines.length) continue;
                    let evtData = {};
                    try {
                        evtData = JSON.parse(dataLines.join('\n'));
                    } catch {
                        continue;
                    }

                    if (eventName === 'status') {
                        streamUi.statusLine.textContent = sanitizeText(evtData.message || 'Working...');
                    } else if (eventName === 'meta' && evtData.conversation_id) {
                        currentConversationId = evtData.conversation_id;
                    } else if (eventName === 'tool') {
                        traceEntries.push(evtData);
                        const chip = document.createElement('span');
                        const ok = evtData.status === 'success';
                        chip.className = `trace-chip ${ok ? 'ok' : 'err'}`;
                        chip.textContent = `${sanitizeText(evtData.tool)} ${ok ? '✓' : '✕'}`;
                        streamUi.traceRow.appendChild(chip);
                        streamUi.statusLine.textContent = `Ran ${sanitizeText(evtData.tool)}`;
                        scrollBottom();
                    } else if (eventName === 'token') {
                        if (!receivedText) {
                            streamUi.bubble.textContent = '';
                            streamUi.bubble.classList.add('stream-cursor');
                            streamUi.statusLine.textContent = 'Responding...';
                        }
                        receivedText += sanitizeText(evtData.delta || '');
                        streamUi.bubble.textContent = receivedText;
                        scrollBottom();
                    } else if (eventName === 'error') {
                        sawError = true;
                        streamUi.row.remove();
                        lastFailedMessage = msg;
                        showError(sanitizeText(evtData.message || 'Unable to process message.'));
                    } else if (eventName === 'done') {
                        completed = true;
                        streamUi.bubble.classList.remove('stream-cursor');
                        streamUi.statusLine.remove();
                        currentConversationId = evtData.conversation_id || currentConversationId;
                        const finalText = sanitizeText(evtData.response || receivedText || 'Done.');
                        streamUi.bubble.textContent = finalText;
                        if (evtData.cards) renderCards(evtData.cards);
                        renderApproval(evtData.pending_approval || null);
                        loadConversations();
                        loadCart();
                        scrollBottom();
                    }
                }
            }

            if (!completed && !sawError) {
                streamUi.bubble.classList.remove('stream-cursor');
                streamUi.statusLine.remove();
                if (receivedText) {
                    streamUi.bubble.textContent = receivedText;
                } else {
                    streamUi.row.remove();
                    await fallbackSendMessage(msg);
                }
            }
        } catch {
            streamUi.row.remove();
            if (!completed && !sawError) {
                try {
                    await fallbackSendMessage(msg);
                } catch {
                    lastFailedMessage = msg;
                    showError('Network error. Please retry.');
                }
            }
        } finally {
            isSending = false;
            sendBtn.disabled = false;
            inputEl.focus();
        }
    }

    async function loadCart() {
        try {
            const res = await fetch('/api/cart');
            if (!res.ok) return;
            const cart = await res.json();
            const items = cart.items || [];
            const totalUnits = items.reduce((s, i) => s + i.quantity, 0);
            dashCartCount.textContent = String(totalUnits);
            if (cartPanelCount) cartPanelCount.textContent = String(totalUnits);

            if (!items.length) {
                cartBody.innerHTML = `
                    <div class="cart-empty-state">
                        <div class="cart-empty-icon">🛒</div>
                        <strong>Your cart is empty</strong>
                        <span>Ask Genie for dishes or click "+ Add to Cart" on any suggestion.</span>
                    </div>
                `;
            } else {
                cartBody.innerHTML = items.map((it) => `
                    <div class="cart-mini-item">
                        <div class="cart-mini-top">
                            <span>${escapeText(it.name)}</span>
                            <span class="cart-mini-price">₹${escapeText(it.line_total)}</span>
                        </div>
                        <div class="cart-mini-actions">
                            <div class="cart-qty-ctrl">
                                <button type="button" class="qty-btn" data-qty-dec="${escapeText(it.dish_id)}" data-qty="${escapeText(it.quantity)}" aria-label="Decrease quantity">-</button>
                                <span class="qty-val">${escapeText(it.quantity)}</span>
                                <button type="button" class="qty-btn" data-qty-inc="${escapeText(it.dish_id)}" data-qty="${escapeText(it.quantity)}" aria-label="Increase quantity">+</button>
                            </div>
                            <button type="button" class="ghost-btn-xs" data-remove="${escapeText(it.dish_id)}">Remove</button>
                        </div>
                    </div>
                `).join('');
                cartBody.querySelectorAll('[data-qty-dec], [data-qty-inc]').forEach((btn) => {
                    btn.addEventListener('click', async () => {
                        const dishId = btn.dataset.qtyDec || btn.dataset.qtyInc;
                        const cur = parseInt(btn.dataset.qty, 10);
                        const nextQty = btn.dataset.qtyDec ? cur - 1 : cur + 1;
                        const r = await fetch(`/api/cart/items/${dishId}`, {
                            method: 'PATCH',
                            headers: jsonHeaders,
                            body: JSON.stringify({ quantity: nextQty }),
                        });
                        if (!r.ok) {
                            const err = await r.json();
                            showError(err.message || 'Could not update quantity.');
                        }
                        loadCart();
                    });
                });
                cartBody.querySelectorAll('[data-remove]').forEach((btn) => {
                    btn.addEventListener('click', async () => {
                        await fetch(`/api/cart/items/${btn.dataset.remove}`, {
                            method: 'DELETE',
                            headers: { 'X-CSRFToken': csrftoken },
                        });
                        loadCart();
                    });
                });
            }

            const subtotalNum = Number(cart.subtotal || 0);
            const effNum = Number(cart.effective_budget || 0);
            const pct = effNum > 0 ? Math.min(100, Math.round((subtotalNum / effNum) * 100)) : 0;
            const fillCls = pct >= 95 ? 'danger' : pct >= 75 ? 'warn' : '';

            cartFooter.innerHTML = `
                <div class="budget-meter-wrap">
                    <div class="budget-meter-head">
                        <span>Budget used</span>
                        <span>${pct}%</span>
                    </div>
                    <div class="budget-meter">
                        <div class="budget-meter-fill ${fillCls}" style="width:${pct}%"></div>
                    </div>
                </div>
                <div class="budget-row"><span>Profile Budget</span><span>₹${escapeText(cart.profile_budget)}</span></div>
                <div class="budget-row"><span>Order Budget</span><span>${cart.order_budget != null ? '₹' + escapeText(cart.order_budget) : 'Default'}</span></div>
                <div class="budget-row"><span>Remaining</span><span>₹${escapeText(cart.budget_remaining)}</span></div>
                <div class="budget-row total"><span>Subtotal</span><strong>₹${escapeText(cart.subtotal)}</strong></div>
                ${items.length ? '<a href="/orders/checkout/" class="btn-primary btn-block" style="margin-top:0.45rem;">Proceed to Checkout</a>' : ''}
            `;
        } catch {
            cartBody.innerHTML = '<div class="sidebar-empty">Could not load cart.</div>';
        }
    }

    formEl.addEventListener('submit', (e) => {
        e.preventDefault();
        sendMessage(inputEl.value);
    });
    inputEl.addEventListener('input', autoResizeInput);
    inputEl.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage(inputEl.value);
        }
    });
    retryBtn.addEventListener('click', () => {
        if (lastFailedMessage) sendMessage(lastFailedMessage);
    });
    document.getElementById('new-chat-btn').addEventListener('click', startNewChat);
    document.getElementById('clear-current-btn').addEventListener('click', async () => {
        if (!currentConversationId) {
            startNewChat();
            return;
        }
        if (!confirm('Clear all messages in the current chat?')) return;
        const res = await fetch(`/api/agent/conversations/${currentConversationId}/clear`, {
            method: 'POST',
            headers: { 'X-CSRFToken': csrftoken },
        });
        if (res.ok) {
            openConversation(currentConversationId);
        } else {
            showError('Could not clear current chat.');
        }
    });
    document.getElementById('clear-chats-btn').addEventListener('click', async () => {
        if (!confirm('Clear all your conversations?')) return;
        await fetch('/api/agent/conversations', {
            method: 'DELETE',
            headers: { 'X-CSRFToken': csrftoken },
        });
        startNewChat();
    });
    document.getElementById('refresh-cart-btn').addEventListener('click', loadCart);
    document.getElementById('sidebar-toggle').addEventListener('click', () => toggleDrawer(sidebarEl));
    document.getElementById('cart-toggle').addEventListener('click', () => toggleDrawer(cartEl));
    const sidebarCloseBtn = document.getElementById('sidebar-close');
    const cartCloseBtn = document.getElementById('cart-close');
    if (sidebarCloseBtn) sidebarCloseBtn.addEventListener('click', closeDrawers);
    if (cartCloseBtn) cartCloseBtn.addEventListener('click', closeDrawers);
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeDrawers();
    });
    if (backdropEl) backdropEl.addEventListener('click', closeDrawers);

    bindPromptChips(document);
    loadConversations();
    loadCart();
})();
