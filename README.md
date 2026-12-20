# AIficant

Senin sesinle konuşan, bilgisayarında **ücretsiz** çalışan yapay zeka asistanı. Tarayıcıda açılır, uygulama (PWA) olarak kurulabilir.

**Aç:** https://tkop0098.github.io/aificant/

| Parça | Ne yapar | Nerede çalışır |
|---|---|---|
| AIficant (bu sayfa) | Sohbet ekranı, ses küresi | Tarayıcı (Chrome / Edge) |
| Ollama + `gemma3:4b` | Düşünür, cevap yazar | Senin bilgisayarın |
| Ses programı (XTTS v2) | Cevapları senin sesinle okur | Senin bilgisayarın |
| Tarayıcının konuşma tanıması | Mikrofondan söyleneni yazıya çevirir | Chrome / Edge |

## Kurulum (Windows)

1. Bu depoyu indir: **Code → Download ZIP**, sonra zip'i aç.
2. 15–30 saniyelik ses kaydını `ses-programi/ses` klasörüne koy.
3. `ses-programi/kur.bat` dosyasına çift tıkla. Ayrıntılar: [`ses-programi/OKUBENI.txt`](ses-programi/OKUBENI.txt)
4. Masaüstündeki **AIficant ses programı** dosyasını aç, sonra AIficant sayfasını aç.

Ses kayıtları `.gitignore` ile depodan uzak tutulur. Kendi kaydını herkese açık bir yere yükleme: sesin klonlanabilir.

## Lisanslar

Ses modeli XTTS v2, [Coqui Public Model License](https://coqui.ai/cpml) ile gelir: kişisel, ticari olmayan kullanım. Düşünme modeli Gemma, Google'ın Gemma kullanım şartlarına tabidir.
