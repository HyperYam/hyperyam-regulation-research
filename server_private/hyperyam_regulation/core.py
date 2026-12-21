"""HyperYam Regulation - gekapselter Regulationskern.

Uebertragung der Regulationslogik 'lecha2' aus dem Original
``lecha_fleet_sim.py`` (Funktion ``run``, SHA-256 3a21a051...288f), Zeilen
253-324 (Steuerung, Leistungsgegenreaktion, Kopplung, Diversitaetsband) und
173-181 (Zustand). Die Ausdruecke sind bewusst 1:1 uebernommen; die Gleichheit
mit dem Original wird in tests/test_equivalence.py bitgenau geprueft.

Nicht Teil des Originals (reine Schnittstellenregeln, freigegeben als E5):
  * Gueltigkeitsmasken (fehlende/ungueltige Messwerte): betroffene Zaehler
    stehen still, es wird nichts Neues ausgeloest, Timer laufen weiter.
  * ``degraded``: kein neuer aktiver Eingriff, Zaehler/Sollwert stehen still.
  * Auffuellmaske ``exists`` fuer Agenten mit weniger als K Verbindungen.
Bei vollstaendig gueltigen Eingaben und exists==True reduziert sich jeder
Ausdruck auf den Originalausdruck.

KEIN Teil dieser Komponente: Optimierung, neue Algorithmen, Parameteraenderung.
"""
from __future__ import annotations

import numpy as np

# Simulationskonstanten des Originals, die in die Entscheidung eingehen.
SIG0 = 0.02   # Basisstreuung (nur fuer die Referenzpruefung relevant)
P_IM = 0.30   # Basis-Imitationswahrscheinlichkeit

PARAM_KEYS = ("band_lo", "band_hi", "gain_div", "gain_coup", "disc_thr",
              "load_thr", "k_close", "reopen", "max_closed", "g_perf", "tau",
              "dead")


class Regulator:
    """Zustand und Schritt der Regulation fuer N Agenten mit je K Eingangsverbindungen."""

    def __init__(self, params, n_agents, max_links, sp0=0.5):
        missing = [k for k in PARAM_KEYS if k not in params]
        if missing:
            raise ValueError("parameter set incomplete")
        self.P = dict(params)
        self.N = int(n_agents)
        self.K = int(max_links)
        # Zustand wie im Original (Zeilen 173-181)
        self.ecl = np.zeros((self.N, self.K), int)    # Kanten-Sperr-Timer
        self.ecnt = np.zeros((self.N, self.K), int)   # Zaehler "schlecht"
        self.sp = np.full(self.N, sp0)                # langsamer Leistungs-Sollwert
        self.tick = -1

    # ------------------------------------------------------------------ state
    def open_mask(self, exists):
        return (self.ecl <= 0) & exists

    def state_digest(self):
        """Kompakter Zustandsabdruck (fuer Tests auf unveraenderten Zustand)."""
        import hashlib
        h = hashlib.sha256()
        for a in (self.ecl, self.ecnt, self.sp):
            h.update(np.ascontiguousarray(a).tobytes())
        h.update(str(self.tick).encode())
        return h.hexdigest()

    # ------------------------------------------------------------------- step
    def step(self, tick, thr, disc_nb, emit_nb, sim, exists,
             v_thr=None, v_evid=None, v_sim=None, active=None, degraded=False):
        """Ein Regelschritt. Alle Arrays: Agent-Achse N, Kanten-Achse K.

        thr      (N)   unabhaengig gemessene Leistung  (Original: thr_o)
        disc_nb  (N,K) gemeldet minus gemessen des Nachbarn
        emit_nb  (N,K) normierte abgegebene Last des Nachbarn
        sim      (N,K) Aehnlichkeit eigener Strategie zu Nachbar (Original: cosm)
        exists   (N,K) bool, Verbindung vorhanden (Auffuellmaske)
        v_*      Gueltigkeitsmasken (None = alles gueltig)
        Rueckgabe: dict mit Entscheidungen fuer die Folgerunde.
        """
        P = self.P
        N, K = self.N, self.K
        full_n = np.ones(N, bool)
        full_e = np.ones((N, K), bool)
        v_thr = full_n if v_thr is None else v_thr
        v_evid = full_e if v_evid is None else v_evid
        v_sim = full_e if v_sim is None else v_sim
        active = full_n if active is None else active
        if degraded:
            v_thr = np.zeros(N, bool)
            v_evid = np.zeros((N, K), bool)
            v_sim = np.zeros((N, K), bool)

        # --- Kantenzustand zu Rundenbeginn (Original Z. 199-201: open_ = ecl <= 0)
        open_ = self.open_mask(exists)
        edge_eff = open_
        em = edge_eff & v_sim                       # Kanten, die in s_loc eingehen
        nedge = em.sum(1)
        sim_m = np.where(v_sim, sim, 0.0)

        # --- Mechanismus 1: Kantenzustandsautomat (Original Z. 270-277)
        bad = ((disc_nb > P["disc_thr"]) | (emit_nb > P["load_thr"])) & open_ & v_evid
        frozen = open_ & ~v_evid                   # keine Evidenz: Zaehler stehen still
        ecnt = np.where(bad, self.ecnt + 1, np.where(frozen, self.ecnt, 0))
        want = (ecnt >= P["k_close"]) & open_ & ~frozen
        closed_n = ((self.ecl > 0) & exists).sum(1)
        allow = (closed_n[:, None] + np.cumsum(want, axis=1)) <= P["max_closed"]
        close = want & allow
        ecl = self.ecl.copy()
        ecl[close] = P["reopen"]
        ecnt[close] = 0
        s_loc = np.where(nedge > 0,
                         (sim_m * em).sum(1) / np.maximum(nedge, 1), np.nan)   # Z. 278
        ecl = np.where(ecl > 0, ecl - 1, 0)        # Z. 280

        # --- Mechanismus 4: Leistungsgegenreaktion (Original Z. 283-287)
        dev = np.clip(self.sp - thr - P["dead"], 0.0, None)
        dev = np.where(v_thr, dev, 0.0)
        explore_add = P["g_perf"] * dev
        sp = np.where(v_thr, self.sp + (thr - self.sp) / P["tau"], self.sp)

        # --- Mechanismus 3: Kopplungsanhebung unten (Original Z. 293-298)
        lo = P["band_lo"]
        hi = max(P["band_hi"], lo + 0.05)
        sl = np.nan_to_num(s_loc, nan=1.0)
        low = sl < lo
        imitation_factor = np.where(
            low, 1 + P["gain_coup"] * (lo - sl) / lo, 1.0)
        p_im = np.where(low, np.minimum(1.0, P_IM * imitation_factor), P_IM)

        # --- Mechanismus 2: Diversitaetsband oben, Betrag (Original Z. 311-323)
        sh = np.nan_to_num(s_loc, nan=0.0)
        inj = (sh > hi) & active
        diversity_push = np.where(inj, P["gain_div"] * (sh - hi), 0.0)

        # Aktive Eingriffe unterdruecken, wenn degradiert (Schnittstellenregel E5)
        if degraded:
            explore_add = np.zeros(N)
            imitation_factor = np.ones(N)
            p_im = np.full(N, P_IM)
            diversity_push = np.zeros(N)

        # --- Zustand uebernehmen
        self.ecl, self.ecnt, self.sp = ecl, ecnt, sp
        self.tick = tick
        return dict(close=close, open_start=open_, explore_add=explore_add,
                    imitation_factor=imitation_factor, p_im=p_im,
                    diversity_push=diversity_push, s_loc=s_loc,
                    release_at=tick + int(P["reopen"]))
