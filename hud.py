#!/usr/bin/env python3
"""Visor a pantalla completa con HUD estilo FPV sobre el vídeo del DJI Mini 2.
Vídeo: /tmp/dji_video (aoa_gadget.py). Telemetría: /tmp/dji_telemetry.json (telemetry.py).
Uso: sudo DISPLAY=:0 XAUTHORITY=$(ls /var/run/sddm/*) python3 hud.py [ancho alto]"""
import json, math, os, subprocess, sys, time

import cairo  # noqa: F401  (registra el tipo cairo.Context para gi)
import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst

W, H = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1920, 1080)
# Decodifica el VPU (OMX/Cedar), 5x más rápido que avdec_h265. Entrega 1280x736: recortar 16.
# La cola leaky tira fotogramas si el HUD se retrasa: nunca acumula retraso.
# El escalado a pantalla completa lo hace Xv (GPU) al agrandar la ventana con xdotool.
# El códec lo escribe aoa_gadget.py al servir vídeo: h264 (por defecto) o h265 (tras usar DJI Fly).
DEC = {"h264": "h264parse ! omxh264dec", "h265": "h265parse ! omxhevcvideodec"}
PIPE = ("fdsrc fd={fd} ! {dec} ! videocrop bottom=16 ! "
        "queue leaky=downstream max-size-buffers=2 max-size-bytes=0 max-size-time=0 ! "
        "videoconvert ! cairooverlay name=hud ! videoconvert ! xvimagesink sync=false")

GREEN, RED, AMBER = (0.55, 1, 0.55), (1, 0.25, 0.2), (1, 0.8, 0.2)
T, size = {}, [1280, 720]


def load():
    global T
    try:
        with open("/tmp/dji_telemetry.json") as f:
            T = json.load(f)
    except (OSError, ValueError):
        pass
    return True


def text(cr, s, x, y, sz=22, col=GREEN, align="l"):
    cr.select_font_face("DejaVu Sans Mono", 0, 1)
    cr.set_font_size(sz)
    ext = cr.text_extents(s)
    x -= {"l": 0, "c": ext.width / 2, "r": ext.width}[align]
    cr.move_to(x, y)
    cr.text_path(s)
    cr.set_source_rgba(0, 0, 0, 0.8)
    cr.set_line_width(4)
    cr.stroke_preserve()
    cr.set_source_rgb(*col)
    cr.fill()


def line(cr, x1, y1, x2, y2, col=GREEN, w=2):
    cr.set_source_rgba(0, 0, 0, 0.6)
    cr.set_line_width(w + 2)
    cr.move_to(x1, y1); cr.line_to(x2, y2); cr.stroke()
    cr.set_source_rgb(*col)
    cr.set_line_width(w)
    cr.move_to(x1, y1); cr.line_to(x2, y2); cr.stroke()


def horizon(cr, w, h, pitch, roll):
    cx, cy, ppd = w / 2, h / 2, h / 50  # píxeles por grado de pitch
    cr.save()
    cr.translate(cx, cy)
    cr.rotate(math.radians(-roll))
    for deg in range(-30, 31, 10):
        y = (pitch - deg) * ppd
        if abs(y) > h * 0.35:
            continue
        half = w * 0.16 if deg == 0 else w * 0.05
        gap = w * 0.04
        line(cr, -half - gap, y, -gap, y, w=3 if deg == 0 else 2)
        line(cr, gap, y, half + gap, y, w=3 if deg == 0 else 2)
        if deg:
            text(cr, f"{deg:+d}", half + gap + 8, y + 7, 16)
    cr.restore()
    line(cr, cx - 18, cy, cx - 6, cy); line(cr, cx + 6, cy, cx + 18, cy); line(cr, cx, cy - 6, cx, cy + 6)


def heading_tape(cr, w, yaw):
    hd = yaw % 360
    cx, y, ppd = w / 2, 40, w * 0.4 / 90
    for d in range(int(hd) - 45, int(hd) + 46):
        if d % 5:
            continue
        x = cx + (d - hd) * ppd
        big = d % 15 == 0
        line(cr, x, y, x, y + (14 if big else 7), w=2)
        if d % 45 == 0:
            text(cr, {0: "N", 90: "E", 180: "S", 270: "W"}.get(d % 360, str(d % 360)), x, y - 6, 18, align="c")
    text(cr, f"{hd:03.0f}°", cx, y + 42, 24, align="c")
    line(cr, cx, y + 16, cx, y + 20, w=3)


def side_box(cr, x, y, label, value, unit, align):
    text(cr, label, x, y - 30, 16, align=align)
    text(cr, value, x, y, 34, align=align)
    text(cr, unit, x, y + 24, 16, align=align)


def draw(_overlay, cr, _ts, _dur):
    w, h = size
    now = time.time()
    if not T or now - T.get("t_osd", 0) > 2:
        text(cr, "SIN TELEMETRÍA", w / 2, h / 2 - 60, 30, RED, "c")
        return
    horizon(cr, w, h, T["pitch"], T["roll"])
    heading_tape(cr, w, T["yaw"])
    spd = math.hypot(T["vx"], T["vy"]) * 3.6
    side_box(cr, 60, h / 2, "VEL", f"{spd:4.1f}", "km/h", "l")
    side_box(cr, w - 60, h / 2, "ALT", f"{T['alt']:5.1f}", "m", "r")
    vs = -T["vz"]
    text(cr, f"{'▲' if vs > 0.1 else '▼' if vs < -0.1 else '•'} {abs(vs):.1f} m/s", w - 60, h / 2 + 56, 18, align="r")

    b = T.get("batt", 100)  # hasta que llega el paquete de batería
    bc = RED if b <= 15 else AMBER if b <= 30 else GREEN
    if int(now * 2) % 2 or b > 15:
        text(cr, f"BAT {T.get('batt', '--'):>3}%  {T.get('volt', 0):.2f}V", 24, 90, 22, bc)
    text(cr, f"RC  {T.get('rc_batt', 0):3d}%", 24, 118, 18)
    link = T.get("link")
    lc = GREEN if link is None or link > 50 else AMBER if link > 25 else RED
    text(cr, f"SEÑAL {link if link is not None else '--'}%", w - 24, 90, 22, lc, "r")
    gc = GREEN if T["gps"] >= 8 else AMBER if T["gps"] >= 4 else RED
    text(cr, f"GPS {T['gps']:2d}", w - 24, 118, 18, gc, "r")
    text(cr, T["mode"], w - 24, 144, 18, align="r")

    m, s = divmod(int(T.get("flytime", 0)), 60)
    text(cr, f"T {m:02d}:{s:02d}", 24, h - 50, 20)
    text(cr, "MOTORES ON" if T.get("motors") else "MOTORES OFF", 24, h - 24, 18, AMBER if T.get("motors") else GREEN)
    d = T.get("dist")
    text(cr, f"H {d:5.0f} m" if d is not None else "H --", w - 24, h - 50, 20, align="r")
    if T["gps"]:
        text(cr, f"{T['lat']:.5f} {T['lon']:.5f}", w - 24, h - 24, 16, align="r")
    if b <= 15 and int(now * 2) % 2:
        text(cr, "BATERÍA BAJA", w / 2, h - 60, 30, RED, "c")
    if T.get("rec") and int(now * 2) % 2:
        text(cr, "● REC", w / 2, 130, 26, RED, "c")


def fullscreen():
    """Agranda la ventana de xvimagesink (clase GStreamer) a pantalla completa; Xv escala en GPU.
    Se repite cada 2 s porque xvimagesink puede redimensionarla al cambiar de caps."""
    ids = subprocess.run(["xdotool", "search", "--class", "GStreamer"], capture_output=True, text=True).stdout.split()
    for wid in ids:
        subprocess.run(["xdotool", "windowsize", wid, str(W), str(H), "windowmove", wid, "0", "0"])
    return True


def caps_changed(_overlay, caps):
    st = caps.get_structure(0)
    size[:] = [st.get_value("width"), st.get_value("height")]


def main():
    subprocess.run(["xset", "s", "off", "-dpms"], stderr=subprocess.DEVNULL)
    Gst.init(None)
    # abrir la FIFO hace que el gadget pida un IDR y anote el códec; esperarlo
    fifo = os.open("/tmp/dji_video", os.O_RDONLY | os.O_NONBLOCK)
    for _ in range(100):
        try:
            if time.time() - os.path.getmtime("/tmp/dji_video.codec") < 5:
                break
        except OSError:
            pass
        time.sleep(0.1)
    else:
        sys.exit("no llega vídeo")
    codec = open("/tmp/dji_video.codec").read().strip()
    print("códec", codec, flush=True)
    os.set_blocking(fifo, True)  # fdsrc: filesrc intenta seek en la FIFO y falla con OMX
    pipe = Gst.parse_launch(PIPE.format(fd=fifo, dec=DEC[codec]))
    hud = pipe.get_by_name("hud")
    hud.connect("draw", draw)
    hud.connect("caps-changed", caps_changed)
    load()
    GLib.timeout_add(200, load)
    GLib.timeout_add(2000, fullscreen)
    loop = GLib.MainLoop()
    bus = pipe.get_bus()
    bus.add_signal_watch()
    bus.connect("message::error", lambda _b, m: (print(m.parse_error()), loop.quit()))
    bus.connect("message::eos", lambda *_: loop.quit())
    pipe.set_state(Gst.State.PLAYING)
    try:
        loop.run()
    finally:
        pipe.set_state(Gst.State.NULL)


if __name__ == "__main__":
    main()
