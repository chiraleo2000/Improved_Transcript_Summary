"""Segment export renderers: txt, vtt, srt, json, docx."""
from __future__ import annotations

import io
import json
from typing import Iterable

from app.db.models import Segment


def _fmt_ts_vtt(ms: int) -> str:
    h = ms // 3_600_000
    m = (ms // 60_000) % 60
    s = (ms // 1000) % 60
    mm = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d}.{mm:03d}"


def _fmt_ts_srt(ms: int) -> str:
    h = ms // 3_600_000
    m = (ms // 60_000) % 60
    s = (ms // 1000) % 60
    mm = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{mm:03d}"


def render_txt(segs: Iterable[Segment]) -> str:
    lines = []
    for s in segs:
        who = (s.speaker or "").strip()
        text = (s.fused_text or "").strip()
        lines.append(f"[{who}] {text}" if who else text)
    return "\n".join(lines) + "\n"


def render_vtt(segs: Iterable[Segment]) -> str:
    out = ["WEBVTT", ""]
    for s in segs:
        out.append(f"{_fmt_ts_vtt(s.start_ms)} --> {_fmt_ts_vtt(s.end_ms)}")
        prefix = f"<v {s.speaker}>" if s.speaker else ""
        out.append(f"{prefix}{(s.fused_text or '').strip()}")
        out.append("")
    return "\n".join(out)


def render_srt(segs: Iterable[Segment]) -> str:
    out = []
    for i, s in enumerate(segs, start=1):
        out.append(str(i))
        out.append(f"{_fmt_ts_srt(s.start_ms)} --> {_fmt_ts_srt(s.end_ms)}")
        prefix = f"{s.speaker}: " if s.speaker else ""
        out.append(f"{prefix}{(s.fused_text or '').strip()}")
        out.append("")
    return "\n".join(out)


def render_json(segs: Iterable[Segment]) -> str:
    rows = []
    for s in segs:
        rows.append({
            "id":         str(s.id),
            "start_ms":   s.start_ms,
            "end_ms":     s.end_ms,
            "speaker":    s.speaker,
            "text":       s.fused_text,
            "confidence": s.confidence,
            "tier":       s.tier.value if hasattr(s.tier, "value") else str(s.tier),
        })
    return json.dumps({"segments": rows}, ensure_ascii=False, indent=2)


def render_docx(segs: Iterable[Segment]) -> bytes:
    from docx import Document  # noqa: PLC0415

    doc = Document()
    doc.add_heading("Transcript", level=1)
    for s in segs:
        para = doc.add_paragraph()
        ts = f"[{_fmt_ts_srt(s.start_ms)} → {_fmt_ts_srt(s.end_ms)}] "
        para.add_run(ts).bold = True
        if s.speaker:
            para.add_run(f"{s.speaker}: ").italic = True
        para.add_run((s.fused_text or "").strip())
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


EXPORT_MEDIA_TYPES = {
    "txt":  "text/plain; charset=utf-8",
    "vtt":  "text/vtt; charset=utf-8",
    "srt":  "application/x-subrip; charset=utf-8",
    "json": "application/json; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def render(fmt: str, segs: Iterable[Segment]) -> tuple[bytes, str]:
    fmt = fmt.lower()
    if fmt == "txt":
        return render_txt(segs).encode("utf-8"), EXPORT_MEDIA_TYPES["txt"]
    if fmt == "vtt":
        return render_vtt(segs).encode("utf-8"), EXPORT_MEDIA_TYPES["vtt"]
    if fmt == "srt":
        return render_srt(segs).encode("utf-8"), EXPORT_MEDIA_TYPES["srt"]
    if fmt == "json":
        return render_json(segs).encode("utf-8"), EXPORT_MEDIA_TYPES["json"]
    if fmt == "docx":
        return render_docx(segs), EXPORT_MEDIA_TYPES["docx"]
    raise ValueError(f"Unsupported export format: {fmt}")
