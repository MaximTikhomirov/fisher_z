"""Операции с интервалами и функция принадлежности z-распределения Фишера.

Если F имеет F-распределение с d1 и d2 степенями свободы, то z = ½·ln F
имеет z-распределение Фишера. Его мода всегда равна нулю, поэтому
μ(z) = f(z) / f(0) = e^(d1·z) · ((d1 + d2) / (d1·e^(2z) + d2))^((d1 + d2) / 2).
"""

from dataclasses import dataclass
from math import inf, isfinite, sqrt

import numpy as np


ALPHA = 0.8
D1 = 5.0
D2 = 10.0


@dataclass(frozen=True)
class FuzzyNumber:
    left: float
    right: float

    def __post_init__(self):
        if not (isfinite(self.left) and isfinite(self.right) and self.left <= self.right):
            raise ValueError("Границы интервала должны быть конечными и упорядоченными.")

    @property
    def center(self) -> float:
        return self.left / 2 + self.right / 2


def check_dof(d1: float, d2: float) -> None:
    """Проверить, что степени свободы положительны и конечны."""
    for name, value in (('d₁', d1), ('d₂', d2)):
        if isinstance(value, bool) or not isfinite(value) or value <= 0:
            raise ValueError(f"Число степеней свободы {name} должно быть положительным и конечным.")


def fisher_z_membership(x, d1: float, d2: float) -> np.ndarray:
    """Степень принадлежности: плотность z-распределения, делённая на значение в моде z = 0."""
    check_dof(d1, d2)
    x = np.asarray(x, dtype=float)
    n = d1 + d2
    with np.errstate(over='ignore'):
        log_mu = d1 * x - 0.5 * n * np.log1p(d1 / n * np.expm1(2 * x))
    return np.exp(np.minimum(log_mu, 0.0))


def _trigamma(x: float) -> float:
    """Тригамма-функция ψ₁(x) для x > 0: рекуррентный сдвиг и асимптотический ряд."""
    result = 0.0
    while x < 6:
        result += 1 / (x * x)
        x += 1
    inv = 1 / x
    inv2 = inv * inv
    return result + inv + inv2 / 2 + inv * inv2 * (1 / 6 - inv2 * (1 / 30 - inv2 * (1 / 42 - inv2 / 30)))


def fisher_z_std(d1: float, d2: float) -> float:
    """Стандартное отклонение z-распределения: ½·√(ψ₁(d1/2) + ψ₁(d2/2))."""
    check_dof(d1, d2)
    return 0.5 * sqrt(_trigamma(d1 / 2) + _trigamma(d2 / 2))


def alpha_cut(d1: float, d2: float, alpha: float) -> tuple[float, float]:
    """Отрезок значений z, для которых μ(z) ≥ α (μ унимодальна с вершиной в нуле)."""
    check_dof(d1, d2)
    if not 0 <= alpha <= 1:
        raise ValueError("Уровень α должен лежать в [0, 1].")
    if alpha == 0:
        return -inf, inf
    if alpha == 1:
        return 0.0, 0.0

    def edge(direction: float) -> float:
        inner, outer = 0.0, direction * fisher_z_std(d1, d2)
        while float(fisher_z_membership(outer, d1, d2)) >= alpha:
            inner, outer = outer, 2 * outer
        for _ in range(200):
            middle = (inner + outer) / 2
            if float(fisher_z_membership(middle, d1, d2)) >= alpha:
                inner = middle
            else:
                outer = middle
        return inner

    return edge(-1.0), edge(1.0)


def calculate(first: FuzzyNumber, second: FuzzyNumber, operation: str) -> FuzzyNumber:
    l1, r1, l2, r2 = first.left, first.right, second.left, second.right
    if operation == '+':
        left, right = l1 + l2, r1 + r2
    elif operation == '-':
        left, right = l1 - r2, r1 - l2
    elif operation in ('*', '/'):
        if operation == '/':
            if l2 <= 0 <= r2:
                raise ValueError("Деление невозможно: интервал делителя включает 0.")
            values = (l1 / l2, l1 / r2, r1 / l2, r1 / r2)
        else:
            values = (l1 * l2, l1 * r2, r1 * l2, r1 * r2)
        left, right = min(values), max(values)
    else:
        raise ValueError(f"Неизвестная операция: {operation}")
    return FuzzyNumber(left, right)


def compare(first: FuzzyNumber, second: FuzzyNumber) -> str:
    """Вернуть знак порядка непересекающихся интервалов или ≈ при пересечении."""
    if first.right < second.left:
        return '<'
    if first.left > second.right:
        return '>'
    return '≈'
