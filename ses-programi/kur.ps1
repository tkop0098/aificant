# AIficant kurulumu (Windows): ses programı + düşünme programı (Ollama)
# kur.bat'a çift tıklayınca bu dosya çalışır.
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Kaynak = Split-Path -Parent $MyInvocation.MyCommand.Path
$Hedef  = Join-Path $env:LOCALAPPDATA "AIficantSes"
$SesKlasoru = Join-Path $Hedef "ses"
$Model = "gemma3:4b"

function Baslik($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }

Write-Host "AIficant kuruluyor. İnternet hızına göre 15-45 dakika sürebilir." -ForegroundColor Yellow

# 1) Python 3.11
Baslik "1/6 Python 3.11 kontrol ediliyor"
function Python-Bul {
    try { $v = & py -3.11 -c "import sys;print(sys.executable)" 2>$null; if ($LASTEXITCODE -eq 0 -and $v) { return $v.Trim() } } catch {}
    foreach ($p in @("$env:LOCALAPPDATA\Programs\Python\Python311\python.exe", "C:\Program Files\Python311\python.exe")) {
        if (Test-Path $p) { return $p }
    }
    return $null
}
$Py = Python-Bul
if (-not $Py) {
    Write-Host "Python 3.11 bulunamadı, kuruluyor..."
    try { winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements } catch { }
    $Py = Python-Bul
}
if (-not $Py) {
    Write-Host "Python 3.11 kurulamadı. https://www.python.org/downloads/release/python-3119/ adresinden 'Windows installer (64-bit)' indirip kur, sonra kur.bat'ı tekrar çalıştır." -ForegroundColor Red
    exit 1
}
Write-Host "Python: $Py"

# 2) Klasör ve sanal ortam
Baslik "2/6 Program klasörü hazırlanıyor: $Hedef"
New-Item -ItemType Directory -Force $Hedef, $SesKlasoru | Out-Null
Copy-Item (Join-Path $Kaynak "ses_sunucusu.py") $Hedef -Force
Copy-Item (Join-Path $Kaynak "izinli_adresler.txt") $Hedef -Force
Copy-Item (Join-Path $Kaynak "baslat.bat") $Hedef -Force
$VPy = Join-Path $Hedef "venv\Scripts\python.exe"
if (-not (Test-Path $VPy)) { & $Py -m venv (Join-Path $Hedef "venv") }

# 3) Paketler
Baslik "3/6 Gerekli paketler indiriliyor (yaklaşık 1 GB)"
& $VPy -m pip install --upgrade pip --quiet
& $VPy -m pip install "coqui-tts==0.29.0" "torch==2.8.*" "torchaudio==2.8.*" "mcp==2.4.*" "imageio-ffmpeg"
if ($LASTEXITCODE -ne 0) { Write-Host "Paketler kurulamadı. İnternet bağlantını kontrol edip tekrar dene." -ForegroundColor Red; exit 1 }

# 4) Ses kaydın
Baslik "4/6 Ses kaydın"
$Uzantilar = @(".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".webm", ".wma", ".mp4", ".amr", ".3gp")
function Kayit-Bul($klasor) { Get-ChildItem $klasor -File -ErrorAction SilentlyContinue | Where-Object { $Uzantilar -contains $_.Extension.ToLower() -and $_.Name -ne "_ornek.wav" } | Sort-Object LastWriteTime -Descending | Select-Object -First 1 }
$Kayit = Kayit-Bul (Join-Path $Kaynak "ses")
if (-not $Kayit) { $Kayit = Kayit-Bul $Kaynak }
if ($Kayit) { Copy-Item $Kayit.FullName $SesKlasoru -Force; Write-Host "Kayıt bulundu: $($Kayit.Name)" }
while (-not (Kayit-Bul $SesKlasoru)) {
    Write-Host "Ses kaydını (25-30 saniye, sessiz ortamda) açılan klasöre koy." -ForegroundColor Yellow
    Start-Process explorer.exe $SesKlasoru
    Read-Host "Kaydı koyduktan sonra Enter'a bas"
}

# 5) Lisans, ses modeli ve deneme
Baslik "5/6 Ses modeli"
Write-Host "Ses modeli (XTTS v2) 'Coqui Public Model License' ile gelir:"
Write-Host "  - Kişisel ve ticari olmayan kullanım içindir."
Write-Host "  - Lisans metni: https://coqui.ai/cpml"
$Onay = Read-Host "Bu şartları kabul ediyor musun? (E/H)"
if ($Onay -notmatch '^[EeYy]') { Write-Host "Kurulum durduruldu." -ForegroundColor Red; exit 1 }
$env:COQUI_TOS_AGREED = "1"
Write-Host "Model indiriliyor (ilk seferde ~1.9 GB) ve senin sesinle bir deneme cümlesi okunacak..."
& $VPy (Join-Path $Hedef "ses_sunucusu.py") --dene "Merhaba! Ben AIficant. Artık senin sesinle konuşuyorum."
if ($LASTEXITCODE -ne 0) { Write-Host "Deneme başarısız oldu. Yukarıdaki hata mesajını Claude'a gönder." -ForegroundColor Red; exit 1 }

# Claude masaüstü uygulaması varsa ona da ekle (yoksa sorun değil)
try { & $VPy (Join-Path $Hedef "ses_sunucusu.py") --claude-ayari } catch { }

# Masaüstüne kısayol
$Masaustu = [Environment]::GetFolderPath("Desktop")
Copy-Item (Join-Path $Kaynak "baslat.bat") (Join-Path $Masaustu "AIficant ses programı.bat") -Force

# 6) Düşünme programı: Ollama
Baslik "6/6 Düşünme programı (Ollama, ücretsiz)"
function Ollama-Bul {
    $c = Get-Command ollama -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    $p = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
    if (Test-Path $p) { return $p }
    return $null
}
$Ollama = Ollama-Bul
if (-not $Ollama) {
    Write-Host "Ollama kuruluyor..."
    try { winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements } catch { }
    $Ollama = Ollama-Bul
}
if (-not $Ollama) {
    Write-Host "Ollama kurulamadı. https://ollama.com/download adresinden kur, sonra kur.bat'ı tekrar çalıştır." -ForegroundColor Red
    exit 1
}
# Yalnızca AIficant sitesi Ollama'ya bağlanabilsin
$Adresler = (Get-Content (Join-Path $Kaynak "izinli_adresler.txt") | Where-Object { $_.Trim() -and -not $_.Trim().StartsWith("#") } | ForEach-Object { $_.Trim().TrimEnd("/") }) -join ","
[Environment]::SetEnvironmentVariable("OLLAMA_ORIGINS", $Adresler, "User")
$env:OLLAMA_ORIGINS = $Adresler
Get-Process -Name "ollama*" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
$OllamaUygulama = "$env:LOCALAPPDATA\Programs\Ollama\ollama app.exe"
if (Test-Path $OllamaUygulama) { Start-Process $OllamaUygulama } else { Start-Process $Ollama "serve" -WindowStyle Hidden }
Start-Sleep -Seconds 6
Write-Host "Düşünme modeli indiriliyor ($Model, ~3.3 GB)..."
& $Ollama pull $Model
if ($LASTEXITCODE -ne 0) { Write-Host "Model indirilemedi. Daha sonra komut satırında 'ollama pull $Model' çalıştırabilirsin." -ForegroundColor Red }

Write-Host ""
Write-Host "Kurulum bitti!" -ForegroundColor Green
Write-Host "Kullanmak için:"
Write-Host "  1) Masaüstündeki 'AIficant ses programı' dosyasına çift tıkla (pencere açık kalsın)."
Write-Host "  2) AIficant sayfasını Chrome ya da Edge'de aç: $Adresler"
Write-Host "  3) Tarayıcı yerel ağ erişimi izni sorarsa 'İzin ver' de. Adres çubuğundaki 'Yükle' simgesiyle uygulama olarak kurabilirsin."
Write-Host "Kaydını değiştirmek istersen yeni kaydı şu klasöre koy: $SesKlasoru"
