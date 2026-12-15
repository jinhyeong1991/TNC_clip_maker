# -*- coding: utf-8 -*-
"""
티앤씨렌탈 쇼츠 메이커 - PC 연결 프로그램
------------------------------------------------------------
크롬 확장 프로그램이 보낸 상품 페이지로 영상을 만든다.
  - 이 PC 안(127.0.0.1)에서만 접속된다. 외부 인터넷에는 열리지 않는다.
  - 크롬 확장 프로그램에서 온 요청만 받는다.
  - 창을 닫으면 꺼진다. (서버실행.bat 으로 다시 켜기)
"""
import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import url_to_clip as uc  # noqa: E402
import story_clip as sc  # noqa: E402

HOST, PORT = "127.0.0.1", 8765
VERSION = "1.1.1"   # 1.1: AI 스토리보드 영상(/story), 미리보기(/file) · 1.1.1: 고친 코드 자동 반영
JOBS = {}
LOCK = threading.Lock()          # 영상은 한 번에 하나씩 만든다


def job_args(versions, voice="auto", sound=True):
    return argparse.Namespace(only=",".join(versions) if versions else None, music=None, preview=False,
                              max_sec=15.0, min_sec=5.0, speed="veryfast", rebuild=False, csv=None, out=None,
                              no_sound=not sound, voice=voice)


def run_job(jid, url, html, versions, voice="auto", sound=True):
    job = JOBS[jid]

    def say(msg):
        job["log"].append(msg)
        job["message"] = msg
        print(f"[{jid[:6]}] {msg}", flush=True)

    with LOCK:
        job["state"] = "running"
        try:
            job["results"] = uc.build(url, job_args(versions, voice, sound), html=html, progress=say)
            job["state"] = "done"
        except Exception as e:
            traceback.print_exc()
            job["state"] = "error"
            job["message"] = f"오류: {e}"


def open_folder(path):
    p = Path(path).resolve()
    if not str(p).startswith(str(BASE)) or not p.exists():
        return False
    if os.name == "nt":
        os.startfile(str(p))  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)])
    return True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def allowed(self):
        origin = self.headers.get("Origin", "")
        return origin.startswith("chrome-extension://") or origin == ""

    def send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        origin = self.headers.get("Origin", "")
        if origin.startswith("chrome-extension://"):
            self.send_header("Access-Control-Allow-Origin", origin)
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if not self.allowed():
            return self.send_json(403, {"error": "forbidden"})
        self.send_response(204)
        origin = self.headers.get("Origin", "")
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        if not self.allowed():
            return self.send_json(403, {"error": "forbidden"})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/ping":
            return self.send_json(200, {"ok": True, "version": VERSION, "folder": str(BASE)})
        if u.path == "/status":
            job = JOBS.get(q.get("id", ""))
            if not job:
                return self.send_json(404, {"error": "작업을 찾을 수 없습니다."})
            return self.send_json(200, {k: job.get(k) for k in ("state", "message", "results", "name", "log", "errors")})
        if u.path == "/open":
            ok = open_folder(q.get("path", ""))
            return self.send_json(200 if ok else 400, {"ok": ok})
        if u.path == "/file":
            return self.send_file(q.get("path", ""))
        if u.path == "/check":
            buf = io.StringIO()
            with LOCK, contextlib.redirect_stdout(buf):
                try:
                    uc.check(job_args([]))
                except Exception as e:
                    print(f"오류: {e}")
            return self.send_json(200, {"text": buf.getvalue()})
        return self.send_json(404, {"error": "not found"})

    def send_file(self, path):
        """만든 영상·커버를 Puture View 화면에서 미리 볼 수 있게 (이 폴더 안의 mp4/jpg만)"""
        p = Path(path).resolve()
        if not str(p).startswith(str(BASE)) or p.suffix.lower() not in (".mp4", ".jpg", ".png") or not p.is_file():
            return self.send_json(404, {"error": "not found"})
        data = p.read_bytes()
        rng = self.headers.get("Range", "")
        start, end = 0, len(data) - 1
        m = re.match(r"bytes=(\d*)-(\d*)", rng)
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else end
            else:
                start = max(0, len(data) - int(m.group(2)))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        else:
            self.send_response(200)
        body = data[start:end + 1]
        self.send_header("Content-Type", {".mp4": "video/mp4", ".jpg": "image/jpeg", ".png": "image/png"}[p.suffix.lower()])
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(body)))
        origin = self.headers.get("Origin", "")
        if origin.startswith("chrome-extension://"):
            self.send_header("Access-Control-Allow-Origin", origin)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self.allowed():
            return self.send_json(403, {"error": "forbidden"})
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", "0") or 0)
        if n > 120_000_000:          # 스토리보드는 컷 그림이 함께 와서 크다
            return self.send_json(413, {"error": "too large"})
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            return self.send_json(400, {"error": "bad json"})
        if u.path == "/make":
            url = (data.get("url") or "").strip()
            html = data.get("html")
            versions = [v for v in data.get("versions", []) if v in ("공간", "하루", "일시불", "기능")]
            if "tncrental.co.kr" not in url:
                return self.send_json(400, {"error": "티앤씨렌탈 상품 페이지에서만 만들 수 있습니다."})
            voice = "off" if data.get("voice") == "off" else "auto"
            sound = data.get("sound", True) is not False
            jid = uuid.uuid4().hex
            JOBS[jid] = {"state": "queued", "message": "대기 중...", "results": [], "log": [],
                         "name": data.get("title", ""), "created": time.time()}
            threading.Thread(target=run_job, args=(jid, url, html, versions, voice, sound), daemon=True).start()
            return self.send_json(200, {"id": jid})
        if u.path == "/batch":
            items = [(i.get("code", ""), i.get("url", ""), i.get("name", "")) for i in data.get("items", [])
                     if "tncrental.co.kr" in (i.get("url") or "")]
            if not items:
                return self.send_json(400, {"error": "만들 상품이 없습니다."})
            versions = [v for v in data.get("versions", []) if v in ("공간", "하루", "일시불", "기능")]
            mode = "all" if data.get("mode") == "all" else "rotate"
            voice = "off" if data.get("voice") == "off" else "auto"
            sound = data.get("sound", True) is not False
            jid = uuid.uuid4().hex
            JOBS[jid] = {"state": "queued", "message": "대기 중...", "results": [], "log": [], "errors": [],
                         "name": f"일괄 {len(items)}개", "created": time.time(), "stop": False}
            threading.Thread(target=run_batch, args=(jid, items, versions, mode, voice, sound), daemon=True).start()
            return self.send_json(200, {"id": jid})
        if u.path == "/story":
            cuts = data.get("cuts") or []
            if len(cuts) < 2:
                return self.send_json(400, {"error": "컷이 2개 이상 필요합니다."})
            jid = uuid.uuid4().hex
            JOBS[jid] = {"state": "queued", "message": "대기 중...", "results": [], "log": [],
                         "name": data.get("title", "스토리보드"), "created": time.time()}
            threading.Thread(target=run_story, args=(jid, data), daemon=True).start()
            return self.send_json(200, {"id": jid})
        if u.path == "/stop":
            job = JOBS.get(data.get("id", ""))
            if job:
                job["stop"] = True
            return self.send_json(200, {"ok": bool(job)})
        return self.send_json(404, {"error": "not found"})


def run_story(jid, data):
    job = JOBS[jid]

    def say(msg):
        job["log"].append(msg)
        job["message"] = msg
        print(f"[{jid[:6]}] {msg}", flush=True)

    with LOCK:
        job["state"] = "running"
        try:
            # 프로그램을 다시 켜지 않아도 고친 story_clip.py·bgm_maker.py가 바로 반영되게
            import importlib
            try:
                import bgm_maker
                importlib.reload(bgm_maker)
            except Exception:
                pass                       # numpy가 없어도 영상은 만든다 (story_clip이 알아서 처리)
            importlib.reload(sc)
            job["results"] = sc.build_story(data, progress=say)
            job["state"] = "done"
        except Exception as e:
            traceback.print_exc()
            job["state"] = "error"
            job["message"] = f"오류: {e}"


def run_batch(jid, items, versions, mode, voice, sound):
    job = JOBS[jid]

    def say(msg):
        job["log"].append(msg)
        job["message"] = msg
        print(f"[{jid[:6]}] {msg}", flush=True)

    with LOCK:
        job["state"] = "running"
        try:
            res, errs = uc.build_many(items, job_args([], voice, sound), versions, mode, progress=say,
                                      should_stop=lambda: job.get("stop"))
            job["results"], job["errors"] = res, errs
            job["state"] = "done"
        except Exception as e:
            traceback.print_exc()
            job["state"] = "error"
            job["message"] = f"오류: {e}"


def main():
    try:
        srv = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        print(f"이미 실행 중이거나 {PORT} 포트를 다른 프로그램이 쓰고 있습니다.")
        input("Enter 를 누르면 닫힙니다.")
        return
    print("=" * 52)
    print(" 티앤씨렌탈 쇼츠 메이커 - 연결 프로그램 실행 중")
    print(f" 주소: http://{HOST}:{PORT}  (이 PC 안에서만 접속)")
    print(" 이 창을 켜 둔 상태에서 크롬 확장 아이콘을 누르세요.")
    print(" 끄려면 이 창을 닫으면 됩니다.")
    print("=" * 52, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
