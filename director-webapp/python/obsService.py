import obsws_python as obs
from obsws_python.error import OBSSDKRequestError, OBSSDKError
from pathlib import Path
import threading   # FIX
import functools   # FIX


# ---- Info bar (role 3): background + text shared by all scenes ----
INFO_BG = "Info_Bar_BG"
INFO_TEXT = "Info_Bar"
INFO_BAR_HEIGHT = 90
DEFAULT_INFO_TEXT = "Welcome to the live session"
DEFAULT_TEXT_COLOR = "#FFFFFF"
DEFAULT_BAR_COLOR = "#1E3A8A"


def hex_to_obs(hex_color):
    """'#RRGGBB' -> OBS integer in 0xAABBGGRR format (fully opaque)."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (0xFF << 24) | (b << 16) | (g << 8) | r


def obs_to_hex(value):
    """OBS integer 0xAABBGGRR -> '#RRGGBB'."""
    value = int(value)
    r, g, b = value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF
    return f"#{r:02X}{g:02X}{b:02X}"


# FIX: one OBS call at a time. The websocket is shared and not thread-safe;
# parallel Flask requests were stealing each other's replies and hanging forever.
def _locked(fn): # Decorator that makes the calls thread safe
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            try:
                return fn(self, *args, **kwargs)
            except OBSSDKRequestError:
                raise              # OBS replied with an error -> connection is fine
            except Exception:
                self._reset()      # timeout / dead socket -> reconnect on next call
                raise
    return wrapper


class OBSController:
    def __init__(self, host="localhost", port=4455, password="SuperSecretOBSPass"):
        self.host = host
        self.port = port
        self.password = password
        self.client = None
        self._lock = threading.RLock()   # FIX (RLock: locked methods can call each other)
        self._text_kind = None   # info bar: detected text source kind
        self._color_kind = None
        self._ensure_standby() #To create the default infographic scene

    def _reset(self):  # FIX: drop a broken connection so the next call reconnects cleanly
        if self.client is not None:
            try:
                self.client.disconnect()
            except Exception:
                pass
        self.client = None

    def _input_exists(self, name):
        return any(i["inputName"] == name for i in self.client.get_input_list().inputs)

    @_locked  # FIX
    def _ensure_standby(self):
        standby = "Standby"
        standby_input = "Standby_Video"
        standby_file = Path(__file__).resolve().parent.parent.parent / "obs-conf" / "assets" / "standby.mp4"

        if not self.client:
           self.connect()
        
        c = self.client

        if not any(s["sceneName"] == standby for s in c.get_scene_list().scenes):
            c.create_scene(standby)

        settings = {
            "is_local_file": True,
            "local_file": str(standby_file),
            "looping": True,
            "restart_on_activate": True,
            "close_when_inactive": False,
        }

        if self._input_exists(standby_input):
            c.set_input_settings(standby_input, settings, True)   # True = overlay (merge)
        else:
            c.create_input(standby, standby_input, "ffmpeg_source", settings, True)
        self._fit_source(standby, standby_input)
        self.add_info_bar(standby)
        self.switch_obs_scene(standby)
        
    def _fit_source(self, scene, source, mode="OBS_BOUNDS_SCALE_OUTER"):
        c = self.client
        v = c.get_video_settings()
        item_id = c.get_scene_item_id(scene, source).scene_item_id
        c.set_scene_item_transform(scene, item_id, {
            "positionX": 0,
            "positionY": 0,
            "alignment": 5,                 
            "boundsType": mode,
            "boundsWidth": v.base_width,
            "boundsHeight": v.base_height,
            "boundsAlignment": 0,
        })
    #################################################################################################

                                    #Service function above

    #################################################################################################

    @_locked  # FIX
    def connect(self):
        """Establishes the WebSocket connection to OBS."""
        if not self.client:
            self.client = obs.ReqClient(host=self.host, port=self.port, password=self.password,
                                        timeout=5)  # FIX: fail instead of hanging forever
            print("Connected to OBS WebSocket.")

    @_locked  # FIX
    def configure_srt(self, srt_port, stream_id, psk):
        """Constructs the SRT URL and applies it to OBS."""
        ctx = srt_port-9000
        if not self.client:
           self.connect()

        scene_name = f"Scene_{ctx}"
        scene_input = f"SRT_{ctx}"
        
        srt_url = f"srt://0.0.0.0:{srt_port}?mode=listener&passphrase={psk}&pbkeylen=16&streamid={stream_id}"
        self.client.create_scene(name=scene_name)

        self.client.create_input(
            sceneName=scene_name, #Quick hack but IDC ATP
            inputName=scene_input,
            inputKind="ffmpeg_source",
            inputSettings={
                    "input": srt_url,
                    "is_local_file": False,
                    "close_when_inactive": False,   # keep the listener alive when scene isn't shown
                    "restart_on_activate": False,   # don't reset the stream when scene is re-shown
                },
            sceneItemEnabled=True
        )

        self._fit_source(scene_name, scene_input)
        self.add_info_bar(scene_name)

    @_locked  # FIX
    def remove_srt(self, srt_port):
        """Removes the SRT input and its scene from OBS."""
        ctx = srt_port - 9000
        if not self.client:
            self.connect()  # FIX: was "self.client = self.connect()", which set client to None

        try:
            self.client.remove_input(f"SRT_{ctx}")
        except OBSSDKRequestError as e:
            if e.code != 600:  # 600 = already gone, ignore
                raise

        try:
            self.client.remove_scene(f"Scene_{ctx}")
        except OBSSDKRequestError as e:
            if e.code != 600:
                raise
    
    @_locked  # FIX
    def switch_obs_scene(self,scene_name):
        if not self.client:
            self.connect()
        self.client.set_current_program_scene(scene_name)

    @_locked  # FIX
    def get_screenshot_uri(self, scene_name, width=640, height=360, quality=60):
        if not self.client:
                self.connect()
        try:
            resp = self.client.get_source_screenshot(
                name=scene_name, img_format="jpg",
                width=width, height=height, quality=quality,
            )
        except OBSSDKRequestError:  # FIX: OBS said no (e.g. scene gone) -> connection is fine
            return None
        except (OBSSDKError, OSError):
            self._reset()           # FIX: timeout / dead socket -> reconnect next time
            return None 
        return resp.image_data

    @_locked  # FIX
    def is_stream_live(self,scene_name, source_name):
        if not self.client:  # FIX: was missing
            self.connect()
        item_id = self.client.get_scene_item_id(scene_name, source_name).scene_item_id
        transform = self.client.get_scene_item_transform(scene_name, item_id).scene_item_transform
        
        return transform.get("sourceWidth", 0) > 0

    @_locked  # FIX
    def get_live_scene(self):
        if not self.client:
            self.connect()
        return self.client.get_current_program_scene().current_program_scene_name

    @_locked  # FIX
    def start_stream(self):
        """Triggers OBS to begin streaming."""
        if self.client:
            self.client.start_stream()
            print("OBS stream started.")
    @staticmethod
    def port_to_names(port):
        ctx = port-9000
        scene_name = f"Scene_{ctx}"
        scene_input = f"SRT_{ctx}"

        return scene_name, scene_input

    #################################################################################################

                                    # Info bar 

    #################################################################################################

    def _detect_kinds(self):
        kinds = self.client.get_input_kind_list(False).input_kinds
        self._text_kind = next((k for k in kinds if k.startswith("text_gdiplus")), None) \
            or next((k for k in kinds if k.startswith("text_ft2_source")), None)
        self._color_kind = next((k for k in kinds if k.startswith("color_source")), "color_source_v3")

    def _text_color_settings(self, hex_color):
        value = hex_to_obs(hex_color)
        if self._text_kind.startswith("text_gdiplus"):
            return {"color": value}
        return {"color1": value, "color2": value}  # ft2 uses a two-color gradient

    def _item_in_scene(self, scene, source):
        return any(i["sourceName"] == source for i in self.client.get_scene_item_list(scene).scene_items)

    def _create_info_sources(self, scene):
        """Creates the info bar inputs (only once), added straight into the given scene."""
        v = self.client.get_video_settings()
        if not self._input_exists(INFO_BG):
            self.client.create_input(scene, INFO_BG, self._color_kind, {
                "color": hex_to_obs(DEFAULT_BAR_COLOR),
                "width": v.base_width,
                "height": INFO_BAR_HEIGHT,
            }, True)
        if not self._input_exists(INFO_TEXT):
            settings = {
                "text": DEFAULT_INFO_TEXT,
                "font": {"face": "Arial", "size": 48, "style": "Bold", "flags": 1},
            }
            settings.update(self._text_color_settings(DEFAULT_TEXT_COLOR))
            self.client.create_input(scene, INFO_TEXT, self._text_kind, settings, True)

    @_locked  # FIX
    def add_info_bar(self, scene):
        """Adds the info bar (background + text) on top of the scene, at the bottom of the frame."""
        if not self.client:
            self.connect()
        if self._text_kind is None:
            self._detect_kinds()
        c = self.client
        v = c.get_video_settings()
        self._create_info_sources(scene)
        top = v.base_height - INFO_BAR_HEIGHT
        for source, x, y in ((INFO_BG, 0, top), (INFO_TEXT, 40, top + 15)):
            if not self._item_in_scene(scene, source):
                c.create_scene_item(scene, source, True)
            item_id = c.get_scene_item_id(scene, source).scene_item_id
            c.set_scene_item_transform(scene, item_id, {
                "positionX": x, "positionY": y, "alignment": 5,
                "boundsType": "OBS_BOUNDS_NONE",
            })
            # move to the top (highest index = topmost)
            count = len(c.get_scene_item_list(scene).scene_items)
            c.set_scene_item_index(scene, item_id, count - 1)

    @_locked  # FIX
    def get_info_bar(self):
        """Returns the current text and colors of the info bar."""
        if not self.client:
            self.connect()
        if self._text_kind is None:
            self._detect_kinds()
        text = self.client.get_input_settings(INFO_TEXT).input_settings
        bg = self.client.get_input_settings(INFO_BG).input_settings
        color_key = "color" if self._text_kind.startswith("text_gdiplus") else "color1"
        return {
            "text": text.get("text", ""),
            "text_color": obs_to_hex(text[color_key]) if color_key in text else DEFAULT_TEXT_COLOR,
            "bar_color": obs_to_hex(bg["color"]) if "color" in bg else DEFAULT_BAR_COLOR,
        }

    @_locked  # FIX
    def set_info_bar(self, text=None, text_color=None, bar_color=None):
        """Changes the info bar. Applies to all scenes at once (shared sources)."""
        if not self.client:
            self.connect()
        if self._text_kind is None:
            self._detect_kinds()
        settings = {}
        if text is not None:
            settings["text"] = text
        if text_color:
            settings.update(self._text_color_settings(text_color))
        if settings:
            self.client.set_input_settings(INFO_TEXT, settings, True)
        if bar_color:
            self.client.set_input_settings(INFO_BG, {"color": hex_to_obs(bar_color)}, True)