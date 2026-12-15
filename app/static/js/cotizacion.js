(() => {
    const items = document.getElementById("items");
    const form = items.closest("form");
    const template = document.getElementById("fila-item");

    function calcular() {
        let centimos = 0;
        items.querySelectorAll("[data-item]").forEach((fila) => {
            const cantidad =
                Number(fila.querySelector('[name="cantidad"]').value) || 0;
            const precio =
                Number(fila.querySelector('[name="precio"]').value) || 0;
            centimos += Math.round(cantidad * precio * 100);
        });
        const igv = Math.round(centimos * 0.18);
        const mostrar = (selector, valor) => {
            form.querySelector(selector).textContent = (valor / 100).toFixed(2);
        };
        mostrar("[data-subtotal]", centimos);
        mostrar("[data-igv]", igv);
        mostrar("[data-total]", centimos + igv);
    }

    form.addEventListener("click", (event) => {
        if (!(event.target instanceof Element)) {
            return;
        }
        if (event.target.closest("[data-agregar-item]")) {
            items.append(template.content.cloneNode(true));
            items.lastElementChild.querySelector("input").focus();
        }
        const quitar = event.target.closest("[data-quitar-item]");
        if (quitar && items.children.length > 1) {
            quitar.closest("[data-item]").remove();
        }
        calcular();
    });
    form.addEventListener("input", calcular);
    form.addEventListener("change", calcular);
    calcular();
})();
