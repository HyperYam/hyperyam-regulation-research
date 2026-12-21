"""Demonstrator-Schnittstelle zum VORHANDENEN Flottensimulator.

Ruft ausschliesslich ``run()`` des unveraenderten Originals mit den vorhandenen
Szenarien, Vergleichsverfahren und Parametersaetzen (``out4_best.json``) auf.
Keine neue Simulationslogik, keine erzeugten Kurven, keine Parameterausgabe.
Alle Ergebnisse gelten nur fuer die Simulation.
"""
from __future__ import annotations

import json
import os
import threading
import types

from .params import DEFAULT_ORIGINALS, verify_originals

PUBLIC_NAMES = {
    "none": "no_protection", "breaker": "circuit_breaker", "red": "red_jitter",
    "supervisor": "central_supervisor", "adapt": "adaptive_exploration",
    "adapt_breaker": "adaptive_exploration_breaker", "lecha": "hyperyam_v1",
    "lecha2": "hyperyam_regulation",
}
_INTERNAL = {v: k for k, v in PUBLIC_NAMES.items()}
SIM_NOTICE = ("Simulation of abstract agents (not LLMs). Results apply to this "
              "simulation only. Parameters are those of the original simulator "
              "files and are not validated for real LLM fleets.")
MAX_SEEDS, MAX_VARIANTS = 3, 8

_SRC = "python_regulation_v2/replikation/lecha_regulation_v2_original_unmodified.py"
_PARAMS = "python_regulation_v2/parameter/out4_best.json"


class Demo:
    def __init__(self, originals_dir=DEFAULT_ORIGINALS, max_parallel=2):
        verify_originals(originals_dir)
        path = os.path.join(originals_dir, _SRC)
        m = types.ModuleType("lecha_fleet_sim")
        m.__file__ = path
        exec(compile(open(path, encoding="utf-8").read(), path, "exec"), m.__dict__)
        self.sim = m
        with open(os.path.join(originals_dir, _PARAMS)) as f:
            self.params = json.load(f)
        self.scenarios = list(m.SCENARIOS) + list(m.HSCEN)
        self.sem = threading.BoundedSemaphore(max_parallel)
        self.run_lock = threading.Lock()   # run() nutzt ein modulweites OBS-Dict: seriell

    def options(self):
        return dict(scenarios=self.scenarios, variants=list(PUBLIC_NAMES.values()),
                    max_seeds=MAX_SEEDS, notice=SIM_NOTICE)

    def run(self, scenario, seeds, variants):
        """Rueckgabe: je Seed und Verfahren die unveraenderten Kennzahlen aus run()."""
        if scenario not in self.scenarios:
            raise ValueError("scenario")
        if (not isinstance(seeds, list) or not 1 <= len(seeds) <= MAX_SEEDS
                or any(isinstance(s, bool) or not isinstance(s, int) or not 0 <= s < 2**31
                       for s in seeds)):
            raise ValueError("seeds")
        if (not isinstance(variants, list) or not 1 <= len(variants) <= MAX_VARIANTS
                or len(set(variants)) != len(variants)
                or any(v not in _INTERNAL for v in variants)):
            raise ValueError("variants")
        out = []
        with self.run_lock:
            for seed in seeds:
                for v in variants:
                    iv = _INTERNAL[v]
                    P = self.params.get(iv, {})
                    r = self.sim.run(iv, P, scenario, seed)
                    out.append(dict(seed=seed, method=v,
                                    metrics={k: r[k] for k in (
                                        "final", "on_global", "mean_all", "mean_post", "pre",
                                        "recovery", "dip", "diversity", "infected_peak",
                                        "cost", "healthy_iso", "healthy_edge")},
                                    trace=r["trace"]))
        return dict(scenario=scenario, source="original_fleet_simulator",
                    notice=SIM_NOTICE, results=out)
