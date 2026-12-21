"""Demonstrator: vorhandene Simulationsszenarien ausprobieren (oeffentlich).

Es werden die Ergebnisse des urspruenglichen Flottensimulators (abstrakte Agenten,
KEINE LLMs) zurueckgegeben. Sie gelten nur fuer die Simulation.
"""
import argparse
import json

from hyperyam_client import HyperYamClient

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://127.0.0.1:8480")
ap.add_argument("--token", required=True)
ap.add_argument("--scenario", default="runaway")
ap.add_argument("--seed", type=int, default=12345)
a = ap.parse_args()

c = HyperYamClient(a.url, a.token)
opts = c._call("GET", "/v1/demo/options")
print("scenarios:", opts["scenarios"])
res = c._call("POST", "/v1/demo/run", dict(
    scenario=a.scenario, seeds=[a.seed],
    methods=["no_protection", "circuit_breaker", "hyperyam_regulation"]))
print(res["notice"])
for r in res["results"]:
    m = r["metrics"]
    print(f'{r["method"]:22s} seed={r["seed"]} final={m["final"]:.3f} '
          f'mean_post={m["mean_post"]:.3f} recovery={m["recovery"]}')
