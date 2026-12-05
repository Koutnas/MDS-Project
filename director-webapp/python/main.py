from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from functools import wraps
import obsService
import cryptoService
import heartbeat
import os
from flask import Response  # role 3: plain-text speaker instructions
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")


app = Flask(__name__, template_folder='../html', static_folder='../static')

obsController = obsService.OBSController(password=os.environ["OBS_WS_PASSWORD"])
crypto = cryptoService.CryptoService(hash=os.environ["DIRECTOR_PASSWORD_HASH"])
sceneCache = {} #Holds state for updating the preview
heart = heartbeat.Heartbeat(password=os.environ["OBS_WS_PASSWORD"])

app.secret_key = os.environ["FLASK_SECRET_KEY"]
app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_SAMESITE="Lax")

#Some random function that ensures you cannot access api endpoints and dashboard unauthenticated
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

############################################################################# ALL THE MAIN REDIRECTS
@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        if crypto.check_director_password(request.form.get('password')):
            session['logged_in'] = True
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid password')
    return render_template('auth.html')

@app.route('/dashboard')
@login_required
def dashboard():
    obsController.connect() #Connecting to OBS
    return render_template('web-app.html', info=obsController.get_info_bar())

############################################################################## endopoint APIs

@app.route("/api/add-speaker")
@login_required
def add_speaker():
    srtid, psk, port = crypto.generate_srt_credentials()
    obsController.configure_srt(port,srtid,psk)
    sceneCache[srtid] = {"port":port,
                         "psk":psk}
    return {"status": "success"}, 200

@app.route("/api/remove-speaker", methods=['POST'])
@login_required
def remove_speaker():
    id = request.json['uniqueId']
    speaker = sceneCache.get(id)
    if speaker is None:
        return {"status": "not found"}, 404

    live_port = get_live_port()

    if live_port == sceneCache[id]["port"]:
        obsController.switch_obs_scene("Standby")

    obsController.remove_srt(speaker["port"])
    crypto.srtids.remove(id)
    sceneCache.pop(id)
    return {"status": "success"}, 200

@app.route("/api/refresh-speakers")
@login_required
def refresh_speakers():
    data = []

    live_port = get_live_port()

    for uniqueId in sceneCache:
        is_selected = True if live_port == sceneCache[uniqueId]["port"] else False
        scene_name,source_name = obsController.port_to_names(sceneCache[uniqueId]["port"])
        data.append({
            "uniqueId": uniqueId, 
            "port": sceneCache[uniqueId]["port"], 
            "psk": sceneCache[uniqueId]["psk"],
            "is_selected": is_selected,
            "is_up": obsController.is_stream_live(scene_name,source_name)
        })
    return jsonify(data)


@app.route("/api/switch-scene",methods=['POST'])
@login_required
def switch_scene():
    data = request.json
    
    new_id = data["uniqueId"]

    if(new_id == "0"):
        obsController.switch_obs_scene("Standby")
        return {"status": "success"}, 200

    port = sceneCache[new_id]["port"]
    obsController.switch_obs_scene(f"Scene_{port-9000}")
    return {"status": "success"}, 200

@app.route("/api/refresh-preview")
@login_required
def refresh_previews():
    result = {}
    for uniqueId in sceneCache:
        uri = obsController.get_screenshot_uri(f"Scene_{sceneCache[uniqueId]["port"] - 9000}")
        result[uniqueId] = uri
    result["0"] = obsController.get_screenshot_uri("Standby")
    return jsonify(result)

############################################################################## Role 3: info bar, ON AIR, speaker instructions

# Address shown to speakers in their instructions (public IP / domain of the central server).
# If not set, the host the director used to open the web UI is used.
SRT_PUBLIC_HOST = os.environ.get("SRT_PUBLIC_HOST")

@app.route('/info-bar', methods=['POST'])
@login_required
def info_bar_form():
    """Plain HTML form (no JS) - text and colors of the info bar."""
    obsController.set_info_bar(
        text=request.form.get('text', ''),
        text_color=request.form.get('text_color'),
        bar_color=request.form.get('bar_color'),
    )
    flash('Info bar updated')
    return redirect(url_for('dashboard'))

@app.route('/speaker/<uniqueId>/instructions')
@login_required
def speaker_instructions(uniqueId):
    """Plain-text instructions for a speaker - opens in a new tab, ready to copy and send."""
    speaker = sceneCache.get(uniqueId)
    if speaker is None:
        return "Speaker not found", 404
    host = SRT_PUBLIC_HOST or request.host.split(':')[0]
    port, psk = speaker["port"], speaker["psk"]
    url = f"srt://{host}:{port}?mode=caller&passphrase={psk}&pbkeylen=16&streamid={uniqueId}"
    text = f"""Instructions for speaker: Speaker {port - 9000}
==========================================

Identifier (Stream ID):  {uniqueId}
SRT port:                {port}
Pre-shared key (PSK):    {psk}
Encryption:              AES-128 (pbkeylen=16)

SRT address:
{url}

--- Option A: OBS Studio ---
Settings -> Stream -> Service: Custom
Server: {url}
Stream key: (leave empty)
Recommended: x264, 2500 kbps, keyframe interval 2 s.

--- Option B: FFmpeg (test pattern) ---
ffmpeg -re -f lavfi -i testsrc2=size=1280x720:rate=30 -f lavfi -i sine=frequency=440 -c:v libx264 -preset veryfast -tune zerolatency -g 60 -b:v 2500k -c:a aac -b:a 128k -f mpegts "{url}"
"""
    return Response(text, mimetype="text/plain; charset=utf-8")

@app.route("/api/status")
@login_required
def status():
    """What is on air right now and whether it has a signal (for the ON AIR badge)."""
    live_scene = obsController.get_live_scene()
    if live_scene.startswith("Scene_"):
        live_name = f"Speaker {live_scene[6:]}"
        is_up = obsController.is_stream_live(live_scene, f"SRT_{live_scene[6:]}")
    else:
        live_name = live_scene
        is_up = True
    return jsonify({"live_scene": live_scene, "live_name": live_name, "is_up": is_up})

#######################################HELPER NO WEB ACCESS###########################################

def get_live_port():
    live_port = 0
    live_scene_name = obsController.get_live_scene()
    if(live_scene_name != "Standby"):
        live_port = int(live_scene_name[6:]) + 9000 #Quick hack to get the live scene port which is tracked
    return live_port

if __name__ == '__main__':
    heart.start_heartbeat()
    app.run(debug=False, host='127.0.0.1', port=5000)