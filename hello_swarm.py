#!/usr/bin/env python3
"""
hello_swarm.py -- Cascade Dynamics hello world.

Two parts, both under a minute:

  1. LOCAL (no account, zero dependencies, Python 3.8+):
     A fleet of simulated agents crosses a grid with and without a
     coordinator -- same seed, same paths, only variable is coordination.
     Watch what happens to the collision count as the fleet grows.

  2. PLATFORM (set CASCADE_CLIENT_ID + CASCADE_CLIENT_SECRET -- free beta):
     The same kind of job, live against production:

       plain-language mission  ->  preflight names its blockers
       launch WITHOUT safety gates  ->  refused, 400, exact gates listed
       launch WITH gates confirmed  ->  runs to completion in ~30s
       signed evidence bundle  ->  downloaded, then verified
       one flipped bit  ->  verification fails

     The last two lines are the product: a record of what autonomous
     machines did that someone who does NOT trust us -- or you -- can check
     against a public key, fetched without an account.

Usage:
  python3 hello_swarm.py                # local demo only
  CASCADE_CLIENT_ID=sa_... CASCADE_CLIENT_SECRET=... python3 hello_swarm.py
                                        # local + live platform run

Optional: `pip install cryptography` upgrades the verification step from
"our public verifier endpoint" to a fully offline Ed25519 + RFC 8785 check
that never asks our servers for an opinion.
"""

import io
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
import zipfile

API_URL = os.environ.get("CASCADE_API_URL", "https://api.cascadedynamics.ai").rstrip("/")
CLIENT_ID = os.environ.get("CASCADE_CLIENT_ID", "").strip()
CLIENT_SECRET = os.environ.get("CASCADE_CLIENT_SECRET", "").strip()
UA = "cascade-hello-swarm/1.0"

# Filled by exchange_token() -- API keys are exchanged for a short-lived
# bearer JWT, so a leaked process environment never holds a live token.
TOKEN = ""

GRID = 12
SEED = 42
MAX_STEPS = 400


# ============================================================ local demo

def make_world(rng, n_agents):
    """Agents start on the grid edge; each target is the mirrored point on
    the opposite edge, so every path crosses the middle. Worst case for an
    uncoordinated fleet -- normal case for a real one."""
    edge = []
    for k in range(GRID):
        edge += [(k, 0), (k, GRID - 1), (0, k), (GRID - 1, k)]
    starts = rng.sample(sorted(set(edge)), n_agents)
    targets = [(GRID - 1 - x, GRID - 1 - y) for (x, y) in starts]
    return starts, targets


def candidate_steps(pos, target, tick, agent_id):
    """Moves toward the target, in preference order. Per-agent parity breaks
    the symmetry that livelocks mirrored pairs; a sidestep to any in-bounds
    neighbour is the last resort before waiting in place."""
    x, y = pos
    tx, ty = target
    dx, dy = tx - x, ty - y
    sx = (x + (1 if dx > 0 else -1), y) if dx else None
    sy = (x, y + (1 if dy > 0 else -1)) if dy else None
    if sx and sy:
        toward = [sx, sy] if (tick + agent_id) % 2 == 0 else [sy, sx]
    else:
        toward = [c for c in (sx, sy) if c]
    detours = [(x + ddx, y + ddy)
               for ddx, ddy in ((1, 0), (-1, 0), (0, 1), (0, -1))
               if 0 <= x + ddx < GRID and 0 <= y + ddy < GRID
               and (x + ddx, y + ddy) not in toward]
    return toward + detours


def run_sim(n_agents, coordinated):
    rng = random.Random(SEED)
    agents, targets = make_world(rng, n_agents)
    done = [False] * n_agents
    collisions = 0
    steps = 0

    while not all(done) and steps < MAX_STEPS:
        steps += 1
        prev = list(agents)
        reserved = {agents[i] for i in range(n_agents) if not done[i]}

        for i in range(n_agents):
            if done[i]:
                continue
            options = candidate_steps(agents[i], targets[i], steps, i)
            nxt = options[0]
            if coordinated:
                # The whole coordinator: take the first candidate cell
                # nobody holds; otherwise wait. ~15 lines, zero tokens.
                nxt = agents[i]
                for cand in options:
                    if cand not in reserved or cand == agents[i]:
                        nxt = cand
                        break
            reserved.discard(agents[i])
            agents[i] = nxt
            if agents[i] == targets[i]:
                done[i] = True          # docked -- cell released
            else:
                reserved.add(nxt)

        # Count collisions identically in both arms: co-occupied cells,
        # plus two agents passing through each other head-on.
        occupied = {}
        for i in range(n_agents):
            if not done[i]:
                occupied.setdefault(agents[i], []).append(i)
        collisions += sum(len(v) - 1 for v in occupied.values() if len(v) > 1)
        for i in range(n_agents):
            for j in range(i + 1, n_agents):
                if not done[i] and not done[j] \
                        and agents[i] == prev[j] and agents[j] == prev[i] \
                        and agents[i] != prev[i]:
                    collisions += 1

    return steps, collisions, all(done)


def local_demo():
    print("=" * 66)
    print(" LOCAL -- same grid, same seed, same goals. The only variable is")
    print(" whether anyone is coordinating.")
    print("=" * 66)
    print(f"\n  {'fleet':>6}   {'uncoordinated':^22}   {'coordinated':^22}")
    print(f"  {'':>6}   {'steps':>8} {'collisions':>11}   {'steps':>8} {'collisions':>11}")
    for n in (6, 10, 16, 20):
        s1, c1, ok1 = run_sim(n, coordinated=False)
        s2, c2, ok2 = run_sim(n, coordinated=True)
        note = "" if (ok1 and ok2) else "   (!) incomplete"
        print(f"  {n:>6}   {s1:>8} {c1:>11}   {s2:>8} {c2:>11}{note}")
    print("""
  Collisions grow superlinearly with fleet size; a reservation table
  holds them at zero for a few extra steps of patience. The table here
  is ~15 lines of arithmetic -- no model calls, no tokens, and it does
  not get slower or more expensive as the fleet grows.

  The platform is the production version of that idea, plus the parts a
  real operation needs: plain-language intent in, safety gates that can
  refuse a launch, and signed evidence out.
""")


# ======================================================== platform demo

class _DropAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """Evidence downloads redirect to presigned object storage. The presigned
    URL carries its own auth in the query string; if urllib re-sends the
    Authorization header across that hop, storage sees two credentials and
    rejects the request. Drop the header on any cross-host redirect --
    exactly what curl does."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and \
                urllib.request.urlparse(newurl).netloc != urllib.request.urlparse(req.full_url).netloc:
            new.headers = {k: v for k, v in new.headers.items()
                           if k.lower() != "authorization"}
        return new


_OPENER = urllib.request.build_opener(_DropAuthOnRedirect)


def exchange_token():
    """API keys are (client_id, client_secret) pairs; trade them for a
    short-lived bearer JWT (15 min). This is the only auth call in the script."""
    global TOKEN
    s, d = api("POST", "/v1/auth/token",
               {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}, auth=False)
    TOKEN = (d or {}).get("access_token") or ""
    if s != 200 or not TOKEN:
        die("token exchange -- check CASCADE_CLIENT_ID / CASCADE_CLIENT_SECRET", s, d)
    say("auth", "key exchanged for a 15-minute bearer token")


def api(method, path, payload=None, timeout=60, auth=True):
    """One JSON call. Returns (status, body). Responses arrive in a
    {data: ...} envelope; we unwrap it so callers read fields directly."""
    headers = {"Content-Type": "application/json", "User-Agent": UA}
    if auth and TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(
        f"{API_URL}{path}",
        data=json.dumps(payload).encode() if payload is not None else None,
        headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read() or b"{}")
        except Exception:
            body = {}
        return e.code, body.get("data", body) if isinstance(body, dict) else body
    return 200, body.get("data", body) if isinstance(body, dict) else body


def say(label, detail):
    print(f"  {label:<34} {detail}")


def die(label, status, body):
    print(f"\n  FAILED at: {label}   (http {status})")
    print(f"  {json.dumps(body)[:300]}")
    print("\n  If this keeps happening, that's on us -- mail beta@cascadedynamics.ai")
    sys.exit(1)


def flip_one_bit(payload):
    """Return a deep copy of the payload with the lowest bit of its first
    integer leaf flipped -- the smallest possible change to the record."""
    copied = json.loads(json.dumps(payload))

    def walk(node):
        if isinstance(node, dict):
            for k in sorted(node):
                if isinstance(node[k], bool):
                    continue
                if isinstance(node[k], int):
                    node[k] ^= 1
                    return True
                if walk(node[k]):
                    return True
        elif isinstance(node, list):
            for item in node:
                if walk(item):
                    return True
        return False

    if not walk(copied):  # no integer anywhere (unlikely) -- flip a string bit
        s = json.dumps(copied, sort_keys=True)
        return json.loads(s.replace("true", "false", 1))
    return copied


def offline_verify(manifest, key):
    """Fully offline check: independent RFC 8785 canonicalization + Ed25519.
    Needs `pip install cryptography`; returns None when unavailable."""
    try:
        import base64
        import hashlib
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return None

    def jcs(v):
        if v is None: return "null"
        if v is True: return "true"
        if v is False: return "false"
        if isinstance(v, str): return json.dumps(v, ensure_ascii=False)
        if isinstance(v, (int, float)): return json.dumps(v)
        if isinstance(v, list): return "[" + ",".join(jcs(x) for x in v) + "]"
        if isinstance(v, dict):
            return "{" + ",".join(
                json.dumps(k, ensure_ascii=False) + ":" + jcs(v[k]) for k in sorted(v)) + "}"
        raise TypeError(type(v))

    pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(key["public_key_b64"]))
    sig = base64.b64decode(manifest["ed25519_signature"])
    canonical = jcs(manifest["payload"]).encode()

    def check(msg):
        try:
            pub.verify(sig, msg)
            return True
        except Exception:
            return False

    digest_ok = hashlib.sha256(canonical).hexdigest() == manifest.get("digest_sha256")
    tampered = bytearray(canonical)
    tampered[len(tampered) // 2] ^= 0x01
    return {"genuine": check(canonical) and digest_ok, "tampered": check(bytes(tampered))}


def platform_demo():
    print("=" * 66)
    print(" PLATFORM -- the same idea, live against production")
    print("=" * 66 + "\n")

    exchange_token()

    # -- 1. A fleet. Simulated devices: real rows, real telemetry, no
    #       hardware to trust, so they activate instantly.
    devices = []
    for i in (1, 2):
        s, d = api("POST", "/v1/devices/sim",
                   {"display_name": f"hello-bot-{i}", "family": "turtlebot"})
        if s not in (200, 201):
            die("create sim device", s, d)
        dev = d.get("device") or {}
        devices.append(d.get("device_id") or d.get("id") or dev.get("device_id") or dev.get("id"))
    say("fleet", f"2 simulated ground units {devices[0][:8]}..., {devices[1][:8]}...")

    # -- 2. The mission is a sentence, not a config file.
    intent = ("Survey the north field perimeter with two ground robots. "
              "Hard ceiling 15 metres AGL. Return home at 30 percent battery.")
    s, d = api("POST", "/v1/missions",
               {"name": "Hello Swarm -- perimeter survey",
                "mission_type": "isr_mapping", "description": intent})
    if s not in (200, 201):
        die("create mission", s, d)
    mid = d.get("mission_id") or d.get("id") or (d.get("mission") or {}).get("id")
    say("mission", mid)

    s, d = api("POST", f"/v1/missions/{mid}/devices", {"device_ids": devices})
    if s not in (200, 201):
        die("attach devices", s, d)

    # -- 3. Preflight tells you EXACTLY what will block the launch.
    s, d = api("GET", f"/v1/missions/{mid}/preflight")
    if s != 200:
        die("preflight", s, d)
    blockers = d.get("blockers") or []
    say("preflight", f"ready={d.get('ready_to_launch')}, "
        f"{len(blockers)} blocker(s): {'; '.join(str(b) for b in blockers) or 'none'}")

    # -- 4. Prove the blockers are enforcement, not decoration: try to
    #       launch WITHOUT confirming the safety gates this mission type
    #       hard-requires.
    launch_body = {"mission_id": mid, "device_ids": devices,
                   "mode": "simulation", "duration_ms": 60000}
    s, d = api("POST", "/v1/runs/launch", launch_body, timeout=120)
    if s == 400 and d.get("error") == "missing_required_doctrine_gates":
        say("launch without gates", f"REFUSED -- missing: {', '.join(sorted(d.get('missing_required') or []))}")
    else:
        die("launch without gates should refuse", s, d)

    # -- 5. Confirm the gates and launch for real.
    launch_body["doctrine_gates"] = [
        {"gate_id": "alt-ceiling",  "required": True, "enforced_at": "runtime"},
        {"gate_id": "no-fly-zones", "required": True, "enforced_at": "runtime"},
    ]
    s, d = api("POST", "/v1/runs/launch", launch_body, timeout=120)
    if s not in (200, 201, 202):
        die("launch", s, d)
    rid = d.get("run_id") or d.get("id") or (d.get("run") or {}).get("id")
    say("launch with gates confirmed", f"run {rid}")

    terminal = {"completed", "complete", "succeeded", "failed", "aborted", "error"}
    status, run_row = None, {}
    for _ in range(40):
        s, run_row = api("GET", f"/v1/runs/{rid}")
        status = str(run_row.get("status") or run_row.get("state") or "").lower()
        if status in terminal:
            break
        time.sleep(3)
    if status not in terminal:
        die("run did not reach a terminal state", 0, {"last_status": status})
    # Close the loop with the local demo: the live run is coordinated by
    # the same kind of arithmetic, so surface its own numbers.
    summary = run_row.get("summary") or {}
    stats = ", ".join(f"{k}={summary[k]}" for k in ("steps", "collisions", "tokens_spent")
                      if k in summary)
    say("execution", f"run {status}" + (f" -- {stats}" if stats else " -- every step recorded"))

    # -- 6. Evidence: generate, download, crack open the bundle.
    s, d = api("POST", f"/v1/runs/{rid}/evidence", {}, timeout=120)
    if s not in (200, 201):
        die("generate evidence", s, d)
    rep = d.get("report_id") or d.get("id")

    req = urllib.request.Request(
        f"{API_URL}/v1/runs/{rid}/evidence/{rep}/download",
        headers={"Authorization": f"Bearer {TOKEN}", "User-Agent": UA})
    raw = _OPENER.open(req, timeout=120).read()
    bundle = zipfile.ZipFile(io.BytesIO(raw))
    manifest = json.loads(bundle.read("manifest.json"))
    say("evidence bundle", f"{len(raw) // 1024} KB, {len(bundle.namelist())} files, "
        f"alg=ed25519, key {str(manifest.get('signing_key_id'))[:8]}...")

    # -- 7. The public key -- fetched ANONYMOUSLY. No account, no token.
    #       That is what makes verification independent instead of
    #       "trust our API's opinion".
    s, d = api("GET", "/v1/audit/signing-keys", auth=False)
    keys = {k.get("kid"): k for k in (d.get("keys") or [])}
    key = keys.get(manifest.get("signing_key_id")) or next(iter(keys.values()), {})
    say("public key (no auth)", f"kid {str(key.get('kid'))[:8]}... alg={key.get('alg')}")

    # -- 8. Verify -- then flip ONE BIT and verify again.
    verify_body = {"payload": manifest["payload"],
                   "signature": manifest["ed25519_signature"],
                   "key_id": manifest["signing_key_id"], "algo": "ed25519"}
    s, ok = api("POST", "/v1/audit/verify-signature", verify_body, auth=False)
    tampered_body = dict(verify_body, payload=flip_one_bit(manifest["payload"]))
    s2, bad = api("POST", "/v1/audit/verify-signature", tampered_body, auth=False)

    print()
    say("genuine bundle", f"valid = {ok.get('valid')}")
    say("after one flipped bit", f"valid = {bad.get('valid')}")

    off = offline_verify(manifest, key)
    if off is not None:
        say("offline verify (no server asked)",
            f"genuine={off['genuine']}, tampered rejected={not off['tampered']}")
    else:
        print("\n  (pip install cryptography to re-check this fully offline --")
        print("   independent RFC 8785 canonicalization + Ed25519, no call to us.)")

    # -- 9. Optional: watch the intent compiler read your sentence.
    #       Metered against your free monthly allowance and needs a
    #       verified email (that's our bot brake, not a paywall), so it's
    #       opt-in rather than default.
    if os.environ.get("CASCADE_PLANNER") == "1":
        print("\n  CASCADE_PLANNER=1 -- compiling the mission sentence...")
        s, d = api("POST", f"/v1/missions/{mid}/intent/compile", {"intent": intent},
                   timeout=180)
        if s in (200, 201):
            alts = []

            def walk(node):
                if isinstance(node, dict):
                    for kk, vv in node.items():
                        if kk in ("alt_m_agl", "altitude_m", "alt_m", "alt_ceiling_m") \
                                and isinstance(vv, (int, float)):
                            alts.append(float(vv))
                        else:
                            walk(vv)
                elif isinstance(node, list):
                    for vv in node:
                        walk(vv)
            walk(d)
            ceiling = f"max planned altitude {max(alts):g} m vs the 15 m you asked for" \
                if alts else "ground mission -- no altitude emitted"
            say("intent compiled", ceiling)
        elif s == 403:
            say("intent compile", "needs a verified email + planner-scope key "
                                  "(check your inbox for the verification link)")
        else:
            say("intent compile", f"http {s}: {str(d)[:80]}")

    print("""
  That last verify pair is the product: what your machines did, provable
  to someone who does not trust you -- or us.

  Your workspace is live at https://cascadedynamics.ai (Home -> Composer
  to plan missions in plain language; Settings -> API Keys for more
  keys). The free beta includes a monthly token allowance for the
  planning endpoints; everything this script just did is unmetered.
""")


if __name__ == "__main__":
    local_demo()
    if CLIENT_ID and CLIENT_SECRET:
        platform_demo()
    else:
        print("  No CASCADE_CLIENT_ID / CASCADE_CLIENT_SECRET set -- skipping the live half.")
        print("  Free beta keys: sign up at https://cascadedynamics.ai/sign-up,")
        print("  create an API key in Settings, and re-run with both exported.")
        print("  The whole live run takes about a minute against production.\n")
