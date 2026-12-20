"""AIficant ses programı.

Claude masaüstü uygulamasında açılan AIficant'ın cevaplarını, senin ses
kaydından öğrenilen sesle bilgisayarının hoparlöründen okur. Ses tamamen bu
bilgisayarda üretilir (XTTS v2), internete ya da ücretli bir servise gitmez.

Kullanım:
  python ses_sunucusu.py                 Claude uygulaması için ses sunucusu (MCP)
  python ses_sunucusu.py --dene "metin"  Sesi bir kez dene (kurulumda kullanılır)
  python ses_sunucusu.py --claude-ayari  Claude uygulamasına bu sunucuyu ekle
  python ses_sunucusu.py --http          Sadece tarayıcı bağlantısı (AIficant PWA için)

Tarayıcı bağlantısı: http://127.0.0.1:8765 (yalnızca bu bilgisayardan erişilir).
Hangi sitelerin bağlanabileceği izinli_adresler.txt dosyasında yazar.
"""
import builtins
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import queue
import wave
from pathlib import Path

# MCP mesajları stdout'tan gider; kütüphanelerin print()'leri onu bozmasın.
_print = builtins.print


def _stderr_print(*args, **kwargs):
    if kwargs.get("file") is None:
        kwargs["file"] = sys.stderr
    _print(*args, **kwargs)


builtins.print = _stderr_print


def log(*args):
    print("[aificant-ses]", *args, file=sys.stderr, flush=True)


BASE = Path(__file__).resolve().parent
SES_KLASORU = BASE / "ses"
ORNEK_WAV = SES_KLASORU / "_ornek.wav"
SES_UZANTILARI = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".webm", ".wma", ".mp4", ".amr", ".3gp"}
DIL = "tr"
SR = 24000
SUNUCU_ADI = "aificant-ses"
HTTP_PORT = int(os.environ.get("AIFICANT_PORT", "8765"))

# Lisans kurulum sırasında kullanıcıya soruldu; sunucu tekrar sormasın (stdin MCP'nindir).
os.environ.setdefault("COQUI_TOS_AGREED", "1")


# ---------------------------------------------------------------- örnek ses
def ornek_ses_bul():
    SES_KLASORU.mkdir(parents=True, exist_ok=True)
    adaylar = [p for p in SES_KLASORU.iterdir()
               if p.is_file() and p.suffix.lower() in SES_UZANTILARI and p.name != ORNEK_WAV.name]
    if not adaylar:
        raise FileNotFoundError(
            f"Ses kaydın bulunamadı. Kaydını şu klasöre koy: {SES_KLASORU}")
    return max(adaylar, key=lambda p: p.stat().st_mtime)


def ornek_hazirla():
    """Kaydı (m4a, mp3...) 22 kHz mono WAV'a çevirir; en fazla 30 saniye."""
    kaynak = ornek_ses_bul()
    if ORNEK_WAV.exists() and ORNEK_WAV.stat().st_mtime >= kaynak.stat().st_mtime:
        return ORNEK_WAV, kaynak.name
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    komut = [ffmpeg, "-y", "-loglevel", "error", "-i", str(kaynak),
             "-ac", "1", "-ar", "22050", "-t", "30",
             "-af", "silenceremove=start_periods=1:start_threshold=-45dB", str(ORNEK_WAV)]
    subprocess.run(komut, check=True, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return ORNEK_WAV, kaynak.name


# ---------------------------------------------------------------- ses motoru
class Motor:
    def __init__(self):
        self.hazir = threading.Event()
        self.hata = None
        self.ornek_adi = None
        self._kilit = threading.Lock()

    def yukle(self):
        try:
            t0 = time.time()
            import torch
            torch.set_num_threads(max(1, os.cpu_count() or 1))
            from TTS.api import TTS
            log("Ses modeli yükleniyor (ilk seferde ~1.9 GB indirilir)...")
            tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to("cpu")
            self.model = tts.synthesizer.tts_model
            wav, self.ornek_adi = ornek_hazirla()
            log(f"Ses örneği: {self.ornek_adi}")
            self.gpt, self.konusmaci = self.model.get_conditioning_latents(audio_path=[str(wav)])
            log(f"Hazır ({time.time() - t0:.0f} sn).")
            self.hazir.set()
        except Exception as e:  # durum aracında gösterilir
            self.hata = f"{type(e).__name__}: {e}"
            log("HATA:", self.hata)
            self.hazir.set()

    def uret(self, metin):
        import numpy as np
        with self._kilit:
            cikti = self.model.inference(metin, DIL, self.gpt, self.konusmaci,
                                         temperature=0.7, enable_text_splitting=False)
        return np.asarray(cikti["wav"], dtype=np.float32)


# ---------------------------------------------------------------- metin
def temizle(metin):
    metin = re.sub(r"https?://\S+", "", metin)
    metin = re.sub(r"[*_#`>|~\[\]]", "", metin)
    metin = re.sub(r"\s+", " ", metin)
    return metin.strip()


def cumlelere_bol(metin, en_fazla=180):
    parcalar = [p.strip() for p in re.split(r"(?<=[.!?…:;])\s+", temizle(metin)) if p.strip()]
    sonuc = []
    for p in parcalar:
        while len(p) > en_fazla:  # çok uzun cümleyi virgülden ya da boşluktan böl
            kes = max(p.rfind(", ", 0, en_fazla), p.rfind(" ", 0, en_fazla))
            kes = kes if kes > 40 else en_fazla
            sonuc.append(p[:kes + 1].strip())
            p = p[kes + 1:].strip()
        if p:
            if sonuc and len(sonuc[-1]) < 25 and len(sonuc[-1]) + len(p) < en_fazla:
                sonuc[-1] += " " + p  # kısa parçaları birleştir: daha doğal tonlama
            else:
                sonuc.append(p)
    return sonuc


# ---------------------------------------------------------------- çalma
def _wav_yaz(ses, yol):
    import numpy as np
    pcm = (np.clip(ses, -1, 1) * 32767).astype("<i2")
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def cal(ses, iptal):
    """Sesi çalar; iptal edilirse hemen susar."""
    sure = len(ses) / SR
    yol = Path(tempfile.gettempdir()) / f"aificant_{os.getpid()}_{threading.get_ident()}.wav"
    _wav_yaz(ses, yol)
    if sys.platform == "win32":
        import winsound
        winsound.PlaySound(str(yol), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        bitis = time.time() + sure + 0.05
        while time.time() < bitis:
            if iptal.is_set():
                winsound.PlaySound(None, 0)
                return
            time.sleep(0.03)
        return
    oynatici = ["afplay", str(yol)] if sys.platform == "darwin" else ["aplay", "-q", str(yol)]
    try:
        p = subprocess.Popen(oynatici, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:  # oynatıcı yoksa sessizce bekle (test ortamı)
        iptal.wait(sure)
        return
    while p.poll() is None:
        if iptal.is_set():
            p.terminate()
            return
        time.sleep(0.03)


class Is:
    """Bir cevabın seslendirilmesi: biri üretir, öbürü çalar; böylece ilk cümle hemen başlar."""

    def __init__(self, motor, cumleler):
        self.motor, self.cumleler = motor, cumleler
        self.iptal = threading.Event()
        self.bitti = threading.Event()
        self.kuyruk = queue.Queue(maxsize=3)
        self.hata = None
        threading.Thread(target=self._uret, daemon=True).start()
        threading.Thread(target=self._cal, daemon=True).start()

    def _uret(self):
        try:
            self.motor.hazir.wait()
            if self.motor.hata:
                raise RuntimeError(self.motor.hata)
            for c in self.cumleler:
                if self.iptal.is_set():
                    break
                self.kuyruk.put(self.motor.uret(c))
        except Exception as e:
            self.hata = f"{type(e).__name__}: {e}"
            log("HATA:", self.hata)
        finally:
            self.kuyruk.put(None)

    def _cal(self):
        while True:
            ses = self.kuyruk.get()
            if ses is None or self.iptal.is_set():
                break
            cal(ses, self.iptal)
        self.bitti.set()

    def durdur(self):
        self.iptal.set()
        try:  # üretici kuyrukta beklemesin
            while True:
                self.kuyruk.get_nowait()
        except queue.Empty:
            pass


class Seslendirici:
    def __init__(self, motor):
        self.motor = motor
        self.is_ = None
        self._kilit = threading.Lock()

    def konus(self, metin):
        cumleler = cumlelere_bol(metin)
        with self._kilit:
            if self.is_:
                self.is_.durdur()
            self.is_ = Is(self.motor, cumleler) if cumleler else None
        return len(cumleler)

    def durdur(self):
        with self._kilit:
            if self.is_:
                self.is_.durdur()

    def konusuyor(self):
        i = self.is_
        return bool(i and not i.bitti.is_set())

    def son_hata(self):
        i = self.is_
        return i.hata if i else None


# ---------------------------------------------------------------- tarayıcı bağlantısı (HTTP)
def izinli_adresler():
    adresler = set()
    dosya = BASE / "izinli_adresler.txt"
    if dosya.exists():
        for satir in dosya.read_text(encoding="utf-8").splitlines():
            satir = satir.strip().rstrip("/")
            if satir and not satir.startswith("#"):
                adresler.add(satir)
    adresler.update(a.strip().rstrip("/") for a in os.environ.get("AIFICANT_ORIGINS", "").split(",") if a.strip())
    return adresler


def _izinli_mi(origin, adresler):
    if not origin:
        return False
    if re.match(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$", origin):
        return True
    return origin.rstrip("/") in adresler


def http_baslat(motor, ses, arka_planda=True):
    """127.0.0.1 üzerinde küçük bir HTTP sunucusu: /status, /speak, /stop."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    adresler = izinli_adresler()

    class Isleyici(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _basliklar(self, kod, govde=b""):
            origin = self.headers.get("Origin")
            self.send_response(kod)
            if _izinli_mi(origin, adresler):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            if govde:
                self.wfile.write(govde)

        def _json(self, veri, kod=200):
            self._basliklar(kod, json.dumps(veri, ensure_ascii=False).encode("utf-8"))

        def do_OPTIONS(self):
            self._basliklar(204)

        def do_GET(self):
            if self.path.split("?")[0] == "/status":
                return self._json(durum_bilgisi(motor, ses))
            self._json({"error": "bulunamadı"}, 404)

        def do_POST(self):
            origin = self.headers.get("Origin")
            if origin and not _izinli_mi(origin, adresler):
                return self._json({"error": "Bu siteye izin verilmedi: " + origin}, 403)
            yol = self.path.split("?")[0]
            if yol == "/stop":
                ses.durdur()
                return self._json({"ok": True})
            if yol == "/speak":
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                    metin = str(json.loads(self.rfile.read(min(n, 100000)) or b"{}").get("text", ""))[:4000]
                except Exception:
                    return self._json({"error": "geçersiz istek"}, 400)
                return self._json(konus_istegi(motor, ses, metin))
            self._json({"error": "bulunamadı"}, 404)

    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", HTTP_PORT), Isleyici)
    except OSError:
        log(f"Tarayıcı bağlantısı açılamadı: {HTTP_PORT} numaralı port kullanımda (program zaten açık olabilir).")
        return None
    log(f"Tarayıcı bağlantısı: http://127.0.0.1:{HTTP_PORT}")
    if arka_planda:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
    else:
        httpd.serve_forever()
    return httpd


def durum_bilgisi(motor, ses):
    return {"ready": motor.hazir.is_set() and not motor.hata,
            "loading": not motor.hazir.is_set(),
            "speaking": ses.konusuyor(),
            "error": motor.hata or ses.son_hata(),
            "sample": motor.ornek_adi}


def konus_istegi(motor, ses, metin):
    if motor.hazir.is_set() and motor.hata:
        return {"ok": False, "ready": True, "error": motor.hata}
    n = ses.konus(metin)
    return {"ok": True, "ready": motor.hazir.is_set(), "sentences": n}


# ---------------------------------------------------------------- MCP sunucusu
def sunucu():
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations

    motor = Motor()
    threading.Thread(target=motor.yukle, daemon=True).start()
    ses = Seslendirici(motor)
    http_baslat(motor, ses)  # aynı ses, tarayıcıdaki AIficant PWA için de
    zararsiz = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)

    app = MCPServer(SUNUCU_ADI, instructions="AIficant'ın cevaplarını kullanıcının kendi sesiyle hoparlörden okur.")

    @app.tool(annotations=zararsiz)
    def speak(text: str) -> dict:
        """Metni kullanıcının klonlanmış sesiyle hoparlörden okur. Önceki konuşmayı keser. Hemen döner; bitip bitmediğini status söyler."""
        return konus_istegi(motor, ses, text)

    @app.tool(annotations=zararsiz)
    def stop() -> dict:
        """Konuşmayı hemen durdurur."""
        ses.durdur()
        return {"ok": True}

    @app.tool(annotations=zararsiz)
    def status() -> dict:
        """Ses programının durumu: hazır mı, şu an konuşuyor mu, hata var mı."""
        return durum_bilgisi(motor, ses)

    app.run("stdio")


def sadece_http():
    motor = Motor()
    threading.Thread(target=motor.yukle, daemon=True).start()
    ses = Seslendirici(motor)
    if http_baslat(motor, ses, arka_planda=False) is None:
        sys.exit(1)


# ---------------------------------------------------------------- yardımcı komutlar
def dene(metin):
    motor = Motor()
    motor.yukle()
    if motor.hata:
        sys.exit(1)
    t0 = time.time()
    ses = Seslendirici(motor)
    ses.konus(metin)
    while ses.konusuyor():
        time.sleep(0.1)
    if ses.son_hata():
        sys.exit(1)
    log(f"Deneme bitti ({time.time() - t0:.1f} sn).")


def claude_ayari():
    """Claude masaüstü uygulamasının ayar dosyasına bu sunucuyu ekler (diğer ayarlara dokunmaz)."""
    adaylar = []
    if os.environ.get("APPDATA"):
        adaylar.append(Path(os.environ["APPDATA"]) / "Claude")
    paketler = Path(os.environ.get("LOCALAPPDATA", "")) / "Packages"
    if paketler.is_dir():  # Microsoft Store sürümü
        adaylar += [p / "LocalCache" / "Roaming" / "Claude" for p in paketler.glob("Claude_*")]
    if sys.platform == "darwin":
        adaylar.append(Path.home() / "Library" / "Application Support" / "Claude")
    var_olanlar = [a for a in adaylar if a.is_dir()] or adaylar[:1]
    if not var_olanlar:
        log("Claude ayar klasörü bulunamadı.")
        sys.exit(1)
    girdi = {"command": sys.executable, "args": [str(Path(__file__).resolve())],
             "env": {"COQUI_TOS_AGREED": "1", "PYTHONIOENCODING": "utf-8"}}
    for klasor in var_olanlar:
        klasor.mkdir(parents=True, exist_ok=True)
        dosya = klasor / "claude_desktop_config.json"
        ayar = {}
        if dosya.exists() and dosya.read_text(encoding="utf-8").strip():
            ayar = json.loads(dosya.read_text(encoding="utf-8"))
            yedek = dosya.with_suffix(".json.yedek")
            if not yedek.exists():
                yedek.write_text(dosya.read_text(encoding="utf-8"), encoding="utf-8")
        ayar.setdefault("mcpServers", {})[SUNUCU_ADI] = girdi
        dosya.write_text(json.dumps(ayar, indent=2, ensure_ascii=False), encoding="utf-8")
        log(f"Eklendi: {dosya}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--dene":
        dene(sys.argv[2] if len(sys.argv) > 2 else "Merhaba! Ben AIficant. Artık senin sesinle konuşuyorum.")
    elif len(sys.argv) > 1 and sys.argv[1] == "--claude-ayari":
        claude_ayari()
    elif len(sys.argv) > 1 and sys.argv[1] == "--http":
        sadece_http()
    else:
        sunucu()
