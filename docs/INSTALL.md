# Installation

Tested on a **Radxa Cubie A7Z** with Radxa's Debian 11 (bullseye) image, kernel `5.15.147-7-a733`.
The commands are run on the Radxa as user `radxa`.

## 1. Get the files

The scripts use fixed paths under `/home/radxa`, so put them there:

```sh
cd /home/radxa
git clone https://github.com/elblogbruno/glassear-dji.git
cp glassear-dji/*.py glassear-dji/*.sh .
chmod +x start.sh view.sh
```

## 2. Packages

```sh
sudo apt update
sudo apt install python3-gi python3-gi-cairo python3-cairo gir1.2-gstreamer-1.0 python3-usb \
    gstreamer1.0-tools gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-x \
    x11-xserver-utils xdotool
```

| Package | Why |
|---|---|
| `python3-gi`, `python3-gi-cairo`, `python3-cairo`, `gir1.2-gstreamer-1.0` | GStreamer and cairo from Python (`hud.py`) |
| `python3-usb` | Talking to the phone in passthrough mode (`PROXY=1`) |
| `gstreamer1.0-plugins-good` | `cairooverlay`, `videocrop` |
| `gstreamer1.0-plugins-bad` | `h264parse`, `h265parse` |
| `gstreamer1.0-x` | `xvimagesink` |
| `xdotool`, `x11-xserver-utils` | Fullscreen window and keeping the screen awake (`xset`) |

**Hardware decoding** (`omxh264dec` / `omxhevcvideodec`) comes from Radxa's `libgstreamer-openmax-allwinner` and `libcedarc-dev-2.0.0-arm64`, which ship with the image. To check:

```sh
gst-inspect-1.0 omxhevcvideodec
```

If it is missing, install those two packages from Radxa's repository (`radxa-repo.github.io/a733-bullseye`).

**If `apt` fails with a 404 on `bullseye-security`:** the `deb.debian.org` mirror no longer serves it on some images. Change that line in `/etc/apt/sources.list` to `http://security.debian.org/debian-security bullseye-security main`, or download the individual `.deb` files from `security.debian.org`.

## 3. Wiring

The splitter used is a [Type-C USB/PWR splitter](https://es.aliexpress.com/item/1005005514513669.html) ("Type-C interface power distributor", sold for the Raspberry Pi 4, about €5). It has three USB-C ports:

| Splitter port | Connects to |
|---|---|
| Top (`RP14`) | Radxa USB-C OTG port (`usbc0`) |
| `USB` | DJI RC-N1 controller (data) |
| `PWR` | 5 V USB-C power supply |

```
                      ┌──────────────────────┐
Radxa usbc0 ◀──USB-C──┤ RP14                 │
                      │      USB      PWR    │
                      └───────┬────────┬─────┘
             DJI RC-N1 ───────┘        └─────── 5 V power supply

Android phone with DJI Fly (optional) ──▶ Radxa USB 3.0
```

- The controller is the USB host. The Radxa's OTG port has no VBUS output, so power comes from the splitter's `PWR` port.
- **Phone:** in the phone's USB preferences notification, set "USB controlled by: **connected device**" and "Use USB for: **no data transfer**". If the phone ends up as host, unplug it and plug it back in.
- ⚠️ **Do not write to `/sys/class/typec/port*/port_type`.** On this board it reboots the system.

## 4. First run (no phone)

```sh
sudo sh -c "cd /home/radxa; UDC=4100000.udc-controller python3 aoa_gadget.py"
```

Turn on the controller and the drone:
- The log should show `ep0 evento ENABLE` and a `duml=… video=…` line with video increasing.
- The controller's AOA strings are saved to `/home/radxa/rc_strings.json`. **Passthrough mode needs this file.** It contains the controller's serial number, so do not publish it.

In another terminal, check the video:

```sh
sudo DISPLAY=:0 XAUTHORITY=$(ls /var/run/sddm/*) python3 /home/radxa/hud.py
```

`XAUTHORITY` points to the login screen's X session (SDDM), because the image runs no desktop session.

## 5. Normal use

```sh
sudo /home/radxa/start.sh
```

This starts the gadget in passthrough mode (`PROXY=1`) and the HUD inside a loop that restarts it, for example when DJI Fly switches the video from H.264 to H.265.
- Logs: `/home/radxa/aoa.log` and `/home/radxa/hud.log`.
- Telemetry: `/tmp/dji_telemetry.json`.

## 6. Start on boot (optional)

```sh
sudo tee /etc/systemd/system/glassear-dji.service >/dev/null <<'EOF'
[Unit]
Description=DJI Mini 2 video + HUD
After=display-manager.service

[Service]
Type=forking
ExecStartPre=/bin/sleep 10
ExecStart=/home/radxa/start.sh

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl enable --now glassear-dji
```

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Black screen | The screen went to sleep (DPMS). `hud.py` disables it; by hand: `xset dpms force on; xset s off -dpms` |
| Video corrupted or grey | The decoder is missing a reference frame. The gadget requests an IDR on its own; you can also run `echo iframe > /tmp/dji_cmd` |
| "SIN TELEMETRÍA" on the HUD | No OSD packets arrive: the drone is off or out of range, or two copies of `aoa_gadget.py` are running (`pgrep -af aoa_gadget`) |
| `video=0` in `aoa.log` | The drone is off or not linked to the controller |
| DJI Fly stays on the "connection guide" | The phone did not enumerate as a device: check `lsusb` and step 3 |
| Lag | Make sure the hardware decoder is used: `hud.log` should not mention `avdec` |
