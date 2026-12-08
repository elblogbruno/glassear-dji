"""Telemetría DUML del DJI Mini 2 → dict → /tmp/dji_telemetry.json (lo lee hud.py).
Formatos según dji-firmware-tools (comm_dissector) y comprobados con capturas reales."""
import json, math, os, struct, time

PATH = "/tmp/dji_telemetry.json"
MODES = {0: "MANUAL", 1: "ATTI", 2: "ATTI", 3: "ATTI", 4: "HOVER", 5: "GPS", 6: "GPS_ATTI", 7: "GPS",
         8: "HOMELOCK", 9: "HOTPOINT", 10: "TAKEOFF", 11: "AUTO_TAKEOFF", 12: "LANDING", 13: "LANDING",
         14: "NAVI", 15: "RTH", 16: "CLICKGO", 17: "JOYSTICK", 23: "ATTI", 24: "GPS_ATTI", 25: "FOLLOW",
         28: "PANO", 30: "FPV", 31: "SPORT", 32: "NOVICE", 33: "FORCE_LAND", 36: "RTH", 37: "LANDING",
         38: "TRIPOD", 41: "MOTOR_START", 43: "CINE"}

T = {}
_last_write = 0.0


def parse(cset, cid, p):
    """Actualiza T con un paquete DUML (payload sin cabecera ni CRC)."""
    now = time.time()
    if (cset, cid) == (0x03, 0x43) and len(p) >= 44:  # FC OSD general
        lon, lat, h, vx, vy, vz, pit, rol, yaw, st = struct.unpack_from("<ddhhhhhhhB", p)
        T.update(lat=math.degrees(lat), lon=math.degrees(lon), alt=h / 10, vx=vx / 10, vy=vy / 10, vz=vz / 10,
                 pitch=pit / 10, roll=rol / 10, yaw=yaw / 10, mode=MODES.get(st & 0x7F, f"#{st & 0x7F}"),
                 motors=bool(struct.unpack_from("<I", p, 32)[0] & 0x08), gps=p[36],
                 flytime=struct.unpack_from("<H", p, 42)[0] / 10, t_osd=now)
    elif (cset, cid) == (0x03, 0x44) and len(p) >= 16:  # punto de casa
        hlon, hlat = struct.unpack_from("<dd", p)
        if abs(hlat) < 1.6 and abs(hlon) < 3.2 and (hlat or hlon):  # radianes válidos
            T.update(home_lat=math.degrees(hlat), home_lon=math.degrees(hlon))
    elif (cset, cid) == (0x0D, 0x02) and len(p) >= 27:  # batería: tensión mV, corriente mA, %
        mv, ma = struct.unpack_from("<Ii", p, 1)
        if 5000 < mv < 20000:
            T.update(volt=mv / 1000, amp=-ma / 1000)
        if p[26] <= 100:  # ponytail: offset deducido en el Mini 2 (el de OSD 03/43 es un contador aquí)
            T.update(batt=p[26])
    elif (cset, cid) == (0x09, 0x08) and p:  # calidad de señal del enlace de vídeo
        T.update(link=p[0] & 0x7F, t_link=now)
    elif (cset, cid) == (0x06, 0x1E) and len(p) >= 5:  # batería del mando
        T.update(rc_batt=p[4])


def dist_home():
    if "home_lat" not in T or not T.get("gps"):
        return None
    la1, lo1, la2, lo2 = map(math.radians, (T["lat"], T["lon"], T["home_lat"], T["home_lon"]))
    a = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(a))


def maybe_write(period=0.2):
    global _last_write
    now = time.time()
    if now - _last_write < period:
        return
    _last_write = now
    T["dist"] = dist_home()
    T["t"] = now
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(T, f)
    os.replace(tmp, PATH)


if __name__ == "__main__":  # comprobación con paquetes reales capturados (dron en el suelo, sin GPS)
    parse(3, 0x43, bytes.fromhex("0000000000000000000000000000000000000000000000000400e7fff7fd0600001480"
                                 "00000000000901000000148a203f00000e000000"))
    parse(0x0D, 2, bytes.fromhex("00691b00006afdffff6c0700000000000030020300000000000014000000012700"))
    parse(9, 8, bytes([0xDA]))
    parse(6, 0x1E, bytes.fromhex("960500003700"))
    assert (T["pitch"], T["roll"], T["yaw"], T["batt"], T["gps"]) == (0.4, -2.5, -52.1, 20, 0), T
    assert (T["volt"], T["link"], T["rc_batt"], T["mode"]) == (7.017, 90, 55, "GPS_ATTI"), T
    assert dist_home() is None
    print("ok", T)
