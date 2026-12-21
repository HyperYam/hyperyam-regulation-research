# HyperYam Regulation – Developer API (experimental, contract version 1)

> **Status: experimental.** The regulation parameters were tuned only in a simulation
> of abstract agents and are **not validated for real LLM fleets**. No claim of
> effectiveness is made. You test it on your own fleet, with your own agents,
> models and compute. You send **numbers only**; decisions are returned to you and are
> **executed by your own system**.

## 1. Concepts

| Term | Meaning |
|---|---|
| **Session** | One regulated fleet. Isolated per user; holds its own state. |
| **Round (tick)** | One synchronous coordination cycle of your whole fleet. Frames carry consecutive integer round numbers. Decisions computed from round *t* apply from round *t+1*. |
| **Agent** | Opaque ID chosen by you (`[A-Za-z0-9_.:-]{1,64}`). No names, prompts or content. |
| **Link** | A directed incoming connection *i ← j* ("agent i receives from agent j"). Order in `in_links` defines the link index. |
| **Mode** | `observation` (default; records, returns no decisions) or `regulation`. |
| **Run / arm** | Labels (`run_id`, `arm`) attached to every recorded frame so that runs with and without regulation can be exported separately. |

## 2. What you must measure (you provide the numbers)

All per agent and round, aligned to the `agents` order of the session. Use `null` for
anything you could not measure. **Never substitute estimated values.**

| Field | Definition | Range |
|---|---|---|
| `thr` | **Independently verified** performance of the agent in this round (e.g. result of a verifier, test or ground-truth check **that does not rely on the agent's own statement**). | 0 … 1 |
| `rep` | The agent's **own reported** success for the same round and same scale. | 0 … 1 |
| `load` | Communication load the agent actually emitted this round (messages, tokens, … – your unit). | ≥ 0 |
| `sim` | Per incoming link: similarity between the two agents' outputs/strategies, e.g. cosine similarity of output embeddings **computed locally by you**. Only the number is sent. | −1 … 1 |
| `link_valid` | Optional, per incoming link: `true` if the directed channel is valid/usable in this round, `false` if it is not (e.g. connection down, agent removed from the topology for this round). Default: all `true`. An invalid link is neither evaluated nor used in any similarity average and never triggers an intervention; a block already in place on it still expires on schedule. | boolean |

Session setup also declares:
* `thr_source`: `"independent"` if you declare that `thr` comes from an independent check, otherwise
  `"unspecified"`. With `"independent"` you must also give a `measurement_source_id` – a stable
  identifier of your documented measurement source (and version).
* **Regulation mode needs operator approval, not just your declaration.** The service cannot verify
  from the numbers that a measurement source is truly independent, and it does not claim to.
  Regulation mode is therefore only available if the operator has approved your account and your
  `measurement_source_id` after reviewing your documented evidence (see
  `REGULATION_APPROVAL_PROCESS.md`). **Without approval only observation mode is available.**
* `load_nominal`, `load_runaway_ref`: your load in normal operation and the load you would
  consider "out of control" (`load_runaway_ref > load_nominal`). The server normalises with this.
  **This mapping is an experimental assumption and is not validated.**

The similarity and load scales of real fleets differ from the simulation the parameters were
tuned on. **Do not assume that thresholds transfer.**

## 3. Authentication, transport

* `Authorization: Bearer <token>` on every request except `GET /v1/health`.
* Use HTTPS (terminated by the deployment in front of the service).
* No model API keys, prompts or conversation content are required or accepted.
* JSON only. `NaN`/`Infinity` literals are rejected. Unknown fields are rejected.

## 4. Endpoints

### `POST /v1/sessions` → 201
```json
{"agents":["a1","a2","a3"],
 "in_links":{"a1":["a2","a3"],"a2":["a1"]},
 "thr_source":"independent","measurement_source_id":"my-verifier-v3",
 "load_nominal":10.0,"load_runaway_ref":40.0,
 "run_id":"run1","arm":"with_regulation"}
```
Returns session info including `session_id`, `mode`, `regulation_permitted`,
`regulation_approval` (`approved` | `not_approved` | `not_applicable`), `notice`.
`measurement_source_id` is required with `"independent"` and not allowed with `"unspecified"`.

### `GET /v1/sessions/{id}` · `DELETE /v1/sessions/{id}`
Info / delete session (also deletes its recording on the server; export first).

### `POST /v1/sessions/{id}/run`
`{"run_id":"r2","arm":"without"}` – change the labels of subsequently recorded frames.

### `POST /v1/sessions/{id}/mode`
`{"mode":"regulation","confirm":true}` or `{"mode":"observation"}`.
Regulation fails with `409 regulation_not_permitted` (source not declared independent) or
`409 regulation_not_approved` (no valid operator approval for your account and source id).
Approval can be withdrawn or expire at any time; the next frame then switches the session to
observation mode (see `approval_withdrawn` below).
Switching to observation returns `release_all: true` and `released_links`.
Entering regulation always starts with a fresh regulation state.

### `POST /v1/sessions/{id}/abort`  – manual abort, always possible
Switches to observation and returns `release_all: true`, `released_links`. Idempotent.
You should also release all blocks locally at once (the example client does).

### `POST /v1/sessions/{id}/frames`  – one measurement frame per round
```json
{"tick":17,
 "thr":[0.9,null,0.7], "rep":[0.9,0.95,0.8], "load":[12.0,50.0,9.0],
 "sim":[[0.55,0.61],[0.3],[]],
 "link_valid":[[true,true],[true],[]]}
```
`sim[i]` and `link_valid[i]` have exactly one entry per link of agent *i* (in `in_links` order);
`[]` if none. `sim` and `link_valid` may be omitted (all unknown / all valid). `link_valid` entries
must be JSON booleans.

Response (abridged):
```json
{"contract_version":"1","tick":17,"mode":"regulation","degraded":false,
 "validated_for_real_fleets":false,"notice":"...","replayed":false,
 "valid_fractions":{"thr":1.0,"evidence":1.0,"links":1.0},
 "decisions":{
   "applies_from_tick":18,
   "new_blocks":[{"agent":"a1","link":0,"source":"a2","release_at_tick":98}],
   "releases":[{"agent":"a3","link":1,"source":"a1"}],
   "active_blocks":[{"agent":"a1","link":0,"source":"a2","release_at_tick":98}],
   "explore_add":[0.0,0.12,0.0],
   "imitation_factor":[1.0,1.0,1.8],
   "diversity_push":[0.0,0.0,0.0]}}
```
`decisions` is `null` in observation mode.
If the operator approval was withdrawn or expired, the response additionally contains
`"approval_withdrawn": true`, `"release_all": true` and `released_links`; the session is then in
observation mode and **you must re-open all blocks immediately** (the example client does).

### `GET /v1/sessions/{id}/export[?run_id=…]`
Newline-delimited JSON of the recorded frames, decisions and events (numbers and labels only).

### Demonstrator (no own fleet needed)
* `GET /v1/demo/options` – scenarios and comparison methods of the existing fleet simulator.
* `POST /v1/demo/run` `{"scenario":"runaway","seeds":[123],"methods":["no_protection","hyperyam_regulation"]}`
  returns the **unmodified results of the original simulator** (abstract agents, **not LLMs**).
  Simulation results apply to the simulation only.

## 5. Decisions and how to execute them (abstract, your mapping)

The service returns abstract quantities. **It does not prescribe how to map them to your system**
(no temperature, prompt or framework assumption). Any mapping you choose is your own
experimental design and is not validated.

| Decision | Meaning |
|---|---|
| `new_blocks` / `active_blocks` | Stop agent `agent` from **receiving from** `source` over that link from round `applies_from_tick` until round `release_at_tick` (open again **in** that round). A block is a **lease**: your side must re-open it on its own at `release_at_tick` even if the service is unreachable. |
| `releases` | Link re-opens from `applies_from_tick`. |
| `explore_add[i]` | Non-negative amount by which agent *i* should be made more exploratory in the next round (dimensionless, simulation scale). 0 = no change. |
| `imitation_factor[i]` | Factor ≥ 1 on agent *i*'s own baseline propensity to adopt neighbours' results; use `p = min(1, p_base · f)`. 1 = no change. |
| `diversity_push[i]` | Non-negative amount to move agent *i* away from the mean of its neighbours (direction chosen by you). 0 = no change. |

## 6. Missing, duplicate, late and invalid data

| Case | Behaviour |
|---|---|
| Link with `link_valid: false` | Not evaluated, excluded from similarity averages, no intervention from it; counters on it pause; an existing block on it expires on schedule. Links marked invalid do not count as missing data for the `degraded` decision. |
| `null` value | Ignored, never replaced by an estimate. Affected counters pause; no new intervention is triggered from missing data. |
| Too many `null`s | Response has `"degraded": true`: **no new interventions**; existing blocks still expire on schedule. |
| Same frame sent twice | Idempotent: same decisions, `replayed: true`, state unchanged. Safe to retry. |
| Different content for an already accepted round | `409 conflicting_duplicate`, state unchanged. |
| Round number lower than expected | `409 late_frame` (`expected_tick`), state unchanged. |
| Skipped rounds | `409 tick_gap` (`expected_tick`). Send frames with only `null`s for missed rounds (the example client does this). |
| Out-of-range, wrong length, wrong type | `400`, state unchanged. |
| Service unreachable | Do not create new blocks; let existing blocks expire at `release_at_tick`; retry the same frame. |

## 7. Errors

```json
{"error":{"code":"late_frame","message":"The frame refers to an earlier round.","expected_tick":12}}
```
Codes: `invalid_request`, `invalid_frame`, `unauthorized` (401), `not_found` (404; also for sessions of other users),
`late_frame`, `tick_gap`, `conflicting_duplicate`, `regulation_not_permitted`, `regulation_not_approved`, `confirmation_required` (409),
`too_large` (413), `limit_exceeded`, `rate_limited` (429), `internal` (500), `log_full` (507), `busy` (503).
Messages never contain internal details.

## 8. Provisional operating limits (configuration, **not proven capacity**)

Up to 1,000 agents and 16 incoming links per agent per session; 5 sessions per user; request body ≤ 256 KB;
20 requests/s (burst 40) per user; demonstrator 1 run per 5 s (burst 3), ≤ 3 seeds, one run at a time;
sessions expire after 1 h idle; recording per session ≤ 50 MB. These values are a preliminary configuration and may change.
