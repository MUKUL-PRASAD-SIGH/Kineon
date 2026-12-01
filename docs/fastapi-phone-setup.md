# Set up FastAPI and connect the Patient and Guardian phones

Run the demo API on the PC and connect both phones to the same trusted Wi-Fi network or password-protected hotspot. The current Android demo can show the linked Patient's live recording scores and trends on the Guardian phone. The PC needs to stay awake and reachable while the phones are using it. Use synthetic test accounts and readings for this setup.

## 1. Start the server on the PC

Use the branch containing the Patient and Guardian demo changes. Install Python 3.12 or later and `uv`. From the repository root, run the following in Bash. Use the same state directory on subsequent runs to retain accounts, links, and recordings.

```bash
cd backend
uv sync --locked

umask 077
export KINEON_DEMO_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/kineon/phone-demo"
mkdir -p "$KINEON_DEMO_DIR"
export KINEON_DB="$KINEON_DEMO_DIR/kineon.sqlite3"
export KINEON_SIGNING_KEY="$KINEON_DEMO_DIR/signing_key.pem"
export KINEON_VOICE_CACHE="$KINEON_DEMO_DIR/voice-cache"
read -r -p 'PC address on the phone Wi-Fi network: ' KINEON_DEMO_HOST
uv run uvicorn app.main:app --host "$KINEON_DEMO_HOST" --port 8000
```

On Linux, `ip -br -4 address` lists the PC's IPv4 addresses. Use the interface the phones can reach. In the **Kineon Phones** hotspot setup, the PC uses `10.42.0.1`, so the app's server URL is `http://10.42.0.1:8000`. On another network, substitute its actual address. Allow TCP port 8000 from the demo network only if the PC firewall blocks it.

If there is no shared private Wi-Fi, create a password-protected hotspot from the PC's network settings, join it from both phones, and use the PC's hotspot address in the command above. A PC with Ethernet and a spare Wi-Fi adapter can keep its wired connection while hosting the two phones.

For the existing Linux demo PC, first run `systemctl --user is-active kineon-phone-demo kineon-phone-wifi`. If both services are active, use the existing hotspot URL and database. The Wi-Fi bridge already exposes the loopback API on the hotspot. A fresh server on the same address and port would fail to bind.

Open `http://<pc-address>:8000/docs` in each phone's browser. Both should reach the FastAPI docs over Wi-Fi. The phone address `127.0.0.1` only works with a USB forwarding setup and would stop working when its cable is unplugged.

## 2. Install the networked Android app

Use a JDK 17 or later and an Android SDK with platform 36. Build the networked debug APK from the repository root. The opt-in **Kineon Patient Demo** variant scores locally, so use the networked app for device-to-device sharing.

```bash
cd android
./gradlew :app:assembleDebug
adb devices -l
adb -s "<phone-serial>" install -r app/build/outputs/apk/debug/app-debug.apk
```

The standard build uses `com.kineon.tremortrack`. The Moto used during the walkthrough has a separate networked build labeled **Kineon Patient** with package ID `com.kineon.tremortrack.patientnet`. Use the matching package and signing key when updating an existing installation. If Android reports `INSTALL_FAILED_UPDATE_INCOMPATIBLE`, build with the original signing key or use a side-by-side package to keep the existing app's data.

## 3. Set the server address and pair accounts

1. On the Patient phone, choose **Patient** and finish local onboarding. On **Connect**, enter the server URL, tap **Test Connection**, and set a unique test **Patient ID**. To change either value later, use **Account → Clinic server** for the URL and **Account → Readings** for the ID.
2. On the Patient phone, open **Account → Guardian alerts**, then create or sign into the server account. A new Patient account uses the Patient ID from setup. Tap **Create invite code** to get an eight-character, single-use code valid for 24 hours.
3. On the Guardian phone, set the same server URL. The Guardian home screen uses the shared server setting. On a fresh install, enter it through the local Patient onboarding **Connect** screen, then switch roles through **Account → Guardian access → Sign in as a Guardian**. Finish local Guardian onboarding. An existing Guardian debug install can also use the USB method below.
4. On the Guardian phone, open **Tremor alerts** and create or sign into a separate Guardian server account. Enter the eight-character code under **Invite code** and tap **Link patient**. The six-digit **Patient code** under **Tremor readings** only looks up local demo accounts on the same phone.

### Set the Guardian server URL over USB

When ADB is authorized, the following updates only the server setting in the Android debug app's preferences. Run it on the PC with the Guardian app installed. The script stops the app before updating its settings and preserves the other entries.

```bash
read -r -p 'Guardian ADB serial: ' guardian_serial
read -r -p 'Server URL, including port: ' demo_url
python3 - "$guardian_serial" "$demo_url" <<'PY'
import subprocess
import sys
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

serial, server_url = sys.argv[1:]
url = urlsplit(server_url)
if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None:
    sys.exit("Enter an HTTP or HTTPS server URL without embedded credentials.")
package = "com.kineon.tremortrack"
adb = ["adb", "-s", serial, "shell"]
path = "shared_prefs/kineon.xml"
subprocess.run([*adb, "am", "force-stop", package], check=True)
subprocess.run([*adb, "run-as", package, "mkdir", "-p", "shared_prefs"], check=True)
read = f'run-as {package} sh -c "if test -f {path}; then cat {path}; fi"'
data = subprocess.check_output([*adb, read])
root = ET.fromstring(data) if data.strip() else ET.Element("map")
setting = root.find("./string[@name='serverURL']")
if setting is None:
    setting = ET.SubElement(root, "string", name="serverURL")
setting.text = server_url
write = f'run-as {package} sh -c "umask 077 && cat > {path}.new && mv {path}.new {path}"'
subprocess.run([*adb, write], input=ET.tostring(root, encoding="UTF-8", xml_declaration=True), check=True)
PY
```

Reopen the Guardian app after the update. Once the phone and app reach the PC over Wi-Fi, you can unplug USB.

## 4. Enable live readings for the linked pair

On the Patient phone, choose **Tremor → Start Live Recording**. Keep it running long enough to upload a complete window, about 10 seconds, then stop. The server needs one live phone upload to identify the source device. A 30-second phone test goes to a different endpoint and appears in the Patient's history.

The demo server reads three values to enable live readings for one paired account and one recording phone. In a second PC terminal, run the following with the same state directory as the server. Use the Patient ID from setup and the email used for Guardian server sign-in. The script reads SQLite in read-only mode and writes a private environment file containing the verified pair and the source device fingerprint.

```bash
umask 077
demo_dir="${XDG_STATE_HOME:-$HOME/.local/state}/kineon/phone-demo"
read -r -p 'Patient ID: ' patient_id
read -r -p 'Guardian server email: ' guardian_email
python3 - "$demo_dir" "$patient_id" "$guardian_email" <<'PY'
import shlex
import sqlite3
import sys
from pathlib import Path

directory = Path(sys.argv[1])
patient_id, email = sys.argv[2], sys.argv[3].strip().lower()
database = directory / "kineon.sqlite3"
with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
    guardian = db.execute(
        "SELECT a.id FROM guardian_links l JOIN accounts a ON a.id = l.guardian_id "
        "WHERE l.patient_id = ? AND a.email = ? AND a.role = 'guardian'",
        (patient_id, email),
    ).fetchone()
    devices = db.execute(
        "SELECT DISTINCT p.device_hash FROM scores s JOIN phone_scores p ON p.score_id = s.id "
        "JOIN raw_windows w ON w.score_id = s.id WHERE s.patient_id = ? AND w.source = 'phone'",
        (patient_id,),
    ).fetchall()
if guardian is None:
    sys.exit("This Guardian account is not linked to the Patient ID.")
if not devices:
    sys.exit("No live phone windows found. Upload a live window, then try again.")
if len(devices) != 1:
    sys.exit("More than one device uploaded. Use a fresh demo Patient ID for this test.")
values = {
    "KINEON_LIVE_PHONE_PATIENT_ID": patient_id,
    "KINEON_LIVE_PHONE_GUARDIAN_ID": guardian[0],
    "KINEON_LIVE_PHONE_DEVICE_HASH": devices[0][0],
}
path = directory / "live-phone.env"
path.write_text("".join(f"{key}={shlex.quote(value)}\n" for key, value in values.items()))
path.chmod(0o600)
print(f"Wrote {path}")
PY
```

For the foreground server, stop Uvicorn with **Ctrl+C**, then run this in the original terminal. Keep the database and signing-key settings from step 1.

```bash
set -a
source "$KINEON_DEMO_DIR/live-phone.env"
set +a
uv run uvicorn app.main:app --host "$KINEON_DEMO_HOST" --port 8000
```

On the existing PC, if `systemctl --user show kineon-phone-demo -p DropInPaths` shows the existing `live-phone.conf` that loads this file, use `systemctl --user restart kineon-phone-demo` instead. Recreate the configuration after changing the linked account, Patient ID, or recording device.

## 5. Verify both phones over Wi-Fi

1. Leave the Guardian app open on **Live phone readings**. Start a new live recording on the Patient.
2. Confirm the window timestamp advances on the Guardian after each upload. The Patient uploads roughly every 10 seconds and the foreground Guardian checks every 2 seconds. The display can show **Not enough data** when FastAPI declines to score a window. Verify the timestamp even when the numeric score repeats.
3. Open **Weekly** or **Monthly** under the Guardian trend chart. If configured for the demo, historical sample points fill gaps and the chart shows **Includes illustrative history**. Live readings and sensor-window totals continue to use recorded data.
4. Stop the Patient recording. The Guardian eventually shows **Waiting for a new window**. **Tremor alerts** can remain empty because the current sustained-alert detector uses watch recordings.

| What you see | What to check |
| --- | --- |
| Neither phone opens FastAPI docs | Confirm the PC address, Wi-Fi network, server listener, and firewall. Guest Wi-Fi may isolate clients. |
| An invite is refused or there is no server pairing | Sign in to the two server accounts, verify the common URL, and generate a fresh eight-character invite. |
| Alerts load but live sharing is disabled | Check the configured Patient ID, Guardian account, and source device fingerprint. Restart FastAPI after updating its settings. |
| Guardian says it is waiting | Run **Start Live Recording** in the networked Patient app and check for a successful `POST /v1/windows` in the server log. |
| Guardian shows a fixed score of 1.25 | This is the **Illustrative live relay** card from the encrypted fixture demo. Open **Live phone readings** in the updated Guardian app for the phone's scores. |

The local demo API scores uploaded windows and stores them in SQLite. The separate control-plane service uses a fixture-only encrypted relay. For that deployment, use the [control-plane guide](control-plane.md).
