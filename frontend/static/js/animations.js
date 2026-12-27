/* Shared resort motion system: GSAP + ScrollTrigger + Lenis, loaded without blocking core UI. */
(() => {
  const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)");
  const CDN = {
    gsap: "https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js",
    scrollTrigger:
      "https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/ScrollTrigger.min.js",
    lenis: "https://unpkg.com/lenis@1.3.30/dist/lenis.min.js",
  };
  const loaded = new Map();
  const loadScript = (src) => {
    if (loaded.has(src)) return loaded.get(src);
    const promise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.async = true;
      script.onload = resolve;
      script.onerror = () =>
        reject(new Error(`Could not load animation library: ${src}`));
      document.head.appendChild(script);
    });
    loaded.set(src, promise);
    return promise;
  };

  const visibleSoon = (element) =>
    element.getBoundingClientRect().top > window.innerHeight * 0.9;
  const connectLenis = () => {
    const { gsap, ScrollTrigger, Lenis } = window;
    if (
      REDUCED.matches ||
      !gsap ||
      !ScrollTrigger ||
      !Lenis ||
      window.resortLenis
    )
      return;
    const lenis = new Lenis({
      lerp: 0.085,
      smoothWheel: true,
      syncTouch: false,
    });
    window.resortLenis = lenis;
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add((time) => lenis.raf(time * 1000));
    gsap.ticker.lagSmoothing(0);
  };
  const startFallback = () => {
    if (REDUCED.matches || !("IntersectionObserver" in window)) return;
    const targets = document.querySelectorAll(
      ".section-head, .grid > *, .facts > *, .steps > *, .room-card, .editorial__copy, .service-card, .dish-card, .stat, .dash-grid > *, .table-wrap, .empty-state, .auth__form",
    );
    const observer = new IntersectionObserver(
      (entries) =>
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }),
      { threshold: 0.02, rootMargin: "0px 0px -32px 0px" },
    );
    targets.forEach((node) => {
      if (
        visibleSoon(node) &&
        !node.closest(".site-footer") &&
        !node.closest(".dish-grid") &&
        !node.closest(".room-card") &&
        !node.closest(".service-carousel") &&
        !node.closest("[data-scroll-pair]")
      ) {
        node.classList.add("reveal-on-scroll");
        observer.observe(node);
      }
    });
  };
  const startMotion = () => {
    const { gsap, ScrollTrigger, Lenis } = window;
    if (!gsap || !ScrollTrigger) return;
    gsap.registerPlugin(ScrollTrigger);

    const admin = Boolean(document.querySelector(".admin, [data-sidebar]"));
    const lift = admin ? 15 : 24;
    const duration = admin ? 0.58 : 0.78;

    // Reusable, guarded helpers so Django and static templates share one motion API.
    const reveal = (targets, trigger = targets, options = {}) => {
      const nodes = gsap.utils
        .toArray(targets)
        .filter(
          (node) =>
            !node.hidden &&
            visibleSoon(node) &&
            !node.closest("[data-scroll-pair]"),
        );
      if (!nodes.length) return;
      gsap.from(nodes, {
        autoAlpha: 0,
        y: options.y ?? lift,
        filter: "blur(3px)",
        duration: options.duration ?? duration,
        stagger: options.stagger ?? 0,
        ease: "power2.out",
        clearProps: "filter",
        scrollTrigger: {
          trigger,
          start: "top 88%",
          once: true,
          fastScrollEnd: true,
        },
      });
    };
    window.ResortMotion = { reveal, refresh: () => ScrollTrigger.refresh() };

    connectLenis();
    if (REDUCED.matches) return;

    // Hero entrance stays short; the admin interface uses smaller movement throughout.
    const hero = document.querySelector(".hero__story");
    if (hero && visibleSoon(hero))
      gsap.from(hero.children, {
        autoAlpha: 0,
        y: 18,
        duration: 0.68,
        stagger: 0.075,
        ease: "power2.out",
        delay: 0.12,
      });

    const groups = [
      ".extra-services__grid",
      ".dish-grid",
      ".steps",
      ".facts",
      ".dash-grid",
      ".grid--2",
      ".grid--3",
      ".grid--4",
    ];
    groups.forEach((selector) =>
      gsap.utils.toArray(selector).forEach((group) => {
        // Footer content stays visible and is excluded from overlapping grid staggers.
        if (
          group.closest(".site-footer") ||
          group.closest(".food-portal-shell") ||
          group.closest(".dining-page") ||
          group.closest(".extra-services") ||
          group.querySelector(".room-card")
        )
          return;
        const statRow =
          admin && group.matches(".grid--4") && group.querySelector(".stat");
        reveal(
          [...group.children].filter((node) => !node.hidden),
          group,
          {
            stagger: admin ? 0.055 : 0.09,
            y: statRow ? 0 : undefined,
          },
        );
      }),
    );

    const singles = [
      ".section-head",
      ".editorial__copy",
      ".editorial__image",
      ".editorial__note",
      "main > .page-head",
      ".table-wrap",
      ".empty-state",
      ".auth__art",
      ".auth__form",
    ].join(",");
    gsap.utils.toArray(singles).forEach((node) => reveal(node, node));

    // A restrained resort photo drift; disabled on small screens and reduced motion.
    const photo = document.querySelector(".home-photo");
    if (photo && window.matchMedia("(min-width: 900px)").matches) {
      gsap.fromTo(
        photo,
        { yPercent: 3 },
        {
          yPercent: -3,
          ease: "none",
          scrollTrigger: {
            trigger: photo,
            start: "top bottom",
            end: "bottom top",
            scrub: 0.6,
          },
        },
      );
    }
    document.fonts?.ready?.then(() => ScrollTrigger.refresh());
  };

  // CDN failures leave all page content visible and the existing UI scripts unaffected.
  if (REDUCED.matches) return;
  loadScript(CDN.lenis)
    .then(connectLenis)
    .catch((error) =>
      console.info(
        "[ResortMotion] Lenis unavailable; native scrolling remains enabled.",
        error,
      ),
    );
  loadScript(CDN.gsap)
    .then(() => loadScript(CDN.scrollTrigger))
    .then(startMotion)
    .catch((error) => {
      console.info("[ResortMotion] Using static page motion fallback.", error);
      startFallback();
    });
})();
