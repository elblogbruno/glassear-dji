"""Genera SPS/PPS H.264 para el stream del DJI Mini 2 (el RC no los envía).
Valores deducidos de las cabeceras de slice: frame_num 9 bits, POC tipo 0 9 bits, CABAC."""


class Bits:
    def __init__(self):
        self.b = []

    def u(self, n, v):
        self.b += [(v >> (n - 1 - i)) & 1 for i in range(n)]

    def ue(self, v):
        v += 1
        n = v.bit_length()
        self.u(n - 1, 0)
        self.u(n, v)

    def se(self, v):
        self.ue(2 * v - 1 if v > 0 else -2 * v)

    def rbsp(self):
        self.b.append(1)
        while len(self.b) % 8:
            self.b.append(0)
        raw = bytes(int("".join(map(str, self.b[i:i + 8])), 2) for i in range(0, len(self.b), 8))
        out, z = bytearray(), 0
        for x in raw:  # emulation prevention
            if z >= 2 and x <= 3:
                out.append(3); z = 0
            out.append(x)
            z = z + 1 if x == 0 else 0
        return bytes(out)


def sps(w=1280, h=720, profile=100, level=31, log2_fn=9, log2_poc=9, refs=1):
    b = Bits()
    b.u(8, profile); b.u(8, 0); b.u(8, level); b.ue(0)
    if profile in (100, 110, 122, 244):
        b.ue(1); b.ue(0); b.ue(0); b.u(1, 0); b.u(1, 0)  # 4:2:0, 8 bit, sin matrices
    b.ue(log2_fn - 4); b.ue(0); b.ue(log2_poc - 4)
    b.ue(refs); b.u(1, 0)
    mw, mh = (w + 15) // 16, (h + 15) // 16
    b.ue(mw - 1); b.ue(mh - 1)
    b.u(1, 1); b.u(1, 1)  # frame_mbs_only, direct_8x8
    crop = mh * 16 - h
    b.u(1, 1 if crop else 0)
    if crop:
        b.ue(0); b.ue(0); b.ue(0); b.ue(crop // 2)
    b.u(1, 0)  # sin VUI
    return b"\x00\x00\x00\x01\x67" + b.rbsp()


def pps(cabac=1, init_qp=26, deblock_ctrl=0, t8x8=0, cip=0):
    b = Bits()
    b.ue(0); b.ue(0); b.u(1, cabac); b.u(1, 0); b.ue(0)
    b.ue(0); b.ue(0)  # num_ref_idx l0/l1 default = 1
    b.u(1, 0); b.u(2, 0)  # weighted
    b.se(init_qp - 26); b.se(0); b.se(0)
    b.u(1, deblock_ctrl); b.u(1, cip); b.u(1, 0)
    if t8x8 is not None:
        b.u(1, t8x8); b.u(1, 0); b.se(0)
    return b"\x00\x00\x00\x01\x68" + b.rbsp()


if __name__ == "__main__":
    s = sps()
    assert s.startswith(b"\x00\x00\x00\x01\x67\x64\x00\x1f"), s.hex()
    print(s.hex(), pps().hex())
