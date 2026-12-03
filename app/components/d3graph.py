"""Interactive D3.js network graph, rendered inside Streamlit.

Used for the promo impact map (where units come from and go to) and for knowledge graph
answers in the Copilot. Nodes can be dragged; hover shows details.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from app.components.embed import html_iframe

VENDOR = Path(__file__).resolve().parents[1] / "static" / "vendor"


@cache
def d3_source() -> str:
    """D3 v7.9.0 ships with the repo (app/static/vendor), so the app works offline."""
    return (VENDOR / "d3.min.js").read_text(encoding="utf-8")


KIND_COLORS = {
    "center": "#86868B",
    "gain": "#0071E3",
    "loss": "#F56300",
    "neutral": "#C7C7CC",
    "Product": "#0071E3",
    "Category": "#5E5CE6",
    "Channel": "#248A3D",
    "Vendor": "#8944AB",
    "Promo": "#F56300",
    "Event": "#C4161C",
    "Document": "#8E8E93",
    "Banana": "#3A3A3C",
}

TEMPLATE = """
<div id="wrap" style="position:relative;width:100%;height:__H__px;font-family:Inter,system-ui,sans-serif;">
  <svg id="g" width="100%" height="__H__"></svg>
  <div id="tip" style="position:absolute;pointer-events:none;opacity:0;background:rgba(29,29,31,.92);color:#fff;
       padding:8px 12px;border-radius:10px;font-size:12px;max-width:260px;line-height:1.4;
       box-shadow:0 4px 14px rgba(0,0,0,.2);transition:opacity .15s"></div>
  <div id="legend" style="position:absolute;left:8px;top:6px;font-size:12px;color:#444"></div>
  <div id="err" style="display:none;padding:20px;color:#666">The interactive map could not load D3.js.</div>
</div>
<script>__D3SRC__</script>
<script>
(function(){
  if (typeof d3 === "undefined") { document.getElementById("err").style.display="block"; return; }
  const data = __DATA__;
  const colors = __COLORS__;
  const svg = d3.select("#g");
  let W = document.getElementById("wrap").clientWidth || 900; const H = __H__;
  const sideX = d => W / 2 + (d.side || 0) * W * 0.32;
  data.nodes.forEach((d, i) => { d.x = sideX(d) + (Math.random() - .5) * 40; d.y = H / 2 + (i % 5 - 2) * 40; });
  svg.append("defs").html(`<style>
     @keyframes dash { to { stroke-dashoffset: -20; } }
     .flow { stroke-dasharray: 6 4; animation: dash 1s linear infinite; }
  </style>`);
  const vals = data.links.map(d => Math.abs(d.value || 1));
  const maxV = d3.max(vals) || 1, minV = d3.min(vals) || 1;
  // Equal weights (for example a knowledge graph): draw thin lines.
  const wScale = maxV === minV ? (() => 2.2) : d3.scaleSqrt().domain([0, maxV]).range([1.5, 16]);
  const maxN = d3.max(data.nodes, d => Math.abs(d.value || 1)) || 1;
  const rScale = d3.scaleSqrt().domain([0, maxN]).range([10, 38]);
  const sim = d3.forceSimulation(data.nodes)
    .force("link", d3.forceLink(data.links).id(d => d.id).distance(__DIST__))
    .force("charge", d3.forceManyBody().strength(-520))
    .force("center", d3.forceCenter(W/2, H/2))
    .force("x", d3.forceX(sideX).strength(d => d.side === undefined ? 0.02 : 0.35))
    .force("y", d3.forceY(H / 2).strength(0.06))
    .force("collide", d3.forceCollide().radius(d => rScale(Math.abs(d.value||1)) + 26));
  const link = svg.append("g").selectAll("line").data(data.links).join("line")
    .attr("stroke", d => colors[d.kind] || "#B0B4BA").attr("stroke-opacity", .75)
    .attr("stroke-width", d => wScale(Math.abs(d.value || 1)))
    .attr("class", d => d.animate ? "flow" : null);
  const linkLabel = svg.append("g").selectAll("text").data(data.links).join("text")
    .text(d => data.links.length <= 16 ? (d.label || "") : "").attr("font-size", 11).attr("fill", "#555").attr("text-anchor", "middle");
  const tip = d3.select("#tip");
  const node = svg.append("g").selectAll("g").data(data.nodes).join("g").style("cursor", "grab")
    .call(d3.drag()
      .on("start", (e, d) => { if (!e.active) sim.alphaTarget(.3).restart(); d.fx = d.x; d.fy = d.y; })
      .on("drag", (e, d) => { d.fx = e.x; d.fy = e.y; })
      .on("end", (e, d) => { if (!e.active) sim.alphaTarget(0); d.fx = null; d.fy = null; }))
    .on("mouseover", (e, d) => { tip.style("opacity", 1).html(d.tooltip || d.label); })
    .on("mousemove", (e) => { tip.style("left", (e.offsetX + 14) + "px").style("top", (e.offsetY + 10) + "px"); })
    .on("mouseout", () => tip.style("opacity", 0));
  node.append("circle").attr("r", d => rScale(Math.abs(d.value || 1)))
    .attr("fill", d => colors[d.kind] || "#999").attr("fill-opacity", .9)
    .attr("stroke", "#fff").attr("stroke-width", 2.5);
  node.append("text").text(d => d.label).attr("text-anchor", "middle")
    .attr("dy", d => rScale(Math.abs(d.value || 1)) + 15).attr("font-size", 12.5)
    .attr("font-weight", 600).attr("fill", "#1F2328");
  node.append("text").text(d => d.sub || "").attr("text-anchor", "middle")
    .attr("dy", d => rScale(Math.abs(d.value || 1)) + 30).attr("font-size", 11.5)
    .attr("fill", d => d.kind === "loss" ? "#B35400" : d.kind === "gain" ? "#0071E3" : "#6E6E73");
  sim.on("tick", () => {
    data.nodes.forEach(d => { d.x = Math.max(50, Math.min(W - 50, d.x)); d.y = Math.max(30, Math.min(H - 45, d.y)); });
    link.attr("x1", d => d.source.x).attr("y1", d => d.source.y).attr("x2", d => d.target.x).attr("y2", d => d.target.y);
    linkLabel.attr("x", d => (d.source.x + d.target.x) / 2).attr("y", d => (d.source.y + d.target.y) / 2 - 4);
    node.attr("transform", d => `translate(${d.x},${d.y})`);
  });
  // Tabs hide the iframe at first. When it gets its real width, re-layout.
  new ResizeObserver(() => {
    const w = document.getElementById("wrap").clientWidth;
    if (w && Math.abs(w - W) > 20) {
      W = w; sim.force("center", d3.forceCenter(W/2, H/2)).force("x").x(sideX);
      sim.alpha(0.9).restart();
    }
  }).observe(document.getElementById("wrap"));
  const kinds = [...new Set(data.nodes.map(d => d.legend).filter(Boolean))];
  document.getElementById("legend").innerHTML = kinds.map(k =>
    `<span style="display:inline-flex;align-items:center;margin-right:12px">
      <span style="width:10px;height:10px;border-radius:50%;background:${colors[k]||'#999'};margin-right:5px"></span>${k}</span>`).join("");
})();
</script>
"""


def render(nodes: list[dict], links: list[dict], height: int = 460, distance: int = 150) -> None:
    html = (
        TEMPLATE.replace("__H__", str(height))
        .replace("__DIST__", str(distance))
        .replace("__DATA__", json.dumps({"nodes": nodes, "links": links}).replace("</", "<\\/"))
        .replace("__COLORS__", json.dumps(KIND_COLORS))
    )
    html = html.replace("__D3SRC__", d3_source())  # last, so its text is never touched
    html_iframe(html, height + 10)
