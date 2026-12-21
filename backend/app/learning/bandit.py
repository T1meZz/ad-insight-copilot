"""EXPERIMENTAL, SIMULATION ONLY. Contextual bandit prototype and offline policy evaluation.

Linear Thompson sampling with delayed rewards, an exploration budget and optional forgetting for drift.
It never drives a connector: the app ranks strategies with `beliefs.py` and a person approves them.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

ARMS = ["landing_page_fix", "creative_refresh", "budget_reallocate", "bid_adjust", "audience_expand"]
FEATURES = ["bias", "conversion_drop", "ctr_drop", "cpm_rise"]
POLICIES = ["thompson", "greedy", "fixed", "random"]


class LinearTS:
    def __init__(self, k: int, d: int, rng: np.random.Generator, sigma: float = 0.12, tau: float = 0.3, forget: float = 1.0, explore: bool = True):
        self.lam = sigma**2 / tau**2       # Bayesian linear regression: noise variance / prior variance
        self.A, self.b = np.stack([np.eye(d) * self.lam] * k), np.zeros((k, d))
        self.rng, self.sigma, self.forget, self.explore, self.updates = rng, sigma, forget, explore, 0

    def scores(self, x: np.ndarray, sample: bool) -> np.ndarray:
        out = []
        for A, b in zip(self.A, self.b):
            cov = np.linalg.inv(A)
            mu = cov @ b
            out.append(float(x @ (self.rng.multivariate_normal(mu, self.sigma**2 * cov) if sample else mu)))
        return np.array(out)

    def choose(self, x: np.ndarray, can_explore: bool = True) -> tuple[int, bool]:
        best = int(np.argmax(self.scores(x, False)))
        if not self.explore or not can_explore:
            return best, False
        a = int(np.argmax(self.scores(x, True)))
        return a, a != best

    def update(self, a: int, x: np.ndarray, r: float) -> None:
        if self.forget < 1:
            self.A, self.b = self.A * self.forget + np.eye(len(x)) * self.lam * (1 - self.forget), self.b * self.forget
        self.A[a] += np.outer(x, x)
        self.b[a] += r * x
        self.updates += 1


def _truth(rng: np.random.Generator) -> np.ndarray:
    base = np.array([[-.02, .45, .0, .0], [-.02, .0, .40, .0], [.04, .02, .02, .02], [-.01, .0, .0, .25], [-.05, -.05, -.05, .05]])
    return base + rng.normal(0, .03, base.shape)


def _context(rng: np.random.Generator) -> np.ndarray:
    x = np.zeros(4)
    x[0] = 1
    x[1 + rng.integers(0, 3)] = rng.uniform(.3, 1)
    return x


def run_policy(policy: str, seed: int, rounds: int, delay: int, drift: bool, exploration_budget: float) -> np.ndarray:
    """Cumulative regret per round. `drift` swaps two actions' effects halfway."""
    env, prng = np.random.default_rng([seed, 1]), np.random.default_rng([seed, 2])
    W = _truth(env)
    ag = LinearTS(len(ARMS), 4, prng, forget=.98 if drift else 1.0, explore=policy == "thompson")
    pending: list[tuple[int, int, np.ndarray, float]] = []
    regret, explored = [], 0
    for t in range(rounds):
        if drift and t == rounds // 2:
            W = W[[1, 0, 2, 3, 4]]
        for p in [p for p in pending if p[0] <= t]:
            ag.update(*p[1:])
        pending = [p for p in pending if p[0] > t]
        x = _context(env)
        noise, seen = env.normal(0, .12), env.random() > .25           # a quarter of tests end inconclusive: no update
        if policy == "random":
            a = int(prng.integers(len(ARMS)))
        elif policy == "fixed":
            a = 0
        else:
            a, ex = ag.choose(x, explored < exploration_budget * (t + 1))
            explored += ex
        mu = W @ x
        regret.append(float(mu.max() - mu[a]))
        if seen:
            pending.append((t + delay, a, x, float(mu[a] + noise)))
    return np.cumsum(regret)


def simulate(rounds: int = 120, seeds: int = 20, delay: int = 2, drift: bool = False, exploration_budget: float = 0.5) -> dict[str, Any]:
    out = []
    for p in POLICIES:
        r = np.stack([run_policy(p, s, rounds, delay, drift, exploration_budget) for s in range(seeds)])
        f = r[:, -1]
        half = 1.96 * f.std(ddof=1) / math.sqrt(seeds)
        idx = sorted({int(i) for i in np.linspace(0, rounds - 1, 25)})
        out.append({"policy": p, "final_regret": float(f.mean()), "ci_low": float(f.mean() - half), "ci_high": float(f.mean() + half), "curve": [{"round": i + 1, "regret": float(r[:, i].mean())} for i in idx]})
    return {"environment": "simulation", "status": "experimental", "config": {"rounds": rounds, "seeds": seeds, "delay": delay, "drift": drift, "exploration_budget": exploration_budget}, "policies": out,
            "note": "Regret is the effect lost against the best action in hindsight, known only in simulation. Lower is better."}


def offline_evaluation(n: int = 3000, seed: int = 0) -> dict[str, Any]:
    """Estimate a new policy from logs of a random one (IPS, SNIPS, doubly robust) and compare with the simulated truth."""
    rng = np.random.default_rng([seed, 9])
    W = _truth(rng)
    X = np.stack([_context(rng) for _ in range(n)])
    k = len(ARMS)
    a = rng.integers(0, k, n)
    r = np.einsum("ij,ij->i", X, W[a]) + rng.normal(0, .12, n)
    target = np.where(X[:, 1] > 0, 0, np.where(X[:, 2] > 0, 1, 2))
    w = (a == target) * k
    est = np.stack([np.linalg.solve(X[a == j].T @ X[a == j] + np.eye(4) * .1, X[a == j].T @ r[a == j]) for j in range(k)])
    q = X @ est.T
    dr = q[np.arange(n), target] + w * (r - q[np.arange(n), a])
    truth = float((X @ W.T)[np.arange(n), target].mean())
    rows = [("IPS", float((w * r).mean()), float((w * r).std(ddof=1) / math.sqrt(n))), ("SNIPS", float((w * r).sum() / w.sum()), None), ("Doubly robust", float(dr.mean()), float(dr.std(ddof=1) / math.sqrt(n)))]
    return {"logged_decisions": n, "effective_sample_size": float(w.sum() ** 2 / (w**2).sum()), "true_value": truth, "logging_policy_value": float(r.mean()),
            "estimates": [{"estimator": e, "value": v, "standard_error": s, "error": v - truth} for e, v, s in rows]}
