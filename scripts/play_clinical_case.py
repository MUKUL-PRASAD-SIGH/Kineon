"""Demo: play a real patient's recording into a signed-in patient's history and show progress as it goes.

The backend must run with KINEON_CLINICAL_REPLAY=1 and the cases made by scripts/make_clinical_cases.py. Use the
0.8 cutoff model for the demo (KINEON_MODEL=data/models/xgb-fv2-20261201-1421-c080.onnx): with the strict 0.995 cutoff
the patient case raises a concern but no alert. Sign in as the demo patient (or a guardian linked to it):

  python scripts/play_clinical_case.py --email demo@example.com --password ... --patient judge-demo
  python scripts/play_clinical_case.py ... --case monipar-hc3-w3      # the healthy control: nothing should happen
  python scripts/play_clinical_case.py ... --list

--every 10 is real time (about 7 minutes for the patient case); the default 3 s takes about 2 minutes.
"""
import argparse
import json
import time
import urllib.error
import urllib.request

GRADES = {0: "no tremor", 1: "slight tremor", 2: "mild tremor"}


def call(server: str, method: str, path: str, token: str | None = None, body: dict | None = None):
    req = urllib.request.Request(server + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"content-type": "application/json",
                                          **({"authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {path}: {e.code} {e.read().decode(errors='replace')}") from None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--server", default="http://localhost:8000")
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--patient", help="patient id (default: the signed-in patient's own)")
    ap.add_argument("--case", default="monipar-sup4-w6")
    ap.add_argument("--every", type=float, default=3.0, help="seconds between windows (10 = real time)")
    ap.add_argument("--list", action="store_true", help="list the cases and stop")
    a = ap.parse_args()
    token = call(a.server, "POST", "/v2/auth/login", body={"email": a.email, "password": a.password})["token"]
    if a.list:
        for c in call(a.server, "GET", "/v2/clinical-cases", token):
            print(f"{c['id']:18} {c['title']} - {c['windows']} windows, {c['clinician_tremor_windows']} graded "
                  f"tremor by a clinician\n{'':18} {c['person']}; {c['source']['dataset']}, {c['source']['licence']}")
        return
    pid = a.patient or call(a.server, "GET", "/v2/auth/me", token)["patient_id"]
    s = call(a.server, "POST", f"/v2/patients/{pid}/clinical-replay", token,
             {"case_id": a.case, "seconds_between": a.every})
    c = s["case"]
    print(f"{s['label']}\n{c['title']}: {c['person']}\nSource: {c['source']['dataset']} "
          f"({c['source']['citation']}, {c['source']['licence']}, {c['source']['url']})\n")
    seen = (-1, None, None)
    while True:
        s = call(a.server, "GET", f"/v2/patients/{pid}/clinical-replay", token)
        m = call(a.server, "GET", f"/v2/patients/{pid}/status", token)
        state = "ALERT" if m["sustained"] else "concern" if m["concern"] else "-"
        now = (s["played"], state, m["open_alerts"])
        if now != seen:
            g = s["current_clinician_grade"]
            print(f"  {s['played']:>2}/{s['total']}  {s['current_exercise'] or '':16} clinician: "
                  f"{GRADES.get(g, 'not graded'):14} Kineon: {state:8} open alerts: {m['open_alerts']}")
            seen = now
        if not s["running"]:
            break
        time.sleep(min(max(a.every, 0.5), 2.0))
    if s["error"]:
        raise SystemExit(f"replay stopped: {s['error']}")


if __name__ == "__main__":
    main()
