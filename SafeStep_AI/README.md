# SafeStep AI — Adaptive Intelligent Safety Footwear Platform

**Full Project Title:** Adaptive AI-Based Smart Safety Footwear for Early Slip-Risk Detection and Personalized Hazard Warning.

SafeStep AI is an offline-capable Python & Streamlit engineering prototype combining **personalized gait analysis**, **adaptive per-user calibration**, **Random Forest slip-risk classification**, **uncertainty-gated consecutive-window decision making**, **haptic alert command preparation**, **AdaptiveFit digital footwear management**, and **ESP32 PySerial hardware readiness**.

---

## Key Capabilities

1. **Multi-User Profile & Demo Access (`app_pages/user_profiles.py`)**
   - Create, select, edit, and delete local user profiles stored in SQLite.
   - Quick Demo Access for immediate review demonstrations.
   - Every user has an isolated calibration baseline and AdaptiveFit history.

2. **Live Sensor Simulation & Acquisition (`modules/sensor_simulator.py`, `app_pages/live_monitoring.py`)**
   - Simulates **3 plantar FSR pressure sensors** (Heel, Mid-Foot, Toe in kPa) and a **6-axis MPU6050 IMU** (Accelerometer X/Y/Z in m/s², Gyroscope X/Y/Z in rad/s).
   - Five selectable gait scenarios: *Normal Walking*, *Unusual Pressure Distribution*, *Unstable Walking Pattern*, *Sudden Movement*, and *Irregular Gait Pattern*.
   - Configurable sampling frequency (10–50 Hz; 50 Hz intended hardware rate) and Raw/Normalized pressure display.

3. **Adaptive Personalized Calibration Engine (`modules/calibration.py`, `app_pages/calibration.py`)**
   - Learns each user's normal-walking baseline mean ($\mu$) and standard deviation ($\sigma$) across 17 biomechanical features.
   - Applies safe personalized standardization $z = (x - \mu) / (\sigma + \varepsilon)$ with low-variance protection.
   - Persists profiles per `user_id` in SQLite so users never overwrite each other.

4. **Machine Learning Pipeline (`models/train_model.py`, `modules/ai_model.py`)**
   - Trains a `RandomForestClassifier` (Scikit-learn, Joblib persistence) on 26 features (17 base gait features + 9 personalized z-score features).
   - Uses **subject-grouped non-overlapping episode splits** (`GroupShuffleSplit`) to prevent temporal window leakage.
   - Explicitly labels evaluation metrics as **synthetic-data testing**, not real-world clinical validation.

5. **Uncertainty-Based Risk Decision Engine (`modules/risk_engine.py`, `app_pages/ai_detection.py`)**
   - Evaluates class probabilities against configurable **Confidence Threshold**, **Risk Probability Threshold**, and **Consecutive Risk Windows** ($N$ windows).
   - Outputs three explicit states: **NORMAL (GREEN)**, **UNCERTAIN (AMBER)**, and **RISK CONFIRMED (RED)**.
   - Displays top contributing sensor features without claiming direct wet-floor or oil sensing.

6. **Alert & Vibration Command Management (`modules/alert_system.py`, `app_pages/alert_history.py`)**
   - Logs confirmed hazard events to SQLite with cooldown deduplication.
   - Prepares JSON vibration-motor activation commands (`{"cmd": "VIBRATE", "pwm": ..., "duration_ms": ..., "pattern": ...}`) for future ESP32 MOSFET driver dispatch.
   - Supports alert filtering, acknowledgement, CSV export, and downloadable Markdown session reports.

7. **AdaptiveFit Footwear Management (`modules/adaptive_fit.py`, `app_pages/adaptive_fit.py`)**
   - Software digital representation of the planned mechanical sliding-and-locking sole (`Small`, `Medium`, `Large`).
   - Computes recommended adjustment state from foot length (mm), foot width (mm), EU size, and fit preference, paired with an interactive sole schematic.

8. **ESP32 Hardware Serial Module (`modules/hardware_serial.py`, `app_pages/settings.py`)**
   - PySerial client supporting COM port enumeration, connect/disconnect/reconnect, JSON & CSV telemetry validation, and outgoing haptic command transmission.
   - Switches cleanly between **SIMULATION MODE** and **HARDWARE MODE** without requiring a physical COM port to start.

---

## Project Structure

```text
SafeStep_AI/
├── app.py                        # Streamlit entry point & navigation
├── config.py                     # Central configuration & feature definitions
├── requirements.txt              # Python dependencies
├── README.md                     # Documentation & setup guide
├── .streamlit/
│   └── config.toml               # Industrial dark-navy Streamlit theme
├── database/
│   ├── schema.sql                # 8-table SQLite schema
│   └── database.py               # Thread-safe CRUD & backup manager
├── modules/
│   ├── sensor_simulator.py       # 3x FSR + MPU6050 scenario simulator
│   ├── preprocessing.py          # Validation, normalization & windowing
│   ├── sensor_manager.py         # Unified Simulation/Hardware buffer manager
│   ├── feature_extraction.py     # 17 base + 9 personalized z-score features
│   ├── calibration.py            # Adaptive per-user baseline engine
│   ├── ai_model.py               # Joblib Random Forest inference wrapper
│   ├── risk_engine.py            # Uncertainty & consecutive-window gate
│   ├── alert_system.py           # Alert deduplication & haptic command prep
│   ├── hardware_serial.py        # ESP32 PySerial protocol module
│   ├── adaptive_fit.py           # Digital footwear fit & notch recommender
│   ├── analytics.py              # ML & monitoring metrics computation
│   └── report_generator.py       # CSV & Markdown session report export
├── app_pages/                    # Streamlit multi-page modules
├── models/
│   ├── train_model.py            # Leak-free synthetic dataset & RF trainer
│   ├── random_forest_model.joblib
│   └── model_metadata.json
├── data/
│   ├── sample_sensor_data.csv    # Generated synthetic telemetry sample
│   └── safestep_ai.db            # SQLite database (auto-initialized)
├── assets/
│   └── logo.png
├── utils/
│   ├── helpers.py                # Session state & Plotly industrial charts
│   └── styles.py                 # Custom CSS & top telemetry header
└── tests/
    ├── test_pipeline.py          # End-to-end backend & DB persistence tests
    └── test_app_ui.py            # Headless Streamlit AppTest suite
```

---

## Setup & Launch Instructions

1. **Navigate to the project directory:**
   ```bash
   cd SafeStep_AI
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **(Optional) Retrain the ML model & regenerate sample data:**
   ```bash
   python -m models.train_model
   ```

4. **Run automated tests:**
   ```bash
   pytest -v
   ```

5. **Launch the Streamlit application:**
   ```bash
   streamlit run app.py
   ```
   To demo without touching `data/safestep_ai.db`, point the app at a copy:
   ```bash
   cp data/safestep_ai.db /tmp/demo.db
   SAFESTEP_DB_PATH=/tmp/demo.db streamlit run app.py
   ```

6. **(Only when changing the 3D views) rebuild the bundle and run the JS checks:**
   ```bash
   cd frontend
   npm install
   npm run build   # writes ../assets/safestep_view.bundle.js
   npm test
   ```

---

## Dashboard design

The dashboard follows the calm dark style of wearable apps such as Oura and Whoop, with Linear-style chrome:

- **One hero status:** Normal, Uncertain or Slip risk, with one sentence and three meters in words:
  slip risk against its 60% gate, model confidence against its 70% gate, and risky windows in a row (3 needed).
- **One 3D stage** beside the hero, with a **Shoe view / Walker view** switch in the toolbar.
- **Exact numbers live under Details:** Trend, Pressure, Motion, Why this status and History tabs.
- **Colour only means state:** green NORMAL, amber UNCERTAIN, red RISK CONFIRMED.
- **Preview a state** (toolbar) pushes a scripted Normal, Uncertain or Near-slip window through the real model,
  risk engine and alert cooldown, for demos.

| State | Shoe view | Walker view |
|---|---|---|
| NORMAL | Heel-to-toe roll, green halo | Normal walk, green halo |
| UNCERTAIN | Amber vibration rings, "Haptic pulse" | Slower, cautious walk, amber ring at the right foot, "Haptic pulse" |
| RISK CONFIRMED | Near-slip slide, then caught; red alert above the shoe | Authored stumble-and-catch (never a fall), red alert above the head, then the cautious walk |

The default models are the SafeStep shoe and walker exported from Blender:

- **Shoe:** the `pad_heel`, `pad_mid` and `pad_toe` meshes glow independently with heel, mid-foot and toe pressure.
  The `imu` mesh anchors the haptic rings and pulse. Sensor placement is provisional.
- **Walker:**
  - NORMAL plays `walk`.
  - UNCERTAIN loops `walk_cautious` and plays the additive `alerted` head/neck reaction once on entry.
  - RISK CONFIRMED plays `stumble_catch` once per risk event, then returns to the cautious loop.

The legacy sneaker and Xbot remain as fallbacks. Without the optional clips, the walker uses walk + `sneak_pose` and a procedural stumble. To run with them:

```bash
SAFESTEP_SHOE_MODEL=sneaker.glb SAFESTEP_WALKER_MODEL=xbot.glb streamlit run app.py
```

The 3D source is in `frontend/` (three.js). Models are in `static/models/`, served by Streamlit static serving.
Sources and licenses are in [`assets/CREDITS.md`](assets/CREDITS.md).

---

## ESP32 Serial Telemetry Protocol

Expected JSON packet per sample (50 Hz target):
```json
{
  "heel": 120,
  "mid": 90,
  "toe": 145,
  "ax": 0.12,
  "ay": 0.05,
  "az": 9.81,
  "gx": 0.01,
  "gy": 0.02,
  "gz": 0.03
}
```
Outgoing alert vibration command:
```json
{
  "cmd": "VIBRATE",
  "pwm": 240,
  "duration_ms": 550,
  "pattern": "RAPID_TRIPLE"
}
```

---

## Prototype Scope & Limitations

- **Simulated Telemetry:** Unless an ESP32 COM stream is connected in *Hardware Mode*, all sensor readings come from the software gait simulator and are explicitly tagged as simulated.
- **Synthetic Model Evaluation:** Current ML accuracy/precision/recall/F1 metrics reflect held-out synthetic subjects only and must be re-validated once physical footwear hardware data is collected.
- **AdaptiveFit Digital Twin:** The AdaptiveFit module models mechanical sole adjustment states (`Small`, `Medium`, `Large`) in software; physical sole rails and locking actuators are part of the separate hardware build.
- **Hazard Scope:** FSR pressure and IMU motion sensors infer abnormal gait instability rather than directly measuring surface moisture, oil, or friction coefficients.

## Persistent storage (hosted Postgres)

By default the app uses a local SQLite file, which Streamlit Community Cloud may discard on a reboot or redeploy.
To keep data, add a Postgres connection URL as a top-level secret (app **Settings → Secrets**, or `.streamlit/secrets.toml` locally, which git ignores) and reboot the app:

```toml
DATABASE_URL = "postgresql://user:password@host/dbname?sslmode=require"
```

- Tables and the two demo wearers are created on first start. Existing SQLite data is not copied.
- If the URL is set but the database can't be reached, the app shows an error rather than falling back to SQLite.
- Postgres keeps about the newest 200,000 raw sensor samples. Profiles, calibrations, windows and alerts are not trimmed.
- **Device settings → Storage** shows which database is in use and downloads a backup as a SQLite file.
- `SAFESTEP_TEST_DATABASE_URL=<url> pytest` runs the database tests on Postgres too, in a temporary schema.
