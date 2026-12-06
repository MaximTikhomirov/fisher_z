"""Общие виджеты и графики (светлая тема)."""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.colors import ListedColormap
from matplotlib.figure import Figure
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QSizePolicy, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from fuzzy_numbers import FuzzyNumber, fisher_z_membership, fisher_z_std


PLOT = '#ffffff'
INK = '#1e2a4a'
MUTED = '#6b6f7b'
GRID = '#eeeae2'
SPINE = '#c9c2b3'
CURVE = '#3d5a98'
ACCENT = '#e4572e'
SERIES = ('#2a9d8f', '#e9a23b', '#e4572e')          # A, B, C
CLUSTER_COLORS = ('#3d5a98', '#e4572e', '#2a9d8f', '#e9a23b',
                  '#8e5ea2', '#5fa8d3', '#c1666b', '#6a994e')


def label(text: str, name: str | None = None, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def button(text: str, *, primary: bool = False) -> QPushButton:
    widget = QPushButton(text)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        widget.setObjectName('primary')
    return widget


def card(layout: QVBoxLayout | QHBoxLayout | None = None) -> QFrame:
    widget = QFrame()
    widget.setObjectName('card')
    if layout is not None:
        widget.setLayout(layout)
    return widget


def vertical(spacing: int = 12, margins=(18, 18, 18, 18)) -> QVBoxLayout:
    result = QVBoxLayout()
    result.setContentsMargins(*margins)
    result.setSpacing(spacing)
    return result


def make_scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(widget)
    return area


def field_layout(caption: str, widget: QWidget, hint: str | None = None) -> QVBoxLayout:
    box = vertical(4, (0, 0, 0, 0))
    caption_label = label(caption, 'field')
    caption_label.setBuddy(widget)
    box.addWidget(caption_label)
    if not widget.accessibleName():
        widget.setAccessibleName(caption)
    box.addWidget(widget)
    if hint:
        box.addWidget(label(hint, 'hint', True))
    return box


def float_box(value: float, minimum: float, maximum: float, decimals: int = 3) -> QDoubleSpinBox:
    widget = QDoubleSpinBox()
    widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    widget.setRange(minimum, maximum)
    widget.setDecimals(decimals)
    widget.setSingleStep(0.1)
    widget.setValue(value)
    return widget


def alpha_control(caption: str, value: float, tooltip: str):
    spin = float_box(value, 0, 1, decimals=4)
    spin.setFixedWidth(100)
    spin.setSingleStep(.01)
    spin.setKeyboardTracking(False)
    spin.setToolTip(tooltip)

    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setAccessibleName(caption)
    slider.setToolTip(tooltip)
    slider.setFixedHeight(30)
    slider.setRange(0, 10000)
    slider.setValue(round(value * 10000))
    slider.setSingleStep(100)
    slider.setPageStep(1000)
    slider.setTracking(False)
    spin.valueChanged.connect(lambda alpha: slider.setValue(round(alpha * 10000)))
    slider.valueChanged.connect(lambda position: spin.setValue(position / 10000))

    layout = QHBoxLayout()
    layout.setSpacing(12)
    layout.addLayout(field_layout(caption, spin))
    layout.addWidget(slider, 1, Qt.AlignmentFlag.AlignBottom)
    return layout, spin, slider


def int_box(value: int, minimum: int, maximum: int) -> QSpinBox:
    widget = QSpinBox()
    widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    widget.setRange(minimum, maximum)
    widget.setValue(value)
    return widget


class Chart(FigureCanvas):
    """Встраиваемый холст для графиков приложения."""
    def __init__(self, *, side_by_side: bool = False):
        fig = Figure(figsize=(9, 6), dpi=100, facecolor=PLOT, layout='constrained')
        super().__init__(fig)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        if side_by_side:
            self.axes = list(fig.subplots(1, 2))
        else:
            self.axes = list(fig.subplots(2, 1, sharex=True, height_ratios=(2.3, 1)))
        self.figure.get_layout_engine().set(h_pad=.12, w_pad=.12, hspace=.10, wspace=.14)

    @staticmethod
    def style_axis(ax) -> None:
        ax.set_facecolor(PLOT)
        ax.tick_params(colors=MUTED, labelsize=9, length=3, color=SPINE)
        for side, spine in ax.spines.items():
            spine.set_color(SPINE)
            spine.set_visible(side == 'bottom')
        ax.xaxis.label.set_color(MUTED)
        ax.yaxis.label.set_color(MUTED)
        ax.title.set_color(INK)
        ax.set_axisbelow(True)
        ax.grid(color=GRID, linewidth=.9)

    def plot_values(self, numbers: tuple[FuzzyNumber, ...], membership: np.ndarray,
                    d1: float, d2: float, alpha: float):
        ax, intervals = self.axes
        for axis in self.axes:
            axis.clear()
            self.style_axis(axis)
        spread = 4 * fisher_z_std(d1, d2)
        low = min(-spread, *(value.left for value in numbers))
        high = max(spread, *(value.right for value in numbers))
        pad = max(.06 * (high - low), .1)
        xs = np.linspace(low - pad, high + pad, 1200)
        xs = np.unique(np.append(xs, 0.))          # точная вершина в моде z = 0
        curve = fisher_z_membership(xs, d1, d2)

        # Линия порога α рисуется последней: на неё опираются тесты.
        ax.axvline(0, color=SPINE, ls=':', lw=1.1)
        ax.fill_between(xs, 0, curve, color=CURVE, alpha=.06)
        ax.fill_between(xs, alpha, curve, where=curve >= alpha, color=ACCENT, alpha=.16, label='α₁-срез')
        ax.plot(xs, curve, color=CURVE, lw=2.4, label=f'd₁ = {d1:g}, d₂ = {d2:g}')
        ax.axhline(alpha, color=ACCENT, ls=(0, (6, 3)), lw=1.5, label=f'Порог α₁ = {alpha:.4f}')

        centers = {}
        for name, number, mu, color in zip('ABC', numbers, membership, SERIES):
            centers.setdefault((number.center, float(mu)), []).append((name, color))
        previous = []
        for (center, mu), labels in sorted(centers.items()):
            color = labels[0][1] if len(labels) == 1 else INK
            nearby = sum(abs(center - x) < .09 * (high - low) and abs(mu - y) < .10
                         for x, y in previous)
            offset = 10 + 17 * nearby
            ax.scatter(center, mu, color=color, edgecolor='white', linewidths=1.5,
                       marker='D', s=58, zorder=4)
            ax.annotate(' / '.join(name for name, _ in labels), (center, mu),
                        xytext=(8, -offset if mu > .83 else offset), textcoords='offset points',
                        color=INK, fontsize=9, fontweight='bold',
                        bbox=dict(boxstyle='round,pad=.25', fc=PLOT, ec=color, lw=.9))
            previous.append((center, mu))
        ax.set_title('Принадлежность центров', loc='left', fontsize=12, fontweight='bold', color=INK)
        ax.set_ylabel('μ(z)')
        ax.set_ylim(-.04, 1.1)
        legend = ax.legend(loc='upper right', fontsize=9, frameon=True, facecolor=PLOT, edgecolor=GRID)
        for item in legend.get_texts():
            item.set_color(INK)

        # Последняя линия на этой оси — интервал результата.
        intervals.axvline(0, color=SPINE, ls=':', lw=1.1)
        for index, (value, color) in enumerate(zip(numbers, SERIES)):
            intervals.plot([value.left, value.right], [index, index], color=color, lw=7,
                           solid_capstyle='round', alpha=.85)
            intervals.scatter([value.center], [index], color='white', edgecolor=color,
                              linewidths=1.6, s=26, zorder=3)
            position = (value.center - low) / (high - low)
            alignment = 'left' if position < .12 else 'right' if position > .88 else 'center'
            bounds = f'[{value.left:g}; {value.right:g}]'.replace('-', '−')
            intervals.annotate(bounds, (value.center, index), xytext=(0, 10),
                               textcoords='offset points', ha=alignment, va='bottom',
                               color=INK, fontsize=9,
                               bbox=dict(boxstyle='round,pad=.2', fc=PLOT, ec=color, lw=.8))
        intervals.set_yticks(range(len(numbers)), ('A', 'B', 'C · результат')[:len(numbers)])
        intervals.set_ylim(len(numbers) - .4, -.8)
        intervals.set_xlim(low - pad, high + pad)
        intervals.set_title('Границы интервалов', loc='left', fontsize=11, fontweight='bold', color=INK)
        intervals.set_xlabel('Значение z')
        self.draw_idle()

    def plot_clusters(self, samples, mask, metric, full=None, filtered=None):
        widths = np.array([number.right - number.left for number in samples])
        centers = np.array([number.center for number in samples])
        ylabel = {1: 'Ширина интервала', 2: 'Квадрат ширины'}.get(metric, 'Расстояние до медоида')
        cmap = ListedColormap(CLUSTER_COLORS)
        top = len(CLUSTER_COLORS) - 1
        for ax, indices, result, title in (
            (self.axes[0], np.ones(len(samples), dtype=bool), full, 'После α₁'),
            (self.axes[1], mask, filtered, 'После α₂'),
        ):
            ax.clear()
            self.style_axis(ax)
            ax.set_title(f'{title}  ·  {int(indices.sum())}', loc='left', fontsize=11,
                         fontweight='bold', color=INK)
            ax.set_xlabel('Центр интервала z')
            if ax is self.axes[0]:
                ax.set_ylabel(ylabel if result is not None else 'Ширина интервала')
            if not np.any(indices):
                ax.text(.5, .5, 'Нет интервалов', transform=ax.transAxes, ha='center', color=MUTED)
                continue
            if result is None and full is not None:
                ax.text(.5, .5, 'Запустите кластеризацию', transform=ax.transAxes,
                        ha='center', color=MUTED, fontsize=9)
                continue
            if result is None:
                ax.scatter(centers[indices], widths[indices], color=CURVE, alpha=.75,
                           edgecolors='white', linewidths=.6, s=30)
                continue
            labels, distance_to_medoid = result
            ordinates = widths[indices] if metric == 1 else distance_to_medoid
            if metric == 2:
                ordinates = widths[indices]**2
            xs = centers[indices]
            ax.scatter(xs, ordinates, c=labels % len(CLUSTER_COLORS), cmap=cmap, vmin=0, vmax=top,
                       edgecolors='white', linewidths=.6, alpha=.9, s=34)
            medoid = np.isclose(distance_to_medoid, 0)
            if medoid.any():
                ax.scatter(xs[medoid], np.asarray(ordinates)[medoid],
                           c=labels[medoid] % len(CLUSTER_COLORS), cmap=cmap, vmin=0, vmax=top,
                           marker='*', s=190, edgecolors=INK, linewidths=.8, zorder=4, label='медоид')
                ax.legend(loc='upper right', fontsize=8, frameon=False, labelcolor=INK)
        if samples:
            first, second = self.axes
            second.set_xlim(first.get_xlim())
            if filtered is not None or full is None:
                lower, upper = zip(first.get_ylim(), second.get_ylim())
                if filtered is not None or mask.any():
                    first.set_ylim(min(lower), max(upper))
                second.set_ylim(first.get_ylim())
        self.draw_idle()
