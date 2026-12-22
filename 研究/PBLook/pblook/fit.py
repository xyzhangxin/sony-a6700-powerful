"""Bounded, integer-valued grid fitting. No per-look configuration."""

from dataclasses import dataclass

import numpy as np
from scipy.linalg import solve as solve_system
from scipy.optimize import least_squares, minimize
from scipy.sparse import bmat, diags, eye
from scipy.stats import qmc

from .format import tone
from .model import (
    LIMIT,
    NODES,
    SHAPE,
    decode,
    delta,
    delta_lab,
    design,
    encode,
    lab,
    luminance,
    predict,
)


def sobol(dimension, seed, power):
    return qmc.Sobol(dimension, scramble=True, seed=seed).random_base2(power)


def grays(levels):
    return np.repeat(levels[:, None], 3, axis=1)


def samples():
    lattice = np.indices((33, 33, 33)).reshape(3, -1).T * (255 / 32)
    s = sobol(4, 1234, 13)
    near_neutral = (s[:, :1] + (s[:, 1:] - 0.5) * 0.28).clip(0, 1) * 255
    neutral = grays(np.linspace(0, 255, 257))
    x = np.vstack((lattice, near_neutral, neutral))
    weight = np.ones(len(x))
    weight[-len(neutral) :] = 2.5
    return x, weight


def regularizer():
    """Penalise magnitude, slope and curvature along each grid axis."""
    ids = np.arange(NODES).reshape(SHAPE[1:])
    unit = eye(NODES, format="csr")
    result = 0.006 * unit
    for axis in range(3):
        lines = np.moveaxis(ids, axis, 0)
        first = unit[lines[:-1].ravel()] - unit[lines[1:].ravel()]
        second = unit[lines[:-2].ravel()] - 2 * unit[lines[1:-1].ravel()] + unit[lines[2:].ravel()]
        result += 0.045 * (first.T @ first) + 0.022 * (second.T @ second)
    return result


def metric(target):
    """Positive local quadratic approximation to squared ΔE00 in grid units."""
    q, reference = encode(target), lab(target)
    step = 0.15
    basis = np.eye(3) * step

    def norm2(v):
        plus = delta_lab(reference, lab(decode(q + v)))
        minus = delta_lab(reference, lab(decode(q - v)))
        return 0.5 * (plus**2 + minus**2) / step**2

    h = np.empty((len(target), 3, 3))
    for i in range(3):
        h[:, i, i] = norm2(basis[i])
        for j in range(i):
            cross = (norm2(basis[i] + basis[j]) - norm2(basis[i] - basis[j])) / 4
            h[:, i, j] = h[:, j, i] = cross
    h += 0.012 * np.eye(3)
    minimum = np.linalg.eigvalsh(h)[:, 0]
    return h + np.maximum(0.01 - minimum, 0)[:, None, None] * np.eye(3)


def normal_equations(weights, penalty, offsets, local):
    """Minimise sum_i ||W_i G - offsets_i||²_local_i + grid smoothness."""
    blocks = [[None] * 3 for _ in range(3)]
    for i in range(3):
        for j in range(i + 1):
            block = weights.T @ weights.multiply(local[:, i, j, None])
            if i == j:
                block += penalty
            blocks[i][j], blocks[j][i] = block, block.T
    rhs = (weights.T @ np.einsum("nij,nj->ni", local, offsets)).T.ravel()
    return bmat(blocks, format="csr"), rhs


def solve(matrix, rhs, locked=None):
    if locked is not None:
        indices, values = locked
        rhs = rhs - matrix[:, indices] @ values
        free = np.ones(len(rhs))
        free[indices] = 0
        matrix = (diags(free) @ matrix @ diags(free) + diags(1 - free)).tocsr()
        rhs[indices] = values

    # The ridge makes this fixed 1215 × 1215 system positive definite.
    # Use LAPACK here (about 12 MB) and retain sparse gradient updates below.
    z = solve_system(matrix.toarray(), rhs, assume_a="pos")
    diag = matrix.diagonal()
    if np.max(abs(z)) > LIMIT:
        scale = 1 / np.sqrt(diag)

        def objective(u):
            w = u * scale
            grad = matrix @ w - rhs
            return 0.5 * w @ (grad - rhs), grad * scale

        bound = LIMIT / scale
        result = minimize(
            objective,
            z.clip(-LIMIT, LIMIT) / scale,
            method="L-BFGS-B",
            jac=True,
            bounds=list(zip(-bound, bound, strict=True)),
            options={"ftol": 1e-12, "maxiter": 400},
        )
        if not result.success:
            raise RuntimeError(result.message)
        z = result.x * scale
    if not np.isfinite(z).all():
        raise RuntimeError("non-finite grid solution")

    # Integer coordinate descent. The normal matrix is symmetric, so one
    # sparse row suffices to update the entire gradient after each step.
    q = np.rint(z).clip(-LIMIT, LIMIT)
    grad = matrix @ q - rhs
    for _ in range(10):
        changed = False
        for i in np.flatnonzero(abs(grad) > 0.5 * diag):
            step = np.clip(np.rint(-grad[i] / diag[i]), -LIMIT - q[i], LIMIT - q[i])
            if step:
                start, end = matrix.indptr[i : i + 2]
                grad[matrix.indices[start:end]] += step * matrix.data[start:end]
                q[i] += step
                changed = True
        if not changed:
            break
    if locked is not None and not np.array_equal(q[indices], values):
        raise RuntimeError("locked neutral nodes changed")
    return q.reshape(SHAPE).astype(np.int8)


def before_grid(x, axis, mix=0.5):
    ramp = np.linspace(0, 255, len(axis))
    y = luminance(x)[:, None]
    per_channel = np.interp(x, ramp, axis)
    luma_only = x + np.interp(y, ramp, axis) - y
    return (mix * per_channel + (1 - mix) * luma_only).clip(0, 255)


def refine_neutrals(cube, grid, axis, black_weight):
    """Use the clipped, visible response for the first two neutral nodes."""
    x = grays(np.arange(120))
    origin = encode(before_grid(x, axis))
    target = cube(x)
    nodes = np.array([40, 121])  # (Y, Cb, Cr) = (0,4,4), (1,4,4)
    weights = design(origin)
    active = weights[:, nodes].toarray()
    z = grid.reshape(3, NODES).T
    original = z[nodes].ravel().astype(float)
    other = origin + weights @ z - active @ z[nodes]
    priority = np.where(x[:, 0] < 64, 1.0, 0.58)
    priority[0] = black_weight

    def residual(t):
        estimate = decode(other + active @ t.reshape(2, 3)).clip(0, 255)
        return np.r_[np.sqrt(priority) * delta(target, estimate), (t - original) * 0.19]

    result = least_squares(residual, original, bounds=(-LIMIT, LIMIT), max_nfev=160, ftol=1e-7)
    # Status 0 gives a budget-limited seed. The discrete search below
    # evaluates actual clipped colours and keeps the current point on ties.
    if result.status < 0:
        raise RuntimeError(f"neutral fit failed: {result.message}")
    if not np.isfinite(result.x).all() or not np.isfinite(result.cost):
        raise RuntimeError("non-finite neutral nodes")
    q = np.rint(result.x)
    for _ in range(8):
        last = q.copy()
        for i, direction in enumerate(np.eye(len(q))):
            options = (q + t * direction for t in (0, -1, 1, -2, 2) if abs(q[i] + t) <= LIMIT)
            q = min(options, key=lambda v: np.sum(residual(v) ** 2))
        if np.array_equal(last, q):
            break
    indices = (nodes[:, None] + NODES * np.arange(3)).ravel()
    return (indices, q), result.status == 0


def selection_score(errors):
    full, dark, gray = np.split(errors, [4096, 5120])

    def cost(e):
        return e.mean() + 0.24 * np.percentile(e, 95)

    return round(float(0.60 * cost(full) + 0.25 * cost(dark) + 0.15 * cost(gray) + 0.025 * gray[0]), 6)


@dataclass
class Fit:
    grid: np.ndarray
    body: bytes
    axis: np.ndarray
    variant: str
    strength: float = 0.0
    black_weight: int = 0
    neutral_seed_budget_reached: bool = False


def fit(cube, identity, toe=False):
    x, weight = samples()
    y = cube(x)
    target, local = encode(y), metric(y)
    validation = np.vstack((sobol(3, 301, 12) * 255, sobol(3, 674, 10) * 64, grays(np.arange(64))))
    goal = cube(validation)
    penalty = regularizer()
    mean = x.mean(axis=1)
    candidates = []

    # If black requires more chroma than the grid permits, favour matching
    # visible near-black colours over minimising unbounded coefficient error.
    if toe or np.max(abs(target[0, 1:])) > LIMIT:
        priority = weight * (1 + 0.5 * (mean < 55))
        for strength in (0.12, 0.24) if toe else (0.0,):
            body, axis = tone(identity, strength)
            base = encode(before_grid(x, axis))
            system = normal_equations(
                design(base),
                0.37 * penalty,
                target - base,
                local * priority[:, None, None],
            )
            start = solve(*system)
            for bw in (1, 12, 42, 140):
                locked, limited = refine_neutrals(cube, start, axis, bw)
                grid = solve(*system, locked=locked)
                errors = [
                    delta(goal, predict(before_grid(validation, axis, mix), grid))
                    for mix in ((0.5, 0, 1) if toe else (0.5,))
                ]
                scores = [selection_score(e) for e in errors]
                black = round(float(errors[0][-64]), 4)
                cost = (scores[0] + max(scores)) / 2 + 0.08 * black
                if toe:
                    cost += 0.44 * black + 0.10 * round(float(np.median(errors[0][4096:5120])), 4)
                candidates.append(
                    (cost, Fit(grid, body, axis, "toe" if toe else "neutral", strength, bw, limited))
                )
    else:
        body, axis = tone(identity, 0)
        base = encode(x)
        weights = design(base)
        priority = weight * (1 + 0.75 * (mean <= 56))
        priority[(x == 0).all(axis=1)] = 115
        priority[(mean < 5) & (np.ptp(x, axis=1) == 0)] += 7
        for scale, importance, variant in [
            (1, weight, "even"),
            (0.55, priority, "anchor"),
            (0.25, priority, "detail"),
        ]:
            grid = solve(
                *normal_equations(
                    weights,
                    scale * penalty,
                    target - base,
                    local * importance[:, None, None],
                )
            )
            cost = selection_score(delta(goal, predict(validation, grid)))
            candidates.append((cost, Fit(grid, body, axis, variant)))
    return min(candidates, key=lambda pair: pair[0])[1]


def diagnostics(cube, result):
    """Separate numerical check sets, never used for candidate ranking."""
    report = {
        "variant": result.variant,
        "curve_strength": result.strength,
        "black_weight": result.black_weight,
        "neutral_seed_budget_reached": bool(result.neutral_seed_budget_reached),
        "at_limit_Y_Cb_Cr": (abs(result.grid) == LIMIT).sum(axis=(1, 2, 3)).tolist(),
        "requested_black_Y_Cb_Cr": encode(cube(np.zeros((1, 3))))[0].round(4).tolist(),
    }
    for name, x in [
        ("rgb", sobol(3, 670033, 14) * 255),
        ("dark", sobol(3, 670064, 12) * 64),
        ("gray", grays(np.arange(256))),
    ]:
        errors = delta(cube(x), predict(before_grid(x, result.axis), result.grid))
        report[name] = {
            "n": len(x),
            "median": round(float(np.median(errors)), 4),
            "p95": round(float(np.percentile(errors, 95)), 4),
            "above5": int((errors > 5).sum()),
        }
        if name == "gray":
            report["black"] = round(float(errors[0]), 4)
    return report
