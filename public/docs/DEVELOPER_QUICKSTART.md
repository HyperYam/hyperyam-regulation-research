# HyperYam Regulation – Quickstart (experimental)

1. **Get a token** from the operator. Keep it secret.
2. **Pick your design** – decide how you measure, per round and agent:
   independent performance (`thr`), the agent's self-report (`rep`), emitted load (`load`),
   per-link similarity (`sim`, computed locally, e.g. embedding cosine), and optionally which
   links are valid this round (`link_valid`).
   See `API_SPECIFICATION.md` §2. Do not invent values; send `null` when unknown.
3. **Observe first.** Create a session (default mode is `observation`) and send frames for a
   while. Nothing is changed in your fleet. Export and inspect the record.
4. **Optionally enable regulation** – only after the operator has approved your measurement source
   (declaring `thr_source: "independent"` is **not** enough; see `REGULATION_APPROVAL_PROCESS.md`).
   Without approval only observation mode is available. Then: `enable_regulation()`. Decide yourself how `new_blocks`, `explore_add`, `imitation_factor`
   and `diversity_push` map onto your agent system. The service gives **no** such mapping.
5. **Always keep the stop switch ready:** `abort()` releases everything immediately, and blocks
   expire on their own even if the service is down.
6. **Compare runs:** use separate `run_id`/`arm` labels (for example `without` / `with`) and
   repeat with several independent tasks/seeds of your own. The service records but does not
   judge effectiveness.

From the extracted release root (the directory with README.md and requirements.txt), run the commands below in a second terminal while the local API is running.

```bash
cd public/example_client/
python3 example_run.py --token $TOKEN --connectivity-check      # random numbers, no meaning
python3 example_run.py --token $TOKEN --connectivity-check --regulate --source-id my-verifier-v3
                                                                 # falls back to observation without approval
python3 example_demo.py --token $TOKEN --scenario runaway       # original simulator, not LLMs
```

Requirements: Python ≥ 3.9, standard library only (client). No model API keys and no prompts or
conversation content are ever sent to the service.

**Limits you should know:** experimental; parameters tuned only in simulation; scales of load,
similarity and exploration are not validated for LLM fleets; the effect on real fleets is unknown
and may be zero or negative; the independence claim of `thr` is your responsibility.
