"""3D interactive agent topology visualizer, radial gauges, and glassmorphic UI components."""

from __future__ import annotations

import html
import json
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

_HTML_3D_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  html, body {
    margin: 0;
    padding: 0;
    background: transparent;
    overflow: hidden;
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
  }
  #wrap {
    position: relative;
    width: 100%;
    height: __HEIGHT_PX__px;
    border-radius: 16px;
    background: radial-gradient(circle at 50% 35%, #172554 0%, #090d1a 70%, #05070f 100%);
    border: 1px solid rgba(99, 102, 241, 0.38);
    box-shadow: 0 18px 45px rgba(0, 0, 0, 0.55), inset 0 0 40px rgba(59, 130, 246, 0.14);
    cursor: grab;
    user-select: none;
  }
  #wrap:active { cursor: grabbing; }
  canvas { display: block; width: 100%; height: 100%; }
  .hud {
    position: absolute;
    top: 12px;
    left: 16px;
    font-size: 12px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #93c5fd;
    background: rgba(15, 23, 42, 0.72);
    padding: 5px 11px;
    border-radius: 999px;
    border: 1px solid rgba(147, 197, 253, 0.25);
    pointer-events: none;
  }
  .hint {
    position: absolute;
    bottom: 10px;
    right: 14px;
    font-size: 11px;
    color: #64748b;
    pointer-events: none;
  }
</style>
</head>
<body>
<div id="wrap">
  <div class="hud">__HUD_TEXT__</div>
  <div class="hint">Drag to rotate 3D view</div>
  <canvas id="scene"></canvas>
</div>
<script>
(function() {
  const STATUSES = __STATUSES_JSON__;
  const LAST_NODE = __LAST_NODE_JSON__;
  const DONE = __DONE_JSON__;

  const canvas = document.getElementById("scene");
  const wrap = document.getElementById("wrap");
  const ctx = canvas.getContext("2d");

  function resize() {
    const dpr = window.devicePixelRatio || 1;
    canvas.width = wrap.clientWidth * dpr;
    canvas.height = wrap.clientHeight * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  resize();
  window.addEventListener("resize", resize);

  const COLOR_MAP = {
    pending: "#64748b",
    idle: "#64748b",
    running: "#3b82f6",
    in_progress: "#3b82f6",
    completed: "#22c55e",
    done: "#22c55e",
    passed: "#22c55e",
    failed: "#ef4444",
    error: "#ef4444",
    skipped: "#94a3b8"
  };

  const nodes = [
    { id: "planner",  label: "1. Planner",  x: -165, y: -45, z: 75 },
    { id: "coder",    label: "2. Coder",    x: -75,  y:  55, z: -85 },
    { id: "reviewer", label: "3. Reviewer", x:  55,  y: -55, z: -90 },
    { id: "tester",   label: "4. Tester",   x:  165, y:  35, z: 55 },
    { id: "debugger", label: "5. Debugger", x:  0,   y:  85, z: 125 }
  ];

  const edges = [
    [0, 1, false],
    [1, 2, false],
    [2, 3, false],
    [2, 1, true],
    [3, 4, true],
    [4, 2, true]
  ];

  const stars = Array.from({ length: 65 }, () => ({
    x: (Math.random() - 0.5) * 520,
    y: (Math.random() - 0.5) * 280,
    z: (Math.random() - 0.5) * 420,
    r: Math.random() * 1.6 + 0.4
  }));

  let rotY = 0.25;
  let rotX = 0.18;
  let dragging = false;
  let lastX = 0, lastY = 0;

  wrap.addEventListener("pointerdown", (e) => {
    dragging = true;
    lastX = e.clientX;
    lastY = e.clientY;
  });
  window.addEventListener("pointerup", () => { dragging = false; });
  window.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    rotY += (e.clientX - lastX) * 0.008;
    rotX += (e.clientY - lastY) * 0.008;
    rotX = Math.max(-0.9, Math.min(0.9, rotX));
    lastX = e.clientX;
    lastY = e.clientY;
  });

  function project(x, y, z, w, h) {
    const cy = Math.cos(rotY), sy = Math.sin(rotY);
    const cx = Math.cos(rotX), sx = Math.sin(rotX);

    const x1 = x * cy - z * sy;
    const z1 = x * sy + z * cy;
    const y2 = y * cx - z1 * sx;
    const z2 = y * sx + z1 * cx;

    const fov = 460;
    const dist = fov + z2 + 90;
    const scale = fov / Math.max(120, dist);
    return {
      sx: w / 2 + x1 * scale,
      sy: h / 2 + y2 * scale,
      scale,
      z: z2
    };
  }

  let t = 0;
  function frame() {
    t += 0.02;
    if (!dragging) rotY += 0.0038;

    const w = wrap.clientWidth;
    const h = wrap.clientHeight;
    ctx.clearRect(0, 0, w, h);

    for (const s of stars) {
      const p = project(s.x, s.y, s.z, w, h);
      ctx.fillStyle = "rgba(148, 163, 184, 0.35)";
      ctx.beginPath();
      ctx.arc(p.sx, p.sy, s.r * p.scale, 0, Math.PI * 2);
      ctx.fill();
    }

    const projected = nodes.map((n, idx) => {
      const status = (STATUSES[n.id] || "pending").toLowerCase();
      const active = !DONE && LAST_NODE.toLowerCase().includes(n.id);
      const bob = Math.sin(t * 2 + idx) * 4;
      const p = project(n.x, n.y + bob, n.z, w, h);
      return { ...n, ...p, status, active, color: COLOR_MAP[status] || "#64748b" };
    });

    for (const [i, j, isFeedback] of edges) {
      const a = projected[i];
      const b = projected[j];
      ctx.save();
      ctx.strokeStyle = isFeedback ? "rgba(245, 158, 11, 0.35)" : "rgba(96, 165, 250, 0.45)";
      ctx.lineWidth = isFeedback ? 1.5 : 2.2;
      if (isFeedback) ctx.setLineDash([5, 5]);
      ctx.beginPath();
      ctx.moveTo(a.sx, a.sy);
      ctx.lineTo(b.sx, b.sy);
      ctx.stroke();
      ctx.restore();

      const progress = (t * (isFeedback ? 0.5 : 0.85) + i * 0.25) % 1;
      const px = a.sx + (b.sx - a.sx) * progress;
      const py = a.sy + (b.sy - a.sy) * progress;
      ctx.fillStyle = isFeedback ? "#fbbf24" : "#38bdf8";
      ctx.beginPath();
      ctx.arc(px, py, 3.2, 0, Math.PI * 2);
      ctx.fill();
    }

    projected.sort((a, b) => b.z - a.z);

    for (const n of projected) {
      const baseR = 20 * n.scale;
      const pulse = n.active ? Math.sin(t * 5) * 5 : 0;

      const grad = ctx.createRadialGradient(n.sx, n.sy, baseR * 0.2, n.sx, n.sy, baseR * 2.2 + pulse);
      grad.addColorStop(0, n.color);
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(n.sx, n.sy, baseR * 2.2 + pulse, 0, Math.PI * 2);
      ctx.fill();

      const sphere = ctx.createRadialGradient(
        n.sx - baseR * 0.35, n.sy - baseR * 0.35, baseR * 0.15,
        n.sx, n.sy, baseR
      );
      sphere.addColorStop(0, "#ffffff");
      sphere.addColorStop(0.35, n.color);
      sphere.addColorStop(1, "#0f172a");
      ctx.fillStyle = sphere;
      ctx.beginPath();
      ctx.arc(n.sx, n.sy, baseR, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = "rgba(255,255,255,0.45)";
      ctx.lineWidth = 1.2;
      ctx.stroke();

      ctx.font = "600 " + Math.max(11, Math.round(12 * n.scale)) + "px Segoe UI, sans-serif";
      ctx.textAlign = "center";
      ctx.fillStyle = "#f8fafc";
      ctx.fillText(n.label, n.sx, n.sy + baseR + 16);
    }

    requestAnimationFrame(frame);
  }
  frame();
})();
</script>
</body>
</html>
"""


def inject_3d_theme() -> None:
    """Inject modern 3D glassmorphic card and hero styling."""
    st.markdown(
        """
        <style>
        .hero-box {
            padding: 20px 24px;
            border-radius: 16px;
            background: linear-gradient(135deg, rgba(30,58,138,0.58) 0%, rgba(15,23,42,0.92) 60%, rgba(88,28,135,0.48) 100%);
            border: 1px solid rgba(99, 102, 241, 0.38);
            box-shadow: 0 12px 32px rgba(0, 0, 0, 0.38);
            margin-bottom: 16px;
        }
        .hero-title {
            font-size: 2rem;
            font-weight: 800;
            background: linear-gradient(90deg, #e0f2fe, #93c5fd, #c4b5fd);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin: 0;
        }
        .hero-sub {
            color: #cbd5e1;
            font-size: 0.95rem;
            margin-top: 6px;
        }
        .card-3d {
            border-radius: 14px;
            padding: 14px;
            background: linear-gradient(160deg, rgba(30,41,59,0.88), rgba(15,23,42,0.96));
            box-shadow: 0 10px 24px rgba(0,0,0,0.4), inset 0 1px 0 rgba(255,255,255,0.08);
            transition: transform 0.22s ease, box-shadow 0.22s ease;
            min-height: 132px;
        }
        .card-3d:hover {
            transform: perspective(700px) translateY(-4px) rotateX(3deg);
            box-shadow: 0 16px 32px rgba(59,130,246,0.24);
        }
        .gauge-card {
            border-radius: 14px;
            padding: 14px 18px;
            background: linear-gradient(155deg, rgba(15,23,42,0.92), rgba(30,41,59,0.75));
            border: 1px solid rgba(148,163,184,0.22);
            display: flex;
            align-items: center;
            gap: 16px;
            box-shadow: 0 10px 24px rgba(0,0,0,0.35);
        }
        .comms-msg {
            border-left: 3px solid #38bdf8;
            padding: 10px 14px;
            margin-bottom: 10px;
            border-radius: 0 10px 10px 0;
            background: rgba(15, 23, 42, 0.72);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_hero_header() -> None:
    st.markdown(
        """
        <div class="hero-box">
            <div class="hero-title">Multi-Agent Software Development System</div>
            <div class="hero-sub">
                Autonomous 5-Agent Engineering Team • Planner • Coder • Reviewer • Sandbox Tester • Debugger
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_3d_agent_network(
    statuses: dict[str, str],
    last_node: str,
    done: bool,
    height: int = 330,
    hud_text: str = "3D LangGraph Agent Topology • Live",
) -> None:
    """Render an interactive 3D rotating topology graph of the 5 agents."""
    html_code = (
        _HTML_3D_TEMPLATE
        .replace("__HEIGHT_PX__", str(height))
        .replace("__HUD_TEXT__", html.escape(hud_text))
        .replace("__STATUSES_JSON__", json.dumps(statuses))
        .replace("__LAST_NODE_JSON__", json.dumps(last_node or ""))
        .replace("__DONE_JSON__", json.dumps(bool(done)))
    )
    components.html(html_code, height=height + 15)


def render_kpi_bar(
    code_files: dict[str, str],
    test_files: dict[str, str],
    review: dict[str, Any],
    test_result: dict[str, Any],
) -> None:
    """Display compact summary metrics across generated artifacts."""
    total_files = len(code_files) + len(test_files)
    total_lines = sum(len(c.splitlines()) for c in {**code_files, **test_files}.values())
    score = review.get("quality_score")
    total_t = test_result.get("total_tests", 0)
    passed_t = test_result.get("passed_tests", 0)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Generated Files", total_files)
    k2.metric("Lines of Code", total_lines)
    k3.metric("Review Score", f"{score}/10" if score is not None else "Pending")
    k4.metric("Tests Passed", f"{passed_t}/{total_t}" if total_t else ("Passed" if test_result.get("passed") else "Pending"))


def _svg_gauge(percent: float, color: str, center_text: str, title: str, subtitle: str) -> str:
    pct = max(0.0, min(100.0, percent))
    radius = 30
    circumference = 2 * 3.14159 * radius
    offset = circumference * (1 - pct / 100.0)
    return f"""
    <div class="gauge-card">
        <svg width="78" height="78" viewBox="0 0 78 78">
            <circle cx="39" cy="39" r="{radius}" stroke="#1e293b" stroke-width="7" fill="none" />
            <circle cx="39" cy="39" r="{radius}" stroke="{color}" stroke-width="7" fill="none"
                stroke-linecap="round"
                stroke-dasharray="{circumference:.1f}"
                stroke-dashoffset="{offset:.1f}"
                transform="rotate(-90 39 39)" />
            <text x="39" y="44" text-anchor="middle" fill="#f8fafc" font-size="14" font-weight="700">{html.escape(center_text)}</text>
        </svg>
        <div>
            <div style="font-weight:700; color:#f8fafc; font-size:0.95rem;">{html.escape(title)}</div>
            <div style="color:#94a3b8; font-size:0.8rem; margin-top:3px;">{html.escape(subtitle)}</div>
        </div>
    </div>
    """


def render_quality_gauges(review: dict[str, Any], test_result: dict[str, Any]) -> None:
    """Render glowing circular SVG gauges for code quality and test pass rate."""
    if not review and not test_result:
        return

    score = float(review.get("quality_score") or 0)
    score_pct = (score / 10.0) * 100.0 if score else 0.0
    score_color = "#22c55e" if score >= 7 else ("#f59e0b" if score >= 4 else "#64748b")

    total_t = int(test_result.get("total_tests") or 0)
    passed_t = int(test_result.get("passed_tests") or 0)
    if total_t > 0:
        pass_pct = (passed_t / total_t) * 100.0
        pass_label = f"{round(pass_pct)}%"
        pass_color = "#22c55e" if pass_pct == 100 else ("#f59e0b" if pass_pct >= 50 else "#ef4444")
        pass_sub = f"{passed_t} of {total_t} pytest checks passed"
    elif test_result:
        passed = bool(test_result.get("passed"))
        pass_pct = 100.0 if passed else 0.0
        pass_label = "PASS" if passed else "FAIL"
        pass_color = "#22c55e" if passed else "#ef4444"
        pass_sub = "Sandbox test execution finished"
    else:
        pass_pct = 0.0
        pass_label = "--"
        pass_color = "#64748b"
        pass_sub = "Waiting for pytest sandbox run"

    g1, g2 = st.columns(2)
    with g1:
        st.markdown(
            _svg_gauge(
                score_pct,
                score_color,
                f"{int(score)}/10" if score else "--",
                "Code Quality Gauge",
                "Approved by Reviewer" if review.get("approved") else "Code Review Assessment",
            ),
            unsafe_allow_html=True,
        )
    with g2:
        st.markdown(
            _svg_gauge(
                pass_pct,
                pass_color,
                pass_label,
                "Sandbox Test Pass Rate",
                pass_sub,
            ),
            unsafe_allow_html=True,
        )


def render_agent_comms_feed(
    plan: dict[str, Any],
    code_files: dict[str, str],
    test_files: dict[str, str],
    review: dict[str, Any],
    test_result: dict[str, Any],
    debug_history: list[Any],
) -> None:
    """Display the multi-agent collaboration as a clear engineering team handoff feed."""
    messages: list[tuple[str, str, str]] = []

    if plan:
        tasks = plan.get("tasks") or []
        messages.append((
            "Planner Agent → Coding Agent",
            "#38bdf8",
            f"Designed architecture for **{plan.get('project_name', 'project')}** with **{len(tasks)}** implementation tasks.",
        ))
    if code_files:
        messages.append((
            "Coding Agent → Code Review Agent",
            "#a78bfa",
            f"Generated **{len(code_files)}** source module(s): " + ", ".join(f"`{k}`" for k in sorted(code_files)[:6]),
        ))
    if review:
        issues = review.get("issues") or []
        verdict = "Approved" if review.get("approved") else "Requested changes"
        messages.append((
            "Code Review Agent → Testing Agent",
            "#22c55e" if review.get("approved") else "#f59e0b",
            f"Verdict: **{verdict}** (Score: **{review.get('quality_score', 'N/A')}/10**, Issues found: **{len(issues)}**).",
        ))
    if test_result or test_files:
        passed = test_result.get("passed", False)
        messages.append((
            "Testing Agent (Isolated Sandbox)",
            "#22c55e" if passed else "#ef4444",
            f"Executed **{len(test_files)}** test file(s). Result: **{'PASSED' if passed else 'FAILED'}** "
            f"({test_result.get('passed_tests', 0)}/{test_result.get('total_tests', 0)} tests passed).",
        ))
    for idx, dbg in enumerate(debug_history or [], start=1):
        root_cause = dbg.get("root_cause", "Analyzed failure and patched code") if isinstance(dbg, dict) else str(dbg)
        messages.append((
            f"Debugging Agent (Cycle #{idx}) → Reviewer/Tester",
            "#fb923c",
            root_cause,
        ))

    if not messages:
        st.info("Agent handoff messages will appear here once a run starts.")
        return

    for sender, color, text in messages:
        st.markdown(
            f"""
            <div class="comms-msg" style="border-left-color: {color};">
                <div style="font-weight:700; color:{color}; font-size:0.88rem; margin-bottom:4px;">{html.escape(sender)}</div>
                <div style="color:#e2e8f0; font-size:0.9rem;">{text}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_file_breakdown(code_files: dict[str, str], test_files: dict[str, str]) -> None:
    """Render visual line-count bars for generated source and test files."""
    all_files = {**code_files, **test_files}
    if not all_files:
        return

    counts = {path: max(1, len(content.splitlines())) for path, content in all_files.items()}
    max_lines = max(counts.values())

    st.markdown("**Module Size Breakdown (Lines of Code)**")
    for path, line_count in sorted(counts.items(), key=lambda x: x[1], reverse=True):
        pct = int((line_count / max_lines) * 100)
        is_test = path in test_files
        bar_color = "#a78bfa" if is_test else "#38bdf8"
        st.markdown(
            f"""
            <div style="margin-bottom:8px;">
                <div style="display:flex; justify-content:space-between; font-size:0.82rem; color:#cbd5e1;">
                    <span><code>{html.escape(path)}</code></span>
                    <span>{line_count} lines</span>
                </div>
                <div style="height:6px; background:#1e293b; border-radius:999px; overflow:hidden; margin-top:3px;">
                    <div style="width:{pct}%; height:100%; background:{bar_color}; border-radius:999px;"></div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )