document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-system-announcement]').forEach((announcement) => {
        const id = announcement.dataset.announcementId;
        const duration = Number(announcement.dataset.duration);
        if (!id || ![0, 5, 10].includes(duration)) {
            announcement.remove();
            return;
        }

        const storageKey = `system-announcement-${id}`;
        try {
            if (sessionStorage.getItem(storageKey) === 'dismissed') {
                announcement.remove();
                return;
            }
        } catch (error) {
            console.warn('No se pudo leer el estado del aviso en esta sesión.', error);
        }

        const timer = announcement.querySelector('.system-announcement__timer');
        if (timer && duration > 0) {
            timer.style.setProperty('--announcement-duration', `${duration}s`);
            requestAnimationFrame(() => timer.classList.add('is-running'));
        }

        let dismissed = false;
        const dismiss = () => {
            if (dismissed) return;
            dismissed = true;
            try {
                sessionStorage.setItem(storageKey, 'dismissed');
            } catch (error) {
                console.warn('No se pudo guardar el estado del aviso en esta sesión.', error);
            }
            announcement.classList.add('is-leaving');
            window.setTimeout(() => announcement.remove(), 200);
        };

        const dismissButton = announcement.querySelector('[data-dismiss-announcement]');
        if (dismissButton) dismissButton.addEventListener('click', dismiss);
        if (duration > 0) window.setTimeout(dismiss, duration * 1000);
    });
});
