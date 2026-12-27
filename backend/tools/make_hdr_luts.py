"""
Builds services/luts/hlg.cube and pq.cube: iPhone HDR (BT.2020 HLG / PQ) → ordinary BT.709 video.

The conversion (linearise, change primaries, Hable tone curve, back to gamma) gives the same answer for the same colour
every time, so it is computed once for a grid of colours here instead of for every pixel of every frame.

    cd backend && python tools/make_hdr_luts.py
"""

import os
import subprocess

import numpy as np

N = 49
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "services", "luts")


def build(transfer, name):
    v = np.linspace(0, 65535, N).round().astype("<u2")
    b, g, r = np.meshgrid(v, v, v, indexing="ij")  # .cube order: red runs fastest
    w, h = N * N, N
    planes = np.concatenate([p.reshape(h, w).ravel() for p in (g, b, r)])  # gbrp16 plane order
    chain = (f"setparams=color_primaries=bt2020:color_trc={transfer}:colorspace=gbr:range=pc,format=gbrpf32le,"
             f"zscale=tin={transfer}:min=gbr:pin=bt2020:rin=pc:t=linear:m=gbr:npl=203,format=gbrpf32le,zscale=p=bt709:m=gbr,"
             "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=gbr:r=pc,format=gbrp16le")
    p = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gbrp16le", "-s", f"{w}x{h}", "-i", "-", "-vf", chain,
                        "-f", "rawvideo", "-pix_fmt", "gbrp16le", "-"], input=planes.tobytes(), capture_output=True)
    if p.returncode:
        raise SystemExit(p.stderr.decode()[-800:])
    og, ob, orr = np.frombuffer(p.stdout, "<u2").reshape(3, -1) / 65535
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", newline="\n") as f:
        f.write(f"LUT_3D_SIZE {N}\n" + "".join(f"{x:.5f} {y:.5f} {z:.5f}\n" for x, y, z in zip(orr, og, ob)))


if __name__ == "__main__":
    build("arib-std-b67", "hlg.cube")
    build("smpte2084", "pq.cube")
