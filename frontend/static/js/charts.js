/* Dashboard charts drawn as SVG from <script type="application/json" id="chart-data">. */
(() => {
  if (document.documentElement.dataset.dashboardChartsScheduled) return;
  document.documentElement.dataset.dashboardChartsScheduled = "true";
  function initCharts() {
  const src = document.getElementById("chart-data");
  if (!src) return;
  let d;
  try {
    d = JSON.parse(src.textContent);
  } catch (error) {
    console.error("Invalid dashboard chart data", error);
    return;
  }
  const NS = "http://www.w3.org/2000/svg";
  const valid = (series) => series && Array.isArray(series.labels) &&
    Array.isArray(series.values) && series.labels.length === series.values.length &&
    series.values.every(Number.isFinite);
  const formatRevenue = (value) => "BDT " + value.toLocaleString("en-US", {
    maximumFractionDigits: 2,
  });
  const css = (n) =>
    getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const mk = (tag, attrs = {}, parent) => {
    const el = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
    parent && parent.appendChild(el);
    return el;
  };

  const barBox = document.querySelector('[data-chart="revenue"]');
  if (barBox && valid(d.revenue)) {
    barBox.replaceChildren();
    const W = 520,
      H = 230,
      pad = 30,
      vals = d.revenue.values,
      max = Math.max(0, ...vals),
      min = Math.min(0, ...vals),
      range = max - min || 1,
      yFor = (value) => H - pad - ((H - pad * 2) * (value - min)) / range,
      bw = (W - pad * 2) / Math.max(vals.length, 1);
    const svg = mk(
      "svg",
      {
        viewBox: `0 0 ${W} ${H}`,
        role: "img",
        "aria-label": "Revenue by month",
      },
      barBox,
    );
    [0, 0.5, 1].forEach((f) => {
      const y = H - pad - (H - pad * 2) * f;
      mk(
        "line",
        { x1: pad, x2: W - pad, y1: y, y2: y, stroke: css("--line") },
        svg,
      );
    });
    vals.forEach((v, i) => {
      const h = Math.abs(yFor(v) - yFor(0)),
        x = pad + i * bw + bw * 0.2;
      const bar = mk(
        "rect",
        {
          x,
          y: Math.min(yFor(v), yFor(0)),
          width: bw * 0.6,
          height: h,
          rx: 4,
          fill: css("--lagoon-2"),
        },
        svg,
      );
      mk("title", {}, bar).textContent =
        `${d.revenue.labels[i]}: ${formatRevenue(v)}`;
      mk(
        "text",
        {
          x: x + bw * 0.3,
          y: H - 10,
          "text-anchor": "middle",
          "font-size": 12,
          fill: css("--muted"),
        },
        svg,
      ).textContent = d.revenue.labels[i];
    });
  }

  const donut = document.querySelector('[data-chart="status"]');
  if (donut && valid(d.status) && d.status.values.every((value) => value >= 0)) {
    donut.replaceChildren();
    const colors = [
      css("--gold"),
      css("--ok"),
      css("--danger"),
      css("--muted"),
      css("--lagoon"),
    ];
    const total = d.status.values.reduce((a, b) => a + b, 0),
      R = 60,
      C = 2 * Math.PI * R;
    let offset = 0;
    const svg = mk(
      "svg",
      {
        viewBox: "0 0 160 160",
        role: "img",
        "aria-label": "Bookings by status",
      },
      donut,
    );
    d.status.values.forEach((v, i) => {
      const len = total ? (C * v) / total : 0;
      mk(
        "circle",
        {
          cx: 80,
          cy: 80,
          r: R,
          fill: "none",
          stroke: colors[i],
          "stroke-width": 22,
          "stroke-dasharray": `${len} ${C - len}`,
          "stroke-dashoffset": -offset,
          transform: "rotate(-90 80 80)",
        },
        svg,
      );
      offset += len;
    });
    mk(
      "text",
      {
        x: 80,
        y: 87,
        "text-anchor": "middle",
        "font-size": 24,
        fill: css("--ink"),
      },
      svg,
    ).textContent = total;
    const legend = document.querySelector("[data-chart-legend]");
    if (!legend) return;
    legend.replaceChildren();
    d.status.labels.forEach((l, i) => {
      const li = document.createElement("li"),
        dot = document.createElement("span"),
        b = document.createElement("b");
      dot.style.background = colors[i];
      b.textContent = d.status.values[i];
      li.append(dot, l, b);
      legend.appendChild(li);
    });
  }
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initCharts, { once: true });
  } else {
    initCharts();
  }
})();
