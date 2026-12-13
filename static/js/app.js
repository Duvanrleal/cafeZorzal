document.addEventListener("DOMContentLoaded", () => {
  // 0. Acceso oculto al panel administrativo desde el texto "Café Zorzal"
  const brandLogo = document.getElementById("brand-logo");
  if (brandLogo) {
    let tapCount = 0;
    let tapTimer = null;

    brandLogo.addEventListener("click", (event) => {
      // Acceso directo desde cualquier vista con Alt+Clic o Shift+Clic
      if (event.altKey || event.shiftKey) {
        event.preventDefault();
        window.location.href = "/admin";
        return;
      }

      // En la página principal, 3 clics rápidos abren /admin; 1 clic sube al inicio
      if (window.location.pathname === "/") {
        event.preventDefault();
        tapCount += 1;
        clearTimeout(tapTimer);

        if (tapCount >= 3) {
          tapCount = 0;
          window.location.href = "/admin";
          return;
        }

        tapTimer = setTimeout(() => {
          if (tapCount === 1) {
            window.scrollTo({ top: 0, behavior: "smooth" });
          }
          tapCount = 0;
        }, 700);
      }
    });
  }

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

  // 7. Efecto ambiental de humo de café flotante (estilo nieve suave)
  function initCoffeeSteamEffect() {
    const canvas = document.getElementById("coffee-steam-canvas");
    if (!canvas) return;
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let width = 0;
    let height = 0;
    let dpr = 1;
    let rafId = null;

    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    resize();
    window.addEventListener("resize", resize);

    const isMobile = width < 768;
    const puffCount = isMobile ? 18 : 30;
    const wispCount = isMobile ? 8 : 15;

    function createPuff(randomY) {
      const radius = 22 + Math.random() * 44;
      return {
        x: Math.random() * width,
        y: randomY ? Math.random() * height : height + radius + Math.random() * 80,
        radius,
        vy: 0.22 + Math.random() * 0.42,
        vxBase: (Math.random() - 0.5) * 0.18,
        swayAmp: 0.25 + Math.random() * 0.55,
        swayFreq: 0.004 + Math.random() * 0.007,
        phase: Math.random() * Math.PI * 2,
        maxAlpha: 0.08 + Math.random() * 0.11,
        warmTone: Math.random() > 0.45 ? "168, 124, 86" : "196, 158, 120",
      };
    }

    function createWisp(randomY) {
      const length = 42 + Math.random() * 58;
      return {
        x: Math.random() * width,
        y: randomY ? Math.random() * height : height + length + Math.random() * 90,
        length,
        curve: 7 + Math.random() * 12,
        lineWidth: 1.6 + Math.random() * 2.2,
        vy: 0.3 + Math.random() * 0.48,
        swayAmp: 0.35 + Math.random() * 0.55,
        swayFreq: 0.006 + Math.random() * 0.009,
        phase: Math.random() * Math.PI * 2,
        maxAlpha: 0.12 + Math.random() * 0.12,
      };
    }

    const puffs = Array.from({ length: puffCount }, () => createPuff(true));
    const wisps = Array.from({ length: wispCount }, () => createWisp(true));
    let tick = 0;

    function edgeFade(y, margin) {
      const topFade = Math.min(1, Math.max(0, (y + margin) / (height * 0.22 + margin)));
      const bottomFade = Math.min(1, Math.max(0, (height + margin - y) / (height * 0.18 + margin)));
      return topFade * bottomFade;
    }

    function render() {
      tick += 1;
      ctx.clearRect(0, 0, width, height);

      // Capa 1: nubecitas suaves de vapor de café
      for (let i = 0; i < puffs.length; i += 1) {
        const p = puffs[i];
        p.y -= p.vy;
        p.x += p.vxBase + Math.sin(tick * p.swayFreq + p.phase) * p.swayAmp;

        if (p.y < -p.radius * 1.5) {
          puffs[i] = createPuff(false);
          continue;
        }
        if (p.x < -p.radius) p.x = width + p.radius;
        if (p.x > width + p.radius) p.x = -p.radius;

        const alpha = p.maxAlpha * edgeFade(p.y, p.radius);
        if (alpha <= 0.003) continue;

        const grad = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.radius);
        grad.addColorStop(0, `rgba(${p.warmTone}, ${alpha.toFixed(3)})`);
        grad.addColorStop(0.55, `rgba(${p.warmTone}, ${(alpha * 0.45).toFixed(3)})`);
        grad.addColorStop(1, `rgba(${p.warmTone}, 0)`);

        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
        ctx.fill();
      }

      // Capa 2: hilos ondulantes de aroma de café
      ctx.lineCap = "round";
      for (let i = 0; i < wisps.length; i += 1) {
        const w = wisps[i];
        w.y -= w.vy;
        w.x += Math.sin(tick * w.swayFreq + w.phase) * w.swayAmp;

        if (w.y < -w.length * 1.5) {
          wisps[i] = createWisp(false);
          continue;
        }
        if (w.x < -40) w.x = width + 40;
        if (w.x > width + 40) w.x = -40;

        const alpha = w.maxAlpha * edgeFade(w.y, w.length);
        if (alpha <= 0.004) continue;

        const wave = Math.sin(tick * 0.02 + w.phase) * w.curve;
        const grad = ctx.createLinearGradient(w.x, w.y + w.length, w.x, w.y);
        grad.addColorStop(0, "rgba(154, 112, 76, 0)");
        grad.addColorStop(0.5, `rgba(154, 112, 76, ${alpha.toFixed(3)})`);
        grad.addColorStop(1, "rgba(154, 112, 76, 0)");

        ctx.strokeStyle = grad;
        ctx.lineWidth = w.lineWidth;
        ctx.beginPath();
        ctx.moveTo(w.x, w.y + w.length);
        ctx.bezierCurveTo(
          w.x + wave,
          w.y + w.length * 0.66,
          w.x - wave,
          w.y + w.length * 0.33,
          w.x + wave * 0.35,
          w.y
        );
        ctx.stroke();
      }

      rafId = window.requestAnimationFrame(render);
    }

    document.addEventListener("visibilitychange", () => {
      if (document.hidden && rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      } else if (!document.hidden && rafId === null) {
        rafId = window.requestAnimationFrame(render);
      }
    });

    rafId = window.requestAnimationFrame(render);
  }

  initCoffeeSteamEffect();
});
