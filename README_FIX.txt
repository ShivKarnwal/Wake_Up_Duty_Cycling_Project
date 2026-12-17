WOKWI STARTUP FIX

Wokwi loads the compiled HEX referenced by wokwi.toml:
build/wokwi_sim.ino.hex. Editing the .ino alone does not change a simulation
that is still using an old HEX. Rebuild is mandatory.

The corrected Wokwi sketch:
- enables virtual microphone mode from boot
- initializes virtual A0 to 512 (silence)
- calibrates from the virtual midpoint, not floating A0
- keeps A0 at 512 when no browser microphone samples arrive

STEPS
1. Stop the current Wokwi simulation.
2. Replace app.py and firmware/wokwi_sim/wokwi_sim.ino with these files.
3. Run build_wokwi.bat from this folder and wait for a successful compile.
4. Restart Wokwi. It reads build/wokwi_sim.ino.hex from wokwi.toml.
5. Only then run: python -m streamlit run app.py

Expected before app.py starts: red LED ON, green LED OFF, state SLEEP.
