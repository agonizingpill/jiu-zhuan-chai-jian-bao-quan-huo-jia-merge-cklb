"""好砖率估计与可留砖数。

用各货架的抽检/实点好坏砖数，结合原垛孔隙比与含湿率拟合好砖率，对尚未
点数的砖取九成（10%）预测下限，折成保守的可留好砖数。
"""

import math

import numpy as np
from scipy.stats import betabinom

# 无历史数据时假定的好砖率先验，以及先验折算的等效砖数。
PRIOR_RATE = 0.6
PRIOR_BRICKS = 10.0
PRIOR_FLOOR = 0.01

# 单侧下限：预测分布的 10% 分位，即九成预测下限。
LOWER_QUANTILE = 0.10
MIN_FIT_PEERS = 3


def observe_rate(good, bad):
    total = good + bad
    if total <= 0:
        return None
    return good / total


def pooled_rate(peers):
    total = sum(p['good'] + p['bad'] for p in peers)
    if total <= 0:
        return PRIOR_RATE
    return sum(p['good'] for p in peers) / total


def prior_rate(feature, peers):
    """按原垛孔形和湿度拟合目标货架的好砖率先验。

    peers 为其他货架的 (good, bad, perforation, wet)。样本过少或矩阵奇异时
    退回合并比例，避免小样本外推。
    """
    pooled = pooled_rate(peers)
    if feature is None or len(peers) < MIN_FIT_PEERS:
        return pooled
    design = np.array([[1.0, p['perforation'], p['wet']] for p in peers], dtype=float)
    rates = np.array([observe_rate(p['good'], p['bad']) for p in peers], dtype=float)
    weights = np.sqrt(np.array([p['good'] + p['bad'] for p in peers], dtype=float))
    try:
        coef, *_ = np.linalg.lstsq(design * weights[:, None], rates * weights, rcond=None)
        point = float(np.array([1.0, feature['perforation'], feature['wet']], dtype=float) @ coef)
    except (np.linalg.LinAlgError, ValueError):
        return pooled
    if not math.isfinite(point):
        return pooled
    # 向合并比例收缩，抑制孔形端点处的极端外推。
    point = 0.5 * pooled + 0.5 * max(0.0, min(1.0, point))
    return min(1.0 - PRIOR_FLOOR, max(PRIOR_FLOOR, point))


def available_count(pieces, good, bad, feature, peers, full=False):
    """返回可留好砖数；没有抽检/实点数据时返回 None（算不出，须等实点）。

    ``full`` 为整架实点：直接按实点好砖数。
    否则为补抽检：已抽到的 good/bad 计入已知好砖，余下未抽的砖数再用
    Beta-Binomial 九成预测下限补足，得到保守可留数。
    """
    pieces = max(0, int(pieces))
    total = good + bad
    if total <= 0:
        return None
    if full:
        # 整架实点：点过几块就用实点里的好砖数。
        return min(pieces, max(0, good))

    remaining = pieces - total
    if remaining <= 0:
        return min(pieces, max(0, good))
    prior = prior_rate(feature, peers)
    alpha = good + PRIOR_BRICKS * prior
    beta = bad + PRIOR_BRICKS * (1.0 - prior)
    low = float(betabinom.ppf(LOWER_QUANTILE, remaining, alpha, beta))
    if not math.isfinite(low):
        low = 0.0
    return min(pieces, max(0, int(math.floor(good + low))))
