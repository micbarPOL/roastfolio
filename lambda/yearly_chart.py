"""Draw the yearly journey chart as a PNG with numpy only; Pillow would exceed the Lambda size limit."""

from __future__ import annotations

import calendar
import math
import struct
import zlib
from datetime import date
from pathlib import Path

import numpy as np

WIDTH, HEIGHT = 1080, 640
LEFT, RIGHT, TOP, BOTTOM = 88, 1070, 120, 572
BACKGROUND, GRID, ZERO_LINE = "#07091A", "#24304d", "#475569"
TEXT, GREEN, RED, PURPLE, GOLD = "#94a3b8", "#4ade80", "#f87171", "#a78bfa", "#fbbf24"
FONT_PATH = Path(__file__).with_name("chart_font.npz")


def _rgb(color: str) -> np.ndarray:
    return np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)


class _Canvas:
    def __init__(self):
        self.pixels = np.tile(_rgb(BACKGROUND), (HEIGHT, WIDTH, 1))
        font = np.load(FONT_PATH)
        self.glyphs, self.advances = font["glyphs"], font["advances"]

    def blend(self, top: int, left: int, alpha: np.ndarray, color: str) -> None:
        y0, x0 = max(0, top), max(0, left)
        y1, x1 = min(HEIGHT, top + alpha.shape[0]), min(WIDTH, left + alpha.shape[1])
        if y0 >= y1 or x0 >= x1:
            return
        cover = alpha[y0 - top:y1 - top, x0 - left:x1 - left, None]
        area = self.pixels[y0:y1, x0:x1]
        area += (_rgb(color) - area) * cover

    def line(self, points: list[tuple[float, float]], color: str, width: float) -> None:
        mask = np.zeros((HEIGHT, WIDTH), dtype=np.float32)
        reach = width / 2 + 1
        left = max(0, int(min(p[0] for p in points) - reach))
        top = max(0, int(min(p[1] for p in points) - reach))
        right = min(WIDTH, int(max(p[0] for p in points) + reach) + 2)
        bottom = min(HEIGHT, int(max(p[1] for p in points) + reach) + 2)
        for (ax, ay), (bx, by) in zip(points, points[1:] or points):
            x0, x1 = max(0, int(min(ax, bx) - reach)), min(WIDTH, int(max(ax, bx) + reach) + 2)
            y0, y1 = max(0, int(min(ay, by) - reach)), min(HEIGHT, int(max(ay, by) + reach) + 2)
            ys, xs = np.mgrid[y0:y1, x0:x1]
            dx, dy = bx - ax, by - ay
            along = np.clip(((xs - ax) * dx + (ys - ay) * dy) / max(dx * dx + dy * dy, 1e-9), 0, 1)
            distance = np.hypot(xs - ax - along * dx, ys - ay - along * dy)
            area = mask[y0:y1, x0:x1]
            np.maximum(area, np.clip(width / 2 + 0.5 - distance, 0, 1), out=area)
        self.blend(top, left, mask[top:bottom, left:right], color)

    def dashed(self, points: list[tuple[float, float]], color: str, width: float, dash: float, gap: float) -> None:
        travelled = 0.0
        piece = [points[0]]
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            length = math.hypot(bx - ax, by - ay)
            done = 0.0
            while done < length:
                phase = travelled % (dash + gap)
                drawing = phase < dash
                step = min((dash if drawing else dash + gap) - phase, length - done) or 1e-6
                done, travelled = done + step, travelled + step
                position = (ax + (bx - ax) * done / length, ay + (by - ay) * done / length)
                if drawing:
                    piece.append(position)
                if not drawing or travelled % (dash + gap) >= dash - 1e-6:
                    if len(piece) > 1:
                        self.line(piece, color, width)
                    piece = [position]
        if len(piece) > 1:
            self.line(piece, color, width)

    def fill_to(self, points: list[tuple[float, float]], baseline: float, color: str) -> None:
        columns = np.arange(math.ceil(points[0][0]), math.floor(points[-1][0]) + 1)
        if not len(columns):
            return
        edge = np.interp(columns, [p[0] for p in points], [p[1] for p in points])
        rows = np.arange(HEIGHT)[:, None]
        inside = (rows >= np.minimum(edge, baseline)) & (rows <= np.maximum(edge, baseline))
        strength = np.abs(rows - baseline) / (BOTTOM - TOP) * 0.34
        self.blend(0, int(columns[0]), (inside * strength).astype(np.float32), color)

    def star(self, x: float, y: float, radius: float, color: str) -> None:
        size, samples = int(radius) + 2, 4
        axis = (np.arange(size * 2 * samples) + 0.5) / samples - size
        px, py = np.meshgrid(axis, axis)
        corners = [
            (math.sin(i * math.pi / 5) * radius * (0.45 if i % 2 else 1), -math.cos(i * math.pi / 5) * radius * (0.45 if i % 2 else 1))
            for i in range(10)
        ]
        inside = np.zeros(px.shape, dtype=bool)
        for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1]):
            crosses = (ay > py) != (by > py)
            inside ^= crosses & (px < (bx - ax) * (py - ay) / ((by - ay) or 1e-9) + ax)
        alpha = inside.reshape(size * 2, samples, size * 2, samples).mean(axis=(1, 3)).astype(np.float32)
        self.blend(round(y) - size, round(x) - size, alpha, color)

    def text_width(self, text: str) -> int:
        return int(sum(self.advances[ord(char) - 32] for char in text))

    def text(self, text: str, x: float, y: float, color: str, align: str = "center") -> None:
        width = self.text_width(text)
        cursor = round(x - {"left": 0, "center": width / 2, "right": width}[align])
        for char in text:
            self.blend(round(y), cursor, self.glyphs[ord(char) - 32].astype(np.float32) / 255, color)
            cursor += int(self.advances[ord(char) - 32])

    def png(self) -> bytes:
        rows = np.clip(self.pixels + 0.5, 0, 255).astype(np.uint8)
        raw = b"".join(b"\0" + row.tobytes() for row in rows)

        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def _segments(series: list[tuple[date, float]], max_gap_days: int) -> list[list[tuple[date, float]]]:
    result: list[list[tuple[date, float]]] = []
    for day, value in series:
        if result and (day - result[-1][-1][0]).days <= max_gap_days:
            result[-1].append((day, value))
        else:
            result.append([(day, value)])
    return result


def _nice_y_ticks(values: list[float], intervals: int = 4) -> list[float]:
    low, high = min([0.0, *values]), max([0.0, *values])
    span = high - low
    if span == 0:
        return [-1.0, 0.0, 1.0]
    raw_step = span / intervals
    magnitude = 10 ** math.floor(math.log10(raw_step))
    fraction = raw_step / magnitude
    step = next(value for value in (1, 2, 2.5, 5, 10) if value >= fraction) * magnitude
    axis_low = math.floor(low / step) * step
    axis_high = math.ceil(high / step) * step
    precision = max(0, -math.floor(math.log10(step)) + 1)
    count = round((axis_high - axis_low) / step)
    return [round(axis_low + step * index, precision) for index in range(count + 1)]


def draw_journey(year: int, portfolio: list[tuple[date, float]], benchmark: list[tuple[date, float]],
                 highs: list[date], best: tuple[date, float], monthly: list[float | None]) -> bytes:
    canvas = _Canvas()
    months = len(monthly)
    slot = (RIGHT - LEFT) / months
    values = [value for _, value in portfolio + benchmark] + [0.0]
    ticks = _nice_y_ticks(values)
    low, high = ticks[0], ticks[-1]
    span = high - low

    def x(day: date) -> float:
        if day.year < year:
            return LEFT
        return LEFT + slot * (day.month - 1 + day.day / calendar.monthrange(day.year, day.month)[1])

    def y(value: float) -> float:
        return TOP + (high - value) / span * (BOTTOM - TOP)

    for index in range(months + 1):
        edge = LEFT + slot * index
        canvas.dashed([(edge, 52), (edge, BOTTOM)], GRID, 2, 7, 8)
    for index, value in enumerate(monthly):
        middle = LEFT + slot * (index + 0.5)
        label = "-" if value is None else f"{value:+.0f}" if abs(value) >= 100 else f"{value:+.1f}"
        canvas.text(label, middle, 8, TEXT if not value else GREEN if value > 0 else RED)
        canvas.text(calendar.month_abbr[index + 1], middle, BOTTOM + 22, TEXT)

    for value in ticks:
        position = y(value)
        if value:
            canvas.dashed([(LEFT, position), (RIGHT, position)], GRID, 2, 7, 8)
        else:
            canvas.line([(LEFT, position), (RIGHT, position)], ZERO_LINE, 2)
        canvas.text(f"{value:g}%", LEFT - 10, position - 17, TEXT, "right")

    color = GREEN if portfolio[-1][1] >= 0 else RED
    for segment in _segments(benchmark, 4):
        canvas.dashed([(x(day), y(value)) for day, value in segment], PURPLE, 4, 12, 8)
    for segment in _segments(portfolio, 1):
        points = [(x(day), y(value)) for day, value in segment]
        canvas.fill_to(points, y(0), color)
        canvas.line(points, color, 5)

    by_day = dict(portfolio)
    for day in highs:
        if day in by_day and day != best[0]:
            canvas.star(x(day), y(by_day[day]), 12, BACKGROUND)
            canvas.star(x(day), y(by_day[day]), 9, GOLD)
    best_x, best_y = x(best[0]), y(best[1])
    canvas.star(best_x, best_y, 32, BACKGROUND)
    canvas.star(best_x, best_y, 26, GOLD)
    label = f"{best[0].day} {calendar.month_abbr[best[0].month]}  {best[1]:+.1f}%"
    half = canvas.text_width(label) / 2 + 10
    label_x = min(max(best_x, LEFT + half), RIGHT - half)
    label_y = best_y - 66
    canvas.blend(round(label_y) - 2, round(label_x - half), np.full((38, round(half * 2)), 0.85, dtype=np.float32), BACKGROUND)
    canvas.text(label, label_x, label_y, GOLD)
    return canvas.png()
