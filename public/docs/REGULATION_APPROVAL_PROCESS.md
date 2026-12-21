# Regulation mode: operator approval (experimental)

**Why approval is required.** Regulation mode acts on your fleet's communication links based on
your measurements. It only makes sense if the performance values you send (`thr`) are measured
independently of what the agents themselves claim. **The service cannot verify this from the
numbers it receives, and it does not claim to.** Therefore your own declaration
(`thr_source: "independent"`) is necessary but **not sufficient**: the operator must review
documented evidence about your measurement source and approve it. Until then your account can use
**observation mode only** (recording and validation, no decisions).

## What to send to the operator
One short evidence document per measurement source and version (identified by your
`measurement_source_id`):

1. **What measures `thr`:** e.g. deterministic test suite, programmatic checker, ground-truth
   labels, human review, or a model-based judge. Name the tool and version.
2. **Independence from the agent under test:** explain why the value does not rely on the agent's
   own claims, confidence or self-assessment, and is not produced by the same agent instance. If a
   model-based judge is used: which model, how it differs from the agents under test, known biases.
3. **Same scale and round:** how the value is normalised to 0…1 and aligned to the round in which
   the agent acted.
4. **Coverage:** how often it is available per round and what you send when it is not (`null`).
5. **Plausibility check:** how you checked a sample of the measurement against a trusted reference
   (method and sample size, not necessarily the data).
6. **Change control:** a new source or a materially changed version gets a **new**
   `measurement_source_id` and a new review.
7. **No sensitive content required.** Do not send prompts, conversations or model keys.

## What happens
* The operator reviews the document offline and decides. There is no automatic verification and no
  response-time commitment.
* An approval is tied to **your account + your `measurement_source_id`** and may have an expiry date.
* You can check `regulation_approval` in the session info (`approved` / `not_approved`).
* The operator can withdraw an approval at any time. A running regulation session then switches to
  observation mode on its next frame and tells you to release all blocks (`approval_withdrawn`,
  `release_all`).
* Approval is **not** a statement that the regulation works or is safe for your fleet. Parameters
  were tuned only in a simulation and are not validated for real LLM fleets.
* You can always stop regulation yourself (`abort`).
