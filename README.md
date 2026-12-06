# Wake-Up Duty Cycling for Field Sensors

**An Arduino-based low-power sensor node that wakes on detected sound or a manual button press, performs a short active cycle, and then returns to sleep mode.**

## Overview

Field-deployed sensor nodes often need to operate for long periods with limited power. Keeping every component active continuously can waste energy.

This project demonstrates a simple **event-driven duty-cycling system** using an Arduino Uno R3. The node stays in a low-activity sleep state and switches to an active state when it detects a sound event or receives a manual wake-up command.

A Streamlit dashboard provides a computer-based interface for monitoring the node's serial output.

## Project Objectives

- Demonstrate event-driven wake-up behaviour.
- Reduce unnecessary active time using a timed duty cycle.
- Detect sound using an analog microphone sensor.
- Provide a manual wake-up mechanism using a pushbutton.
- Indicate system states using LEDs.
- Provide an audible indication using a buzzer.
- Display sensor and system information through a Streamlit dashboard.

## Hardware Components

| Component | Purpose |
|---|---|
| Arduino Uno R3 | Main microcontroller |
| Analog sound sensor | Detects changes in surrounding sound |
| Pushbutton | Manual wake-up input |
| Green LED | Indicates active state |
| Red LED | Indicates sleep state |
| Active buzzer | Audible wake-up indication |
| Breadboard and jumper wires | Circuit connections |
| USB cable | Power, programming and serial communication |

## Circuit Connections

| Component pin | Arduino pin |
|---|---|
| Sound sensor AO | A0 |
| Sound sensor DO | Not connected |
| Sound sensor VCC | 5V |
| Sound sensor GND | GND |
| Pushbutton | D3 and GND |
| Green LED | D8 through 330Ω resistor |
| Red LED | D9 through 330Ω resistor |
| Active buzzer (+) | D10 |
| Active buzzer (−) | GND |

**Note:** The pushbutton uses the Arduino's internal pull-up configuration. The LEDs must use current-limiting resistors.

## System Working

The project follows a simple state-based operating cycle:

1. **Sleep state:** The node remains in its low-activity state. The red LED indicates this state.
2. **Event detection:** The Arduino monitors the analog sound sensor for changes in signal amplitude. A button press can also request a wake-up.
3. **Wake-up:** When a valid event is detected, the node enters its active state.
4. **Active state:** The green LED indicates activity, and the buzzer provides an audible indication.
5. **Return to sleep:** After the configured active period, the node returns to the sleep state.

The current prototype uses an approximately **8-second active window**.

## Sound Detection

The microphone module produces an analog signal whose resting voltage can vary around a baseline. Therefore, the raw analog reading alone is not a reliable measurement of sound intensity.

The firmware uses a peak-to-peak measurement over a sampling window:

`Sound amplitude = Maximum ADC reading - Minimum ADC reading`

This helps distinguish changes in sound from the microphone's resting DC bias.

The sound threshold is configurable in the Arduino firmware and requires calibration for the microphone module and surrounding environment.

## Software

- **Arduino C/C++:** Sensor reading, event detection, state transitions and output control.
- **Arduino CLI:** Firmware compilation and uploading.
- **Python:** Dashboard application runtime.
- **Streamlit:** Web-based monitoring dashboard.
- **Serial communication:** Transfers Arduino status and event data to the dashboard.

## Project Structure

```text
Wake_Up_Duty_Cycling_Project/
│
├── app.py
├── requirements.txt
│
└── firmware/
    └── field_sensor_node/
        └── field_sensor_node.ino
```

## Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/YOUR_REPOSITORY.git
cd YOUR_REPOSITORY
```

### 2. Install Python dependencies

```bash
python -m pip install -r requirements.txt
```

### 3. Connect the Arduino Uno

Connect the Arduino Uno to your computer using USB.

Check the available serial ports:

```bash
arduino-cli board list
```

### 4. Compile the firmware

```bash
arduino-cli compile --fqbn arduino:avr:uno ./firmware/field_sensor_node
```

### 5. Upload the firmware

Replace `COM7` with the serial port assigned to your Arduino:

```bash
arduino-cli upload -p COM7 --fqbn arduino:avr:uno ./firmware/field_sensor_node
```

Close other applications using the Arduino's serial port before uploading or starting the dashboard.

### 6. Run the dashboard

```bash
python -m streamlit run app.py
```

Open the local URL displayed in the terminal.

## Current Development Status

The prototype has been tested with an Arduino Uno, analog sound sensor, pushbutton, LEDs and active buzzer.

Implemented and tested during development:

- Arduino firmware compilation and upload.
- Analog microphone input through A0.
- Manual wake-up input through D3.
- LED-based state indication.
- Buzzer output.
- Timed active-state operation.
- Serial communication with the computer.

**Ongoing calibration:** The analog sound sensor's response to background noise and music needs further calibration. The sound threshold should not be considered universally calibrated.

## Limitations

- The current prototype is a demonstration, not a fully optimized ultra-low-power field deployment.
- The Arduino Uno is not being placed into a verified hardware sleep mode in this prototype; the sleep state represents the project's duty-cycling logic.
- The analog microphone module is sensitive to environmental noise and requires threshold calibration.
- The dashboard requires a USB serial connection to the Arduino.
- Power consumption has not yet been characterized with dedicated measurement equipment.

## Future Improvements

- Implement actual microcontroller low-power sleep modes.
- Measure and compare power consumption across operating states.
- Improve sound detection using adaptive noise filtering.
- Add battery-powered operation.
- Introduce wireless communication for remote monitoring.
- Test the system under different environmental conditions.

## Learning Outcomes

This project explores:

- Embedded systems programming.
- Arduino GPIO and analog input.
- Event-driven system design.
- State machines and duty cycling.
- Serial communication.
- Python-based hardware monitoring.
- Basic sensor signal processing.

## License

This project is intended for educational and learning purposes. Add a license file if you want to define how others may use, modify or distribute the code.


## Laptop microphone in Wokwi (simulation-only)

The Wokwi diagram no longer contains a potentiometer. In Wokwi mode, the browser microphone is captured with WebRTC; `app.py` converts the PCM waveform to 10-bit ADC samples and sends batches over the Wokwi RFC2217 serial bridge. The separate `firmware/wokwi_sim/wokwi_sim.ino` consumes those samples as virtual A0 readings. Silence is centered near 512; sound moves the readings above and below 512.

This is a software-injected virtual A0 input, not a physical electrical connection from the laptop microphone. The original `firmware/field_sensor_node/field_sensor_node.ino` is preserved unchanged and is the ONLY sketch compiled/uploaded by the Physical Arduino mode. Wokwi simulation uses only `firmware/wokwi_sim/wokwi_sim.ino`.

### Build and run Wokwi

1. Install dependencies: `pip install -r requirements.txt`
2. Build the simulation firmware: run `build_wokwi.bat` from the project folder.
3. Start the Wokwi simulation in VS Code. The RFC2217 bridge uses port 4000.
4. Start the dashboard: `python -m streamlit run app.py`
5. Select Wokwi Simulation and press START in the browser microphone panel.
6. In Physical Arduino mode, the microphone panel is not rendered and the original physical sketch is used.
