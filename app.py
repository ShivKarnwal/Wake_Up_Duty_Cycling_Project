import json
import shutil
import subprocess
import time
import threading
from collections import deque

try:
    from streamlit_webrtc import webrtc_streamer, WebRtcMode
    import numpy as np
except ImportError:
    webrtc_streamer = None
    WebRtcMode = None
    np = None

# Browser audio is converted to genuine 10-bit ADC sample values (0..1023).
# A0's virtual midpoint is 512; sound creates positive/negative waveform changes.
_MIC_QUEUE = deque(maxlen=512)
_MIC_LOCK = threading.Lock()
_MIC_STATE = {"rms": 0.0, "peak": 0.0, "last_adc": 512, "error": None}


def _browser_audio_callback(frame):
    """Queue downsampled PCM waveform points as virtual Arduino ADC readings."""
    try:
        raw = frame.to_ndarray()
        if raw.size == 0:
            return frame
        if np.issubdtype(raw.dtype, np.integer):
            info = np.iinfo(raw.dtype)
            scale = float(max(abs(info.min), abs(info.max)))
            samples = raw.astype(np.float32) / scale
        else:
            samples = raw.astype(np.float32)
            peak_abs = float(np.max(np.abs(samples)))
            if peak_abs > 1.5:
                samples /= 32768.0
        samples = samples.reshape(-1)
        samples = samples - float(np.mean(samples))
        rms = float(np.sqrt(np.mean(np.square(samples))))
        peak = float(np.max(np.abs(samples)))

        # Two time-spaced points per 20 ms WebRTC frame ~= 100 ADC samples/sec.
        # Preserve waveform polarity instead of sending only an RMS envelope.
        if samples.size >= 2:
            indices = (samples.size // 4, (3 * samples.size) // 4)
            points = [int(np.clip(round(512 + float(samples[i]) * 480), 0, 1023)) for i in indices]
        else:
            points = [int(np.clip(round(512 + float(samples[0]) * 480), 0, 1023))]
        with _MIC_LOCK:
            _MIC_QUEUE.extend(points)
            _MIC_STATE.update({"rms": rms, "peak": peak, "last_adc": points[-1], "error": None})
    except Exception as exc:
        with _MIC_LOCK:
            _MIC_STATE["error"] = str(exc)
    return frame

from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import serial
from serial.tools import list_ports
import streamlit as st

ROOT = Path(__file__).resolve().parent
SKETCH = ROOT / "firmware" / "field_sensor_node"
LOG_FILE = ROOT / "data" / "field_sensor_events.csv"
BAUD = 9600
FQBN_UNO = "arduino:avr:uno"

st.set_page_config(page_title="Wake-Up Duty Cycling", page_icon="🌿", layout="wide")

if tuple(int(part) for part in st.__version__.split(".")[:2]) < (1, 37):
    st.error("This app uses Streamlit fragments for smooth partial updates. Upgrade with: pip install --upgrade 'streamlit>=1.37'")
    st.stop()

# ---------------------------------------------------------------------------
# Custom styling (CSS only - no app logic changed)
# Headings: Inter | Everything else: Roboto
# ---------------------------------------------------------------------------
CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Roboto:wght@300;400;500;700&display=swap');

:root {
    --bg-1: #0b1410;
    --bg-2: #14231b;
    --bg-3: #1d3326;
    --card: rgba(255, 255, 255, 0.04);
    --card-border: rgba(255, 255, 255, 0.07);
    --text: #f1f5f2;
    --muted: #aab5ae;
    --green: #8fd19e;
    --salmon: #ff7f66;
}

/* ---------- Background ---------- */
.stApp {
    background:
        radial-gradient(1200px 700px at 75% 10%, var(--bg-3) 0%, transparent 60%),
        radial-gradient(900px 600px at 10% 90%, #12261b 0%, transparent 60%),
        linear-gradient(160deg, var(--bg-2) 0%, var(--bg-1) 100%);
    background-attachment: fixed;
    color: var(--text);
}
[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top: 4rem; }

/* ---------- Body font: Roboto ---------- */
html, body, .stApp,
.stApp p, .stApp label, .stApp li, .stApp a, .stApp small,
.stApp div, .stApp button, .stApp input, .stApp textarea,
.stApp span:not([data-testid="stIconMaterial"]),
[data-testid="stCaptionContainer"],
[data-testid="stMarkdownContainer"],
[data-testid="stMetricLabel"],
[data-testid="stMetricValue"],
[data-testid="stAlert"],
[data-testid="stDataFrame"],
[data-testid="stSidebar"] * :not([data-testid="stIconMaterial"]) {
    font-family: 'Roboto', sans-serif;
}

/* ---------- Heading font: Inter ---------- */
h1, h2, h3, h4, h5, h6,
[data-testid="stHeading"],
[data-testid="stHeading"] *,
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3,
.stApp h1 span, .stApp h2 span, .stApp h3 span {
    font-family: 'Inter', sans-serif !important;
    letter-spacing: -0.01em;
}
h1 { font-weight: 700 !important; }
h2, h3 { font-weight: 600 !important; }

/* Keep Streamlit icon glyphs intact */
[data-testid="stIconMaterial"] {
    font-family: 'Material Symbols Rounded', 'Material Icons' !important;
}

/* ---------- Sidebar ---------- */
[data-testid="stSidebar"] {
    background: rgba(8, 14, 11, 0.85);
    border-right: 1px solid var(--card-border);
}
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {
    padding-top: 1.5rem;
}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"] {
    background: transparent;
}
[data-testid="stSidebar"] hr {
    border-color: var(--card-border);
}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
    color: var(--muted);
    padding: 0.55rem 0.2rem;
    border-bottom: 1px solid var(--card-border);
}

/* ---------- Inputs & buttons ---------- */
[data-baseweb="select"] > div {
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid var(--card-border);
    border-radius: 10px;
}
.stButton > button {
    background: rgba(143, 209, 158, 0.28);
    color: var(--text);
    border: 1px solid rgba(143, 209, 158, 0.35);
    border-radius: 10px;
    font-weight: 500;
    transition: all 0.2s ease;
}
.stButton > button:hover {
    background: rgba(143, 209, 158, 0.45);
    border-color: rgba(143, 209, 158, 0.7);
    color: #ffffff;
}
.stDownloadButton > button {
    background: rgba(255, 255, 255, 0.06);
    color: var(--text);
    border: 1px solid var(--card-border);
    border-radius: 10px;
}
.stDownloadButton > button:hover {
    border-color: var(--green);
    color: var(--green);
}

/* ---------- Metrics ---------- */
[data-testid="stMetricLabel"] {
    color: var(--muted);
    font-weight: 400;
}
[data-testid="stMetricValue"] {
    color: var(--text);
    font-weight: 300;
    font-size: 2.3rem;
}

/* Coloured values on the 4-column metric row (sleep / awake / wake-ups) */
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(4):last-child)
  > [data-testid="stColumn"]:nth-child(1) [data-testid="stMetricValue"],
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(4):last-child)
  > [data-testid="stColumn"]:nth-child(2) [data-testid="stMetricValue"] {
    color: var(--green);
}
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(4):last-child)
  > [data-testid="stColumn"]:nth-child(3) [data-testid="stMetricValue"],
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(4):last-child)
  > [data-testid="stColumn"]:nth-child(3) [data-testid="stMetricLabel"] {
    color: var(--salmon);
}

/* ---------- Alerts ---------- */
[data-testid="stAlert"] {
    border-radius: 12px;
    border: 1px solid var(--card-border);
}

/* ---------- Caption / subtitle ---------- */
[data-testid="stCaptionContainer"] {
    color: var(--muted);
}

/* ---------- Tables, charts, expander ---------- */
[data-testid="stDataFrame"] {
    border: 1px solid var(--card-border);
    border-radius: 12px;
    overflow: hidden;
}
[data-testid="stExpander"] {
    background: var(--card);
    border: 1px solid var(--card-border);
    border-radius: 12px;
}
[data-testid="stPlotlyChart"] {
    background: transparent;
}
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

def detect_ports():
    return [{"device": p.device, "description": p.description} for p in list_ports.comports()]

def cli_path():
    return shutil.which("arduino-cli")

def run_cli(args, timeout=180):
    exe = cli_path()
    if not exe:
        raise RuntimeError("arduino-cli was not found on PATH. Install Arduino CLI or add it to PATH.")
    result = subprocess.run([exe] + args, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError((result.stdout + "\n" + result.stderr).strip()[-5000:])
    return result.stdout + result.stderr

def upload_firmware(port):
    # Arduino Uno R3 uses the standard Uno board definition.
    run_cli(["compile", "--fqbn", FQBN_UNO, str(SKETCH)], timeout=180)
    output = run_cli(["upload", "--fqbn", FQBN_UNO, "--port", port, str(SKETCH)], timeout=120)
    return f"Firmware uploaded successfully ({FQBN_UNO}).\n{output}"

def open_serial(port):
    """Open a physical Arduino USB serial port."""
    ser = serial.Serial(port, BAUD, timeout=0.05, write_timeout=0.2)
    time.sleep(2.0)  # Uno resets when the serial port opens
    ser.reset_input_buffer()
    return ser


def open_wokwi_serial(url="rfc2217://localhost:4000"):
    """Open Wokwi's RFC2217 bridge with pySerial's unsupported timeout disabled.

    RFC2217 in pySerial does not implement write_timeout. Create the port
    closed, explicitly set write_timeout=None, and only then open it. Passing
    no write_timeout argument to serial_for_url() is not sufficient on every
    pySerial release because its default may be non-None.
    """
    ser = serial.serial_for_url(
        url,
        baudrate=BAUD,
        timeout=0.05,
        do_not_open=True,
    )
    ser.write_timeout = None
    ser.open()
    return ser


def close_serial_connection():
    """Close the active serial connection without interrupting app reruns."""
    current = st.session_state.get("serial_obj")
    if current is not None:
        try:
            current.close()
        except Exception:
            pass
    st.session_state.serial_obj = None

def append_event(event_name, state, source):
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    row = {"timestamp": datetime.now().isoformat(timespec="seconds"),
           "event": event_name, "state": state, "source": source}
    df = pd.DataFrame([row])
    df.to_csv(LOG_FILE, mode="a", header=not LOG_FILE.exists(), index=False)

st.title("🌿 Wake-Up Duty Cycling for Field Sensors")
st.caption("Arduino Uno / Wokwi · Laptop microphone PCM → virtual 10-bit A0 input")

if "serial_obj" not in st.session_state:
    st.session_state.serial_obj = None
if "connected_port" not in st.session_state:
    st.session_state.connected_port = None
if "upload_attempted" not in st.session_state:
    st.session_state.upload_attempted = set()
if "events" not in st.session_state:
    st.session_state.events = []
if "latest" not in st.session_state:
    st.session_state.latest = {"state": "UNKNOWN", "sound": 0, "button": 0, "sound_raw": None, "button_raw": None, "fw": "not detected", "uptime_ms": 0}
if "last_event_key" not in st.session_state:
    st.session_state.last_event_key = None
if "last_status_time" not in st.session_state:
    st.session_state.last_status_time = None

ports = detect_ports()
port_names = [p["device"] for p in ports]
if "mode" not in st.session_state:
    st.session_state.mode = "Wokwi simulation"
if "mic_state" not in st.session_state:
    st.session_state.mic_state = {"amplitude": 0}
if "mic_error" not in st.session_state:
    st.session_state.mic_error = None

with st.sidebar:
    st.header("Operating mode")
    mode = st.radio("Select controller", ["Wokwi simulation", "Physical Arduino Uno"], key="mode")
    st.caption("Wokwi mode connects to the Wokwi VS Code simulator over RFC2217 (localhost:4000).")
    st.divider()
    st.header("Hardware connection")
    st.write("Arduino CLI:", "✅ Available" if cli_path() else "❌ Not found")
    if mode == "Physical Arduino Uno":
        if ports:
            preferred = st.session_state.connected_port if st.session_state.connected_port in port_names else port_names[0]
            selected_port = st.selectbox("Detected serial port", port_names, index=port_names.index(preferred))
        else:
            selected_port = None
            st.warning("No serial device detected. Connect the Arduino Uno using USB.")
        auto_upload = st.toggle("Automatically upload firmware on first connection", value=True)
        if st.button("Upload firmware now", disabled=not selected_port, use_container_width=True):
            try:
                with st.spinner(f"Compiling and uploading to {selected_port}..."):
                    if st.session_state.serial_obj:
                        try: st.session_state.serial_obj.close()
                        except Exception: pass
                    st.session_state.serial_obj = None
                    msg = upload_firmware(selected_port)
                    st.success(msg)
                    st.session_state.upload_attempted.add(selected_port)
                    st.rerun()
            except Exception as exc:
                st.error(str(exc))
    else:
        selected_port = "rfc2217://localhost:4000"
        auto_upload = False
        st.info("Start the Wokwi simulation in VS Code first. Its serial bridge is configured for port 4000.")
        st.caption("Use the browser microphone control below. Your browser asks for permission when you press START.")
    st.divider()
    st.caption("Board: Arduino Uno R3 (ATmega328P)")
    st.caption("Serial: 9600 baud")
    st.caption("Mode: software duty-cycle simulation")

# Reconnect whenever the selected operating mode/device changes.
connection_key = (mode, selected_port)
if st.session_state.get("connection_key") != connection_key:
    # Release the previous serial connection when changing operating modes.
    close_serial_connection()
    with _MIC_LOCK:
        _MIC_QUEUE.clear()
        _MIC_STATE.update({"rms": 0.0, "peak": 0.0, "last_adc": 512, "error": None})
    st.session_state.latest = {
        "state": "UNKNOWN", "sound": 0, "button": 0,
        "sound_raw": None, "button_raw": None,
        "fw": "not detected", "uptime_ms": 0,
    }
    st.session_state.connection_key = connection_key
    st.session_state.connected_port = selected_port

if mode == "Physical Arduino Uno":
    if selected_port and auto_upload and selected_port not in st.session_state.upload_attempted:
        try:
            with st.spinner(f"First connection: compiling and uploading Arduino firmware to {selected_port}..."):
                upload_firmware(selected_port)
            st.session_state.upload_attempted.add(selected_port)
            st.session_state.serial_obj = open_serial(selected_port)
            st.success(f"Firmware uploaded and connected on {selected_port}.")
        except Exception as exc:
            st.session_state.upload_attempted.add(selected_port)
            st.error(f"Automatic firmware upload/connection failed: {exc}")
    elif selected_port and st.session_state.serial_obj is None:
        try:
            st.session_state.serial_obj = open_serial(selected_port)
        except Exception as exc:
            st.warning(f"Could not open {selected_port}: {exc}")
else:
    if st.session_state.serial_obj is None:
        try:
            st.session_state.serial_obj = open_wokwi_serial(selected_port)
            # Explicitly select virtual-microphone mode and seed silence.
            # Firmware is already safe before app.py connects.
            with _MIC_LOCK:
                _MIC_QUEUE.clear()
                _MIC_STATE.update({
                    "rms": 0.0, "peak": 0.0, "last_adc": 512, "error": None
                })
            st.session_state.serial_obj.write(b"SIM\\n")
            st.session_state.serial_obj.write(b"MIC,512,512,512,512\\n")
            time.sleep(0.15)
        except Exception as exc:
            st.warning(
                f"Could not connect to Wokwi serial bridge at {selected_port}: {exc}. "
                "Confirm the Wokwi VS Code simulation is running and wokwi.toml has "
                "rfc2217ServerPort = 4000."
            )
            st.session_state.serial_obj = None

# Browser microphone is available only in Wokwi mode. The WebRTC component
# disappears in Physical Arduino mode, closing the browser microphone track.
if mode == "Wokwi simulation":
    st.subheader("Laptop microphone → virtual A0 input")
    if webrtc_streamer is None:
        st.error("Install browser microphone support with: pip install streamlit-webrtc av numpy")
    else:
        st.caption(
            "Press START and allow microphone access. Live PCM waveform samples are "
            "converted to 10-bit ADC values and streamed to the Wokwi-only firmware."
        )
        mic_ctx = webrtc_streamer(
            key="wokwi-browser-microphone",
            mode=WebRtcMode.SENDONLY,
            audio_frame_callback=_browser_audio_callback,
            media_stream_constraints={"audio": True, "video": False},
            async_processing=True,
        )
        with _MIC_LOCK:
            mic_rms = float(_MIC_STATE["rms"])
            mic_peak = float(_MIC_STATE["peak"])
            mic_last_adc = int(_MIC_STATE["last_adc"])
            mic_error = _MIC_STATE["error"]
            queued_samples = len(_MIC_QUEUE)
        if mic_ctx.state.playing:
            st.success("Browser microphone active · virtual A0 sample: " + str(mic_last_adc) + "/1023")
            st.caption(f"Audio RMS: {mic_rms:.4f} · peak: {mic_peak:.4f} · queued ADC samples: {queued_samples}")
        else:
            st.info("Microphone stopped. Press START to request browser permission.")
        if mic_error:
            st.warning(f"Microphone capture error: {mic_error}")

        # Audio callback fills the thread-safe queue; the live fragment streams it.
else:
    # Clear any pending simulation samples. No microphone widget is rendered.
    with _MIC_LOCK:
        _MIC_QUEUE.clear()
        _MIC_STATE.update({"rms": 0.0, "peak": 0.0, "last_adc": 512, "error": None})

@st.fragment(run_every="100ms")
def live_dashboard():
    """Poll serial, forward mic ADC samples, and refresh only live metrics."""
    ser = st.session_state.serial_obj

    # Keep the Wokwi microphone stream moving at approximately the firmware's
    # 100 samples/second consumption rate. The WebRTC callback itself remains
    # mounted outside this fragment and is never restarted by dashboard ticks.
    if mode == "Wokwi simulation" and ser is not None and getattr(ser, "is_open", True):
        try:
            with _MIC_LOCK:
                batch = [_MIC_QUEUE.popleft() for _ in range(min(12, len(_MIC_QUEUE)))]
            if batch:
                payload = "MIC," + ",".join(str(v) for v in batch) + "\n"
                ser.write(payload.encode("ascii"))
        except Exception as exc:
            st.warning(f"Could not stream microphone samples to Wokwi: {exc}")

    # Drain a bounded amount of serial telemetry on each short fragment tick.
    if ser is not None:
        try:
            if not getattr(ser, "is_open", True):
                if mode == "Wokwi simulation":
                    ser = open_wokwi_serial(selected_port)
                else:
                    ser = open_serial(selected_port)
                st.session_state.serial_obj = ser

            for _ in range(40):
                if ser.in_waiting <= 0:
                    break
                raw = ser.readline().decode("utf-8", errors="ignore").strip()
                if not raw:
                    continue
                try:
                    packet = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                if packet.get("type") == "status":
                    st.session_state.latest = packet
                    st.session_state.last_status_time = datetime.now()
                elif packet.get("type") == "event":
                    event = packet.get("event", "EVENT")
                    state = packet.get("state", st.session_state.latest.get("state", "UNKNOWN"))
                    source = packet.get("source", "")
                    key = (packet.get("uptime_ms"), event, source)
                    if key != st.session_state.last_event_key:
                        st.session_state.last_event_key = key
                        item = {
                            "Time": datetime.now().strftime("%H:%M:%S"),
                            "Event": event.replace("_", " ").title(),
                            "State": state,
                            "Source": source.title(),
                        }
                        st.session_state.events.insert(0, item)
                        st.session_state.events = st.session_state.events[:100]
                        append_event(item["Event"], state, source)
        except (serial.SerialException, OSError) as exc:
            st.warning(f"Serial connection lost: {exc}")
            try:
                ser.close()
            except Exception:
                pass
            st.session_state.serial_obj = None

    latest = st.session_state.latest
    state = str(latest.get("state", "UNKNOWN")).upper()
    connected = (
        st.session_state.serial_obj is not None
        and getattr(st.session_state.serial_obj, "is_open", True)
    )

    sleep_count = sum(1 for e in st.session_state.events if "sleep" in e["Event"].lower())
    awake_count = sum(1 for e in st.session_state.events if "wake" in e["Event"].lower() or "active" in e["Event"].lower())
    total = sleep_count + awake_count
    sleep_pct = 100.0 * sleep_count / total if total else (100.0 if state == "SLEEP" else 0.0)
    awake_pct = 100.0 - sleep_pct

    status_color = "🟢" if connected else "🔴"
    c1, c2, c3 = st.columns([2, 1, 1])
    c1.metric("Connection", f"{status_color} {'Wokwi' if mode == 'Wokwi simulation' else (selected_port or 'No board')}")
    c2.metric("Current state", state)
    c3.metric("Uptime", f"{int(latest.get('uptime_ms', 0))/1000:.1f} s")

    a, b, c, d = st.columns(4)
    a.metric("Sleep share (event estimate)", f"{sleep_pct:.1f}%")
    b.metric("Awake share (event estimate)", f"{awake_pct:.1f}%")
    c.metric("Wake-up events", sum(1 for e in st.session_state.events if "wake" in e["Event"].lower()))
    d.metric("Sound / button input", f"{latest.get('sound', 0)} / {latest.get('button', 0)}")

    diag1, diag2, diag3 = st.columns(3)
    diag1.metric("Sound sensor A0 raw", str(latest.get("sound_raw", "—")))
    diag2.metric("Push button D3 raw", str(latest.get("button_raw", "—")))
    diag3.metric("Firmware version", str(latest.get("fw", "not detected")))

    st.subheader("Live sensor-node state")
    if state == "SLEEP":
        st.info("🌙 SLEEP — waiting for sound or button event")
    elif state == "AWAKE":
        st.success("☀️ AWAKE — active monitoring window")
    else:
        st.warning("Waiting for valid telemetry from Arduino...")
    st.caption("This project simulates duty cycling in firmware. The Uno continues polling its inputs; it is not yet using hardware deep-sleep.")
    if latest.get("fw") not in ("UNO-ANALOG-2", "UNO-ANALOG-3", "UNO-WOKWI-MIC-1"):
        st.warning("Waiting for project telemetry. Start Wokwi simulation or connect the physical Uno.")
    elif latest.get("button_raw") == 0 and state == "SLEEP":
        st.info("D3 is currently LOW. Check whether the pushbutton is stuck or wired permanently to GND.")


@st.fragment(run_every="2s")
def slower_history_panel():
    """Refresh heavier chart, event history and download controls less often."""
    latest = st.session_state.latest
    state = str(latest.get("state", "UNKNOWN")).upper()
    sleep_count = sum(1 for e in st.session_state.events if "sleep" in e["Event"].lower())
    awake_count = sum(1 for e in st.session_state.events if "wake" in e["Event"].lower() or "active" in e["Event"].lower())
    total = sleep_count + awake_count
    sleep_pct = 100.0 * sleep_count / total if total else (100.0 if state == "SLEEP" else 0.0)
    awake_pct = 100.0 - sleep_pct
    st.subheader("Duty-cycle overview")
    fig = go.Figure(go.Pie(labels=["Sleep", "Awake"], values=[sleep_pct, awake_pct], hole=0.62, sort=False))
    fig.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=10), showlegend=True)
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Recent wake-up events")
    if st.session_state.events:
        st.dataframe(pd.DataFrame(st.session_state.events), use_container_width=True, hide_index=True)
    else:
        st.info("No wake-up events received yet. Make a sound into the laptop microphone (Wokwi mode) or press the push button.")

    if LOG_FILE.exists():
        st.download_button("Download event history CSV", LOG_FILE.read_bytes(), file_name="field_sensor_events.csv", mime="text/csv")
    else:
        st.caption("CSV logging begins when the first event is received.")


live_dashboard()
slower_history_panel()

with st.expander("Troubleshooting"):
    st.markdown("""
    - If no COM port appears, reconnect the Uno and check Windows Device Manager.
    - If upload fails, check the selected COM port and close Arduino IDE Serial Monitor or other apps using it.
    - At silence, the sound input should settle near the ADC midpoint; sound should create waveform movement around 512.
    - Pushbutton D3 raw should be 1 when released and 0 only while pressed. Connect one side to D3 and the opposite side to GND.
    - Close Arduino IDE Serial Monitor or any other program using the same COM port.
    """)
