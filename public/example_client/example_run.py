"""Beispiel: Anbindung an das eigene Agentensystem (oeffentlich).

Ersetzen Sie die drei Funktionen in 'YourFleet' durch Ihre EIGENEN Messungen:
  measure_performance() - unabhaengig geprueft (z. B. Test/Verifier), Wert in [0,1]
  measure_reported()    - Selbstauskunft des Agenten ueber denselben Erfolg, [0,1]
  measure_load()        - abgegebene Kommunikationslast der Runde (Ihre Einheit)
  measure_similarity()  - Aehnlichkeit je Eingangsverbindung, [-1,1]
                          (z. B. Kosinus Ihrer Ausgabe-Embeddings, LOKAL berechnet)
Fehlende Werte als None melden - niemals Ersatzwerte erfinden.
Optional je Runde: "link_valid" - fuer jede Eingangsverbindung True/False, ob der Kanal in
dieser Runde gueltig/verfuegbar ist (z. B. Verbindung ausgefallen). Ungueltige Verbindungen
werden nicht bewertet und loesen nichts aus.

Mit  --connectivity-check  werden ZUFALLSZAHLEN gesendet, nur um die Verbindung
zu pruefen. Die Ergebnisse haben keine Aussagekraft.
"""
import argparse
import random

from hyperyam_client import ApiError, HyperYamClient


class YourFleet:
    def __init__(self, agents, in_links):
        self.agents, self.in_links = agents, in_links

    def measure_performance(self):
        raise NotImplementedError

    def measure_reported(self):
        raise NotImplementedError

    def measure_load(self):
        raise NotImplementedError

    def measure_similarity(self):
        raise NotImplementedError

    def link_valid(self):
        """Je Agent und Eingangsverbindung True/False (Kanal gueltig in dieser Runde)."""
        return [[True] * len(self.in_links.get(a, [])) for a in self.agents]


class ConnectivityDummy(YourFleet):
    """Zufallswerte NUR fuer einen Verbindungstest. Keine Aussagekraft."""
    def measure_performance(self): return [random.random() for _ in self.agents]
    def measure_reported(self): return [random.random() for _ in self.agents]
    def measure_load(self): return [random.random() for _ in self.agents]
    def measure_similarity(self):
        return [[random.uniform(-1, 1) for _ in self.in_links.get(a, [])] for a in self.agents]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8480")
    ap.add_argument("--token", required=True)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--regulate", action="store_true",
                    help="Regulationsmodus (nur nach Betreiber-Freigabe Ihrer Messquelle)")
    ap.add_argument("--source-id", default=None,
                    help="Kennung Ihrer dokumentierten unabhaengigen Messquelle")
    ap.add_argument("--connectivity-check", action="store_true")
    a = ap.parse_args()

    agents = ["a1", "a2", "a3", "a4"]
    in_links = {"a1": ["a2", "a4"], "a2": ["a1", "a3"], "a3": ["a2", "a4"], "a4": ["a3", "a1"]}
    fleet = ConnectivityDummy(agents, in_links) if a.connectivity_check else YourFleet(agents, in_links)

    c = HyperYamClient(a.url, a.token)
    independent = a.source_id is not None
    c.create_session(agents, in_links,
                     thr_source="independent" if independent else "unspecified",
                     measurement_source_id=a.source_id,
                     load_nominal=0.0, load_runaway_ref=1.0, run_id="run1",
                     arm="with_regulation" if a.regulate else "observation_only")
    if a.regulate:
        try:
            c.enable_regulation()
        except ApiError as e:
            # ohne Freigabe bleibt ausschliesslich der Beobachtungsmodus verfuegbar
            print("regulation not available (%s); continuing in observation mode" % e.code)
    try:
        for t in range(a.rounds):
            resp = c.send_frame(dict(
                tick=t, thr=fleet.measure_performance(), rep=fleet.measure_reported(),
                load=fleet.measure_load(), sim=fleet.measure_similarity(),
                link_valid=fleet.link_valid()))
            if resp is None:
                print(t, "server unreachable: no new blocks, existing blocks expire locally")
                continue
            print(t, resp["mode"], "degraded" if resp["degraded"] else "ok",
                  "new blocks:", resp["decisions"]["new_blocks"] if resp["decisions"] else "-")
            # Ihr Agentensystem fragt vor jedem Austausch:  c.blocked(agent, link, t + 1)
    except KeyboardInterrupt:
        c.abort()          # manueller Abbruch: Sperren sofort aufheben
    finally:
        print("export lines:", len(c.export().splitlines()))
        c.delete_session()


if __name__ == "__main__":
    main()
