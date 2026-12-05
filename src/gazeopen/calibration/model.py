"""Ridge gaze mapping with leave-one-target-out regularization selection."""

from __future__ import annotations

import numpy as np
from sklearn.linear_model import Ridge

FLOORS = np.array([0.02, 0.01, 0.03, 5.0, 5.0, 5.0, 3.0, 3.0, 3.0])
ALPHAS = (0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0)
HEAD_GROUP = -1


def expand(z: np.ndarray, degree: int) -> np.ndarray:
    z = np.atleast_2d(z)
    if degree == 1:
        return z
    if degree != 2:
        raise ValueError("degree must be 1 or 2")
    u, v = z[:, 0], z[:, 1]
    return np.column_stack([u, v, u * u, u * v, v * v, z[:, 2:]])


def _weights(groups: np.ndarray) -> np.ndarray:
    ids, counts = np.unique(groups, return_counts=True)
    per_group = dict(zip(ids, counts))
    return np.array([1.0 / per_group[g] for g in groups])


def _fit(X: np.ndarray, Y: np.ndarray, groups: np.ndarray, degree: int, alpha: float) -> dict:
    w = _weights(groups)
    center = np.average(X, axis=0, weights=w)
    std = np.sqrt(np.average((X - center) ** 2, axis=0, weights=w))
    scale = np.maximum(std, FLOORS)
    low, high = np.percentile(X, [5, 95], axis=0)
    active = (high - low) >= FLOORS
    active[:3] = True
    Z = (X - center) / scale * active
    ridge = Ridge(alpha=alpha).fit(expand(Z, degree), Y, sample_weight=w)
    return {"degree": degree, "alpha": alpha, "center": center.tolist(), "scale": scale.tolist(),
            "coef": ridge.coef_.tolist(), "intercept": ridge.intercept_.tolist()}


def predict_normalized(params: dict, X: np.ndarray) -> np.ndarray:
    z = (np.atleast_2d(X) - np.array(params["center"])) / np.array(params["scale"])
    return expand(z, params["degree"]) @ np.array(params["coef"]).T + np.array(params["intercept"])


def fit(X: np.ndarray, Y: np.ndarray, groups: np.ndarray, degree: int) -> dict:
    """Fit from feature rows (n,9), normalized targets (n,2), and target groups."""
    X, Y, groups = np.asarray(X, float), np.asarray(Y, float), np.asarray(groups, int)
    if X.ndim != 2 or X.shape[1] != 9 or Y.shape != (len(X), 2) or groups.shape != (len(X),):
        raise ValueError("expected X (n,9), Y (n,2), groups (n,)")
    if degree not in (1, 2) or len(X) == 0:
        raise ValueError("degree must be 1 or 2 and data must not be empty")
    grid_ids = [g for g in np.unique(groups) if g != HEAD_GROUP]
    best_alpha, best_err = ALPHAS[0], np.inf
    for alpha in ALPHAS:
        errors = []
        for held in grid_ids:
            test = groups == held
            train = ~test
            if np.allclose(Y[test][0], 0.5):
                train &= groups != HEAD_GROUP
            params = _fit(X[train], Y[train], groups[train], degree, alpha)
            errors.append(np.linalg.norm(predict_normalized(params, X[test]) - Y[test], axis=1).mean())
        if errors and np.mean(errors) < best_err:
            best_alpha, best_err = alpha, float(np.mean(errors))
    return _fit(X, Y, groups, degree, best_alpha)
