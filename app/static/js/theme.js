(() => {
    const root = document.documentElement;
    let saved = null;
    try {
        saved = localStorage.getItem("tema");
    } catch (error) {
        // Continue with the system preference when storage is unavailable.
    }

    const systemPrefersDark = window.matchMedia(
        "(prefers-color-scheme: dark)"
    ).matches;
    root.dataset.bsTheme = saved || (systemPrefersDark ? "dark" : "light");

    document.addEventListener("click", (event) => {
        if (!(event.target instanceof Element)) {
            return;
        }
        if (event.target.closest("[data-imprimir]")) {
            window.print();
        }
    });

    document.addEventListener("click", (event) => {
        if (!(event.target instanceof Element)) {
            return;
        }
        if (!event.target.closest("[data-theme-toggle]")) {
            return;
        }

        root.dataset.bsTheme = root.dataset.bsTheme === "dark" ? "light" : "dark";
        try {
            localStorage.setItem("tema", root.dataset.bsTheme);
        } catch (error) {
            // The theme still changes for the current page.
        }
    });

    let themeBeforePrint = null;
    window.addEventListener("beforeprint", () => {
        if (themeBeforePrint === null) {
            themeBeforePrint = root.dataset.bsTheme;
        }
        root.dataset.bsTheme = "light";
    });
    window.addEventListener("afterprint", () => {
        if (themeBeforePrint === null) {
            return;
        }
        root.dataset.bsTheme = themeBeforePrint;
        themeBeforePrint = null;
    });
})();

document.addEventListener("click", (event) => {
    if (!(event.target instanceof Element)) {
        return;
    }
    const button = event.target.closest("[data-ver-clave]");
    if (!button) {
        return;
    }

    const input = document.getElementById("password");
    if (!(input instanceof HTMLInputElement)) {
        return;
    }
    input.type = input.type === "password" ? "text" : "password";
});

document.addEventListener("change", (event) => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || input.name !== "descripcion") {
        return;
    }
    const catalogId = input.getAttribute("list");
    const catalog = catalogId ? document.getElementById(catalogId) : null;
    if (!(catalog instanceof HTMLDataListElement)) {
        return;
    }
    const option = Array.from(catalog.options).find(
        (candidate) => candidate.value === input.value
    );
    const row = input.closest(".row");
    const price = row && row.querySelector('[name="precio"]');
    if (option && price instanceof HTMLInputElement) {
        price.value = option.dataset.precio || "";
        price.dispatchEvent(new Event("input", { bubbles: true }));
    }
});
