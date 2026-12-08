# glassear-dji

Live video from a **DJI Mini 2** on a **Radxa Cubie A7Z**, with an FPV-style telemetry HUD on top, and no DJI app needed.
It also works in passthrough mode: a phone running DJI Fly keeps working while the Radxa shows the same feed.

![HUD](docs/hud1.jpg)

**Installation:** see [docs/INSTALL.md](docs/INSTALL.md).

## How it works

The RC-N1 controller is a USB host and expects an Android phone in **Android Open Accessory (AOA)** mode.
`aoa_gadget.py` makes the Radxa impersonate that phone with a configfs + FunctionFS gadget (18d1:2d00).

- **Controller USB framing:** `55 cc <channel> 57` + le32 length. Channel `0x49` = DUML, `0x4A` = video.
- **With no phone attached:** the DUML packets that request an ACK must be ACKed, or the drone sends no video.
- **Requesting an IDR frame** (captured from DJI Fly): DUML to `0x0e`, set `01` id `01`, payload `00 00000000 24000000 2400` sent twice, then the same with `0x04` one second later.
- **Codec:** H.264 1280x720 by default. Once DJI Fly connects, the drone switches to H.265.
- **Telemetry** (`telemetry.py`):

  | DUML packet | Contents |
  |---|---|
  | `03/43` | OSD: position, height, speeds, attitude, flight mode, GPS |
  | `03/44` | Home point |
  | `0d/02` | Battery: mV, mA, % |
  | `09/08` | Link quality |
  | `06/1e` | Controller battery |

- **Controller shutter button without a phone:** the button state is bit `0x40` of byte 12 in the controller's `06/05` packet (sent about 10 times per second). DJI Fly reads that bit and sends the camera command itself. With no phone attached, `aoa_gadget.py` does the same:
  - **Short press:** take a photo (`02/01 01`).
  - **Long press (more than 1 s):** start recording (`02/e1 01` to switch to video mode, then `02/02 01`) or stop it (`02/02 00`, then `02/e1 05` to switch back to photo mode).
  - The HUD shows `● REC` while recording.
- **Third USB channel:** frames starting `55 cc 30 75` appear once DJI Fly is connected (file and thumbnail transfer). They are recognised and skipped.
- **Viewer** (`hud.py`): GStreamer with hardware decoding (OMX/Cedar VPU). The HUD is drawn with cairo, and Xv scales the image to fullscreen.

## Hardware

- **Radxa Cubie A7Z** (Allwinner A733, Debian 11).
- **Controller:** connected to the USB-C OTG port (`usbc0`) through a [Type-C USB/PWR splitter](https://es.aliexpress.com/item/1005005514513669.html) ("Type-C interface power distributor", about €5). The splitter powers the Radxa and passes the controller's data through.
- **Optional:** an Android phone with DJI Fly on the Radxa's USB 3.0 port (passthrough mode). On the phone, set "USB controlled by: connected device".

## Usage

```sh
sudo /home/radxa/start.sh   # gadget in passthrough mode + HUD (restarts by itself when the codec changes)
```

To start the pieces separately:

```sh
sudo sh -c "cd /home/radxa; UDC=4100000.udc-controller python3 aoa_gadget.py"   # add PROXY=1 for the phone
sudo DISPLAY=:0 XAUTHORITY=$(ls /var/run/sddm/*) python3 hud.py
```

`RCLOG=/path` (for example `sudo env RCLOG=/home/radxa/rc_ts.log /home/radxa/start.sh`) logs every packet from the controller with a timestamp. Use it to find new commands.

`/tmp/dji_cmd` accepts commands, one per line:
- `dst type set id [payload_hex]`: send a raw DUML packet.
- `iframe`: request an IDR frame.

## Files

| File | Purpose |
|---|---|
| `aoa_gadget.py` | AOA gadget, controller protocol parser, ACKs, video to `/tmp/dji_video`, phone passthrough |
| `telemetry.py` | Decodes DUML telemetry into `/tmp/dji_telemetry.json`. `python3 telemetry.py` runs a self-check. |
| `hud.py` | Fullscreen viewer with the HUD |
| `start.sh` | Starts everything |
| `view.sh` | Simple viewer without the HUD (software decoding, H.265) |
| `spspps.py` | H.264 SPS/PPS generator (an experiment, no longer needed) |

## To do

- The battery percentage offset (`0d/02`, byte 26) was inferred from captures; it is not documented anywhere.
- Flight time is not verified.

Personal research project. Not affiliated with DJI.
