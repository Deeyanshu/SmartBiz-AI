/* ==========================================================================
   SmartBiz AI — Lightweight Accessible SVG Charts (Zero HTML Injection)
   All text nodes use textContent via DOM/SVG creation helpers.
   ========================================================================== */

const SVG_NS = "http://www.w3.org/2000/svg";

const STATUS_META = [
  { key: "new", label: "New", color: "#059669" },
  { key: "reviewed", label: "Reviewed", color: "#0D9488" },
  { key: "contacted", label: "Contacted", color: "#0284C7" },
  { key: "in_progress", label: "In Progress", color: "#D97706" },
  { key: "converted", label: "Converted", color: "#064E3B" },
  { key: "archived", label: "Archived", color: "#94A3B8" }
];

const PRIORITY_COLORS = {
  low: "#64748B",
  normal: "#059669",
  high: "#EA580C",
  urgent: "#DC2626"
};

const MONTH_SHORT = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
];

function svgEl(tag, attrs = {}, text = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v !== null && v !== undefined) {
      node.setAttribute(k, String(v));
    }
  }
  if (text !== null && text !== undefined) {
    node.textContent = String(text);
  }
  return node;
}

function htmlEl(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null && text !== undefined) {
    node.textContent = String(text);
  }
  return node;
}

function clearAndRenderEmpty(container, message) {
  if (!container) return;
  container.replaceChildren();
  const empty = htmlEl("div", "crm-chart-empty", message);
  container.appendChild(empty);
}

function pluralUnit(count, singular, plural) {
  const num = Number(count || 0);
  return `${num} ${num === 1 ? singular : plural}`;
}

function formatAxisLabel(raw, mode) {
  const text = String(raw || "");
  if (mode === "daily" && /^\d{4}-\d{2}-\d{2}$/.test(text)) {
    const parts = text.split("-");
    const mIdx = Number(parts[1]) - 1;
    const dNum = Number(parts[2]);
    return `${MONTH_SHORT[mIdx] || parts[1]} ${dNum}`;
  }
  if (mode === "weekly" && text.includes("-W")) {
    return text.split("-")[1] || text;
  }
  if (mode === "monthly" && /^\d{4}-\d{2}$/.test(text)) {
    const parts = text.split("-");
    const mIdx = Number(parts[1]) - 1;
    return `${MONTH_SHORT[mIdx] || parts[1]} '${parts[0].slice(2)}`;
  }
  return text;
}

function computeNiceYScale(rawMax) {
  const cleanMax = Math.max(1, Number(rawMax || 1));
  if (cleanMax <= 3) {
    return { niceMax: cleanMax, steps: cleanMax };
  }
  if (cleanMax <= 8) {
    const evenMax = cleanMax % 2 === 0 ? cleanMax : cleanMax + 1;
    return { niceMax: evenMax, steps: Math.min(4, evenMax) };
  }
  const step = Math.ceil(cleanMax / 4);
  return { niceMax: step * 4, steps: 4 };
}

/**
 * Render Daily / Weekly / Monthly SVG trend area + line chart with dynamic Y-axis.
 */
export function renderTrendChart(container, series, mode = "daily") {
  if (!container) return;
  const points = Array.isArray(series) ? series : [];
  const totalCount = points.reduce((sum, p) => sum + Number(p.count || 0), 0);

  if (points.length === 0 || totalCount === 0) {
    clearAndRenderEmpty(
      container,
      `No enquiry activity recorded in this ${mode} window yet.`
    );
    return;
  }

  container.replaceChildren();

  const legendRow = htmlEl("div", "crm-chart-legend-row");
  const legTotal = htmlEl("span", "crm-legend-item");
  const swTotal = htmlEl("span", "crm-legend-swatch");
  swTotal.style.backgroundColor = "#059669";
  legTotal.append(swTotal, document.createTextNode("Total Enquiries"));

  const legConv = htmlEl("span", "crm-legend-item");
  const swConv = htmlEl("span", "crm-legend-swatch");
  swConv.style.backgroundColor = "#064E3B";
  legConv.append(swConv, document.createTextNode("Converted"));

  const latest = points[points.length - 1];
  const tooltipPill = htmlEl(
    "span",
    "crm-chart-tooltip",
    `${formatAxisLabel(latest.label, mode)}: ${pluralUnit(latest.count, "enquiry", "enquiries")}, ${Number(latest.converted || 0)} converted`
  );
  legendRow.append(legTotal, legConv, tooltipPill);
  container.appendChild(legendRow);

  const isCompact = container.clientWidth > 0 && container.clientWidth < 580;
  const width = isCompact ? 420 : 960;
  const height = isCompact ? 195 : 220;
  const padLeft = 36;
  const padRight = 24;
  const padTop = 18;
  const padBottom = 32;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const rawMax = Math.max(
    1,
    ...points.map((p) => Number(p.count || 0)),
    ...points.map((p) => Number(p.converted || 0))
  );
  const { niceMax, steps: gridSteps } = computeNiceYScale(rawMax);

  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "crm-svg-chart",
    role: "img",
    "aria-label": `Enquiry volume and conversion trend (${mode})`
  });

  const defs = svgEl("defs");
  const grad = svgEl("linearGradient", {
    id: "crmTrendFill",
    x1: "0",
    y1: "0",
    x2: "0",
    y2: "1"
  });
  grad.append(
    svgEl("stop", { offset: "0%", "stop-color": "#059669", "stop-opacity": "0.24" }),
    svgEl("stop", { offset: "100%", "stop-color": "#059669", "stop-opacity": "0.02" })
  );
  defs.appendChild(grad);
  svg.appendChild(defs);

  // Dynamic integer Y-axis ticks & subtle grid lines
  for (let i = 0; i <= gridSteps; i++) {
    const ratio = i / gridSteps;
    const y = padTop + plotH - ratio * plotH;
    const tickVal = Math.round(niceMax * ratio);
    svg.appendChild(
      svgEl("line", {
        x1: padLeft,
        y1: y.toFixed(1),
        x2: width - padRight,
        y2: y.toFixed(1),
        stroke: i === 0 ? "#CBDAD2" : "#E6EFEA",
        "stroke-width": i === 0 ? 1.4 : 1
      })
    );
    svg.appendChild(
      svgEl(
        "text",
        {
          x: padLeft - 8,
          y: (y + 4).toFixed(1),
          "text-anchor": "end",
          fill: "#526963",
          "font-size": 11,
          "font-weight": 500
        },
        tickVal
      )
    );
  }

  const stepX = points.length > 1 ? plotW / (points.length - 1) : 0;
  const totalCoords = points.map((p, idx) => {
    const x = points.length > 1 ? padLeft + idx * stepX : padLeft + plotW / 2;
    const y = padTop + plotH - (Number(p.count || 0) / niceMax) * plotH;
    return { x, y, p, idx };
  });
  const convCoords = points.map((p, idx) => {
    const x = points.length > 1 ? padLeft + idx * stepX : padLeft + plotW / 2;
    const y = padTop + plotH - (Number(p.converted || 0) / niceMax) * plotH;
    return { x, y };
  });

  if (totalCoords.length > 1) {
    const linePath = totalCoords
      .map((c, idx) => `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`)
      .join(" ");
    const baseY = (padTop + plotH).toFixed(1);
    const areaPath = `${linePath} L${totalCoords[totalCoords.length - 1].x.toFixed(1)},${baseY} L${totalCoords[0].x.toFixed(1)},${baseY} Z`;

    svg.appendChild(svgEl("path", { d: areaPath, fill: "url(#crmTrendFill)" }));
    svg.appendChild(
      svgEl("path", {
        d: linePath,
        fill: "none",
        stroke: "#059669",
        "stroke-width": 2.75,
        "stroke-linecap": "round",
        "stroke-linejoin": "round"
      })
    );

    const convPath = convCoords
      .map((c, idx) => `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`)
      .join(" ");
    svg.appendChild(
      svgEl("path", {
        d: convPath,
        fill: "none",
        stroke: "#064E3B",
        "stroke-width": 2,
        "stroke-dasharray": "5 4",
        "stroke-linecap": "round"
      })
    );
  }

  const hoverRing = svgEl("circle", {
    cx: totalCoords[totalCoords.length - 1].x.toFixed(1),
    cy: totalCoords[totalCoords.length - 1].y.toFixed(1),
    r: 8,
    fill: "#059669",
    opacity: 0.18
  });
  svg.appendChild(hoverRing);

  const labelSkip = isCompact ? (points.length > 7 ? 3 : 2) : (points.length > 9 ? 2 : 1);
  totalCoords.forEach(({ x, y, p, idx }) => {
    if (idx % labelSkip === 0 || idx === points.length - 1) {
      svg.appendChild(
        svgEl(
          "text",
          {
            x: x.toFixed(1),
            y: height - 8,
            "text-anchor": "middle",
            fill: "#526963",
            "font-size": 11,
            "font-weight": 500
          },
          formatAxisLabel(p.label, mode)
        )
      );
    }

    const convY = convCoords[idx].y;
    svg.appendChild(
      svgEl("circle", {
        cx: x.toFixed(1),
        cy: convY.toFixed(1),
        r: 3.3,
        fill: "#064E3B",
        stroke: "#FFFFFF",
        "stroke-width": 1.4
      })
    );

    const dot = svgEl("circle", {
      cx: x.toFixed(1),
      cy: y.toFixed(1),
      r: 4.5,
      fill: "#059669",
      stroke: "#FFFFFF",
      "stroke-width": 2,
      tabindex: 0,
      style: "cursor: pointer;"
    });
    const inspectPoint = () => {
      hoverRing.setAttribute("cx", x.toFixed(1));
      hoverRing.setAttribute("cy", y.toFixed(1));
      tooltipPill.textContent =
        `${formatAxisLabel(p.label, mode)}: ${pluralUnit(p.count, "enquiry", "enquiries")}, ${Number(p.converted || 0)} converted`;
    };
    dot.addEventListener("mouseenter", inspectPoint);
    dot.addEventListener("focus", inspectPoint);
    svg.appendChild(dot);
  });

  container.appendChild(svg);
}

/**
 * Render clean horizontal progress breakdown for services or sources.
 */
export function renderHorizontalBreakdown(container, items, config) {
  if (!container) return;
  const rows = Array.isArray(items) ? items : [];
  const total = rows.reduce((sum, item) => sum + Number(item.count || 0), 0);
  if (rows.length === 0 || total === 0) {
    clearAndRenderEmpty(container, config.emptyMessage || "No data recorded in this period.");
    return;
  }

  container.replaceChildren();
  const list = htmlEl("div", "crm-bar-list");
  const maxItem = Math.max(1, ...rows.map((r) => Number(r.count || 0)));

  rows.forEach((item) => {
    const count = Number(item.count || 0);
    const labelText = config.getLabel(item);
    const metaText = config.getMeta ? config.getMeta(item, total) : `${count}`;
    const pct = Math.max(4, Math.round((count / maxItem) * 100));

    const row = htmlEl("div", "crm-bar-row");
    const meta = htmlEl("div", "crm-bar-meta");
    meta.append(
      htmlEl("span", "crm-bar-label", labelText),
      htmlEl("span", "crm-bar-val", metaText)
    );

    const track = htmlEl("div", "crm-bar-track");
    const fill = htmlEl("div", "crm-bar-fill");
    fill.style.width = `${count === 0 ? 0 : pct}%`;
    if (config.barColor) {
      fill.style.background = config.barColor;
    }
    track.appendChild(fill);
    row.append(meta, track);
    list.appendChild(row);
  });

  container.appendChild(list);
}

/**
 * Render segmented SVG donut chart across all six CRM statuses.
 */
export function renderStatusDonutChart(container, statusBreakdown) {
  if (!container) return;
  const counts = statusBreakdown || {};
  const entries = STATUS_META.map((item) => ({
    ...item,
    count: Number(counts[item.key] || 0)
  }));
  const total = entries.reduce((sum, item) => sum + item.count, 0);

  if (total === 0) {
    clearAndRenderEmpty(container, "No enquiries in this time window.");
    return;
  }

  container.replaceChildren();
  const layout = htmlEl("div", "crm-donut-layout");

  const size = 156;
  const cx = size / 2;
  const cy = size / 2;
  const radius = 56;
  const circumference = 2 * Math.PI * radius;

  const svg = svgEl("svg", {
    width: size,
    height: size,
    viewBox: `0 0 ${size} ${size}`,
    role: "img",
    "aria-label": "Enquiry status distribution"
  });

  svg.appendChild(
    svgEl("circle", {
      cx,
      cy,
      r: radius,
      fill: "none",
      stroke: "#ECFDF5",
      "stroke-width": 17
    })
  );

  let offset = 0;
  entries.forEach((seg) => {
    if (seg.count <= 0) return;
    const len = (seg.count / total) * circumference;
    svg.appendChild(
      svgEl("circle", {
        cx,
        cy,
        r: radius,
        fill: "none",
        stroke: seg.color,
        "stroke-width": 17,
        "stroke-dasharray": `${len.toFixed(2)} ${circumference.toFixed(2)}`,
        "stroke-dashoffset": (-offset).toFixed(2),
        transform: `rotate(-90 ${cx} ${cy})`
      })
    );
    offset += len;
  });

  svg.appendChild(
    svgEl(
      "text",
      {
        x: cx,
        y: cy - 2,
        "text-anchor": "middle",
        fill: "#102A25",
        "font-size": 21,
        "font-weight": 700
      },
      total
    )
  );
  svg.appendChild(
    svgEl(
      "text",
      {
        x: cx,
        y: cy + 15,
        "text-anchor": "middle",
        fill: "#526963",
        "font-size": 10.5,
        "font-weight": 600
      },
      total === 1 ? "Enquiry" : "Enquiries"
    )
  );

  const legend = htmlEl("div", "crm-donut-legend");
  entries.forEach((seg) => {
    const row = htmlEl("div", "crm-donut-row");
    const nameWrap = htmlEl("span", "crm-donut-name");
    const dot = htmlEl("span", "crm-legend-swatch");
    dot.style.backgroundColor = seg.color;
    nameWrap.append(dot, document.createTextNode(seg.label));
    const share = Math.round((seg.count / total) * 100);
    const val = htmlEl("span", "crm-donut-count", `${seg.count} (${share}%)`);
    row.append(nameWrap, val);
    legend.appendChild(row);
  });

  layout.append(svg, legend);
  container.appendChild(layout);
}

/**
 * Render priority distribution vertical column SVG chart with dynamic scaling.
 */
export function renderPriorityChart(container, priorityDistribution) {
  if (!container) return;
  const rows = Array.isArray(priorityDistribution) ? priorityDistribution : [];
  const total = rows.reduce((sum, item) => sum + Number(item.count || 0), 0);

  if (rows.length === 0 || total === 0) {
    clearAndRenderEmpty(container, "No priority records in this time window.");
    return;
  }

  container.replaceChildren();
  const width = 460;
  const height = 175;
  const padX = 28;
  const padTop = 24;
  const padBottom = 30;
  const plotH = height - padTop - padBottom;
  const maxVal = Math.max(1, ...rows.map((r) => Number(r.count || 0)));

  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "crm-svg-chart",
    role: "img",
    "aria-label": "Enquiry priority distribution"
  });

  svg.appendChild(
    svgEl("line", {
      x1: padX,
      y1: padTop + plotH,
      x2: width - padX,
      y2: padTop + plotH,
      stroke: "#DCE9E3",
      "stroke-width": 1.5
    })
  );

  const slotW = (width - padX * 2) / rows.length;
  const barW = Math.min(44, slotW * 0.56);

  rows.forEach((item, idx) => {
    const key = String(item.priority || "normal").toLowerCase();
    const count = Number(item.count || 0);
    const barH = count === 0 ? 4 : Math.max(12, (count / maxVal) * plotH);
    const x = padX + idx * slotW + (slotW - barW) / 2;
    const y = padTop + plotH - barH;
    const color = PRIORITY_COLORS[key] || "#059669";

    svg.appendChild(
      svgEl("rect", {
        x: x.toFixed(1),
        y: y.toFixed(1),
        width: barW.toFixed(1),
        height: barH.toFixed(1),
        rx: 6,
        fill: color,
        opacity: count === 0 ? 0.35 : 0.92
      })
    );

    svg.appendChild(
      svgEl(
        "text",
        {
          x: (x + barW / 2).toFixed(1),
          y: (y - 6).toFixed(1),
          "text-anchor": "middle",
          fill: "#102A25",
          "font-size": 12,
          "font-weight": 700
        },
        count
      )
    );

    const label = key.charAt(0).toUpperCase() + key.slice(1);
    svg.appendChild(
      svgEl(
        "text",
        {
          x: (x + barW / 2).toFixed(1),
          y: height - 9,
          "text-anchor": "middle",
          fill: "#526963",
          "font-size": 11,
          "font-weight": 600
        },
        label
      )
    );
  });

  container.appendChild(svg);
}
