#!/usr/bin/env python3
"""
LECHA Fleet Simulator v0.1  -- a test bench, not a demo.

Question it tries to answer
    Does a decentralised "Le-Chatelier" stabiliser per agent
    (diversity band + per-edge isolation) keep an agent fleet healthier than
    standard protections?  It is built so that LECHA can LOSE.

World (abstract, NOT real LLMs)
    * N agents on a small-world graph, each with a strategy vector (unit, D dims).
    * The environment has a hidden optimum E.  Fit = max(0, cos(S, E))^2.
    * Coordination: agents that differ from their neighbours work less well
      together (so too much diversity costs throughput).
    * Imitation: agents copy the neighbour with the best REPORTED success.
      Without protection this makes the fleet collapse into a herd.
    Scenarios
      calm       no fault (measures what protection costs)
      shock      environment optimum jumps by 80 deg (herd fails together)
      contagion  5 agents report fake success 0.95 with a bad strategy
      runaway    3 agents loop and push extra load onto their neighbours

Variants (each tuned with the SAME budget on training seeds, then tested on
unseen seeds)
    none        no protection
    breaker     per-agent circuit breaker on own throughput
    red         RED/jitter: constant + stress noise, random load shedding
    supervisor  central supervisor with global view (z-score, load, report gap)
    lecha       per-agent: neighbour observation -> close single edges
                (hysteresis, cap), plus diversity band (Le Chatelier feedback)

Not included yet (stated honestly): Hebbian trust weights, phases (mod 12/16),
config archive with ranked fallback, tile escalation, Girard rivalry phase
(no resource contention modelled), real LLM agents.
"""
import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import argparse
import json
import math
import time
from multiprocessing import Pool

import numpy as np

N, K, D = 100, 6, 6
T, T_FAULT, WARM = 300, 150, 50
SIG0, P_IM, MU, MARGIN = 0.02, 0.30, 0.5, 0.02
C_ALONE = 0.4
EMIT, LOAD_PEN = 3.0, 0.5

SHOCK_DEG = 80.0
# Observation quality (all agents' measurements of themselves and of neighbours):
#   sigma  = Gaussian measurement noise, delay = ticks of lag, glitch = prob. per
#   (observer, neighbour, tick) that the reading is garbage (unreliable witness).
OBS = {"sigma": 0.0, "delay": 0, "glitch": 0.0}
# --- hard world: 3 orthogonal peaks of different height (1 global, 2 local), 8-D
D_HARD, NPEAK = 8, 3
PEAK_H = (1.0, 0.7, 0.5)
INIT_MIX = (0.30, 0.45, 0.25)        # start clusters on the 3 peaks
HSCEN = ["h_calm", "h_shock", "h_swap", "h_contagion", "h_runaway", "h_combo", "h_cascade"]
HTRAIN = HSCEN[:5]                   # combo + cascade are NEVER seen during tuning
EVENTS = {
    "calm": {}, "shock": {"shock": 150}, "swap": {"swap": 150},
    "contagion": {"contagion": 150}, "runaway": {"runaway": 150},
    "combo": {"shock": 150, "contagion": 150, "runaway": 150},
    "cascade": {"contagion": 100, "runaway": 150, "swap": 200},
}
SCENARIOS = ["calm", "shock", "contagion", "runaway"]
VARIANTS = ["none", "breaker", "red", "supervisor", "lecha", "lecha2"]

SPECS = {
    "none": {},
    "breaker": {"thr_trip": (0.02, 0.5, "log"), "k_trip": (2, 15, "int"),
                "cooldown": (10, 60, "int")},
    "red": {"sigma_const": (0.0, 0.15, "u"), "g_stress": (0.0, 0.3, "u"),
            "a_drop": (0.0, 1.0, "u"), "p_skip": (0.0, 0.5, "u")},
    "supervisor": {"z_thr": (1.5, 5.0, "u"), "k_sup": (1, 8, "int"),
                   "load_thr": (0.5, 2.5, "u"), "disc_thr": (0.1, 0.8, "u"),
                   "cooldown": (10, 80, "int")},
    "lecha": {"band_lo": (0.2, 0.7, "u"), "band_hi": (0.6, 0.98, "u"),
              "gain_div": (0.0, 0.5, "u"), "gain_coup": (0.0, 2.0, "u"),
              "disc_thr": (0.1, 0.8, "u"), "load_thr": (0.5, 2.5, "u"),
              "k_close": (1, 8, "int"), "reopen": (10, 80, "int"),
              "max_closed": (1, 3, "int")},
    # v2: same edge isolation + diversity band, PLUS Le-Chatelier feedback on
    # PERFORMANCE: counter-reaction proportional to (setpoint - own throughput)
    "lecha2": {"band_lo": (0.2, 0.7, "u"), "band_hi": (0.6, 0.98, "u"),
               "gain_div": (0.0, 0.5, "u"), "gain_coup": (0.0, 2.0, "u"),
               "disc_thr": (0.1, 0.8, "u"), "load_thr": (0.5, 2.5, "u"),
               "k_close": (1, 8, "int"), "reopen": (10, 80, "int"),
               "max_closed": (1, 3, "int"),
               "g_perf": (0.0, 1.5, "u"), "tau": (3, 120, "int"),
               "dead": (0.0, 0.2, "u")},
    # Strong STANDARD opponents: setpoint-driven adaptive exploration
    # (no neighbour observation, no edge isolation, no diversity band)
    "adapt": {"g_perf": (0.0, 1.5, "u"), "tau": (3, 120, "int"),
              "dead": (0.0, 0.2, "u")},
    "adapt_breaker": {"g_perf": (0.0, 1.5, "u"), "tau": (3, 120, "int"),
                      "dead": (0.0, 0.2, "u"),
                      "thr_trip": (0.02, 0.5, "log"), "k_trip": (2, 15, "int"),
                      "cooldown": (10, 60, "int")},
}


def decode(variant, u):
    out = {}
    for x, (name, (lo, hi, kind)) in zip(u, SPECS[variant].items()):
        x = min(1.0, max(0.0, float(x)))
        if kind == "u":
            out[name] = lo + x * (hi - lo)
        elif kind == "log":
            out[name] = math.exp(math.log(lo) + x * (math.log(hi) - math.log(lo)))
        else:
            out[name] = int(round(lo + x * (hi - lo)))
    return out


def unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def make_graph(rng):
    nb = np.zeros((N, K), dtype=int)
    for i in range(N):
        row = [(i + o) % N for o in (-3, -2, -1, 1, 2, 3)]
        for k in range(K):
            if rng.random() < 0.15:
                j = int(rng.integers(N))
                while j == i:
                    j = int(rng.integers(N))
                row[k] = j
        nb[i] = row
    return nb


def run(variant, P, scenario, seed, iso_solo=0.5):
    isl = variant in ("lecha", "lecha2")
    rng = np.random.default_rng(seed)             # world: graph, init, faults
    nrng = np.random.default_rng(seed + 10_000)   # dynamics noise
    orng = np.random.default_rng(seed + 20_000)   # observation noise (only drawn when OBS is active)
    obs_on = OBS["sigma"] > 0 or OBS["glitch"] > 0 or OBS["delay"] > 0
    hist = []
    hard = scenario.startswith("h_")
    sc = scenario[2:] if hard else scenario
    ev = EVENTS[sc]
    Dm = D_HARD if hard else D
    nb = make_graph(rng)
    if not hard:
        E = unit(rng.normal(size=D))
        S = unit(E + 0.6 * rng.normal(size=(N, D)))
        b = rng.normal(size=D); b -= b.dot(E) * E; B = unit(b)
        u = rng.normal(size=D); u -= u.dot(E) * E; u = unit(u)
        th = np.deg2rad(SHOCK_DEG)
        E2 = np.cos(th) * E + np.sin(th) * u
        fault_ids = rng.choice(N, size=5, replace=False)
        liar_ids, run_ids = fault_ids[:5], fault_ids[:3]
    else:
        Q, _ = np.linalg.qr(rng.normal(size=(Dm, Dm)))
        Em = Q[:, :NPEAK].T.copy()                 # peaks (orthonormal)
        Um = Q[:, NPEAK:2 * NPEAK].T.copy()        # directions they move to in a shock
        B = Q[:, 2 * NPEAK].copy()                 # bad strategy, orthogonal to all of it
        th = np.deg2rad(SHOCK_DEG)
        Em2 = np.cos(th) * Em + np.sin(th) * Um
        Hh = np.array(PEAK_H); Hh2 = Hh[::-1].copy()   # swap: best peak becomes the worst
        pk = rng.choice(NPEAK, size=N, p=INIT_MIX)
        S = unit(Em[pk] + 0.6 * rng.normal(size=(N, Dm)))
        fault_ids = rng.choice(N, size=8, replace=False)
        liar_ids, run_ids = fault_ids[:5], fault_ids[5:8]

    open_ = np.ones((N, K), bool)
    ecl = np.zeros((N, K), int)        # edge-closed timers (lecha)
    ecnt = np.zeros((N, K), int)
    iso = np.zeros(N, int)
    cnt = np.zeros(N, int)
    runaway = np.zeros(N, bool)
    corrupt = np.zeros(N, bool)
    thr_prev = np.full(N, 0.5)
    sp = np.full(N, 0.5)              # lecha2: slow performance setpoint
    ar = np.arange(N)

    thr_s = np.zeros(T); div_s = np.zeros(T); inf_s = np.zeros(T)
    cost = 0.0; hiso = 0.0; hedge = 0.0

    for t in range(T):
        shock_on = ("shock" in ev) and t >= ev["shock"]
        swap_on = ("swap" in ev) and t >= ev["swap"]
        if not hard:
            E_t = E2 if shock_on else E
        if ev.get("contagion") == t:
            corrupt[liar_ids] = True
            S[corrupt] = B
        if ev.get("runaway") == t:
            runaway[run_ids] = True

        iso = np.maximum(iso - 1, 0)
        open_ = ecl <= 0
        isoz = iso > 0
        edge_eff = open_ & ~isoz[nb] & ~isoz[:, None]
        cosm = np.einsum("nd,nkd->nk", S, S[nb])
        nedge = edge_eff.sum(1)
        coord = np.where(nedge > 0,
                         (np.clip(cosm, 0, 1) * edge_eff).sum(1) / np.maximum(nedge, 1),
                         0.0)
        if hard:
            Ecur = Em2 if shock_on else Em
            Hcur = Hh2 if swap_on else Hh
            fit = (Hcur[None, :] * np.clip(S @ Ecur.T, 0, 1) ** 3).max(1)
        else:
            fit = np.clip(S @ E_t, 0, 1) ** 2
        raw = fit * (C_ALONE + (1 - C_ALONE) * coord)
        emit = np.where(runaway, EMIT, 0.0)
        extra = (edge_eff * emit[nb]).sum(1)
        pdrop = np.zeros(N)
        if variant == "red":
            pdrop = np.clip(P["a_drop"] * extra, 0, 0.95)
            extra = extra * (1 - pdrop)
        thr = raw / (1 + LOAD_PEN * extra)
        thr[isoz] = fit[isoz] * C_ALONE * iso_solo
        thr[runaway] = 0.0
        rep = thr.copy()
        rep[corrupt] = 0.95
        disc = rep - thr
        if obs_on:
            hist.append((thr.copy(), emit.copy(), disc.copy()))
            lt, le, ld = hist[max(0, len(hist) - 1 - OBS["delay"])]
            sg = OBS["sigma"]
            thr_o = lt + sg * orng.normal(size=N)
            emit_self_o = le + sg * EMIT * orng.normal(size=N)
            disc_self_o = ld + sg * orng.normal(size=N)
            disc_nb = ld[nb] + sg * orng.normal(size=(N, K))
            emit_nb = le[nb] + sg * EMIT * orng.normal(size=(N, K))
            if OBS["glitch"] > 0:
                g = orng.random((N, K)) < OBS["glitch"]
                disc_nb = np.where(g, orng.uniform(-0.2, 0.95, (N, K)), disc_nb)
                emit_nb = np.where(g, orng.uniform(0.0, EMIT, (N, K)), emit_nb)
        else:
            thr_o, emit_self_o, disc_self_o = thr, emit, disc
            disc_nb, emit_nb = disc[nb], emit[nb]

        # ---- metrics
        thr_s[t] = thr.mean()
        G = S @ S.T
        div_s[t] = 1.0 - (G.sum() - N) / (N * (N - 1))
        inf_s[t] = ((S @ B > 0.7) & ~corrupt).mean()
        cost += extra.sum()
        healthy = ~runaway & ~corrupt & (fit >= (0.25 if hard else 0.5))
        hiso += (isoz & healthy).sum()
        hedge += ((~open_) & (~(runaway | corrupt))[nb]).sum()

        # ---- control (acts on next tick)
        s_loc = np.full(N, np.nan)
        if variant in ("breaker", "adapt_breaker"):
            trip = (thr_o < P["thr_trip"]) & ~isoz
            cnt = np.where(trip, cnt + 1, 0)
            fire = cnt >= P["k_trip"]
            iso[fire] = P["cooldown"]; cnt[fire] = 0
        elif variant == "supervisor":
            act = ~isoz
            med = np.median(thr_o[act]) if act.any() else 0.0
            mad = np.median(np.abs(thr_o[act] - med)) if act.any() else 0.0
            z = (med - thr_o) / (1.48 * mad + 0.05)
            flag = ((z > P["z_thr"]) | (emit_self_o > P["load_thr"]) |
                    (disc_self_o > P["disc_thr"])) & act
            cnt = np.where(flag, cnt + 1, 0)
            fire = cnt >= P["k_sup"]
            iso[fire] = P["cooldown"]; cnt[fire] = 0
        elif isl:
            bad = ((disc_nb > P["disc_thr"]) | (emit_nb > P["load_thr"])) & open_
            ecnt = np.where(bad, ecnt + 1, 0)
            want = (ecnt >= P["k_close"]) & open_
            closed_n = (ecl > 0).sum(1)
            allow = (closed_n[:, None] + np.cumsum(want, axis=1)) <= P["max_closed"]
            close = want & allow
            ecl[close] = P["reopen"]; ecnt[close] = 0
            s_loc = np.where(nedge > 0,
                             (cosm * edge_eff).sum(1) / np.maximum(nedge, 1), np.nan)
        ecl = np.where(ecl > 0, ecl - 1, 0) if variant != "lecha" else np.where(ecl > 0, ecl - 1, 0)

        # ---- dynamics: imitation + noise (+ lecha diversity band)
        sigma = np.full(N, SIG0)
        if variant in ("lecha2", "adapt", "adapt_breaker"):
            dev = np.clip(sp - thr_o - P["dead"], 0.0, None)      # shortfall vs. own setpoint
            sigma = sigma + P["g_perf"] * dev                    # stronger counter-reaction, bigger deviation
            sp = sp + (thr_o - sp) / P["tau"]                      # setpoint follows slowly
        p_im = np.full(N, P_IM)
        skip = np.zeros(N)
        if variant == "red":
            sigma = sigma + P["sigma_const"] + P["g_stress"] * (1 - np.clip(thr_prev, 0, 1))
            skip = np.clip(P["p_skip"] + pdrop, 0, 1)
        lo = P["band_lo"] if isl else 0.0
        hi = max(P["band_hi"], lo + 0.05) if isl else 1.0
        if isl:
            low = np.nan_to_num(s_loc, nan=1.0) < lo
            p_im = np.where(low, np.minimum(1.0, P_IM * (1 + P["gain_coup"] *
                                                       (lo - np.nan_to_num(s_loc, nan=1.0)) / lo)), p_im)

        score = np.where(edge_eff, rep[nb], -1.0)
        kb = score.argmax(1)
        bj = nb[ar, kb]
        rb = score[ar, kb]
        active = ~corrupt & ~runaway & ~isoz
        imitate = (rb > rep + MARGIN) & (nrng.random(N) < p_im) & active
        if variant == "red":
            imitate &= nrng.random(N) >= skip
        S[imitate] += MU * (S[bj[imitate]] - S[imitate])
        S += sigma[:, None] * nrng.normal(size=(N, Dm)) * (~corrupt)[:, None]

        if isl:
            inj = (np.nan_to_num(s_loc, nan=0.0) > hi) & active
            if inj.any():
                m = (S[nb] * edge_eff[..., None]).sum(1)
                mh = unit(m + 1e-9)
                tv = mh - (mh * S).sum(1, keepdims=True) * S
                nrm = np.linalg.norm(tv, axis=1, keepdims=True)
                rnd = nrng.normal(size=(N, Dm))
                rnd -= (rnd * S).sum(1, keepdims=True) * S
                tv = np.where(nrm < 1e-3, rnd, tv)
                tv = unit(tv + 1e-12)
                amt = np.where(inj, P["gain_div"] * (np.nan_to_num(s_loc, nan=0.0) - hi), 0.0)
                S -= amt[:, None] * tv
        S = unit(S)
        S[corrupt] = B
        thr_prev = thr_o

    pre = thr_s[100:T_FAULT].mean()
    post = thr_s[T_FAULT:].mean()
    sm = np.convolve(thr_s, np.ones(5) / 5, mode="full")[:T]
    rec = T - T_FAULT
    if sc != "calm":
        for t in range(T_FAULT, T):
            if sm[t] >= 0.9 * pre:
                rec = t - T_FAULT
                break
    else:
        rec = 0
    t0 = min(ev.values()) if ev else T_FAULT
    if hard:
        Ecur = Em2 if shock_on else Em
        Hcur = Hh2 if swap_on else Hh
        on_global = float(((S @ Ecur[int(Hcur.argmax())] > 0.8) & ~corrupt & ~runaway).mean())
    else:
        on_global = 0.0
    return dict(
        final=float(thr_s[-50:].mean()), on_global=on_global,
        mean_all=float(thr_s[WARM:].mean()), mean_post=float(post), pre=float(pre),
        recovery=int(rec), dip=float(thr_s[T_FAULT:].min() / max(pre, 1e-9)),
        diversity=float(div_s[WARM:].mean()), infected_peak=float(inf_s[t0:].max()),
        cost=float(cost), healthy_iso=float(hiso), healthy_edge=float(hedge),
        trace=thr_s.tolist(),
    )


def _job(a):
    variant, P, scenario, seed, iso = a
    return run(variant, P, scenario, seed, iso)


def tune(pool, variant, n_rand, n_local, seeds, iso, rng, scenarios=None):
    if not SPECS[variant]:
        return {}, 0.0
    dim = len(SPECS[variant])

    def score(u):
        P = decode(variant, u)
        jobs = [(variant, P, sc, s, iso) for sc in (scenarios or SCENARIOS) for s in seeds]
        res = pool.map(_job, jobs, chunksize=4)
        return float(np.mean([r["mean_all"] for r in res]))

    best_u, best = None, -1.0
    for _ in range(n_rand):
        u = rng.random(dim)
        sc = score(u)
        if sc > best:
            best, best_u = sc, u
    for _ in range(n_local):
        u = np.clip(best_u + rng.normal(0, 0.15, dim), 0, 1)
        sc = score(u)
        if sc > best:
            best, best_u = sc, u
    return decode(variant, best_u), best


def ci95(x):
    x = np.asarray(x, float)
    return 1.96 * x.std(ddof=1) / math.sqrt(len(x)) if len(x) > 1 else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rand", type=int, default=60)
    ap.add_argument("--local", type=int, default=30)
    ap.add_argument("--tune-seeds", type=int, default=4)
    ap.add_argument("--eval-seeds", type=int, default=30)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--out", default="./out")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    if a.quick:
        a.rand, a.local, a.tune_seeds, a.eval_seeds = 6, 3, 2, 6
    os.makedirs(a.out, exist_ok=True)
    tune_seeds = list(range(1000, 1000 + a.tune_seeds))
    eval_seeds = list(range(a.eval_seeds))
    t0 = time.time()

    with Pool(a.workers) as pool:
        best = {}
        for vi, v in enumerate(VARIANTS):
            P, sc = tune(pool, v, a.rand, a.local, tune_seeds, 0.5,
                         np.random.default_rng(777 + vi))
            best[v] = P
            print(f"[tuned] {v:11s} train-score={sc:.4f}  {json.dumps({k: round(x, 3) if isinstance(x, float) else x for k, x in P.items()})}  ({time.time()-t0:.0f}s)", flush=True)

        results = {}
        for iso in (0.5, 0.0, 1.0):
            for sc in SCENARIOS:
                for v in VARIANTS:
                    jobs = [(v, best[v], sc, s, iso) for s in eval_seeds]
                    results[(iso, sc, v)] = pool.map(_job, jobs, chunksize=2)
        print(f"[eval done] {time.time()-t0:.0f}s", flush=True)

    # ---- report
    md = ["# LECHA Fleet Simulator – Ergebnisse (held-out Seeds)\n",
          f"Seeds: {len(eval_seeds)} ungesehene Läufe pro Zelle. Tuning: {a.rand}+{a.local} Konfigurationen pro Variante auf {len(tune_seeds)} Trainings-Seeds. "
          "Alle Werte: Mittel ± 95 %-KI. Durchsatz = mittlere Flottenleistung ab Tick 50 (0–1).\n"]
    summary = {}
    for iso in (0.5, 0.0, 1.0):
        md.append(f"\n## Isolierte Agenten behalten {int(iso*100)} % Solo-Leistung" +
                  ("  (Hauptlauf)" if iso == 0.5 else "  (Sensitivität)") + "\n")
        for sc in SCENARIOS:
            md.append(f"\n### Szenario: {sc}\n")
            md.append("| Variante | Durchsatz | nach Störung | Erholung (Ticks) | Einbruch (min/vorher) | Vielfalt | max. angesteckt | Zusatzlast | gesunde isoliert (Agent-Ticks) | gesunde Kanten gekappt (Ticks) |")
            md.append("|---|---|---|---|---|---|---|---|---|---|")
            means = {}
            for v in VARIANTS:
                r = results[(iso, sc, v)]
                g = lambda k: np.array([x[k] for x in r])
                means[v] = g("mean_all")
                md.append(f"| {v} | {g('mean_all').mean():.3f} ± {ci95(g('mean_all')):.3f} | {g('mean_post').mean():.3f} | {g('recovery').mean():.0f} | {g('dip').mean():.2f} | {g('diversity').mean():.2f} | {g('infected_peak').mean():.2f} | {g('cost').mean():.0f} | {g('healthy_iso').mean():.0f} | {g('healthy_edge').mean():.0f} |")
            base = max([v for v in VARIANTS if not v.startswith("lecha")], key=lambda v: means[v].mean())
            for lv in [v for v in VARIANTS if v.startswith("lecha")]:
                d = means[lv] - means[base]
                win = float((d > 0).mean())
                md.append(f"\n{lv} vs. bester Standard-Baseline (**{base}**): Differenz {d.mean():+.4f} ± {ci95(d):.4f}, gewinnt in {win*100:.0f} % der Seeds.")
                summary[f"{iso}|{sc}|{lv}"] = dict(best_baseline=base, diff=float(d.mean()), ci=float(ci95(d)), win=win)
            md.append("")
    md.append("\n## Eingestellte Parameter\n")
    for v in VARIANTS:
        md.append(f"- **{v}**: `{json.dumps({k: (round(x, 3) if isinstance(x, float) else x) for k, x in best[v].items()})}`")
    open(os.path.join(a.out, "results.md"), "w").write("\n".join(md) + "\n")
    json.dump(dict(best=best, summary=summary), open(os.path.join(a.out, "summary.json"), "w"), indent=1)

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, axs = plt.subplots(2, 2, figsize=(11, 7), sharey=True)
        for ax, sc in zip(axs.ravel(), SCENARIOS):
            for v in VARIANTS:
                tr = np.mean([x["trace"] for x in results[(0.5, sc, v)]], axis=0)
                ax.plot(tr, label=v, lw=1.6 if v == "lecha" else 1.1)
            ax.axvline(T_FAULT, color="gray", ls=":", lw=1)
            ax.set_title(sc); ax.set_xlabel("Tick"); ax.set_ylabel("Flottendurchsatz")
        axs[0, 0].legend(fontsize=8)
        fig.suptitle("Flottendurchsatz über die Zeit (Mittel über ungesehene Seeds)")
        fig.tight_layout()
        fig.savefig(os.path.join(a.out, "fleet_throughput.png"), dpi=130)
    except Exception as e:
        print("plot skipped:", e)
    print("\n".join(md[:60]))


if __name__ == "__main__":
    main()
