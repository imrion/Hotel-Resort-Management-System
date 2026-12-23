(() => {
  const viewport = document.querySelector("[data-service-carousel]");
  const track = viewport?.querySelector("[data-service-track]");
  const controls = viewport?.querySelector("[data-service-controls]");
  const previous = controls?.querySelector("[data-service-prev]");
  const next = controls?.querySelector("[data-service-next]");
  if (!viewport || !track || !controls || !previous || !next) return;

  const sourceCards = [...track.querySelectorAll(".service-card")];
  const count = sourceCards.length;
  let sequence = sourceCards;
  let originalStart = 0;
  let activeIndex = 0;
  let copiesEachSide = 0;
  let moving = false;
  let moveTimer;
  let settleTimer;
  if (count < 2) {
    controls.hidden = true;
    track.classList.add("is-static");
    return;
  }

  const gapSize = () => parseFloat(getComputedStyle(track).columnGap) || 0;
  const cycleSize = () =>
    sourceCards.reduce(
      (sum, card) => sum + card.getBoundingClientRect().width,
      0,
    ) +
    gapSize() * count;
  const makeClone = (card) => {
    const clone = card.cloneNode(true);
    clone.dataset.carouselClone = "true";
    clone.setAttribute("aria-hidden", "true");
    clone.style.animation = "none";
    clone
      .querySelectorAll("a,button,[tabindex]")
      .forEach((node) => (node.tabIndex = -1));
    return clone;
  };
  const placeAt = (index) => {
    track.style.scrollBehavior = "auto";
    track.scrollLeft = sequence[index].offsetLeft;
    requestAnimationFrame(() => {
      track.style.scrollBehavior = "";
    });
  };
  const buildLoop = (logicalIndex = 0) => {
    track
      .querySelectorAll("[data-carousel-clone]")
      .forEach((card) => card.remove());
    const width = Math.max(1, cycleSize());
    copiesEachSide = Math.max(
      1,
      Math.ceil((track.clientWidth + width) / width),
    );
    const before = document.createDocumentFragment();
    const after = document.createDocumentFragment();
    for (let cycle = 0; cycle < copiesEachSide; cycle++) {
      sourceCards.forEach((card) => before.append(makeClone(card)));
      sourceCards.forEach((card) => after.append(makeClone(card)));
    }
    track.prepend(before);
    track.append(after);
    sequence = [...track.querySelectorAll(".service-card")];
    originalStart = copiesEachSide * count;
    activeIndex = originalStart + (((logicalIndex % count) + count) % count);
    placeAt(activeIndex);
    controls.hidden = false;
  };
  const nearestIndex = () => {
    let nearest = activeIndex;
    let distance = Infinity;
    sequence.forEach((card, index) => {
      const nextDistance = Math.abs(card.offsetLeft - track.scrollLeft);
      if (nextDistance < distance) {
        distance = nextDistance;
        nearest = index;
      }
    });
    return nearest;
  };
  const settle = () => {
    clearTimeout(settleTimer);
    clearTimeout(moveTimer);
    moving = false;
    activeIndex = nearestIndex();
    if (activeIndex >= originalStart + count) {
      activeIndex -= count;
      placeAt(activeIndex);
    } else if (activeIndex < originalStart) {
      activeIndex += count;
      placeAt(activeIndex);
    }
  };
  const move = (direction) => {
    if (moving) return;
    moving = true;
    activeIndex = Math.max(
      0,
      Math.min(sequence.length - 1, activeIndex + direction),
    );
    track.scrollTo({
      left: sequence[activeIndex].offsetLeft,
      behavior: "smooth",
    });
    moveTimer = setTimeout(settle, 700);
  };

  previous.addEventListener("click", () => move(-1));
  next.addEventListener("click", () => move(1));
  track.addEventListener(
    "scroll",
    () => {
      clearTimeout(settleTimer);
      settleTimer = setTimeout(settle, 160);
    },
    { passive: true },
  );
  track.addEventListener("scrollend", settle);
  window.setInterval(() => move(1), 3000);
  buildLoop();

  if ("ResizeObserver" in window) {
    let resizeTimer;
    new ResizeObserver(() => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        const width = Math.max(1, cycleSize());
        const required = Math.max(
          1,
          Math.ceil((track.clientWidth + width) / width),
        );
        if (required !== copiesEachSide)
          buildLoop((activeIndex - originalStart + count) % count);
      }, 100);
    }).observe(viewport);
  }
})();
