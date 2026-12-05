# MDS project

## Video pipeline (OBS → nginx → ffmpeg → HLS)

```
OBS ──RTMP──> rtmp://127.0.0.1/obs/program          (endpoint len pre OBS)
                 │
          support-scripts/transcode.bat (ffmpeg, NVENC)
                 │  1080p 5 Mb/s · 720p 2,8 Mb/s · 480p 1,3 Mb/s
                 ▼
         rtmp://127.0.0.1/hls/program_{1080,720,480}
                 │  nginx-rtmp: HLS fragmenty 2 s + adaptívny master playlist
                 ▼
         https://<server>/hls/program.m3u8  ──>  https://<server>/  (stránka diváka)
```

| Adresa | Čo to je |
|---|---|
| `https://localhost/` | stránka diváka (Video.js, automatický aj ručný výber kvality) |
| `https://localhost/hls/program.m3u8` | adaptívny HLS stream |
| `https://localhost:8443/` | rozhranie režiséra cez HTTPS (proxy na Flask `127.0.0.1:5000`) |
| `https://localhost/stats` | štatistiky RTMP servera (iba z localhostu) |
| `http://…` | presmeruje na HTTPS |

### Požiadavky

* Windows, nginx s RTMP modulom z e-learningu (je v `nginx/`)
* ffmpeg v PATH alebo v `C:\ffmpeg\ffmpeg\bin\ffmpeg.exe`
* NVIDIA GPU pre hardvérové kódovanie (bez nej spusti transkodér s parametrom `cpu`)
* OBS Studio 28+
* Python 3.12+

### Režisérská webová aplikace

1. **Instalace**
   ```powershell
   cd director-webapp
   python -m venv .venv
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. **Tajné klíče**: `python python\setup_env.py` vytvoří `python/.env` a vypíše heslo pro OBS WebSocket a heslo režiséra.
3. **OBS**
   * *Profil → Importovat* → `obs-conf/profile` a vyber ho.
   * *Nástroje → Nastavení WebSocket serveru*: zapnout, port 4455, heslo = `OBS_WS_PASSWORD` z `.env`.
4. **Spuštění** (OBS musí běžet): `python python\main.py`, pak otevři `https://localhost:8443` a přihlas se heslem režiséra.

### Spustenie Nginx

1. **Certifikát** – `support-scripts\gen-cert.ps1`.
2. **Video časť** – dvojklik na `start-video.bat` v koreni repozitára (otvorí 2 okná: nginx a transkodér).
   Bez NVIDIA GPU: `start-video.bat cpu`. Jednotlivo: `nginx\start-nginx.bat` a `support-scripts\transcode.bat`.
3. **OBS** – *Profil → Importovat* → `obs-conf/profile` a vyber ho v menu *Profil*
   (nastaví stream na `rtmp://127.0.0.1/obs`, klíč `program`, 1920×1080 @ 30 fps, 8000 kb/s, klíčové snímky 2 s)
   Potom **Spustiť vysielanie**.
4. **Divák** – otvor `https://localhost/` (prehliadač upozorní na self-signed certifikát → *Pokračovať*).
   Kým OBS nevysiela, stránka zobrazuje hlášku o čakaní; prehrávač sa objaví sám do pár sekúnd od začiatku vysielania.

Z iného zariadenia v sieti: `https://<IP-počítača>/` – vo Windows Firewall treba povoliť porty 443 (a 8443 pre réžiu).

### Pred odovzdaním

Vypni nginx a transkodér a spusti `support-scripts\clean-temp.bat` – zmaže HLS fragmenty, logy a nahrávky.

### Poznámky

* Transkodér beží ako samostatný skript, lebo nginx-rtmp na Windows nepodporuje direktívy `exec` (viď README modulu, „Windows limitations“).
  Skript beží v slučke – keď OBS nevysiela, každé 2 s sa skúsi pripojiť znova.
* Na iPhone (Safari) sa HLS prehráva natívne, kvalitu volí automaticky systém; ručný výber funguje v Chrome/Edge (desktop aj Android).
