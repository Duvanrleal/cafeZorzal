document.addEventListener("DOMContentLoaded", () => {
  // 1. Menú móvil accesible
  const navToggle = document.getElementById("nav-toggle");
  const mobileMenu = document.getElementById("mobile-menu");
  if (navToggle && mobileMenu) {
    const closeMenu = () => {
      mobileMenu.classList.remove("open");
      navToggle.setAttribute("aria-expanded", "false");
    };

    navToggle.addEventListener("click", () => {
      const isOpen = mobileMenu.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
    });

    mobileMenu.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", closeMenu);
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && mobileMenu.classList.contains("open")) {
        closeMenu();
        navToggle.focus();
      }
    });
  }

  // 2. Selector Detal / Mayorista en catálogo público
  const btnDetal = document.getElementById("btn-detal");
  const btnMayor = document.getElementById("btn-mayor");
  const productCards = document.querySelectorAll("[data-producto-id]");

  function formatCOP(amount) {
    return "$" + Math.round(amount).toLocaleString("es-CO");
  }

  function setModalidadCatalogo(mode) {
    if (!btnDetal || !btnMayor) return;
    const isMayor = mode === "mayorista";
    btnDetal.classList.toggle("active-detal", !isMayor);
    btnMayor.classList.toggle("active-mayor", isMayor);
    btnDetal.setAttribute("aria-pressed", !isMayor ? "true" : "false");
    btnMayor.setAttribute("aria-pressed", isMayor ? "true" : "false");

    productCards.forEach((card) => {
      const prodId = card.dataset.productoId || "";
      const precio = Number(isMayor ? card.dataset.precioMayorista : card.dataset.precioDetal);
      const minimo = Number(card.dataset.minMayorista || "1");
      const unidad = card.dataset.unidadMayorista || "uds";
      const factor = isMayor ? 1.5 : 1.0;
      const puntos = Math.floor((precio / 1000) * factor);

      const priceTarget = card.querySelector(".js-price");
      const ptsTarget = card.querySelector(".js-points");
      const minTarget = card.querySelector(".js-minimo");
      const orderLink = card.querySelector(".js-order-link");

      if (priceTarget) priceTarget.textContent = formatCOP(precio);
      if (ptsTarget) ptsTarget.textContent = `+${puntos} pts Zorzal por unidad`;
      if (minTarget) {
        minTarget.textContent = isMayor ? `Mínimo ${minimo} ${unidad}` : "Desde 1 unidad";
      }
      if (orderLink) {
        const baseHref = orderLink.dataset.baseHref || "/portal";
        orderLink.href = `${baseHref}?producto=${encodeURIComponent(prodId)}&modalidad=${encodeURIComponent(mode)}`;
      }
    });
  }

  if (btnDetal && btnMayor) {
    btnDetal.addEventListener("click", () => setModalidadCatalogo("detal"));
    btnMayor.addEventListener("click", () => setModalidadCatalogo("mayorista"));
  }

  // 3. Copiar teléfono comercial
  document.querySelectorAll("[data-copy-phone]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const phone = btn.dataset.copyPhone || "";
      if (navigator.clipboard && phone) {
        navigator.clipboard.writeText(phone).catch(() => {});
      }
      const original = btn.dataset.originalLabel || btn.textContent;
      btn.dataset.originalLabel = original;
      btn.textContent = "Copiado";
      setTimeout(() => {
        btn.textContent = original;
      }, 1800);
    });
  });

  // 4. Mostrar / ocultar contraseña
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.togglePassword;
      const input = targetId ? document.getElementById(targetId) : null;
      if (!input) return;
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      btn.textContent = showing ? "Ver" : "Ocultar";
      btn.setAttribute("aria-pressed", showing ? "false" : "true");
    });
  });

  // 5. Autocompletado de cuentas demo (solo presente cuando DEMO_MODE=true)
  document.querySelectorAll("[data-demo-email]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const emailInput = document.getElementById("email");
      const passInput = document.getElementById("password");
      if (emailInput && passInput) {
        emailInput.value = btn.dataset.demoEmail || "";
        passInput.value = "Zorzal2026!";
        emailInput.focus();
      }
    });
  });

  // 6. Cotizador dinámico en Portal de Clientes y Panel Admin
  function bindQuoteCalculator(formId) {
    const form = document.getElementById(formId);
    if (!form) return;

    const prodSelect = form.querySelector("[data-quote-product]");
    const modSelect = form.querySelector("[data-quote-modalidad]");
    const qtyInput = form.querySelector("[data-quote-cantidad]");
    const clientSelect = form.querySelector("[data-quote-client]");
    const totalOut = form.querySelector("[data-quote-total]");
    const detailOut = form.querySelector("[data-quote-detail]");
    const pointsOut = form.querySelector("[data-quote-points]");
    const minHint = form.querySelector("[data-quote-min-hint]");

    if (!prodSelect || !modSelect || !qtyInput) return;

    function updateQuote(enforceMin) {
      const opt = prodSelect.options[prodSelect.selectedIndex];
      if (!opt) return;

      const isMayor = modSelect.value === "mayorista";
      const unitPrice = Number(isMayor ? opt.dataset.precioMayorista : opt.dataset.precioDetal) || 0;
      const minimo = Number(opt.dataset.minMayorista || "1");
      const minRequired = isMayor ? minimo : 1;

      qtyInput.min = String(minRequired);
      if (enforceMin && Number(qtyInput.value) < minRequired) {
        qtyInput.value = String(minRequired);
      }
      const qty = Math.max(1, Number(qtyInput.value) || 1);

      let descPct = 0;
      if (clientSelect) {
        const cOpt = clientSelect.options[clientSelect.selectedIndex];
        const pts = Number(cOpt?.dataset.puntos || "0");
        if (pts >= 600) descPct = 10;
        else if (pts >= 200 && !isMayor) descPct = 5;
      } else {
        descPct = Number(isMayor ? form.dataset.descMayorista : form.dataset.descDetal) || 0;
      }

      const subtotal = unitPrice * qty;
      const discount = Math.round(subtotal * (descPct / 100));
      const total = Math.max(0, subtotal - discount);
      const factor = isMayor ? 1.5 : 1.0;
      const estPoints = Math.floor((total / 1000) * factor);

      if (totalOut) totalOut.textContent = formatCOP(total);
      if (detailOut) {
        detailOut.textContent =
          descPct > 0
            ? `Subtotal ${formatCOP(subtotal)} · Descuento nivel (-${descPct}%): -${formatCOP(discount)}`
            : `${qty} × ${formatCOP(unitPrice)} (${isMayor ? "tarifa mayorista" : "tarifa al detal"})`;
      }
      if (pointsOut) {
        pointsOut.textContent = `+${estPoints} pts Zorzal al confirmar`;
      }
      if (minHint) {
        minHint.textContent = isMayor
          ? `Mínimo mayorista para esta presentación: ${minimo}.`
          : "Pedido al detal desde 1 unidad.";
      }
    }

    if (clientSelect) {
      clientSelect.addEventListener("change", () => {
        const cOpt = clientSelect.options[clientSelect.selectedIndex];
        if (cOpt?.dataset.tipo) {
          modSelect.value = cOpt.dataset.tipo;
        }
        updateQuote(true);
      });
    }

    prodSelect.addEventListener("change", () => updateQuote(true));
    modSelect.addEventListener("change", () => updateQuote(true));
    qtyInput.addEventListener("input", () => updateQuote(false));
    updateQuote(true);
  }

  bindQuoteCalculator("portal-order-form");
  bindQuoteCalculator("admin-sale-form");
});
