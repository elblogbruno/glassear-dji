#!/usr/bin/env python3
"""Radxa se hace pasar por un móvil Android en modo AOA para el mando DJI RC-N1.
Uso: sudo UDC=4100000.udc-controller python3 aoa_gadget.py [volcado_duml.bin]"""
import telemetry
import collections, json, os, queue, struct, sys, threading, subprocess, time

G = "/sys/kernel/config/usb_gadget/aoa"
FFS = "/dev/ffs-aoa"
UDC = os.environ.get("UDC", "6a00000.xhci2-controller")  # OTG/splitter: 4100000.udc-controller
OUT = sys.argv[1] if len(sys.argv) > 1 else None  # volcado DUML opcional (~70 MB/h)


def w(path, val):
    with open(path, "w") as f:
        f.write(val)


def setup_gadget():
    subprocess.run("modprobe libcomposite; modprobe usb_f_fs", shell=True)
    if os.path.exists(G):
        teardown()
    os.makedirs(G + "/strings/0x409")
    w(G + "/idVendor", "0x18d1")   # Google
    w(G + "/idProduct", os.environ.get("PID", "0x2d00"))  # 0x2d00 = AOA; 0x4ee1 = móvil normal (fuerza handshake)
    w(G + "/bcdUSB", "0x0200")
    w(G + "/strings/0x409/manufacturer", "Google")
    w(G + "/strings/0x409/product", "Android")
    w(G + "/strings/0x409/serialnumber", "0123456789ABCDEF")
    os.makedirs(G + "/configs/c.1/strings/0x409")
    w(G + "/configs/c.1/strings/0x409/configuration", "accessory")
    w(G + "/configs/c.1/MaxPower", "100")
    os.makedirs(G + "/functions/ffs.aoa")
    os.symlink(G + "/functions/ffs.aoa", G + "/configs/c.1/ffs.aoa")
    os.makedirs(FFS, exist_ok=True)
    subprocess.run(["mount", "-t", "functionfs", "aoa", FFS], check=True)


def teardown():
    subprocess.run(f"echo '' > {G}/UDC; umount {FFS}; rm -f {G}/configs/c.1/ffs.aoa;"
                   f"rmdir {G}/configs/c.1/strings/0x409 {G}/configs/c.1 {G}/functions/ffs.aoa "
                   f"{G}/strings/0x409 {G}", shell=True, stderr=subprocess.DEVNULL)


def descriptors():
    intf = bytes([9, 4, 0, 0, 2, 0xFF, 0xFF, 0, 1])
    def ep(addr, mps):
        return bytes([7, 5, addr, 2]) + struct.pack("<H", mps) + b"\0"
    comp = bytes([6, 0x30, 0, 0, 0, 0])
    fs = intf + ep(0x81, 64) + ep(0x02, 64)
    hs = intf + ep(0x81, 512) + ep(0x02, 512)
    ss = intf + ep(0x81, 1024) + comp + ep(0x02, 1024) + comp
    # HAS_FS|HAS_HS|HAS_SS|ALL_CTRL_RECIP|CONFIG0_SETUP
    flags = 1 | 2 | 4 | 64 | 128
    body = struct.pack("<IIII", flags, 3, 3, 5) + fs + hs + ss
    hdr = struct.pack("<II", 3, 8 + len(body))  # MAGIC_V2
    d = hdr + body
    s = b"Accessory\0"
    strs = struct.pack("<IIIIH", 2, 16 + 2 + len(s), 1, 1, 0x0409) + s
    return d, strs


AOA = {51: "GET_PROTOCOL", 52: "SEND_STRING", 53: "START", 54: "REGISTER_HID",
       58: "SET_AUDIO_MODE"}


def ep0_loop(ep0):
    while True:
        try:
            buf = os.read(ep0, 12 * 4)
        except OSError as e:  # UDC desligado durante re-enumeración
            print("ep0:", e, flush=True); time.sleep(0.3)
            continue
        for i in range(0, len(buf), 12):
            rt, req, val, idx, ln, typ = struct.unpack("<BBHHHB3x", buf[i:i + 12])
            if typ != 4:  # 4 = SETUP
                print("ep0 evento", {0: "BIND", 1: "UNBIND", 2: "ENABLE", 3: "DISABLE",
                                     5: "SUSPEND", 6: "RESUME"}.get(typ, typ), flush=True)
                continue
            name = AOA.get(req, "?")
            if rt & 0x80:  # IN
                if req == 51:
                    os.write(ep0, struct.pack("<H", 2)[:ln])  # AOA v2
                else:
                    os.read(ep0, 0)  # stall
                print(f"SETUP IN  rt={rt:#x} req={req}({name}) val={val} idx={idx} len={ln}", flush=True)
            else:
                try:
                    data = os.read(ep0, ln) if ln else os.read(ep0, 0)
                except OSError as e:  # p.ej. START sin data stage
                    data = b""
                    print("ep0:", e, flush=True)
                txt = data.rstrip(b"\0").decode(errors="replace")
                print(f"SETUP OUT rt={rt:#x} req={req}({name}) val={val} idx={idx} data={txt!r}", flush=True)
                if req == 52:
                    RC_STRINGS[idx] = data.hex()
                    json.dump(RC_STRINGS, open("/home/radxa/rc_strings.json", "w"))
                elif req == 53:
                    threading.Thread(target=reenumerate_accessory, daemon=True).start()


RC_STRINGS = {}
TSLOG = open("/home/radxa/fly_ts.log", "a")
RCLOG = open(os.environ["RCLOG"], "a", buffering=1) if os.environ.get("RCLOG") else None


def reenumerate_accessory():
    """Tras AOA START, el móvil real reaparece como 18d1:2d00."""
    time.sleep(0.2)
    w(G + "/UDC", "")
    w(G + "/idProduct", "0x2d00")
    time.sleep(0.5)
    w(G + "/UDC", UDC)
    print("re-enumerado como 18d1:2d00", flush=True)


FIFO = "/tmp/dji_video"   # Annex B (H.264/H.265) para ffplay
READSZ = int(os.environ.get("READSZ", "512"))  # musb (OTG) pierde datos con lecturas > 512
CH_DUML, CH_VIDEO = 0x49, 0x4A
FRAMES = {(CH_DUML, 0x57), (CH_VIDEO, 0x57), (0x30, 0x75)}  # (canal, 4º byte) de las cabeceras 55 cc


def crc(data, init, poly):
    c = init
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ poly if c & 1 else c >> 1
    return c


def duml(src, dst, seq, typ, cset, cid, payload=b""):
    hdr = struct.pack("<BH", 0x55, (13 + len(payload)) | 0x400)
    body = hdr + bytes([crc(hdr, 0x77, 0x8C)]) + struct.pack("<BBHBBB", src, dst, seq, typ, cset, cid) + payload
    return body + struct.pack("<H", crc(body, 0x3692, 0x8408))


def wrap(frame, ch=CH_DUML):
    w = bytes([0x55, 0xCC, ch, 0x57]) + struct.pack("<I", len(frame)) + frame
    return w + b"\0" * (-len(w) % 512)


class Video:
    """Escribe vídeo en la FIFO si hay lector; guarda los parameter sets para reenganchar."""
    def __init__(self):
        if not os.path.exists(FIFO):
            os.mkfifo(FIFO)
        os.chmod(FIFO, 0o666)
        self.bytes = 0
        self.q = queue.Queue(maxsize=1024)  # ~1 s de holgura; si se llena, se vacía y se resincroniza
        self.resync = False
        threading.Thread(target=self._pump, daemon=True).start()

    def write(self, chunk):
        """Nunca bloquea: si el lector va lento se descarta, el USB del mando no puede esperar."""
        self.bytes += len(chunk)
        try:
            self.q.put_nowait(chunk)
        except queue.Full:  # perder vídeo corrompe todo hasta el próximo IDR: tirar la cola y pedir uno
            self.resync = True

    def _pump(self):
        fd, asked = None, 0.0
        while True:
            chunk = self.q.get()
            if self.resync:
                while not self.q.empty():
                    self.q.get_nowait()
                self.resync, started, asked = False, False, 0.0
                print("vídeo: cola llena, resincronizando con IDR", flush=True)
                continue
            if fd is None:
                try:  # ¿hay lector? (open no bloqueante falla con ENXIO si no)
                    fd = os.open(FIFO, os.O_WRONLY | os.O_NONBLOCK)
                    os.set_blocking(fd, True)
                    started = False
                except OSError:
                    continue
            if not started:
                k, codec = chunk.find(b"\x00\x00\x00\x01\x40\x01"), "h265"  # VPS (HEVC, tras usar DJI Fly)
                if k < 0:
                    k, codec = chunk.find(b"\x00\x00\x00\x01\x67"), "h264"  # SPS (H.264, por defecto)
                if k < 0:
                    if time.time() - asked > 1 and EP_IN is not None:
                        request_keyframe(EP_IN)  # lector nuevo: pedir IDR
                        asked = time.time()
                    continue
                chunk, started = chunk[k:], True
                with open(FIFO + ".codec", "w") as f:  # lo lee hud.py para elegir decodificador
                    f.write(codec)
            elif chunk.find(b"\x00\x00\x00\x01\x40\x01" if codec == "h264" else b"\x00\x00\x00\x01\x67") >= 0:
                # DJI Fly cambió el códec: cerrar la FIFO (EOS en hud.py, que se relanza con el nuevo)
                os.close(fd); fd = None
                continue
            try:
                os.write(fd, chunk)
            except OSError:
                os.close(fd); fd = None


_lock = threading.Lock()


def send(ep_in, data):
    with _lock:
        os.write(ep_in, data)


EP_IN = None


def request_keyframe(ep_in, seq=[0x4000]):
    """Lo que hace DJI Fly al ver errores: 2x DUML a 0x0e, set 01 id 01, flag 0x24 = pedir IDR.
    El dron responde con VPS/SPS/PPS+IDR en ~70 ms. Luego confirma con 0x04."""
    def pkt(flag):
        seq[0] = (seq[0] + 1) & 0xFFFF
        return wrap(duml(0x02, 0x0E, seq[0], 0x00, 0x01, 0x01, bytes([0, 0, 0, 0, 0, flag, 0, 0, 0, flag, 0])))
    send(ep_in, pkt(0x24)); send(ep_in, pkt(0x24))
    threading.Timer(1.0, lambda: send(ep_in, pkt(0x04))).start()


def cmd_loop(ep_in):
    """FIFO /tmp/dji_cmd: 'dst type set id [payload_hex]' por línea, o 'iframe'."""
    path, seq = "/tmp/dji_cmd", 0x5000
    if not os.path.exists(path):
        os.mkfifo(path)
    os.chmod(path, 0o666)
    while True:
        with open(path) as f:
            for line in f:
                a = line.split()
                if not a:
                    continue
                if a[0] == "iframe":
                    request_keyframe(ep_in)
                elif a[0] == "corrupt":  # fuerza errores en el vídeo del móvil
                    PHONE.drop = int(a[1]) if len(a) > 1 else 60
                    TSLOG.write(f"{time.time():.3f} CORRUPT\n"); TSLOG.flush()
                else:
                    dst, typ, cset, cid = (int(x, 16) for x in a[:4])
                    seq += 1
                    send(ep_in, wrap(duml(0x02, dst, seq, typ, cset, cid, bytes.fromhex(a[4]) if len(a) > 4 else b"")))
                print("CMD enviado:", line.strip(), flush=True)


def rx_loop(ep_in):
    vid, buf, n = Video(), b"", collections.Counter()
    out = open(OUT, "wb") if OUT else None
    last = time.time()
    fd = os.open(FFS + "/ep2", os.O_RDONLY)
    while True:
        try:
            raw = os.read(fd, READSZ)
            buf += raw
            if PHONE.ep_out is not None:
                PHONE.forward(raw)
        except OSError as e:  # el mando se desconecta/reconecta
            print("ep2:", e, flush=True)
            buf = b""; time.sleep(0.5)
            continue
        j = 0
        while j + 8 <= len(buf):
            if not (buf[j:j + 2] == b"\x55\xcc" and (buf[j + 2], buf[j + 3]) in FRAMES):
                # relleno a 512 (no siempre está) o basura: buscar la siguiente cabecera
                k = j
                while True:
                    k = buf.find(b"\x55\xcc", k + 1)
                    if k < 0 or (k + 3 < len(buf) and tuple(buf[k + 2:k + 4]) in FRAMES):
                        break
                end = k if k >= 0 else len(buf) - 3
                if buf[j:end].strip(b"\0"):
                    n["resync"] += 1
                    if n["resync"] <= 8:  # depuración
                        print(f"RESYNC j={j} salto={end - j} prev={buf[max(0, j - 24):j].hex()} aqui={buf[j:j + 48].hex()}", flush=True)
                j = max(end, j + 1) if k >= 0 else end
                if k < 0:
                    break
                continue
            ch, ln = buf[j + 2], struct.unpack_from("<I", buf, j + 4)[0]
            if j + 8 + ln > len(buf):
                break
            body = buf[j + 8:j + 8 + ln]
            j += 8 + ln
            n[ch] += 1
            if ch == CH_VIDEO:
                vid.write(body)
                if b"\x00\x00\x00\x01\x40\x01" in body:
                    TSLOG.write(f"{time.time():.3f} VPS\n"); TSLOG.flush()
            elif ch == 0x30 and RCLOG:  # canal que aparece con DJI Fly (¿miniaturas?): solo registrar
                RCLOG.write(f"{time.time():.3f} CH30 len={ln} {body[:48].hex()}\n")
            elif ch == CH_DUML:
                k = 0  # un bloque puede llevar varios paquetes DUML seguidos
                while k + 13 <= len(body) and body[k] == 0x55:
                    dl = struct.unpack_from("<H", body, k + 1)[0] & 0x3FF
                    if dl < 13:
                        break
                    handle_duml(ep_in, body[k:k + dl], out, n)
                    n["multi"] += k > 0
                    k += dl
        buf = buf[min(j, len(buf)):]
        if time.time() - last > 2:
            last = time.time()
            print(f"duml={n[CH_DUML]} video={n[CH_VIDEO]} ({vid.bytes // 1024} KiB) acks={n['ack']} otros={dict((k, v) for k, v in n.items() if k not in (CH_DUML, CH_VIDEO, 'ack'))}", flush=True)


BTN = {"t": None, "rec": False, "seq": 0x6000}


def cam(ep_in, cid, payload):
    """Orden a la cámara (0x01, set 02) como las que manda DJI Fly."""
    BTN["seq"] = (BTN["seq"] + 1) & 0xFFFF
    send(ep_in, wrap(duml(0x02, 0x01, BTN["seq"], 0x40, 0x02, cid, payload)))


def rc_button(ep_in, p):
    """Botón foto/vídeo del mando sin móvil (06/05 byte 12, bit 0x40): corto = foto, largo (>1 s) = grabar/parar."""
    down = p[12] & 0x40
    if down and BTN["t"] is None:
        BTN["t"] = time.time()
    elif not down and BTN["t"] is not None:
        held, BTN["t"] = time.time() - BTN["t"], None
        if held < 1:
            cam(ep_in, 0x01, b"\x01")  # 02/01: foto
            print("botón: foto", flush=True)
        elif not BTN["rec"]:
            cam(ep_in, 0xE1, b"\x01")  # 02/e1 01: modo vídeo
            threading.Timer(0.7, cam, (ep_in, 0x02, b"\x01")).start()  # 02/02 01: grabar
            BTN["rec"] = True
            print("botón: grabar", flush=True)
        else:
            cam(ep_in, 0x02, b"\x00")  # 02/02 00: parar
            threading.Timer(0.7, cam, (ep_in, 0xE1, b"\x05")).start()  # 02/e1 05: volver a modo foto
            BTN["rec"] = False
            print("botón: parar", flush=True)
        telemetry.T["rec"] = BTN["rec"]


def handle_duml(ep_in, body, out, n):
    if out:
        out.write(body)
    src, dst, seq, typ, cset, cid = struct.unpack_from("<BBHBBB", body, 4)
    if RCLOG:  # depuración: todo lo que llega del mando, con marca de tiempo
        RCLOG.write(f"{time.time():.3f} {src:02x}->{dst:02x} t={typ:02x} {cset:02x}/{cid:02x} {body[11:-2].hex()}\n")
    telemetry.parse(cset, cid, body[11:-2])
    telemetry.maybe_write()
    if (src, cset, cid) == (0x06, 0x06, 0x05) and len(body) >= 26 and PHONE.ep_out is None:
        rc_button(ep_in, body[11:-2])
    if typ & 0x60 and not typ & 0x80 and PHONE.ep_out is None:  # pide ACK (si no hay móvil)
        send(ep_in, wrap(duml(dst, src, seq, 0x80, cset, cid, b"\x00")))
        n["ack"] += 1


class Phone:
    """Passthrough: móvil Android con DJI Fly en el puerto host (USB 3.0)."""
    ep_out = None

    def __init__(self):
        self.q = queue.Queue(maxsize=512)
        threading.Thread(target=self._writer, daemon=True).start()

    drop = 0  # depuración: descartar N lecturas de vídeo hacia el móvil

    def forward(self, data):
        """No bloquea la lectura del mando: encola y escribe otro hilo."""
        if self.drop and data[2:3] == bytes([CH_VIDEO]):
            self.drop -= 1
            return
        try:
            self.q.put_nowait(data)
        except queue.Full:
            print("-> móvil: cola llena, descarto", flush=True)

    def _writer(self):
        while True:
            data = self.q.get()
            ep = self.ep_out
            if ep is None:
                continue
            try:
                ep.write(data, timeout=5000)
            except Exception as e:  # timeout: se pierde este bloque pero seguimos
                print("-> móvil:", e, flush=True)
                if getattr(e, "errno", None) != 110:
                    self.ep_out = None

    def find(self):
        import usb.core
        for d in usb.core.find(find_all=True):
            if d.bDeviceClass != 9 and d.idVendor not in (0x1D6B, 0xA69C):
                return d

    def loop(self, ep_in):
        import usb.core, usb.util
        strings = {int(k): bytes.fromhex(v) for k, v in json.load(open("/home/radxa/rc_strings.json")).items()}
        log = open("/home/radxa/phone2rc.bin", "ab")
        while True:
            d = self.find()
            if d is None:
                time.sleep(1); continue
            if d.idVendor != 0x18D1 or not 0x2D00 <= d.idProduct <= 0x2D05:
                try:
                    proto = d.ctrl_transfer(0xC0, 51, 0, 0, 2)
                    print(f"móvil {d.idVendor:04x}:{d.idProduct:04x} AOA v{proto[0]}; enviando handshake del RC", flush=True)
                    for i in range(6):
                        d.ctrl_transfer(0x40, 52, 0, i, strings[i])
                    d.ctrl_transfer(0x40, 53, 0, 0, None)
                except Exception as e:
                    print("handshake:", e, flush=True)
                time.sleep(3); continue
            print(f"móvil en modo accesorio {d.idProduct:04x}", flush=True)
            try:
                if d.is_kernel_driver_active(0):
                    d.detach_kernel_driver(0)
                try:
                    d.get_active_configuration()
                except usb.core.USBError:
                    d.set_configuration()
                intf = d.get_active_configuration()[(0, 0)]
                usb.util.claim_interface(d, intf)
                e_out = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
                e_in = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
                self.ep_out = e_out
                seen = collections.Counter()
                while True:
                    try:
                        data = bytes(e_in.read(65536, timeout=1000))
                    except usb.core.USBError as e:
                        if e.errno == 110:  # timeout (pyusb 1.0 no tiene USBTimeoutError)
                            continue
                        raise
                    send(ep_in, data)
                    log.write(data); log.flush()
                    j = 0  # registrar DUML nuevos que manda DJI Fly
                    while j + 8 <= len(data) and data[j:j + 2] == bytes([0x55, 0xCC]):
                        ln = struct.unpack_from("<I", data, j + 4)[0]
                        b = data[j + 8:j + 8 + ln]
                        if data[j + 2] == CH_DUML and len(b) >= 13:
                            src, dst, sq, typ, cs, ci = struct.unpack_from("<BBHBBB", b, 4)
                            k = (dst, typ & 0x80, cs, ci)
                            seen[k] += 1
                            TSLOG.write(f"{time.time():.3f} FLY {dst:02x} t={typ:02x} {cs:02x}/{ci:02x} {b[11:-2].hex()}\n")
                            if seen[k] <= 3:
                                print(f"FLY {src:02x}->{dst:02x} t={typ:02x} {cs:02x}/{ci:02x} {b[11:-2].hex()[:80]}", flush=True)
                        else:
                            print(f"FLY canal {data[j + 2]:02x} len={ln}", flush=True)
                        j += 8 + ln; j += -j % 512
            except Exception as e:
                print("móvil:", e, flush=True)
                self.ep_out = None
                usb.util.dispose_resources(d)
                time.sleep(1)


PHONE = Phone()


def main():
    setup_gadget()
    ep0 = os.open(FFS + "/ep0", os.O_RDWR)
    d, s = descriptors()
    os.write(ep0, d)
    os.write(ep0, s)
    w(G + "/UDC", UDC)
    print("gadget AOA activo en", UDC, flush=True)
    global EP_IN
    ep_in = EP_IN = os.open(FFS + "/ep1", os.O_WRONLY)
    threading.Thread(target=rx_loop, args=(ep_in,), daemon=True).start()
    threading.Thread(target=cmd_loop, args=(ep_in,), daemon=True).start()
    if os.environ.get("PROXY"):
        threading.Thread(target=PHONE.loop, args=(ep_in,), daemon=True).start()
    try:
        ep0_loop(ep0)
    finally:
        teardown()


if __name__ == "__main__":
    main()
