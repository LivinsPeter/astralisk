from __future__ import annotations

import json

import numpy as np

from gazeopen.calibration.model import HEAD_GROUP, fit, predict_normalized


def dataset(points: int, head: bool, seed: int = 12) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    grid = [(x, y) for x in np.linspace(0.08, 0.92, 3) for y in np.linspace(0.08, 0.92, 3)]
    if points == 5:
        grid = [grid[i] for i in (0, 2, 4, 6, 8)]
    xs, ys, gs = [], [], []
    for group, (tx, ty) in enumerate(grid):
        for _ in range(30):
            w = 0.0
            xs.append([.16*(tx-.5)-.004*w+rng.normal(0,.002), .07*(ty-.5)+rng.normal(0,.002), .28, w+rng.normal(0,.2), rng.normal(0,.2), rng.normal(0,.2), rng.normal(0,.1), rng.normal(0,.1), -50+rng.normal(0,.1)])
            ys.append([tx, ty]); gs.append(group)
    if head:
        for w in rng.uniform(-10,10,150):
            xs.append([rng.normal(0,.002), rng.normal(0,.002), .28, w, rng.normal(0,.2), rng.normal(0,.2), rng.normal(0,.1), rng.normal(0,.1), -50+rng.normal(0,.1)])
            ys.append([.5,.5]); gs.append(HEAD_GROUP)
    return np.asarray(xs), np.asarray(ys), np.asarray(gs)


def test_nine_point_mapping_accuracy_with_and_without_head_motion() -> None:
    X,Y,G = dataset(9, False)
    model = fit(X,Y,G,2)
    grid = np.array([[x,y] for x in np.linspace(.1,.9,5) for y in np.linspace(.1,.9,5)])
    tests = np.array([[.16*(x-.5),.07*(y-.5),.28,0,0,0,0,0,-50] for x,y in grid])
    assert np.median(np.linalg.norm(predict_normalized(model,tests)-grid,axis=1)) < .05
    X,Y,G = dataset(9, True)
    model = fit(X,Y,G,2)
    tests[:,3] = 8
    assert np.median(np.linalg.norm(predict_normalized(model,tests)-grid,axis=1)) < .08


def test_inactive_head_features_are_exactly_ignored_and_json_roundtrip() -> None:
    X,Y,G = dataset(9, False)
    model = fit(X,Y,G,2)
    assert np.all(np.asarray(model["coef"])[:, 5:] == 0)
    shifted = X.copy(); shifted[:,3:] += (8,8,8,5,5,8)
    assert np.max(np.abs(predict_normalized(model, X)-predict_normalized(model, shifted))) <= 1e-9
    restored = json.loads(json.dumps(model))
    assert np.allclose(predict_normalized(model,X),predict_normalized(restored,X),atol=1e-12)


def test_five_point_linear_mapping_accuracy() -> None:
    X,Y,G = dataset(5,False)
    model=fit(X,Y,G,1)
    grid=np.array([[x,y] for x in np.linspace(.1,.9,5) for y in np.linspace(.1,.9,5)])
    tests=np.array([[.16*(x-.5),.07*(y-.5),.28,0,0,0,0,0,-50] for x,y in grid])
    assert np.median(np.linalg.norm(predict_normalized(model,tests)-grid,axis=1)) < .05
