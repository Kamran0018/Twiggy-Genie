document.addEventListener('DOMContentLoaded', () => {
    // Theme toggle (persisted in localStorage)
    const toggle = document.getElementById('theme-toggle');
    const savedTheme = localStorage.getItem('tg-theme');
    if (savedTheme === 'dark') {
        document.body.classList.add('dark');
        if (toggle) toggle.textContent = '☀️';
    }
    if (toggle) {
        toggle.addEventListener('click', () => {
            const isDark = document.body.classList.toggle('dark');
            localStorage.setItem('tg-theme', isDark ? 'dark' : 'light');
            toggle.textContent = isDark ? '☀️' : '🌙';
        });
    }

    // Mobile navbar hamburger drawer
    const navToggle = document.getElementById('nav-toggle');
    const navMenu = document.getElementById('nav-menu');
    if (navToggle && navMenu) {
        const closeNav = () => {
            navMenu.classList.remove('open');
            navToggle.setAttribute('aria-expanded', 'false');
        };
        navToggle.addEventListener('click', (e) => {
            e.stopPropagation();
            const isOpen = navMenu.classList.toggle('open');
            navToggle.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
        });
        navMenu.querySelectorAll('a').forEach((link) => {
            link.addEventListener('click', closeNav);
        });
        document.addEventListener('click', (e) => {
            if (!navMenu.contains(e.target) && !navToggle.contains(e.target)) closeNav();
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') closeNav();
        });
    }

    // Auto-dismiss alerts after 5 seconds
    document.querySelectorAll('.alert-dismissible').forEach((el) => {
        setTimeout(() => {
            el.style.opacity = '0';
            el.style.transform = 'translateY(-6px)';
            setTimeout(() => el.remove(), 300);
        }, 5000);
    });

    // Quantity stepper buttons
    document.querySelectorAll('.qty-stepper').forEach((stepper) => {
        const input = stepper.querySelector('input[type="number"]');
        const dec = stepper.querySelector('.qty-dec');
        const inc = stepper.querySelector('.qty-inc');
        if (!input) return;

        if (dec) {
            dec.addEventListener('click', () => {
                const min = parseInt(input.getAttribute('min') || '0', 10);
                const val = parseInt(input.value || '1', 10);
                if (val > min) input.value = val - 1;
            });
        }
        if (inc) {
            inc.addEventListener('click', () => {
                const max = parseInt(input.getAttribute('max') || '50', 10);
                const val = parseInt(input.value || '1', 10);
                if (val < max) input.value = val + 1;
            });
        }
    });

    // Image fallback handler
    document.querySelectorAll('img[data-fallback]').forEach((img) => {
        img.addEventListener('error', () => {
            img.src = img.getAttribute('data-fallback');
        }, { once: true });
    });

    // Smooth card entrance animation
    const cards = document.querySelectorAll('.restaurant-card, .feature-card, .cuisine-chip, .dish-row');
    cards.forEach((card, i) => {
        card.style.animation = `fadeUp 0.35s ease ${Math.min(i * 0.03, 0.4)}s both`;
    });

    // ------------------------------------------------------------------
    // Dual-Engine Voice Search:
    //  1) Browser Web Speech API (instant on Chrome/Edge over HTTPS/localhost)
    //  2) Automatic Groq Whisper fallback (/api/agent/transcribe) via MediaRecorder
    //     for Firefox, Brave (which blocks Google Speech), or network speech errors.
    // ------------------------------------------------------------------
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    let activeRecognition = null;
    let activeRecorder = null;
    let activeStream = null;
    let activeAutoStopTimer = null;
    let activeVoiceBtn = null;

    function getCookie(name) {
        const value = `; ${document.cookie}`;
        const parts = value.split(`; ${name}=`);
        if (parts.length === 2) return parts.pop().split(';').shift();
        return '';
    }

    function showVoiceNotice(btn, message) {
        let note = document.getElementById('tg-voice-toast');
        if (!note) {
            note = document.createElement('div');
            note.id = 'tg-voice-toast';
            note.className = 'voice-toast';
            note.setAttribute('role', 'status');
            document.body.appendChild(note);
        }
        note.textContent = message;
        note.classList.add('visible');
        clearTimeout(note._timer);
        note._timer = setTimeout(() => note.classList.remove('visible'), 4000);
        if (btn) btn.setAttribute('title', message);
    }

    function stopActiveVoice(releaseStream = true) {
        clearTimeout(activeAutoStopTimer);
        activeAutoStopTimer = null;
        if (activeRecognition) {
            try { activeRecognition.stop(); } catch {}
        }
        if (activeRecorder && activeRecorder.state !== 'inactive') {
            try { activeRecorder.stop(); } catch {}
            // Keep tracks open until recorder.onstop flushes final chunk and releases them.
            releaseStream = false;
        }
        if (releaseStream && activeStream) {
            try { activeStream.getTracks().forEach((t) => t.stop()); } catch {}
            activeStream = null;
        }
        if (activeVoiceBtn) {
            activeVoiceBtn.classList.remove('listening');
            activeVoiceBtn.setAttribute('aria-pressed', 'false');
        }
        activeRecognition = null;
        activeRecorder = null;
        activeVoiceBtn = null;
    }

    function applyCapturedText(btn, input, text) {
        const cleaned = (text || '').trim();
        if (!cleaned) return;
        input.value = cleaned;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.focus();
        if (btn.dataset.voiceSubmit === 'true' && input.form) {
            input.form.submit();
        } else {
            showVoiceNotice(btn, 'Voice captured — press Enter or Send.');
        }
    }

    async function startWhisperFallback(btn, input, originalPlaceholder) {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === 'undefined') {
            showVoiceNotice(btn, 'Voice search is not supported in this browser.');
            return;
        }
        let stream;
        try {
            stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        } catch (err) {
            const msg = err && err.name === 'NotAllowedError'
                ? 'Microphone permission denied. Allow mic access in browser settings.'
                : 'Could not access microphone.';
            showVoiceNotice(btn, msg);
            return;
        }

        const chunks = [];
        const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
            ? 'audio/webm;codecs=opus'
            : (MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '');
        const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);

        activeStream = stream;
        activeRecorder = recorder;
        activeVoiceBtn = btn;
        btn.classList.add('listening');
        btn.setAttribute('aria-pressed', 'true');
        input.setAttribute('placeholder', 'Recording... click mic again to stop');
        showVoiceNotice(btn, 'Recording via Whisper — speak now, then click mic to stop.');

        recorder.ondataavailable = (e) => {
            if (e.data && e.data.size > 0) chunks.push(e.data);
        };

        recorder.onstop = async () => {
            stream.getTracks().forEach((t) => t.stop());
            input.setAttribute('placeholder', originalPlaceholder);
            btn.classList.remove('listening');
            btn.setAttribute('aria-pressed', 'false');
            if (activeRecorder === recorder) activeRecorder = null;
            if (activeStream === stream) activeStream = null;
            if (activeVoiceBtn === btn) activeVoiceBtn = null;

            if (!chunks.length) {
                showVoiceNotice(btn, 'No audio captured. Try again.');
                return;
            }
            showVoiceNotice(btn, 'Transcribing voice...');
            const mime = recorder.mimeType || 'audio/webm';
            const blob = new Blob(chunks, { type: mime });
            const ext = mime.includes('ogg') ? 'ogg' : (mime.includes('mp4') ? 'mp4' : 'webm');
            const formData = new FormData();
            formData.append('audio', blob, `voice.${ext}`);

            try {
                const resp = await fetch('/api/agent/transcribe', {
                    method: 'POST',
                    headers: { 'X-CSRFToken': getCookie('csrftoken') },
                    body: formData,
                });
                const data = await resp.json().catch(() => ({}));
                if (resp.status === 401) {
                    showVoiceNotice(btn, 'Log in to use cloud voice transcription.');
                    return;
                }
                if (!resp.ok) {
                    showVoiceNotice(btn, data.message || 'Voice transcription failed.');
                    return;
                }
                if (!data.text) {
                    showVoiceNotice(btn, 'No speech detected. Try speaking louder.');
                    return;
                }
                applyCapturedText(btn, input, data.text);
            } catch {
                showVoiceNotice(btn, 'Network error while transcribing voice.');
            }
        };

        recorder.start();
        // Auto-stop after 12 seconds so the microphone never stays open indefinitely.
        activeAutoStopTimer = setTimeout(() => {
            if (recorder.state !== 'inactive') {
                try { recorder.stop(); } catch {}
            }
        }, 12000);
    }

    document.querySelectorAll('[data-voice-target]').forEach((btn) => {
        btn.addEventListener('click', () => {
            const targetId = btn.dataset.voiceTarget;
            const input = document.getElementById(targetId);
            if (!input) return;

            if (activeVoiceBtn === btn) {
                stopActiveVoice();
                return;
            }
            stopActiveVoice();

            const originalPlaceholder = input.getAttribute('placeholder') || '';

            if (!SpeechRecognition) {
                startWhisperFallback(btn, input, originalPlaceholder);
                return;
            }

            const recognition = new SpeechRecognition();
            recognition.lang = btn.dataset.voiceLang || 'en-IN';
            recognition.interimResults = true;
            recognition.maxAlternatives = 1;
            recognition.continuous = false;

            let fellBack = false;
            let gotSpeechError = false;
            let heardResult = false;

            activeRecognition = recognition;
            activeVoiceBtn = btn;
            btn.classList.add('listening');
            btn.setAttribute('aria-pressed', 'true');
            input.setAttribute('placeholder', 'Listening... speak now');
            showVoiceNotice(btn, 'Listening... speak your food search or command.');

            recognition.onresult = (event) => {
                let transcript = '';
                for (let i = 0; i < event.results.length; i++) {
                    transcript += event.results[i][0].transcript;
                }
                const cleaned = transcript.trim();
                if (cleaned) heardResult = true;
                input.value = cleaned;
                input.dispatchEvent(new Event('input', { bubbles: true }));
            };

            recognition.onerror = (event) => {
                const code = event.error || 'unknown';
                if (code === 'network' || code === 'service-not-allowed' || code === 'language-not-supported') {
                    fellBack = true;
                    stopActiveVoice();
                    startWhisperFallback(btn, input, originalPlaceholder);
                    return;
                }
                gotSpeechError = true;
                if (code === 'not-allowed') {
                    showVoiceNotice(btn, 'Microphone permission denied. Allow mic access in browser settings.');
                } else if (code === 'no-speech') {
                    showVoiceNotice(btn, 'No speech detected. Try speaking again.');
                } else if (code === 'audio-capture') {
                    showVoiceNotice(btn, 'No microphone found on this device.');
                } else {
                    showVoiceNotice(btn, `Voice error (${code}). Please try again.`);
                }
            };

            recognition.onend = () => {
                if (fellBack) return;
                input.setAttribute('placeholder', originalPlaceholder);
                const captured = input.value.trim();
                stopActiveVoice();
                if (!gotSpeechError && heardResult && captured) {
                    applyCapturedText(btn, input, captured);
                }
            };

            try {
                recognition.start();
            } catch {
                stopActiveVoice();
                startWhisperFallback(btn, input, originalPlaceholder);
            }
        });
    });
});
