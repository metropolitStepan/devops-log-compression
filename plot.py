"""Render the size and compression-time charts from a completed benchmark."""

import argparse
import json
from math import ceil, floor, log10
from pathlib import Path

from reportlab.graphics import renderSVG
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors

from benchmark import LEVELS, PROFILES


PALETTE = (colors.HexColor("#286D9B"), colors.HexColor("#D16A37"))
INK = colors.HexColor("#1F2937")
MUTED = colors.HexColor("#556478")
RULE = colors.HexColor("#DCE4ED")


def add_panel(drawing, x, heading, series, limit, increment):
    drawing.add(String(x - 31, 254, heading, fontName="Helvetica-Bold", fontSize=13, fillColor=INK))

    chart = VerticalBarChart()
    chart.x, chart.y = x, 73
    chart.width, chart.height = 312, 156
    chart.data = series
    chart.categoryAxis.categoryNames = [str(x) for x in LEVELS]
    chart.categoryAxis.labels.fontSize = 10
    chart.categoryAxis.labels.boxAnchor = "n"
    chart.categoryAxis.labels.dy = -3
    chart.categoryAxis.strokeColor = RULE
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = limit
    chart.valueAxis.valueStep = increment
    chart.valueAxis.labels.fontSize = 9
    chart.valueAxis.strokeColor = RULE
    chart.valueAxis.visibleGrid = True
    chart.valueAxis.gridStrokeColor = RULE
    for index, color in enumerate(PALETTE):
        chart.bars[index].fillColor = color
        chart.bars[index].strokeColor = None
    drawing.add(chart)
    drawing.add(String(x + 156, 37, "Уровень gzip", fontSize=10, textAnchor="middle", fillColor=MUTED))


def axis_scale(series):
    largest = max(map(max, series))
    target_step = largest / 4
    order_of_magnitude = 10 ** floor(log10(target_step))
    step = next(
        factor * order_of_magnitude
        for factor in (1, 2, 2.5, 5, 10)
        if factor * order_of_magnitude >= target_step
    )
    return step * ceil(largest / step), step


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, default=Path("results/reference/summary.json"))
    parser.add_argument("--output", type=Path, default=Path("assets/comparison.svg"))
    args = parser.parse_args()
    rows = json.loads(args.summary.read_text(encoding="utf-8"))
    metadata_file = args.summary.with_name("metadata.json")
    metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    lookup = {(row["profile"], row["level"]): row for row in rows}

    drawing = Drawing(812, 374)
    drawing.add(Rect(0, 0, 812, 374, fillColor=colors.white, strokeColor=None))
    drawing.add(String(29, 339, "Цена уменьшения архива gzip", fontName="Helvetica-Bold", fontSize=23, fillColor=INK))
    events = f"{metadata['events_per_profile']:,}".replace(",", " ")
    subtitle = f"Строк на профиль: {events}. Число повторов: {metadata['repeats_per_level']}."
    drawing.add(String(30, 316, subtitle, fontSize=12, fillColor=MUTED))

    for index, label in enumerate(("Повторяющийся trace_id", "Случайный trace_id")):
        x = 30 + index * 205
        drawing.add(Rect(x, 281, 12, 12, fillColor=PALETTE[index], strokeColor=None))
        drawing.add(String(x + 18, 282, label, fontSize=11, fillColor=INK))

    for x, name, key in (
        (62, "Архив, % от исходного размера", "archive_pct_of_input"),
        (466, "Время сжатия, мс, медиана", "compression_ms_median"),
    ):
        series = [[lookup[(profile, level)][key] for level in LEVELS] for profile in PROFILES]
        limit, increment = axis_scale(series)
        add_panel(drawing, x, name, series, limit, increment)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    renderSVG.drawToFile(drawing, str(args.output))


if __name__ == "__main__":
    main()
