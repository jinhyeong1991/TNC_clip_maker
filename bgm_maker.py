# -*- coding: utf-8 -*-
"""
영상마다 새로 만드는 배경음악 (저작권 걱정 없는 자체 작곡, numpy 필요)
------------------------------------------------------------
seed가 다르면 조성(키)·빠르기·코드 진행·악기·리듬이 모두 달라져, 같은 상품으로 여러 번 만들어도
매번 다른 음악이 나온다.

분위기(mood)
    bright   밝은      : 장조, 110~124 BPM, 통통 튀는 아르페지오
    chill    잔잔한    : 로파이, 96~106 BPM, 부드러운 피아노·가벼운 드럼
    upbeat   신나는    : 122~134 BPM, 꽉 찬 드럼
    funny    귀엽고 웃긴: 116~128 BPM, 짧게 끊는 소리·통통 베이스
    emotional 감성     : 98~108 BPM, 피아노·패드, 가벼운 박자
"""
import wave
from pathlib import Path

import numpy as np

SR = 32000
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MOODS = ["bright", "chill", "upbeat", "funny", "emotional"]
MOOD_KO = {"bright": "밝은", "chill": "잔잔한", "upbeat": "신나는", "funny": "귀엽고 웃긴", "emotional": "감성"}

# 장조 기준 음계 도수 → (반음, 장/단)
DEGREE = {"I": (0, ""), "ii": (2, "m"), "iii": (4, "m"), "IV": (5, ""), "V": (7, ""), "vi": (9, "m")}
PROGRESSIONS = {
    "bright": [["I", "V", "vi", "IV"], ["I", "IV", "V", "IV"], ["IV", "V", "iii", "vi"], ["I", "vi", "IV", "V"]],
    "chill": [["ii", "V", "I", "vi"], ["IV", "iii", "ii", "I"], ["vi", "IV", "I", "V"], ["I", "iii", "IV", "iv"]],
    "upbeat": [["vi", "IV", "I", "V"], ["I", "V", "vi", "IV"], ["IV", "I", "V", "vi"]],
    "funny": [["I", "IV", "I", "V"], ["I", "vi", "ii", "V"], ["I", "IV", "V", "I"]],
    "emotional": [["vi", "IV", "I", "V"], ["I", "V", "vi", "iii"], ["IV", "V", "iii", "vi"], ["vi", "V", "IV", "V"]],
}
DEGREE["iv"] = (5, "m")
# 쇼츠는 느리면 넘겨 버리므로 전부 빠른 편으로 (가장 느린 것도 96 BPM 이상)
BPM = {"bright": (110, 124), "chill": (96, 106), "upbeat": (122, 134), "funny": (116, 128), "emotional": (98, 108)}


def hz(semi_from_c4):
    return 261.6256 * 2 ** (semi_from_c4 / 12)


def lowpass(x, cutoff):
    """빠른 저역 통과 (지수 감쇠 FIR)"""
    a = np.exp(-2 * np.pi * cutoff / SR)
    k = np.arange(int(min(4000, max(16, 6 / max(1e-4, 1 - a)))))
    h = (1 - a) * a ** k
    return np.convolve(x, h)[: len(x)]


def env(n, a=0.005, d=0.2, s=0.0, r=0.05):
    t = np.arange(n) / SR
    e = s + (1 - s) * np.exp(-np.maximum(0, t - a) / max(d, 1e-4))
    ai = int(a * SR)
    if ai:
        e[:ai] = np.linspace(0, 1, ai)
    ri = min(int(r * SR), n)
    if ri:
        e[-ri:] *= np.linspace(1, 0, ri)
    return e


def osc(f, n, kind):
    t = np.arange(n) / SR
    ph = 2 * np.pi * f * t
    if kind == "sine":
        return np.sin(ph)
    if kind == "tri":
        return 2 / np.pi * np.arcsin(np.sin(ph))
    if kind == "square":     # 귀여운 8비트 느낌 (배음 줄인 사각파)
        return sum(np.sin(ph * k) / k for k in (1, 3, 5, 7)) * 0.8
    if kind == "piano":      # 배음이 빨리 사라지는 피아노 비슷한 소리
        return sum(np.sin(ph * k) * np.exp(-t * (2 + 3 * k)) / k ** 1.3 for k in range(1, 6))
    if kind == "bell":
        return (np.sin(ph) + 0.4 * np.sin(ph * 2.01) * np.exp(-t * 4) + 0.2 * np.sin(ph * 3.98) * np.exp(-t * 7))
    return sum(np.sin(ph * k) / k ** 1.6 for k in range(1, 7))   # soft


def add(buf, sig, start):
    s = int(start * SR)
    if s >= len(buf) or s < 0:
        return
    e = min(len(buf), s + len(sig))
    buf[s:e] += sig[: e - s]


def soft(x, a=0.002, r=0.03):
    """앞뒤를 아주 짧게 페이드해 '틱'·'지직' 소리를 막는다"""
    n = len(x)
    ai, ri = min(n, int(a * SR)), min(n, int(r * SR))
    if ai:
        x[:ai] *= np.linspace(0, 1, ai)
    if ri:
        x[-ri:] *= np.linspace(1, 0, ri)
    return x


def kick(rng, n=0.32):
    k = int(n * SR)
    t = np.arange(k) / SR
    f = 48 + rng.uniform(70, 110) * np.exp(-t * 28)
    return soft(np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9))


def snare(rng, n=0.2):
    k = int(n * SR)
    t = np.arange(k) / SR
    noise = rng.standard_normal(k)
    noise = noise - lowpass(noise, 1600)
    band = lowpass(lowpass(lowpass(noise, 4200), 4200), 4200)   # 쉬익 거리는 고음은 걸러 '탁' 소리만
    body = np.sin(2 * np.pi * 185 * t) + 0.5 * np.sin(2 * np.pi * 330 * t)
    return soft(0.9 * band * np.exp(-t * 34) + 0.32 * body * np.exp(-t * 28))


def clap(rng, n=0.18):
    k = int(n * SR)
    t = np.arange(k) / SR
    noise = rng.standard_normal(k)
    noise = noise - lowpass(noise, 1200)
    burst = sum(np.exp(-np.maximum(0, t - d) * 60) * (t >= d) for d in (0, 0.011, 0.022))
    return soft(0.7 * lowpass(lowpass(lowpass(noise, 3800), 3800), 3800) * burst)


def hat(rng, n=0.05):
    k = int(n * SR)
    t = np.arange(k) / SR
    noise = rng.standard_normal(k)
    hp = noise - lowpass(noise, 6000)
    return soft(0.07 * lowpass(hp, 8000) * np.exp(-t * 80), a=0.001, r=0.01)


def compose(seed, mood=None, seconds=18.0):
    """seed·분위기로 곡 하나를 만든다. 반환: (모노 신호 float, 설명 dict)"""
    rng = np.random.default_rng(int(seed) % (2 ** 32))
    mood = mood if mood in MOODS else MOODS[rng.integers(len(MOODS))]
    key = int(rng.integers(12))                    # 조성
    bpm = int(rng.integers(*BPM[mood]))
    prog = PROGRESSIONS[mood][rng.integers(len(PROGRESSIONS[mood]))]
    lead = {"bright": ["tri", "bell", "piano"], "chill": ["piano", "sine"], "upbeat": ["tri", "square", "bell"],
            "funny": ["square", "bell", "tri"], "emotional": ["piano", "bell"]}[mood]
    lead = lead[rng.integers(len(lead))]
    pattern = [[0, 1, 2, 3, 2, 1, 2, 3], [0, 2, 1, 3, 0, 2, 1, 3], [0, 1, 2, 1, 3, 2, 1, 2], [3, 2, 1, 0, 1, 2, 3, 2],
               [0, 0, 2, 1, 3, 3, 2, 1]][rng.integers(5)]
    swing = rng.uniform(0, 0.12) if mood in ("chill", "funny") else 0.0
    oct_shift = int(rng.choice([-12, 0, 0, 12])) if mood != "emotional" else 0
    n = int(seconds * SR)
    mix = np.zeros(n)
    beat = 60 / bpm
    bar = beat * 4
    for b in range(int(np.ceil(seconds / bar)) + 1):
        semi, qual = DEGREE[prog[b % len(prog)]]
        root = key + semi - 12                       # C3 근처
        tones = [root, root + (3 if qual == "m" else 4), root + 7, root + 12]
        if mood in ("chill", "emotional") and rng.random() < 0.6:
            tones.append(root + (10 if qual == "m" else 11))   # 7th
        t0 = b * bar
        L = int(bar * SR)
        pad_kind = "soft" if mood != "funny" else "sine"
        pad = sum(osc(hz(x), L, pad_kind) for x in tones[:3]) / 3
        pad = lowpass(pad, {"chill": 900, "emotional": 1300}.get(mood, 1600)) * env(L, a=0.12, d=bar, s=0.75, r=0.15)
        add(mix, (0.2 if mood == "emotional" else 0.13) * pad, t0)
        # 베이스
        bass_hits = {"funny": [0, 1.5, 2, 3.5], "upbeat": [0, 1, 2, 3], "emotional": [0], "chill": [0, 2.5]}.get(mood, [0, 2])
        for k in bass_hits:
            bl = int(beat * (0.5 if mood == "funny" else 1.5) * SR)
            add(mix, 0.38 * osc(hz(root - 12), bl, "sine") * env(bl, a=0.004, d=0.3, r=0.04), t0 + k * beat)
        # 멜로디/아르페지오 (8분음, 가끔 쉼표)
        for k in range(8):
            if rng.random() < (0.15 if mood in ("emotional", "chill") else 0.08):
                continue
            pl = int(beat * (0.35 if mood == "funny" else 0.7) * SR)
            note = tones[pattern[k] % len(tones)] + 12 + oct_shift
            st = t0 + k * beat / 2 + (swing * beat if k % 2 else 0)
            add(mix, 0.12 * osc(hz(note), pl, lead) * env(pl, a=0.006, d=0.18 if lead != "piano" else 0.5, r=0.04), st)
        # 드럼
        if mood == "emotional":                    # 감성도 가벼운 박자를 넣어 늘어지지 않게
            for k in range(4):
                if k in (0, 2):
                    add(mix, 0.35 * kick(rng), t0 + k * beat)
                if k in (1, 3):
                    add(mix, 0.14 * snare(rng), t0 + k * beat)
            for k in range(8):
                add(mix, (0.35 if k % 2 else 0.2) * hat(rng), t0 + k * bar / 8)
            continue
        for k in range(4):
            if k in (0, 2) or (mood == "upbeat" and k == 3 and b % 2):
                add(mix, (0.4 if mood == "chill" else 0.58) * kick(rng), t0 + k * beat + (beat / 2 if k == 3 else 0))
            if k in (1, 3):
                add(mix, (0.18 if mood == "chill" else 0.26) * (clap(rng) if mood == "funny" else snare(rng)), t0 + k * beat)
        hats = 16 if mood == "upbeat" else 8
        for k in range(hats):
            add(mix, (0.45 if k % 2 else 0.28) * hat(rng), t0 + k * bar / hats + (swing * beat if k % 2 and hats == 8 else 0))
    mix *= np.minimum(1, np.arange(n) / (0.3 * SR))
    mix *= np.minimum(1, (n - np.arange(n)) / (0.05 * SR))
    mix = 0.7 * mix + 0.3 * lowpass(mix, 6000)       # 거친 고음을 살짝 눌러 부드럽게
    mix = mix / (np.max(np.abs(mix)) or 1) * 0.9
    mix = np.tanh(mix * 1.05)
    mix = mix / (np.max(np.abs(mix)) or 1) * 0.8
    info = {"mood": mood, "mood_ko": MOOD_KO[mood], "key": NAMES[key], "bpm": bpm, "progression": "-".join(prog), "lead": lead}
    return mix, info


def save(path, x):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path


def make(path, seed, mood=None, seconds=18.0):
    x, info = compose(seed, mood, seconds)
    save(path, x)
    return info


if __name__ == "__main__":
    import sys
    import time
    out = Path(__file__).resolve().parent / "bgm_test"
    for i, m in enumerate(MOODS):
        t = time.time()
        info = make(out / f"{m}.wav", int(sys.argv[1]) + i if len(sys.argv) > 1 else int(time.time()) + i, m, 16)
        print(info, f"{time.time() - t:.1f}s")
