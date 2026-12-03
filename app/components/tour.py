"""Guided product tour with Driver.js.

Streamlit renders components in an iframe. The script below loads Driver.js into the main
page and highlights elements by their Streamlit key class (`st-key-<key>`).
The tour starts by itself on a viewer's first visit (remembered in localStorage) and again
whenever the user clicks "Take the tour".
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from app.components.embed import html_iframe

VENDOR = Path(__file__).resolve().parents[1] / "static" / "vendor"


@cache
def _assets() -> tuple[str, str]:
    """Driver.js v1.3.1 ships with the repo (app/static/vendor), so the tour works offline."""
    return (VENDOR / "driver.js.iife.js").read_text(encoding="utf-8"), (VENDOR / "driver.css").read_text(encoding="utf-8")


SIMULATOR_STEPS = [
    {
        "element": ".st-key-tour_plan",
        "title": "1. Plan your promo",
        "description": "Pick a product, a channel, dates and a discount. Or load a past promo to replay it.",
    },
    {
        "element": ".st-key-tour_funding",
        "title": "2. Who pays?",
        "description": "Banana, the vendor and the platform can share the discount. Only Banana's share costs Banana money.",
    },
    {
        "element": ".st-key-tour_verdict",
        "title": "3. The answer",
        "description": "Green means the promo makes money for Banana after every effect. Red means it loses money, even if units go up.",
    },
    {
        "element": ".st-key-tour_kpis",
        "title": "4. Key numbers",
        "description": "Extra units, truly new units, the discount cost, and the break-even discount.",
    },
    {
        "element": ".st-key-tour_tabs",
        "title": "5. See why",
        "description": "The profit bridge shows each effect in SGD. The impact map shows where the extra units come from. Drag the circles.",
    },
    {
        "element": ".st-key-tour_save",
        "title": "6. Compare plans",
        "description": "Save up to three plans and compare them side by side on the Compare page.",
    },
    {
        "element": "header[data-testid='stHeader']",
        "title": "7. Ask the Copilot",
        "description": "Ask questions in plain English about sales, promos, vendors and campaign reviews. Every answer shows its sources.",
    },
]

TEMPLATE = """
<script>
(function () {
  const P = window.parent, doc = P.document;
  const steps = __STEPS__, force = __FORCE__, key = "bpl_tour_seen___NAME__";
  function load(cb) {
    if (P.driver && P.driver.js) return cb();
    if (!doc.getElementById("driver-css")) {
      const l = doc.createElement("style"); l.id = "driver-css"; l.textContent = __CSS__;
      doc.head.appendChild(l);
      const st = doc.createElement("style");
      st.textContent = `.driver-popover{border-radius:18px;font-family:Inter,system-ui,sans-serif;max-width:340px;padding:20px}
        .driver-popover-title{font-size:17px;font-weight:700}
        .driver-popover-description{font-size:14px;line-height:1.45;color:#333}
        .driver-popover-next-btn{background:#0A66D6!important;color:#FFFFFF!important;text-shadow:none!important;border:none!important;font-weight:600}
        .driver-popover-progress-text{color:#888}`;
      doc.head.appendChild(st);
    }
    const s = doc.createElement("script"); s.textContent = __JS__; doc.head.appendChild(s); cb();
  }
  let seen = false;
  try { seen = P.localStorage.getItem(key) === "1"; } catch (e) {}
  if (!force && seen) return;
  load(function () {
    // Wait until the page has drawn the first target.
    let tries = 0;
    const t = setInterval(function () {
      tries += 1;
      if (doc.querySelector(steps[0].element) || tries > 40) {
        clearInterval(t);
        const present = steps.filter(s => doc.querySelector(s.element)).map(s => ({
          element: s.element, popover: { title: s.title, description: s.description }
        }));
        if (!present.length) return;
        const d = P.driver.js.driver({ showProgress: true, animate: true, allowClose: true,
          overlayOpacity: 0.55, stagePadding: 6, stageRadius: 10,
          nextBtnText: "Next →", prevBtnText: "← Back", doneBtnText: "Got it", steps: present });
        d.drive();
        try { P.localStorage.setItem(key, "1"); } catch (e) {}
      }
    }, 250);
  });
})();
</script>
"""


def run(steps: list[dict], name: str, force: bool = False, nonce: int = 0) -> None:
    js, css = _assets()
    html = (
        TEMPLATE.replace("__STEPS__", json.dumps(steps))
        .replace("__FORCE__", "true" if force else "false")
        .replace("__NAME__", name)
        .replace("__CSS__", json.dumps(css))
    )
    # Insert the library last, and escape "</" so it cannot close the script tag early.
    html = html.replace("__JS__", json.dumps(js).replace("</", "<\\/"))
    # The nonce makes Streamlit re-create the iframe, so the tour runs again on request.
    html_iframe(html + f"<!-- {nonce} -->", 0)
