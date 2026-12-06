"""Генерация набора и фоновая кластеризация.

Правая часть страницы — вертикальный разделитель: сверху графики, снизу таблица.
При растягивании окна дополнительная высота уходит таблице интервалов,
а высоту графиков можно поменять, перетащив границу между ними.
"""

from collections.abc import Callable

import numpy as np
from PyQt6.QtCore import QObject, QThread, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QMessageBox,
    QSplitter, QTableWidget, QTableWidgetItem, QWidget,
)

from clustering import METRICS, alpha_mask, generate_samples, k_medoids, pairwise_distances
from fuzzy_numbers import ALPHA, D1, D2, FuzzyNumber, fisher_z_membership
from .storage import Journal, write_samples_csv
from .widgets import (
    CLUSTER_COLORS, Chart, alpha_control, button, card, field_layout, int_box, label, make_scroll, vertical,
)


CHART_HEIGHT = 330        # начальная высота блока графиков, пикселей
CHART_MIN_HEIGHT = 220    # меньше графики не сжимаются
TABLE_MIN_HEIGHT = 150    # таблица всегда показывает хотя бы несколько строк
ROW_HEIGHT = 26
DEFAULT_CLUSTER_ALPHA = 0.9


class ClusteringWorker(QObject):
    result = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, numbers, k, metric, max_iter, seed):
        super().__init__()
        self.numbers = numbers
        self.k = k
        self.metric = metric
        self.max_iter = max_iter
        self.seed = seed

    def _cluster(self, distances):
        labels, medoids = k_medoids(
            distances, min(self.k, len(distances)), self.max_iter, self.seed,
        )
        return labels, distances[np.arange(len(distances)), medoids[labels]]

    @pyqtSlot()
    def run(self):
        try:
            distances = pairwise_distances(self.numbers, self.metric)
            self.result.emit(self._cluster(distances))
        except Exception as exc:
            self.error.emit(str(exc))


class ClustersPage(QWidget):
    busy_changed = pyqtSignal(bool)

    def __init__(self, write_log: Callable[[str], None], journal: Journal):
        super().__init__()
        self._write_log = write_log
        self.journal = journal
        self.alpha1 = ALPHA
        self.d1, self.d2 = D1, D2
        self.samples: list[FuzzyNumber] = []
        self.all_samples: list[FuzzyNumber] = []
        self.full = self.filtered = None
        self.worker: ClusteringWorker | None = None
        self.thread: QThread | None = None
        self.setObjectName('page')
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(split)
        split.addWidget(self._build_settings_panel())
        split.addWidget(self._build_results_panel())
        split.setSizes([288, 960])
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        self._refresh_results()

    # ----------------------------------------------------------- построение
    def _build_settings_panel(self):
        panel = QWidget()
        panel.setObjectName('page')
        stack = vertical(8, (0, 0, 4, 0))
        panel.setLayout(stack)
        filter_controls, self.alpha2, self.alpha2_slider = alpha_control(
            'Порог кластеров α₂', DEFAULT_CLUSTER_ALPHA,
            'Отбирает интервалы для правого графика из набора после α₁',
        )
        self.alpha2.valueChanged.connect(self._refresh_results)
        filter_card = card(vertical(7, (14, 11, 14, 11)))
        filter_card.layout().addLayout(filter_controls)
        stack.addWidget(filter_card)

        generator = card(vertical(7, (14, 11, 14, 11)))
        g = generator.layout()
        g.addWidget(label('Генерация выборки', 'section'))
        self.n_samples = int_box(150, 100, 300)
        self.seed = int_box(42, 0, 2_147_483_647)
        sample_fields = QHBoxLayout()
        sample_fields.addLayout(field_layout('Интервалы', self.n_samples))
        sample_fields.addLayout(field_layout('Seed', self.seed))
        self.n_samples.setToolTip('От 100 до 300 интервалов')
        self.seed.setToolTip('Задаёт воспроизводимость выборки и начальных медоидов')
        g.addLayout(sample_fields)
        self.generate_btn = button('Сгенерировать')
        self.generate_btn.clicked.connect(self.generate_data)
        g.addWidget(self.generate_btn)
        stack.addWidget(generator)

        settings = card(vertical(7, (14, 11, 14, 11)))
        s = settings.layout()
        s.addWidget(label('Настройки k-medoids', 'section'))
        self.k_count = int_box(3, 1, 300)
        self.iterations = int_box(100, 1, 1000)
        self.metric = QComboBox()
        self.metric.addItems(('Хаусдорф', 'Разность ширин', 'Разность квадратов', 'Евклидова'))
        for index, metric_name in enumerate(METRICS):
            self.metric.setItemData(index, metric_name, Qt.ItemDataRole.ToolTipRole)
        self.metric.currentIndexChanged.connect(self._metric_changed)
        cluster_fields = QHBoxLayout()
        cluster_fields.addLayout(field_layout('Кластеры', self.k_count))
        cluster_fields.addLayout(field_layout('Макс. итераций', self.iterations))
        s.addLayout(cluster_fields)
        s.addLayout(field_layout('Метрика', self.metric))
        self.cluster_btn = button('Выполнить кластеризацию', primary=True)
        self.cluster_btn.clicked.connect(self.cluster_data)
        s.addWidget(self.cluster_btn)
        stack.addWidget(settings)
        stack.addStretch(1)
        scroll = make_scroll(panel)
        scroll.setMinimumWidth(260)
        return scroll

    def _build_results_panel(self):
        self.results_split = QSplitter(Qt.Orientation.Vertical)
        self.results_split.setObjectName('resultsSplit')
        self.results_split.setChildrenCollapsible(False)
        self.results_split.setHandleWidth(12)

        chart_frame = card(vertical(7, (14, 13, 14, 13)))
        self.cluster_chart = Chart(side_by_side=True)
        self.cluster_chart.setMinimumHeight(CHART_MIN_HEIGHT - 40)
        chart_frame.setMinimumHeight(CHART_MIN_HEIGHT)
        chart_frame.layout().addWidget(self.cluster_chart, 1)
        self.cluster_status = label('Сначала сгенерируйте набор.', 'hint', True)
        chart_frame.layout().addWidget(self.cluster_status)
        self.results_split.addWidget(chart_frame)

        table_frame = card(vertical(8, (14, 12, 14, 12)))
        table_header = QHBoxLayout()
        table_header.addWidget(label('Интервалы', 'section'))
        self.table_count = label('', 'badge')
        table_header.addWidget(self.table_count)
        table_header.addSpacing(10)
        table_header.addWidget(label('⇕ потяните границу над таблицей, чтобы изменить высоту', 'hint'))
        table_header.addStretch()
        self.export_btn = button('Сохранить CSV')
        self.export_btn.clicked.connect(self.export_csv)
        table_header.addWidget(self.export_btn)
        table_frame.layout().addLayout(table_header)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(['№', 'Левая', 'Правая', 'μ центра', 'Кластер', 'После α₂'])
        self.table.horizontalHeaderItem(4).setToolTip('Кластер в наборе после отбора по α₁')
        self.table.horizontalHeaderItem(5).setToolTip('Кластер для интервала, прошедшего отбор по α₂')
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(TABLE_MIN_HEIGHT)
        table_frame.layout().addWidget(self.table, 1)
        self.results_split.addWidget(table_frame)

        # Графики не растут вместе с окном — вся добавленная высота уходит таблице.
        self.results_split.setStretchFactor(0, 0)
        self.results_split.setStretchFactor(1, 1)
        self.results_split.setSizes([CHART_HEIGHT, 1000])
        return self.results_split

    # ---------------------------------------------------------------- логика
    def _mask(self):
        return alpha_mask(self.samples, self.d1, self.d2, self.alpha2.value())

    def _metric_changed(self):
        self.full = self.filtered = None
        self._refresh_results()

    def set_filter(self, alpha1: float, d1: float, d2: float):
        self.alpha1, self.d1, self.d2 = alpha1, d1, d2
        passed = alpha_mask(self.all_samples, d1, d2, alpha1)
        self.samples = [
            sample for sample, keep in zip(self.all_samples, passed) if keep
        ]
        self.full = self.filtered = None
        self._refresh_results()

    def _refresh_results(self):
        mask = self._mask()
        self.filtered = None
        if self.full is not None and mask.any():
            labels, distances = self.full
            self.filtered = labels[mask], distances[mask]
        self.cluster_chart.plot_clusters(self.samples, mask, self.metric.currentIndex(),
                                         self.full, self.filtered)
        self._refresh_table(mask)
        if self.all_samples:
            message = (
                f'После α₁ = {self.alpha1:g}: {len(self.samples)} из {len(self.all_samples)}. '
                f'После α₂ = {self.alpha2.value():g}: {mask.sum()} из {len(self.samples)}.'
            )
            if not self.samples:
                message += '\nИзмените α₁ в верхней панели.'
            elif self.full is None:
                message += '\nЗапустите кластеризацию.'
            self.cluster_status.setText(message)

    def generate_data(self):
        try:
            n = self.n_samples.value()
            seed = self.seed.value()
            self.all_samples = generate_samples(n, self.d1, self.d2, seed=seed)
            self.set_filter(self.alpha1, self.d1, self.d2)
            self._write_log(f'Сгенерировано {n} интервалов при d₁={self.d1:g}, d₂={self.d2:g}, seed={seed}.')
            for index, number in enumerate(self.samples, 1):
                self.journal.info('X%d: [%.8g; %.8g].', index, number.left, number.right)
        except (ValueError, OverflowError) as exc:
            QMessageBox.warning(self, 'Ошибка генерации', str(exc))

    def _set_busy(self, busy: bool):
        for widget in (self.cluster_btn, self.generate_btn, self.metric, self.alpha2, self.alpha2_slider,
                       self.k_count, self.iterations, self.seed, self.n_samples):
            widget.setDisabled(busy)
        self.busy_changed.emit(busy)

    def cluster_data(self):
        if self.thread is not None:
            return
        if not self.samples:
            QMessageBox.information(self, 'Нет данных', self.cluster_status.text())
            return
        self.cluster_status.setText('Вычисление кластеров…')
        self._set_busy(True)
        self.thread = QThread(self)
        self.worker = ClusteringWorker(
            self.samples, self.k_count.value(),
            self.metric.currentIndex(), self.iterations.value(), self.seed.value(),
        )
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.result.connect(self._cluster_success)
        self.worker.error.connect(self._cluster_error)
        self.worker.result.connect(self.thread.quit)
        self.worker.error.connect(self.thread.quit)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self._worker_finished)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.start()

    @pyqtSlot(object)
    def _cluster_success(self, results):
        self.full = results
        self._refresh_results()
        self._write_log(f'k-medoids: k={self.k_count.value()}, метрика «{METRICS[self.metric.currentIndex()]}», '
                        f'd₁={self.d1:g}, d₂={self.d2:g}. {self.cluster_status.text()}')
        for idx, label_id in enumerate(self.full[0], 1):
            self.journal.info('X%d: кластер %d.', idx, label_id + 1)
        if self.filtered is not None:
            indices = np.flatnonzero(self._mask())
            for idx, label_id in zip(indices, self.filtered[0]):
                self.journal.info('X%d: кластер после α₂ %d.', idx + 1, label_id + 1)

    @pyqtSlot(str)
    def _cluster_error(self, message: str):
        self.cluster_status.setText('Ошибка анализа — см. журнал.')
        self._write_log(f'Ошибка кластеризации: {message}')
        QMessageBox.warning(self, 'Ошибка кластеризации', message)

    @pyqtSlot()
    def _worker_finished(self):
        self.thread = None
        self.worker = None
        self._set_busy(False)

    def _refresh_table(self, mask):
        membership = fisher_z_membership([number.center for number in self.samples], self.d1, self.d2)
        filtered_labels = self._filtered_labels(mask)
        self.table_count.setText(f'{len(self.samples)} строк' if self.samples else '')
        self.table_count.setVisible(bool(self.samples))
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(self.samples))
            for idx, number in enumerate(self.samples):
                full_id = '—' if self.full is None else str(self.full[0][idx] + 1)
                filtered_id = filtered_labels.get(idx, '—') if mask[idx] else 'Отсеян'
                values = (str(idx + 1), f'{number.left:.4f}', f'{number.right:.4f}',
                          f'{membership[idx]:.4f}', full_id, str(filtered_id))
                for col, value in enumerate(values):
                    cell = QTableWidgetItem(value)
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if col >= 4 and value.isdecimal():
                        cell.setForeground(QColor(CLUSTER_COLORS[(int(value) - 1) % len(CLUSTER_COLORS)]))
                    self.table.setItem(idx, col, cell)
        finally:
            self.table.setUpdatesEnabled(True)

    def _filtered_labels(self, mask):
        if self.filtered is None:
            return {}
        return dict(zip(np.flatnonzero(mask), self.filtered[0] + 1))

    def export_csv(self):
        if not self.samples:
            QMessageBox.information(self, 'Нет данных', self.cluster_status.text())
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Сохранить набор', 'fuzzy_samples.csv',
                                              'CSV-файлы (*.csv)')
        if not path:
            return
        try:
            mask = self._mask()
            labels = None if self.full is None else self.full[0] + 1
            write_samples_csv(path, self.samples, self.d1, self.d2, self.alpha1, mask,
                              labels, self._filtered_labels(mask), alpha2=self.alpha2.value())
            self._write_log(f'Экспортировано {len(self.samples)} величин: {path}')
            QMessageBox.information(self, 'Готово', 'CSV-файл успешно сохранён.')
        except OSError as exc:
            QMessageBox.warning(self, 'Не удалось сохранить файл', str(exc))
