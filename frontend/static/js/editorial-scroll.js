(() => {
  const sections = [...document.querySelectorAll("[data-scroll-pair]")]
    .map((section) => ({
      section,
      copy: section.querySelector("[data-scroll-copy]"),
      visual: section.querySelector("[data-scroll-visual]"),
    }))
    .filter((pair) => pair.copy && pair.visual);
  if (
    !sections.length ||
    matchMedia("(prefers-reduced-motion: reduce)").matches
  )
    return;

  let frame = 0;
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  const update = () => {
    frame = 0;
    const viewportHeight = window.innerHeight || 1;
    const travel = Math.min(76, Math.max(28, window.innerWidth * 0.055));
    sections.forEach(({ section, copy, visual }) => {
      const bounds = section.getBoundingClientRect();
      const progress = clamp(
        (viewportHeight - bounds.top) / (viewportHeight + bounds.height),
        0,
        1,
      );
      const presence = Math.sin(Math.PI * progress);
      const offset = travel * (1 - presence);
      const opacity = 0.28 + 0.72 * presence;
      copy.style.translate = `${-offset}px 0`;
      visual.style.translate = `${offset}px 0`;
      copy.style.opacity = opacity;
      visual.style.opacity = opacity;
    });
  };
  const schedule = () => {
    if (!frame) frame = requestAnimationFrame(update);
  };

  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule);
  update();
})();
