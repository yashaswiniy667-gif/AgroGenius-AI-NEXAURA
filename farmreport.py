"""General farm analysis report (PDF) built from an /api/analyze result."""
import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

GREEN = colors.HexColor("#1b5e20")


def _inr(x):
    x = x or 0
    return ("-" if x < 0 else "") + "Rs " + f"{abs(round(x)):,}"


def build_pdf(a, farm):
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], textColor=GREEN, fontSize=19)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=GREEN, fontSize=12, spaceBefore=8)
    b = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=12)
    s = ParagraphStyle("s", parent=b, fontSize=7.5, textColor=colors.HexColor("#555555"))
    P = lambda t, st=b: Paragraph(escape(str(t)), st)
    g = lambda d, *k, default=None: _get(d, k, default)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm, title="AgroGenius AI - Farm Report")
    S = [Paragraph("AgroGenius AI - Farm Analysis Report", h1), P(f"Generated {datetime.now().strftime('%d %b %Y, %H:%M')}", s),
         Spacer(1, 4), P(f"Crop: {g(a, 'crop_name', default=farm.get('crop', ''))}   |   Location: {farm.get('district', '-')}   |   Area: {farm.get('area', '-')} acres   |   Irrigated: {'yes' if farm.get('irrigated') else 'no'}")]
    S += [Paragraph("Summary", h2), P(g(a, "summary", default="-"))]
    r = g(a, "risk", default={}) or {}
    S += [Paragraph("Crop-loss risk", h2), P(f"{g(r, 'level_text', default='-')} ({round((r.get('probability') or 0) * 100)}% chance of 15%+ loss from weather and disease signals)")]
    drv = [d for d in (r.get("drivers") or []) if d.get("impact", 0) > 0.005]
    if drv:
        S.append(P("Main drivers: " + ", ".join(f"{d['factor']} (+{round(d['impact'] * 100)}%)" for d in drv)))
    d = g(a, "disease")
    if d and not d.get("error"):
        S += [Paragraph("Disease check", h2), P(f"{d.get('name', '-')}  -  about {round((d.get('severity') or 0) * 100)}% of leaf area affected"), P(d.get("action", ""))]
    y = g(a, "yield_forecast", default={}) or {}
    pr = g(a, "profit", default={}) or {}
    rec = pr.get("recommended") or {}
    rows = [["Measure", "Estimate"], ["Expected yield (quintal/acre)", f"{y.get('p50', 0):.1f}  (likely {y.get('p10', 0):.1f} - {y.get('p90', 0):.1f})"],
            ["Expected profit (whole area)", _inr(rec.get("p50"))], ["Worst case (P10) / best case (P90)", f"{_inr(rec.get('p10'))} / {_inr(rec.get('p90'))}"],
            ["Chance of making a loss", f"{round((rec.get('prob_loss') or 0) * 100)}%"]]
    t = Table(rows, colWidths=[75 * mm, 95 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), GREEN), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), .3, colors.lightgrey), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
    S += [Paragraph("Yield and profit", h2), t]
    if pr.get("treat_text"):
        S.append(P("Treatment decision: " + pr["treat_text"]))
    sl = g(a, "sell", default={}) or {}
    S += [Paragraph("Selling advice", h2), P(sl.get("text", "-"))]
    S += [Spacer(1, 8), P(g(a, "disclaimer", default="Decision-support estimate from a prototype model; verify with your local agriculture officer."), s)]
    doc.build(S)
    return buf.getvalue()


def _get(d, keys, default):
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d
