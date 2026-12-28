# -*- coding: utf-8 -*-
"""منسوخ حرفياً من أداة نينجا القديمة (pubg_res_tool.pyw) — المرجع اللي بيشتغل
على درايفر نيفيديا. الاختبارات بتقارن ناتجنا بناتجه بايت ببايت.

مش جزء من البرنامج، وبيتستخدم في الاختبارات بس.
"""
import math
import struct


NV_TIMING_FMT = "<5HBx5HBxH2xI" + "I" + "H2x" + "II" + "H2x" + "I" + "40s"   # NV_TIMING + NV_TIMINGEXT
NV_STATUS_CUST = 0x40001C00     # القيمة اللي الدرايفر نفسه رجّعها لتوقيت مخصص
NV_FORMAT_A8R8G8B8 = 21


def cvt_rb_timing(w, h, hz):
    """توقيت CVT Reduced-Blanking (v1) — نفس اللي نيفيديا بتستخدمه في الوضع Automatic."""
    import math
    ratio = w / h
    if abs(ratio - 4 / 3) < 0.02:
        vsync = 4
    elif abs(ratio - 16 / 9) < 0.02:
        vsync = 5
    elif abs(ratio - 16 / 10) < 0.02:
        vsync = 6
    elif abs(ratio - 5 / 4) < 0.02 or abs(ratio - 15 / 9) < 0.02:
        vsync = 7
    else:
        vsync = 10
    h_total = w + 160
    h_period = ((1e6 / hz) - 460.0) / h          # microseconds
    vbi = int(math.floor(460.0 / h_period)) + 1
    vbi = max(vbi, 3 + vsync + 6)
    v_total = h + vbi
    pclk = math.floor(hz * h_total * v_total / 250000.0) * 250000.0   # Hz, خطوة 0.25MHz
    return dict(w=w, h=h, h_total=h_total, h_fp=48, h_sw=32, v_total=v_total, v_fp=3,
                v_sw=vsync, pclk=pclk, rr=pclk / (h_total * v_total))


def build_nv_custom_display(t, depth, color_fmt, status):
    import struct as st
    buf = bytearray(144)
    st.pack_into("<IIIII4fff", buf, 0, 144 | (1 << 16), t["w"], t["h"], depth, color_fmt,
                 0.0, 0.0, 1.0, 1.0, 1.0, 1.0)
    name = ("CUST:%dx%dx%.3fHz" % (t["w"], t["h"], t["rr"])).encode("ascii")
    st.pack_into(NV_TIMING_FMT, buf, 44,
                 t["w"], 0, t["h_fp"], t["h_sw"], t["h_total"], 0,          # H: visible,border,fp,sw,total,pol(+)
                 t["h"], 0, t["v_fp"], t["v_sw"], t["v_total"], 1,          # V: ... pol(-)
                 0, int(round(t["pclk"] / 10000.0)),                        # interlaced, pclk (10kHz)
                 0, int(round(t["rr"])), int(round(t["rr"] * 1000)), 0, 1,  # ext: flag, rr, rrx1k, aspect, rep
                 status, name)
    return buf


