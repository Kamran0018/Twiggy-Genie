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
});
