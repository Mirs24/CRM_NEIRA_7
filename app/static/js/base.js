// ======================================
// BASE.JS MODERN UI VERSION
// ======================================
// Mostrar alertas
function showAlert(message, type = 'success') {

    const container =
        document.getElementById('alert-container');

    if (!container) {
        console.warn('No existe #alert-container');
        return;
    }

    const alert =
        document.createElement('div');

    alert.className =
        `alert alert-${type} alert-dismissible fade show shadow-sm`;

    alert.style.animation =
        'slideInRight .4s ease';

    alert.innerHTML = `
        ${message}
        <button
            type="button"
            class="btn-close"
            data-bs-dismiss="alert"
            aria-label="Close">
        </button>
    `;

    container.appendChild(alert);

    setTimeout(() => {

        alert.classList.remove('show');

        setTimeout(() => {
            alert.remove();
        }, 300);

    }, 5000);
}

// AJAX COMPATIBLE
function sendAjaxRequest(
    url,
    method = 'GET',
    data = null,
    callback
) {

    fetch(url, {
        method: method,
        headers: {
            'Content-Type': 'application/json'
        },
        body: data
            ? JSON.stringify(data)
            : null
    })
    .then(response => {

        if (!response.ok) {
            throw new Error(
                `${response.status} ${response.statusText}`
            );
        }

        return response.json();
    })
    .then(result => {

        if (callback) {
            callback(null, result);
        }

    })
    .catch(error => {

        if (callback) {
            callback(error, null);
        }

        console.error(error);
    });
}

// Validar formulario
function validateForm(form) {

    let valid = true;

    const fields =
        form.querySelectorAll(
            'input, select, textarea'
        );

    fields.forEach(field => {

        field.classList.remove(
            'is-valid',
            'is-invalid'
        );

        if (
            field.hasAttribute('required') &&
            !field.value.trim()
        ) {

            field.classList.add(
                'is-invalid'
            );

            valid = false;

        } else {

            field.classList.add(
                'is-valid'
            );
        }
    });

    if (!valid) {

        showAlert(
            'Complete los campos obligatorios.',
            'danger'
        );
    }

    return valid;
}

// Limpiar formulario
function clearForm(form) {

    form.reset();

    form
        .querySelectorAll(
            '.is-valid, .is-invalid'
        )
        .forEach(el => {

            el.classList.remove(
                'is-valid',
                'is-invalid'
            );
        });
}


// Animación de tarjetas
function animateCards() {

    const cards =
        document.querySelectorAll('.card');

    cards.forEach((card, index) => {

        card.style.opacity = 0;

        setTimeout(() => {

            card.style.transition =
                'all .5s ease';

            card.style.opacity = 1;

        }, index * 100);
    });
}

// Contadores KPI
function animateCounter(
    element,
    target
) {

    let current = 0;

    const increment =
        target / 60;

    const timer =
        setInterval(() => {

            current += increment;

            if (current >= target) {

                current = target;

                clearInterval(timer);
            }

            element.textContent =
                Math.floor(current);

        }, 16);
}

// Inicializar KPIs
function initCounters() {

    document
        .querySelectorAll(
            '[data-counter]'
        )
        .forEach(el => {

            const value =
                parseInt(
                    el.dataset.counter
                );

            if (!isNaN(value)) {

                animateCounter(
                    el,
                    value
                );
            }
        });
}

// Scroll Reveal
function initScrollReveal() {

    const observer =
        new IntersectionObserver(
            entries => {

                entries.forEach(entry => {

                    if (
                        entry.isIntersecting
                    ) {

                        entry.target.classList.add(
                            'visible'
                        );
                    }
                });

            },
            {
                threshold: 0.15
            }
        );

    document
        .querySelectorAll(
            '.reveal'
        )
        .forEach(el =>
            observer.observe(el)
        );
}

// Loader Global
function showLoader() {

    const loader =
        document.getElementById(
            'global-loader'
        );

    if (loader) {

        loader.style.display =
            'flex';
    }
}

function hideLoader() {

    const loader =
        document.getElementById(
            'global-loader'
        );

    if (loader) {

        loader.style.display =
            'none';
    }
}

// Confirmación de eliminación
function confirmDelete(
    message =
    '¿Está seguro de eliminar este registro?'
) {

    return confirm(message);
}

// Tooltips Bootstrap
function initTooltips() {

    if (
        typeof bootstrap ===
        'undefined'
    ) {
        return;
    }

    const tooltips =
        document.querySelectorAll(
            '[data-bs-toggle="tooltip"]'
        );

    tooltips.forEach(el => {

        new bootstrap.Tooltip(el);
    });
}

// Guardar tema
function saveTheme(theme) {

    localStorage.setItem(
        'theme',
        theme
    );
}

// Obtener tema
function getTheme() {

    return localStorage.getItem(
        'theme'
    );
}

// Dark Mode
function toggleDarkMode() {

    document.body.classList.toggle(
        'dark-mode'
    );

    saveTheme(
        document.body.classList.contains(
            'dark-mode'
        )
        ? 'dark'
        : 'light'
    );
}

// Cargar tema guardado
function loadTheme() {

    const theme =
        getTheme();

    if (theme === 'dark') {

        document.body.classList.add(
            'dark-mode'
        );
    }
}

// Animación de números simples
function countUp(
    selector,
    value
) {

    const el =
        document.querySelector(
            selector
        );

    if (!el) return;

    animateCounter(
        el,
        value
    );
}

// ======================================
// AUTO INIT
// ======================================

document.addEventListener(
    'DOMContentLoaded',
    () => {

        animateCards();

        initCounters();

        initScrollReveal();

        initTooltips();

        loadTheme();
    }
);

function toggleSidebar() {
    document.querySelector('.sidebar').classList.toggle('show');
}

