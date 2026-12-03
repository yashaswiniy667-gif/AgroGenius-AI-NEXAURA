"""Downloadable soil analysis report (PDF, built with ReportLab - a pure-Python library)."""
import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .reference import IRRIGATION, PARAMS, SEASONS, SOIL_TYPES

GREEN = colors.HexColor("#1b5e20")
LIGHT = colors.HexColor("#e8f5e9")
COLORS = {"green": colors.HexColor("#2e7d32"), "amber": colors.HexColor("#ef8f00"), "red": colors.HexColor("#c62828")}


def inr(x):
    return ("-" if x < 0 else "") + "Rs " + f"{abs(round(x)):,}"


def _p(text, style):
    return Paragraph(escape(str(text)), style)


def _chart(title, names, series, labels, width=170 * mm, height=60 * mm, fmt=None):
    d = Drawing(width, height + 14)
    d.add(String(0, height + 2, title, fontSize=9, fontName="Helvetica-Bold"))
    c = VerticalBarChart()
    c.x, c.y, c.width, c.height = 40, 22, width - 60, height - 24
    c.data = series
    c.categoryAxis.categoryNames = [n.split(" (")[0][:14] for n in names]
    c.categoryAxis.labels.fontSize = 7
    c.valueAxis.labels.fontSize = 7
    c.bars.strokeColor = None
    palette = [colors.HexColor("#2e7d32"), colors.HexColor("#1565c0"), colors.HexColor("#ef8f00")]
    for i in range(len(series)):
        c.bars[i].fillColor = palette[i % 3]
    c.barSpacing, c.groupSpacing = 1, 8
    d.add(c)
    for i, lab in enumerate(labels):
        d.add(String(60 + i * 110, 4, "■ " + lab, fontSize=7, fillColor=palette[i % 3]))
    return d


def build_pdf(rec):
    rep = rec["recommendation"]
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], textColor=GREEN, fontSize=20, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=GREEN, fontSize=13, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=12)
    small = ParagraphStyle("s", parent=body, fontSize=7.5, textColor=colors.HexColor("#555555"), leading=10)
    cell = ParagraphStyle("c", parent=body, fontSize=8, leading=10)
    loc = rep["location"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title="AgroGenius AI - Soil Analysis Report")
    S = []
    S += [Paragraph("AgroGenius AI - Soil Analysis & Crop Recommendation", h1),
          _p(f"Generated {datetime.now().strftime('%d %b %Y, %H:%M')}   |   Report ID {rec['id'][:8]}", small), Spacer(1, 4)]

    # ---- farm details
    farm = [["State / District", f"{loc['state']} / {loc['district']}", "Taluk / Village", f"{loc['taluk'] or '-'} / {loc['village'] or '-'}"],
            ["Land area", f"{loc['area_acres']:g} acres", "Planting season", SEASONS[loc['season']]['label']],
            ["Irrigation", IRRIGATION[loc['irrigation']].split(' (')[0], "Soil type", SOIL_TYPES.get(loc['soil_type'], "Not specified")],
            ["Original report", f"{rec.get('filename') or 'manual entry (no file)'}", "File checksum (SHA-256)", (rec.get('sha256') or '-')[:16] + ("..." if rec.get('sha256') else "")]]
    t = Table([[ _p(c, cell) for c in r] for r in farm], colWidths=[28 * mm, 55 * mm, 35 * mm, 55 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .3, colors.lightgrey), ("BACKGROUND", (0, 0), (0, -1), LIGHT), ("BACKGROUND", (2, 0), (2, -1), LIGHT)]))
    S += [t]

    # ---- soil health
    sm = rec["summary"]
    S += [Paragraph("1. Soil health summary", h2), _p(f"Overall: {sm['rating']}. {sm['message']}", body), Spacer(1, 4)]
    rows = [["Parameter", "Value", "Status", "Reference used"]]
    style = [("BACKGROUND", (0, 0), (-1, 0), GREEN), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), .3, colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    for i, r in enumerate(rec["ratings"], 1):
        rows.append([_p(r["label"], cell), _p(f"{r['value']:.2f} {r['unit']}".strip(), cell), _p(r["status"], cell), _p(r["reference"], cell)])
        style.append(("TEXTCOLOR", (2, i), (2, i), COLORS[r["color"]]))
    tb = Table(rows, colWidths=[44 * mm, 24 * mm, 28 * mm, 77 * mm], repeatRows=1)
    tb.setStyle(TableStyle(style))
    S += [tb, _p("Ratings depend on the laboratory method; compare with your state's guidance. Values were verified by the farmer before analysis.", small)]

    # ---- crops
    S += [Paragraph("2. Top recommended crops", h2),
          _p(rep["model"]["definition"], small), Spacer(1, 3)]
    rows = [["#", "Crop", "Suitability\n(rule-based)", "ML likelihood\n(vote share)", "Yield q/acre\n(P10-P90)", "Cost", "Revenue", "Profit (est.)"]]
    for t_ in rep["top"]:
        e = t_["economics"]
        rows.append([t_["rank"], _p(t_["name"]["en"], cell), f"{t_['suitability_score']:.0f}/100\n{t_['fit_label']}", f"{t_['ml_probability'] * 100:.0f}%",
                     f"{e['yield_p50']:.1f}\n({e['yield_p10']:.1f}-{e['yield_p90']:.1f})", inr(e["cost"]), inr(e["revenue"]), inr(e["profit"])])
    tb = Table(rows, colWidths=[7 * mm, 36 * mm, 23 * mm, 22 * mm, 24 * mm, 22 * mm, 22 * mm, 22 * mm], repeatRows=1)
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), GREEN), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8),
                            ("GRID", (0, 0), (-1, -1), .3, colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    S += [tb]
    if rep.get("fit_warning"):
        S += [Spacer(1, 3), _p("Note: " + rep["fit_warning"], small)]
    if rep["evidence"].get("warning"):
        S += [_p("Note: " + rep["evidence"]["warning"], small)]
    ch = rep["chart"]
    S += [Spacer(1, 6), _chart("Suitability score vs ML likelihood (%)", ch["names"], [ch["suitability"], ch["ml"]], ["Suitability", "ML likelihood"]),
          Spacer(1, 4), _chart("Cultivation cost, revenue and profit (Rs)", ch["names"], [ch["cost"], ch["revenue"], ch["profit"]], ["Cost", "Revenue", "Profit"])]
    for t_ in rep["top"]:
        e = t_["economics"]
        blk = [Paragraph(f"{t_['rank']}. {escape(t_['name']['en'])}", h2),
               _p("Why recommended: " + "; ".join(t_["why"]) + ".", body),
               _p(f"Soil suitability {t_['soil_suitability']['score']}/100  |  Climate suitability {t_['climate_suitability']['score']}/100  |  Season fit {t_['climate_suitability']['season_fit']:.0f}/100", body),
               _p(f"Expected yield {e['yield_p50']:.1f} q/acre (likely {e['yield_p10']:.1f}-{e['yield_p90']:.1f}); price used {inr(e['price'])}/q ({e['price_source']}); "
                  f"profit range for {loc['area_acres']:g} acres {inr(e['profit_p10'])} to {inr(e['profit_p90'])} (P10-P90).", body),
               _p("Risks: " + "; ".join(t_["risks"]) + ".", body)]
        S.append(KeepTogether(blk))

    # ---- improvements
    S += [Paragraph("3. Soil improvement recommendations", h2)]
    for it in rep["improvements"]:
        S.append(_p(f"[{it['category']}] {it['title']}: {it['text']}", body)); S.append(Spacer(1, 2))

    # ---- assumptions
    S += [Paragraph("4. Assumptions and limits", h2)]
    for a in rep["assumptions"] + [rep["model"]["data_note"], "This report is decision support only. It does not replace advice from your local agriculture officer / KVK, and it prescribes no fertiliser quantities."]:
        S.append(_p("- " + a, small))
    m = rep["model"]["metrics"]
    S.append(_p(f"ML validation (held-out {m['n_test']} samples, {m['n_crops']} crops): top-1 {m['top1'] * 100:.0f}% (chance {m['chance_top1'] * 100:.0f}%), top-5 {m['top5'] * 100:.0f}% (chance {m['chance_top5'] * 100:.0f}%). Data: {m['data_source']}.", small))
    doc.build(S)
    return buf.getvalue()
