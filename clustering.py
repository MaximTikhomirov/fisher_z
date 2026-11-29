"""Генерация интервалов, фильтрация по α и кластеризация k-medoids."""

from math import isfinite, log

import numpy as np

from fuzzy_numbers import D1, D2, FuzzyNumber, fisher_z_membership, fisher_z_std


METRICS = (
    'Хаусдорф для границ',
    'Разность ширин',
    'Разность квадратов ширин',
    'Евклидово расстояние между границами',
)


def _draw_z(rng: np.random.Generator, d1: float, d2: float) -> float:
    """Одна реализация z = ½·ln F, F ~ F(d1, d2)."""
    value = float(rng.f(d1, d2))
    return 0.5 * log(value) if value > 0 and isfinite(value) else float('inf')


def generate_samples(n: int, d1: float = D1, d2: float = D2, *, seed: int = 42) -> list[FuzzyNumber]:
    if isinstance(n, bool) or not isinstance(n, (int, np.integer)) or not 100 <= n <= 300:
        raise ValueError("Количество величин должно быть от 100 до 300.")
    sigma = fisher_z_std(d1, d2)          # заодно проверяет d1 и d2
    limit = 4 * sigma                     # отсечение редких далёких хвостов
    rng = np.random.Generator(np.random.MT19937(seed))
    result = []
    for _ in range(n):
        center = _draw_z(rng, d1, d2)
        while abs(center) > limit:
            center = _draw_z(rng, d1, d2)
        half_width = max(0.02, sigma * rng.uniform(0.05, 0.30))
        result.append(FuzzyNumber(center - half_width, center + half_width))
    return result


def alpha_mask(numbers: list[FuzzyNumber], d1: float, d2: float, alpha: float) -> np.ndarray:
    if not 0 <= alpha <= 1:
        raise ValueError("Уровень α должен лежать в [0, 1].")
    return fisher_z_membership([number.center for number in numbers], d1, d2) >= alpha


def pairwise_distances(numbers: list[FuzzyNumber], metric: int = 0) -> np.ndarray:
    if not numbers:
        raise ValueError("Набор нечётких величин пуст.")
    left = np.array([number.left for number in numbers])
    right = np.array([number.right for number in numbers])
    if metric == 0:
        return np.maximum(np.abs(left[:, None] - left), np.abs(right[:, None] - right))
    if metric == 3:
        return np.hypot(left[:, None] - left, right[:, None] - right)
    width = right - left
    if metric == 2:
        width = width**2
    elif metric != 1:
        raise ValueError("Неизвестная метрика.")
    return np.abs(width[:, None] - width)


def k_medoids(distances: np.ndarray, k: int, max_iter: int = 100,
              seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Вернуть метки с нуля и индексы медоидов."""
    n = len(distances)
    if not 1 <= k <= n:
        raise ValueError(f"Количество кластеров должно быть от 1 до {n}.")
    if max_iter < 1:
        raise ValueError("Число итераций должно быть положительным.")
    rng = np.random.Generator(np.random.MT19937(seed))
    medoids = [int(rng.integers(n))]
    while len(medoids) < k:
        nearest = distances[:, medoids].min(axis=1)
        nearest[medoids] = -1
        medoids.append(int(nearest.argmax()))

    labels = np.full(n, -1)
    for _ in range(max_iter):
        new_labels = distances[:, medoids].argmin(axis=1)
        changed = not np.array_equal(labels, new_labels)
        labels = new_labels
        for group, medoid in enumerate(medoids):
            members = np.flatnonzero(labels == group)
            if members.size:
                costs = distances[np.ix_(members, members)].sum(axis=1)
                best = int(members[costs.argmin()])
            else:
                nearest = distances[:, medoids].min(axis=1)
                nearest[medoids] = -1
                best = int(nearest.argmax()) if len(medoids) < n else medoid
            if best != medoid:
                medoids[group] = best
                changed = True
        if not changed:
            break
    return labels, np.array(medoids)
