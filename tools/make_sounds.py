# -*- coding: utf-8 -*-
"""
저작권 걱정 없는 자체 제작 배경음악·효과음 생성기 (numpy 필요, 한 번만 실행)
    python tools/make_sounds.py
결과: sounds/bgm/*.wav, sounds/sfx/*.wav
"""
import wave
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parent.parent / "sounds"
rng = np.random.default_rng(7)

NOTE = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}


def hz(name, octave):
    return 440.0 * 2 ** ((NOTE[name] + 12 * (octave + 1) - 69) / 12)


def env(n, a=0.005, d=0.2, s=0.0, r=0.05):
    t = np.arange(n) / SR
    e = np.ones(n)
    ai = int(a * SR)
    if ai:
        e[:ai] = np.linspace(0, 1, ai)
    e[ai:] = s + (1 - s) * np.exp(-(t[ai:] - a) / max(d, 1e-4))
    ri = min(int(r * SR), n)
    if ri:
        e[-ri:] *= np.linspace(1, 0, ri)
    return e


def osc(f, n, kind="sine"):
    t = np.arange(n) / SR
    ph = 2 * np.pi * f * t
    if kind == "sine":
        return np.sin(ph)
    if kind == "tri":
        return 2 / np.pi * np.arcsin(np.sin(ph))
    if kind == "soft":   # 배음이 적은 부드러운 톱니
        return sum(np.sin(ph * k) / k ** 1.6 for k in range(1, 7))
    raise ValueError(kind)


def lowpass(x, cutoff):
    a = np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc = (1 - a) * v + a * acc
        y[i] = acc
    return y


def add(buf, sig, start):
    s = int(start * SR)
    e = min(len(buf), s + len(sig))
    if s < len(buf):
        buf[s:e] += sig[: e - s]


def kick(n=0.35):
    k = int(n * SR)
    t = np.arange(k) / SR
    f = 50 + 90 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)


def snare(n=0.22):
    k = int(n * SR)
    t = np.arange(k) / SR
    noise = rng.standard_normal(k)
    noise = noise - lowpass(noise, 1800)
    return 0.55 * noise * np.exp(-t * 22) + 0.35 * np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30)


def hat(n=0.06):
    k = int(n * SR)
    t = np.arange(k) / SR
    noise = rng.standard_normal(k)
    noise = noise - lowpass(noise, 7000)
    return 0.25 * noise * np.exp(-t * 70)


def song(bpm, key_oct, chords, seconds=17.0, drums="full", pluck="tri", bright=1.0):
    n = int(seconds * SR)
    mix = np.zeros(n)
    beat = 60 / bpm
    bar = beat * 4
    bars = int(np.ceil(seconds / bar))
    for b in range(bars):
        root, quality = chords[b % len(chords)]
        t0 = b * bar
        third = 3 if quality == "m" else 4
        tones = [hz(root, key_oct), hz(root, key_oct) * 2 ** (third / 12), hz(root, key_oct) * 2 ** (7 / 12)]
        # 패드
        L = int(bar * SR)
        pad = sum(osc(f, L, "soft") for f in tones) / 3
        pad = lowpass(pad, 1400 * bright) * env(L, a=0.08, d=bar, s=0.7, r=0.12)
        add(mix, 0.16 * pad, t0)
        # 베이스 (1, 3박)
        for k in (0, 2):
            bl = int(beat * 1.6 * SR)
            add(mix, 0.42 * osc(hz(root, key_oct - 2), bl, "sine") * env(bl, a=0.004, d=0.35, r=0.05), t0 + k * beat)
        # 아르페지오 (8분음)
        arp = tones + [tones[0] * 2]
        for k in range(8):
            pl = int(beat * 0.5 * SR)
            f = arp[(k * 3 + b) % len(arp)] * 2
            add(mix, 0.11 * osc(f, pl, pluck) * env(pl, a=0.002, d=0.12, r=0.02), t0 + k * beat / 2)
        # 드럼
        if drums != "none":
            for k in range(4):
                if k in (0, 2) or (drums == "full" and k == 3 and b % 2):
                    add(mix, 0.6 * kick(), t0 + k * beat + (beat / 2 if k == 3 else 0))
                if k in (1, 3):
                    add(mix, 0.28 * snare(), t0 + k * beat)
            for k in range(8):
                add(mix, (0.5 if k % 2 else 0.3) * hat(), t0 + k * beat / 2)
    # 시작·끝 페이드, 마스터
    mix *= np.minimum(1, np.arange(n) / (0.25 * SR))
    mix = np.tanh(mix * 1.0)
    mix = mix / np.max(np.abs(mix)) * 0.8
    return mix


def whoosh(sec=0.45):
    k = int(sec * SR)
    noise = rng.standard_normal(k)
    t = np.linspace(0, 1, k)
    out = np.empty(k)
    acc = 0.0
    for i in range(k):
        cut = 300 + 5000 * np.sin(np.pi * t[i]) ** 2
        a = np.exp(-2 * np.pi * cut / SR)
        acc = (1 - a) * noise[i] + a * acc
        out[i] = acc
    out *= np.sin(np.pi * t) ** 1.5
    return out / np.max(np.abs(out)) * 0.55


def pop(sec=0.09):
    k = int(sec * SR)
    t = np.arange(k) / SR
    f = 700 + 900 * (t / sec)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 45)
    return s * 0.6


def ding(sec=1.3):
    k = int(sec * SR)
    t = np.arange(k) / SR
    s = (np.sin(2 * np.pi * 1318.5 * t) + 0.6 * np.sin(2 * np.pi * 1975.5 * t) + 0.25 * np.sin(2 * np.pi * 2637 * t))
    return s * np.exp(-t * 4.5) * 0.35


def bell(f, sec):
    k = int(sec * SR)
    t = np.arange(k) / SR
    s = (np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 2.0 * t) * np.exp(-t * 3)
         + 0.25 * np.sin(2 * np.pi * f * 3.01 * t) * np.exp(-t * 6))
    return s * np.exp(-t * 3.2) * env(k, a=0.003, d=10, s=1, r=0.02)


def christmas(bpm=132, seconds=30.0):
    """징글벨 후렴 (1857년 J. L. Pierpont 작곡, 공공 저작물) — 직접 편곡"""
    n = int(seconds * SR)
    mix = np.zeros(n)
    beat = 60 / bpm
    B, D, G, A, C = hz("B", 4), hz("D", 5), hz("G", 4), hz("A", 4), hz("C", 5)
    line_a = [(B, 1), (B, 1), (B, 2), (B, 1), (B, 1), (B, 2), (B, 1), (D, 1), (G, 1.5), (A, .5), (B, 4)]
    line_b = [(C, 1), (C, 1), (C, 1.5), (C, .5), (C, 1), (B, 1), (B, 1), (B, .5), (B, .5),
              (B, 1), (A, 1), (A, 1), (B, 1), (A, 2), (D, 2)]
    line_c = [(C, 1), (C, 1), (C, 1.5), (C, .5), (C, 1), (B, 1), (B, 1), (B, .5), (B, .5),
              (D, 1), (D, 1), (C, 1), (A, 1), (G, 4)]
    melody = line_a + line_b + line_a + line_c
    t = 0.0
    for f, b in melody:
        add(mix, 0.32 * bell(f, b * beat + 0.6), t)
        t += b * beat
    chords = ["G", "G", "G", "G", "C", "G", "D", "D", "G", "G", "G", "G", "C", "G", "D", "G"]
    for i, ch in enumerate(chords):
        t0 = i * 4 * beat
        for k in (0, 2):
            bl = int(beat * 1.8 * SR)
            add(mix, 0.32 * osc(hz(ch, 2), bl, "sine") * env(bl, a=0.004, d=0.4, r=0.05), t0 + k * beat)
        L = int(4 * beat * SR)
        third = hz(ch, 3) * 2 ** (4 / 12)
        pad = (osc(hz(ch, 3), L, "soft") + osc(third, L, "soft") + osc(hz(ch, 3) * 1.5, L, "soft")) / 3
        add(mix, 0.07 * lowpass(pad, 1200) * env(L, a=0.1, d=4 * beat, s=0.7, r=0.1), t0)
        for k in range(8):   # 썰매 방울 소리
            add(mix, (0.35 if k % 2 else 0.22) * hat(0.09), t0 + k * beat / 2)
        add(mix, 0.45 * kick(), t0)
        add(mix, 0.2 * snare(), t0 + 2 * beat)
    mix *= np.minimum(1, np.arange(n) / (0.2 * SR))
    mix = np.tanh(mix)
    return mix / np.max(np.abs(mix)) * 0.8


def save(path, x):
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


if __name__ == "__main__":
    save(ROOT / "bgm" / "bgm_bright.wav",
         song(112, 4, [("C", ""), ("G", ""), ("A", "m"), ("F", "")]))
    save(ROOT / "bgm" / "bgm_chill.wav",
         song(92, 4, [("A", "m"), ("F", ""), ("C", ""), ("G", "")], drums="light", pluck="sine", bright=0.8))
    save(ROOT / "bgm" / "bgm_upbeat.wav",
         song(124, 4, [("D", ""), ("A", ""), ("B", "m"), ("G", "")], bright=1.2))
    save(ROOT / "bgm" / "bgm_christmas.wav", christmas())
    save(ROOT / "sfx" / "whoosh.wav", whoosh())
    save(ROOT / "sfx" / "pop.wav", pop())
    save(ROOT / "sfx" / "ding.wav", ding())
    print("완료:", ROOT)
