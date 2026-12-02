# YouTube Music for Amazon Alexa (Self-Hosted)

A self-hosted private Alexa Skill that lets you play music from YouTube Music on Amazon Echo devices using voice commands, powered by `ytmusicapi`, `yt-dlp`, Flask/Gunicorn, Docker, and `ngrok`.

---

## Architecture

```text
Amazon Echo
   │  ("Alexa, ask candy crush to play ...")
   ▼
Alexa Cloud ──► HTTPS (ngrok) ──► Docker: ytmusic-alexa (:5000)
                                      ├── POST /alexa        (ASK SDK + ytmusicapi search)
                                      └── GET  /stream/<id>  (yt-dlp audio stream proxy)
```

---

## Files in `~/ytmusic-alexa/`

- `app.py` — Flask + ASK SDK backend handling Alexa intents (`PlayMusicIntent`, `Pause`, `Resume`, `Next`, `Previous`, `Stop`) and proxying audio streams.
- `Dockerfile` — Python 3.12 image with `ffmpeg`, `yt-dlp`, `ytmusicapi`, `ask-sdk-core`, `flask-ask-sdk`, `gunicorn`, and patched `oscrypto`.
- `docker-compose.yml` — Runs `ytmusic-alexa` and `ngrok` together.
- `cookies.txt` (optional) — Netscape-format YouTube cookies for YouTube Music Premium / avoiding bot checks.

---

## Quick Start (Docker)

### 1. Configure `docker-compose.yml`

Set your `PUBLIC_URL`, `ngrok` static domain, and `NGROK_AUTHTOKEN` in `docker-compose.yml`:

### 2. Start the Stack

```bash
cd ~/ytmusic-alexa
docker compose up -d --build
```

### 3. Useful Commands

- Check container status: `docker compose ps`
- View live logs: `docker compose logs -f`
- Restart services: `docker compose restart`
- Update `yt-dlp` (if YouTube changes streaming):

  ```bash
  docker compose build --no-cache && docker compose up -d
  ```

- Ngrok web inspector (via SSH tunnel):

  ```bash
  ssh -L 4040:127.0.0.1:4040 username@hostname.local
  # Open http://localhost:4040
  ```

---

## Alexa Developer Console Setup

1. Create a **Custom** skill (*Provision your own*) at <https://developer.amazon.com/alexa/console/ask> using the same Amazon account and language as your Echo device.
2. **Build → Interfaces**: Enable **Audio Player** and click **Save Interfaces**.
3. **Build → Interaction Model → JSON Editor**:
   - Set `"invocationName"` to a non-music-provider phrase (e.g., `"custom jukebox"`).
   - Include `PlayMusicIntent` with slot `query` (`AMAZON.SearchQuery`) and built-in intents (`AMAZON.PauseIntent`, `AMAZON.ResumeIntent`, `AMAZON.NextIntent`, `AMAZON.PreviousIntent`, `AMAZON.StopIntent`, `AMAZON.CancelIntent`, `AMAZON.HelpIntent`).
   - Click **Save** and **Build Model**.
4. **Build → Endpoint**:
   - Select **HTTPS**.
   - **Default Region**: `https://YOUR-DOMAIN.ngrok-free.dev/alexa`
   - **SSL certificate type**: *My development endpoint is a sub-domain of a domain that has a wildcard certificate from a certificate authority (or trusted certificate authority).*
   - Click **Save Endpoints**.
5. **Test** tab: Set *Skill testing is enabled in:* to **Development**.

---

## Voice Commands

- **Play music**:
  - *"Alexa, ask candy crush to play Daft Punk"*
  - *"Alexa, play Daft Punk with candy crush"*
  - *"Alexa, play Daft Punk using candy crush"*
  - *"Alexa, open candy crush"* → *"Play Daft Punk"*
- **Playback controls** (while playing):
  - *"Alexa, pause"* / *"Alexa, resume"* / *"Alexa, next"* / *"Alexa, previous"* / *"Alexa, stop"*
- **Custom shortcuts** (Alexa App → More → Routines):
  - Create a voice trigger (e.g., *"Alexa, play my chill music"*) with a **Custom** action: `ask candy crush to play chill lo-fi beats`.

---

## Optional: YouTube Music Premium Cookies

To stream using your YouTube Music Premium account (and avoid YouTube anti-bot checks):

1. Log into `music.youtube.com` in a private/incognito browser window.
2. Export cookies in Netscape format as `cookies.txt` and close the browser window.
3. Place the file at `~/ytmusic-alexa/cookies.txt` and restart:

   ```bash
   docker compose restart ytmusic-alexa
   ```

---

## Ubuntu 24.04 Home Server Notes

- **Keep laptop awake with lid closed**:
  - `/etc/systemd/logind.conf`: `HandleLidSwitch=ignore`, `HandleLidSwitchExternalPower=ignore`, `HandleLidSwitchDocked=ignore`
  - `sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target`
- **Disable Wi-Fi power saving**:
  - `/etc/NetworkManager/conf.d/wifi-powersave-off.conf` → `[connection]` / `wifi.powersave = 2`
- **Local SSH**: `ssh <your_host_name>.local` (via `avahi-daemon`)
- **Remote SSH from anywhere**: Install Tailscale on the server (`sudo tailscale up`, with key expiry disabled) and on your phone/laptop, then connect to `ssh username@<tailscale-ip>`.
