# hello_swarm

**The 60-second introduction to [Cascade Dynamics](https://cascadedynamics.ai) — fleet coordination from plain language, with signed evidence.**

One Python file, zero dependencies, Python 3.8+. It runs in two halves:

1. **Local** (no account): a fleet of simulated agents crosses a grid with and
   without a coordinator — same seed, same goals, only variable is
   coordination. Watch collisions scale superlinearly, then vanish.
2. **Live** (free beta key): the same idea against our production platform —
   a mission described in one English sentence, safety gates that *refuse* an
   unsafe launch, and a signed evidence bundle you can verify yourself,
   including the part where flipping a single bit makes verification fail.

```
git clone https://github.com/Cascade-Dynamics-AI/hello-swarm
python3 hello-swarm/hello_swarm.py
```

## What the local half shows

```
   fleet       uncoordinated             coordinated
              steps  collisions      steps  collisions
       6         20           2         22           0
      10         20          11         22           0
      16         22          36         26           0
      20         22          51         30           0
```

Collisions grow superlinearly with fleet size; a ~15-line reservation table
holds them at zero for a few extra steps of patience. No model calls, no
tokens — coordination is arithmetic, and it doesn't get slower or more
expensive as the fleet grows. The platform is the production version of that
idea, plus the parts a real operation needs.

## Running the live half

1. **Sign up** (free during beta, no card): <https://cascadedynamics.ai/sign-up>
2. In the app: **Settings → API Keys → Create key.** Copy the `client_id` and
   the secret (shown once).
3. Run:

```bash
export CASCADE_CLIENT_ID=sa_...
export CASCADE_CLIENT_SECRET=...
python3 hello_swarm.py
```

About fifteen seconds later you'll have watched, in order:

| Beat | What it proves |
|---|---|
| key exchanged for a 1h bearer token | keys are credentials, not long-lived tokens |
| 2 simulated ground units created | real device rows, no hardware needed |
| mission created from an English sentence | intent is the input format |
| preflight lists its blockers | the platform tells you what will stop a launch |
| **launch WITHOUT safety gates → refused, 400** | safety rules are enforcement, not decoration — the API names the exact missing gates |
| launch with gates confirmed → runs to completion | ~10s of simulated execution, every step recorded |
| evidence bundle downloaded (signed, Ed25519) | the run produced an auditable artifact |
| public key fetched **with no auth** | verification doesn't require trusting our API |
| genuine bundle `valid = True` · one flipped bit `valid = False` | the record is tamper-evident |

Optional extras:

- `pip install cryptography` — the script re-verifies the bundle **fully
  offline** (independent RFC 8785 canonicalization + Ed25519), never asking
  our servers for an opinion.
- `CASCADE_PLANNER=1` — adds one call to the intent compiler so you can watch
  your stated altitude ceiling arrive as a bound in the plan. Metered against
  your free monthly allowance and requires a verified email (that gate is our
  bot brake, not a paywall).

## FAQ

**Is it really free?** Yes — the beta is free, no card at signup. Everything
this script does by default is unmetered. Planning/reasoning endpoints draw
from a free monthly token allowance.

**What does the script send?** Exactly what you can read in the source: your
key exchange, two simulated devices, one mission with the sentence in the
file, and the verification calls. Nothing else. It's ~430 lines — read it
first; that's the point of shipping it as one file.

**Why does the first launch get refused?** Deliberately. The mission type
hard-requires safety gates (altitude ceiling, no-fly zones), and a launch
that doesn't confirm them is refused with the exact missing list. We think a
safety system you can't watch say "no" is indistinguishable from one that
doesn't work.

**Can I verify the evidence without trusting you?** Yes. The signing key's
public half is fetchable without an account, the bundle's canonical form is
RFC 8785, and the offline verification path in this script is an independent
implementation. An auditor who distrusts both of us can check the record.

**Why does creating a default API key ask me to verify my email?** Default
keys include planning scopes, which hit LLM-metered endpoints that cost us
real money — email verification is the anti-abuse brake. The mission chain
in this script needs no special scopes.

**Is this simulated?** The devices are (that's what makes it instant and
free). The platform, the safety enforcement, the evidence chain, and the
signatures are the production systems — the same ones that drive hardware
through our device adapters (PX4/ArduPilot, ROS 2, and friends) from the
same API.

**Where are the benchmark numbers behind the marketing?** Every claim we
make — including the ones we tested and retired — is on our public claims
ledger: <https://cascadedynamics.ai/claims>.

**I hit a rate limit / weird error.** Per-account and per-IP limits are
real (a 429 means they're working). If something looks genuinely broken,
that's a bug we want: open an issue here or email
[beta@cascadedynamics.ai](mailto:beta@cascadedynamics.ai).

## Field notes (read before filing your tenth issue)

You're flying a beta. The safety rails are bolted down and the evidence
chain is honest, but some paint is still drying — if something wobbles,
that's a bug, not a feature. We fix fast, we publish what we retract, and
breaking it counts as helping.

## Links

- Sign up: <https://cascadedynamics.ai/sign-up>
- Docs: <https://cascadedynamics.ai/docs>
- Claims ledger (what's measured, what's retired): <https://cascadedynamics.ai/claims>
- Contact: [beta@cascadedynamics.ai](mailto:beta@cascadedynamics.ai)

## License

[MIT](LICENSE). The script is yours to read, run, fork, and adapt.
