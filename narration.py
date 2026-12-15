# -*- coding: utf-8 -*-
"""
나레이션(읽어주기) 음성 만들기
------------------------------------------------------------
엔진
  windows : 윈도우 기본 한국어 음성(Heami). 무료·설치 불필요. (기본값)
  azure   : Microsoft Azure 음성(고품질). azure_key.txt 에 '키,지역' 한 줄 (예: abcd1234,koreacentral)
  off     : 나레이션 없음
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent
TOKEN = re.compile(r"\[([^\]]+)\]")

UNIT = [
    (r"(\d)\s*cm\b", r"\1센티"), (r"(\d)\s*mm\b", r"\1밀리"), (r"(\d)\s*kg\b", r"\1킬로그램"),
    (r"(\d)\s*L\b", r"\1리터"), (r"(\d)\s*%", r"\1퍼센트"), (r"(\d)\s*~\s*(\d)", r"\1에서 \2"),
    (r"vs", "대"), (r"VS", "대"), (r"UV", "유브이"), (r"A/S", "에이에스"), (r"OK", "오케이"),
    (r"·", ", "), (r"…", ""),
]


def clean(text):
    """화면용 문구 → 읽기용 문장"""
    parts = [p.strip() for p in text.split("/") if p.strip() and not p.strip().startswith("※")]
    t = " ".join(parts)
    t = TOKEN.sub(r"\1", t)
    for a, b in UNIT:
        t = re.sub(a, b, t)
    return re.sub(r"\s+", " ", t).strip()


def scene_text(text):
    """장면 문법(숫자:/표:)을 자연스러운 문장으로"""
    body = "/".join(p for p in text.split("/") if not p.strip().startswith("※"))
    if body.startswith("숫자:"):
        value, _, cap = body[3:].partition("|")
        return clean(f"{cap}, {value}")
    m = re.match(r"^표(?:\((.*?)\))?:(.*)$", body, re.S)
    if m:
        title = m.group(1) or "한눈에 비교해 볼게요"
        rows = [r.split("|") for r in m.group(2).split(";") if r.strip()]
        hi = [r for r in rows[1:] if any("[" in c for c in r)]
        if hi:
            r = hi[0]
            cells = [TOKEN.sub(r"\1", c) for c in r]
            return clean(f"{title}. {cells[0]}은 {' '.join(cells[1:])}")
        return clean(f"{title}. 화면에서 확인해 보세요")
    return clean(body)


# ───────────────────────── 엔진 ─────────────────────────
def _windows(text, out):
    ps = shutil.which("powershell") or shutil.which("powershell.exe")
    if not ps:
        raise RuntimeError("PowerShell 없음")
    fd, tmp = tempfile.mkstemp(suffix=".txt")
    os.close(fd)                       # 윈도우는 열린 파일을 다른 프로그램이 못 쓰므로 바로 닫는다
    tf = Path(tmp)
    tf.write_text(text, encoding="utf-8")
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq 'ko-KR' } | Select-Object -First 1;"
        "if (-not $v) { exit 3 };"
        "$s.SelectVoice($v.VoiceInfo.Name);"
        "$s.Rate = 4;"
        f"$s.SetOutputToWaveFile('{out}');"
        f"$t = Get-Content -Raw -Encoding UTF8 '{tf}';"
        "$s.Speak($t); $s.Dispose();"
    )
    r = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, timeout=60)
    try:
        tf.unlink()
    except OSError:
        pass
    if r.returncode == 3:
        raise RuntimeError("윈도우에 한국어 음성이 없습니다 (설정 > 시간 및 언어 > 음성에서 한국어 음성 추가)")
    if r.returncode != 0 or not Path(out).exists():
        raise RuntimeError(r.stderr.decode("cp949", "ignore")[:300])


def _azure(text, out):
    f = BASE / "azure_key.txt"
    key, region = (f.read_text(encoding="utf-8").strip().split(",") + ["koreacentral"])[:2]
    voice = os.environ.get("TNC_VOICE", "ko-KR-SunHiNeural")
    ssml = (f"<speak version='1.0' xml:lang='ko-KR'><voice name='{voice}'>"
            f"<prosody rate='+8%'>{text.replace('&', ' 그리고 ').replace('<', '').replace('>', '')}</prosody>"
            f"</voice></speak>")
    req = urllib.request.Request(
        f"https://{region.strip()}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode("utf-8"),
        headers={"Ocp-Apim-Subscription-Key": key.strip(), "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm", "User-Agent": "tnc-clip-maker"})
    Path(out).write_bytes(urllib.request.urlopen(req, timeout=30).read())


def engine_name(choice="auto"):
    if choice in ("off", "none", "", None):
        return None
    if choice == "azure" or (choice == "auto" and (BASE / "azure_key.txt").exists()):
        return "azure"
    if choice in ("windows", "auto") and os.name == "nt":
        return "windows"
    if choice == "test":
        return "test"
    return None


def _test(text, out):
    """개발용: 글자 수만큼 길이를 가진 무음+삐 소리 (리눅스 테스트용)"""
    import math
    import struct
    sr, sec = 24000, max(0.8, len(text) * 0.13)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        frames = b"".join(struct.pack("<h", int(3000 * math.sin(2 * math.pi * 220 * i / sr)) if (i // 2400) % 3 == 0 else 0)
                          for i in range(int(sr * sec)))
        w.writeframes(frames)


def synth(text, out, engine):
    {"windows": _windows, "azure": _azure, "test": _test}[engine](text, str(out))


def wav_seconds(path):
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def trim_silence(path):
    """음성 앞뒤의 빈 소리를 잘라 장면이 늘어지지 않게"""
    try:
        sys.path.insert(0, str(BASE))
        from make_clips import ffmpeg_bin
        tmp = Path(str(path) + ".trim.wav")
        subprocess.run([ffmpeg_bin(), "-y", "-v", "error", "-i", str(path), "-af",
                        "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
                        "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08,areverse",
                        str(tmp)], check=True, timeout=30)
        if tmp.exists() and tmp.stat().st_size > 2000:
            tmp.replace(path)
    except Exception:
        pass


def make_scene_voices(texts, folder, choice="auto"):
    """장면별 문장 → wav 목록과 길이. 실패하면 나레이션 없이 진행."""
    eng = engine_name(choice)
    if not eng:
        return None
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    try:
        for i, t in enumerate(texts):
            if not t:
                out.append((None, 0.0))
                continue
            p = folder / f"voice_{i:02d}.wav"
            synth(t, p, eng)
            trim_silence(p)
            out.append((p, wav_seconds(p)))
        (folder / "narration.json").write_text(json.dumps({"engine": eng, "texts": texts}, ensure_ascii=False,
                                                          indent=1), encoding="utf-8")
        return out
    except Exception as e:
        print(f"    ! 나레이션 생략: {e}", file=sys.stderr)
        return None
