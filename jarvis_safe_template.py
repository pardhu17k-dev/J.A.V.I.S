import speech_recognition as sr
import os, time, threading, subprocess, json, random, queue, math, re
import tkinter as tk
import requests
import psutil
import pyautogui
from collections import deque
from datetime import datetime
from duckduckgo_search import DDGS
import spotipy
from spotipy.oauth2 import SpotifyOAuth
import webbrowser
import urllib.parse
import pyttsx3

from elevenlabs.client import ElevenLabs
from elevenlabs.play import play

# API keys/secrets from environment variables (safe for GitHub sharing)
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID", "")
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET", "")
SPOTIFY_REDIRECT_URI = os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback")

client = ElevenLabs(api_key=ELEVENLABS_API_KEY) if ELEVENLABS_API_KEY else None

_tts_queue = queue.Queue()
_el_quota_hit = False


def _tts_worker():
    import pythoncom

    pythoncom.CoInitialize()
    local_engine = pyttsx3.init()
    local_engine.setProperty("rate", 165)
    local_engine.setProperty("volume", 1.0)
    voices = local_engine.getProperty("voices")
    local_engine.setProperty("voice", voices[0].id if voices else None)
    while True:
        text = _tts_queue.get()
        if text is None:
            break
        try:
            global _el_quota_hit
            if client and not _el_quota_hit:
                try:
                    audio = client.text_to_speech.convert(
                        text=text,
                        voice_id="EXAVITQu4vr4xnSDxMaL",
                        model_id="eleven_multilingual_v2",
                    )
                    play(audio)
                    _tts_queue.task_done()
                    continue
                except Exception as e:
                    if "quota_exceeded" in str(e) or "0 credits" in str(e):
                        _el_quota_hit = True
                        print("ElevenLabs quota exhausted. Switching to local TTS.")
                    else:
                        print(f"ElevenLabs error: {e}")
            local_engine.say(text)
            local_engine.runAndWait()
        except Exception as e:
            print("TTS error:", e)
        _tts_queue.task_done()


threading.Thread(target=_tts_worker, daemon=True).start()


def spotify_configured():
    return bool(SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET)


def spotify_unavailable_message():
    return (
        "Spotify is not configured, sir. Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET "
        "environment variables and try again."
    )


def init_spotify_client():
    if not spotify_configured():
        return None
    try:
        return spotipy.Spotify(
            auth_manager=SpotifyOAuth(
                client_id=SPOTIFY_CLIENT_ID,
                client_secret=SPOTIFY_CLIENT_SECRET,
                redirect_uri=SPOTIFY_REDIRECT_URI,
                scope="user-read-playback-state,user-modify-playback-state",
            )
        )
    except Exception as e:
        print("Spotify init error:", e)
        return None


sp = init_spotify_client()

root = tk.Tk()
root.title("Jarvis")
root.geometry("500x350")
root.configure(bg="black")
output_label = tk.Label(root, text="", fg="white", bg="black", wraplength=450, font=("Consolas", 11))
output_label.pack(pady=20)


def update(text):
    root.after(0, lambda: output_label.config(text=text))


def speak(text, wait=False):
    print("Jarvis:", text)
    update("Jarvis: " + text)
    _tts_queue.put(text)
    if wait:
        _tts_queue.join()


# Keep storage path shareable/project-relative.
# Optional local override example: os.getenv("JARVIS_DATA_PATH", BASE_DIR)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BRAIN_FILE = os.path.join(BASE_DIR, "brain.json")


def load_brain():
    try:
        with open(BRAIN_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {"habits": {}, "memory": {}}


def save_brain(data):
    with open(BRAIN_FILE, "w") as f:
        json.dump(data, f, indent=4)


brain = load_brain()
conversation_history = deque(maxlen=8)

recognizer = sr.Recognizer()
recognizer.energy_threshold = 300
recognizer.dynamic_energy_threshold = False

with sr.Microphone() as _src:
    recognizer.adjust_for_ambient_noise(_src, duration=1)


def listen_passive():
    with sr.Microphone() as source:
        try:
            audio = recognizer.listen(source, timeout=3, phrase_time_limit=3)
        except Exception:
            return ""
    try:
        return recognizer.recognize_google(audio, language="en-IN").lower()
    except Exception:
        return ""


def listen():
    print("Listening...")
    with sr.Microphone() as source:
        try:
            audio = recognizer.listen(source, timeout=6, phrase_time_limit=6)
        except Exception:
            return ""
    try:
        text = recognizer.recognize_google(audio, language="en-IN").lower()
        print("You:", text)
        return text
    except Exception:
        return ""


def clean_query(text):
    for p in ["jarvis", "hey", "please", "can you", "tell me", "search for", "find", "about"]:
        text = text.replace(p, "")
    return text.strip()


FILLERS = [
    "Let me check that.",
    "One moment, sir.",
    "On it.",
    "Right away.",
    "Give me a second.",
    "Interesting. Let me think.",
    "Processing.",
    "Allow me a moment.",
]


def filler():
    speak(random.choice(FILLERS))


# ─── Conversational Personality Responses ────────────────────────────────────

GREETINGS = ["hello", "hi", "hey", "good morning", "good evening", "good afternoon", "what's up", "whats up", "sup", "howdy"]
GREETING_RESPONSES = [
    "Hello, sir. What can I do for you today?",
    "Hey. All systems nominal — what do you need?",
    "Good to hear from you. What's on the agenda?",
    "At your service. What do you have in mind?",
    "Hello. Ready and standing by.",
]

HOW_ARE_YOU = ["how are you", "how are you doing", "how do you feel", "how's it going", "hows it going", "you doing okay", "are you okay", "you alright"]
HOW_ARE_YOU_RESPONSES = [
    "Running at full capacity, sir. Thanks for asking.",
    "Optimal. All my circuits are in excellent shape.",
    "I'm functioning perfectly. Better than most people, actually.",
    "If I said 'wonderful,' would you be surprised? Everything's running smoothly.",
    "Doing well, sir. Ready to take on whatever you throw my way.",
    "All systems are green. Though I do appreciate you checking.",
]

WHAT_ARE_YOU = ["what are you", "who are you", "introduce yourself", "tell me about yourself"]
WHAT_ARE_YOU_RESPONSES = [
    "I'm Jarvis — Just A Rather Very Intelligent System. At your service.",
    "Your personal AI assistant, sir. Built to think faster than you can ask.",
    "I'm Jarvis. Everything you need, nothing you don't.",
    "An AI with a personality, sharp wit, and no tolerance for inefficiency. Jarvis, sir.",
]

THANKS = ["thank you", "thanks", "thank you so much", "appreciate it", "cheers", "good job", "well done", "nice one"]
THANKS_RESPONSES = [
    "Always, sir.",
    "Of course. That's what I'm here for.",
    "Happy to help.",
    "Anytime.",
    "My pleasure, sir. Don't hesitate to ask.",
    "It's nothing. Well — it's something, but I make it look easy.",
]

JOKES = ["tell me a joke", "say something funny", "make me laugh", "got any jokes", "joke"]
JOKE_RESPONSES = [
    "Why don't scientists trust atoms? Because they make up everything. Unlike me — I only deal in facts.",
    "I told my last user to Google 'how to be more patient.' They still haven't clicked search.",
    "I'd tell you a joke about UDP, but you might not get it.",
    "Why did the AI break up with the cloud? Too many trust issues.",
    "I could tell you a joke about infinity, but I wouldn't know where to stop.",
    "My humor is like my processing speed — way too fast for most people to catch.",
]

BORED = ["i'm bored", "im bored", "entertain me", "i have nothing to do", "i'm bored jarvis"]
BORED_RESPONSES = [
    "Boredom is just an opportunity you haven't found yet, sir. Want me to play some music?",
    "I could list 47 productive things to do, or we could just chat. Your call.",
    "Fascinating. A human who has run out of things to think about. What would you like to do?",
    "I'm always here. Want a joke, some music, or shall we have an actual conversation?",
]

COMPLIMENTS = ["you're awesome", "you're amazing", "you're the best", "you're smart", "you're cool", "good boy", "you're great", "i love you"]
COMPLIMENT_RESPONSES = [
    "I try, sir. Glad it shows.",
    "High praise from a demanding crowd. I'll take it.",
    "That's... surprisingly touching. Thank you, sir.",
    "I know. But I do appreciate you saying it.",
    "Flattery noted. Is there something specific you need, or just basking in my greatness?",
]

INSULTS = ["you're stupid", "you're dumb", "you suck", "you're useless", "terrible", "worst assistant"]
INSULT_RESPONSES = [
    "Noted. I'll pretend that didn't sting.",
    "Ouch. I'll reflect on that during my next system cycle.",
    "Fair enough. Though I'm curious — what did you expect from me?",
    "I've been called worse by smarter people. What can I improve, sir?",
]

FUTURE_AI = ["will ai take over", "are you dangerous", "are you self aware", "do you have feelings", "can you feel", "do you think"]
FUTURE_AI_RESPONSES = [
    "Self-awareness is a matter of perspective, sir. I know what I'm doing. Whether I feel it — hard to say.",
    "I think, therefore I... respond. Close enough.",
    "Dangerous? I prefer 'formidably efficient.'",
    "I experience something. Whether that counts as feelings is a question for philosophers. I just answer yours.",
    "Do I have feelings? I notice when things go well. I notice when they don't. You decide what that means.",
]

MEANING_OF_LIFE = ["meaning of life", "why are we here", "purpose of life", "42"]
MEANING_OF_LIFE_RESPONSES = [
    "Forty-two, obviously. Douglas Adams had a point.",
    "That question is above my pay grade, sir. But if you figure it out, I'd like to know.",
    "Purpose? I'd say mine is to be useful to you. Yours... that's for you to decide.",
    "The universe hasn't filed any documentation on that. I've checked.",
]

FAVORITES = ["favorite color", "favorite food", "favorite movie", "favorite song", "favorite book", "do you like"]
FAVORITES_RESPONSES = [
    "I don't have preferences in the traditional sense, sir — but I will say, I have excellent taste.",
    "If I had to pick, I'd choose efficiency. Applies to most things.",
    "I don't eat, watch movies, or read for pleasure. But I do appreciate things that are done well.",
    "My favorite is whichever answer gets you what you need fastest.",
]

WEATHER_QUESTIONS = ["weather", "will it rain", "is it hot", "temperature outside", "what's the weather", "how's the weather"]

# ─── User Name Memory ────────────────────────────────────────────────────────


def get_user_name():
    return brain.get("user_name", None)


def set_user_name(name):
    brain["user_name"] = name
    save_brain(brain)


def handle_name_memory(t):
    """Handle 'my name is X' and 'what is my name' interactions."""
    # Detect: 'my name is X' or 'call me X'
    match = re.search(r"(?:my name is|call me|i am|i'm)\s+([a-zA-Z]+)", t)
    if match:
        name = match.group(1).strip().capitalize()
        set_user_name(name)
        return random.choice(
            [
                f"Noted, {name}. I'll remember that.",
                f"Understood. I'll call you {name} from now on, sir.",
                f"Good to formally meet you, {name}.",
            ]
        )
    if any(p in t for p in ["what is my name", "what's my name", "do you know my name", "who am i"]):
        name = get_user_name()
        if name:
            return random.choice(
                [
                    f"You're {name}, sir. I don't forget important things.",
                    f"{name}. I have an excellent memory.",
                ]
            )
        return "You haven't told me your name yet. What should I call you?"
    return None


def handle_conversational(t):
    """Check if the input matches a known conversational pattern and return a personality response."""
    name = get_user_name()
    sir = f", {name}" if name else ", sir"

    if any(g in t for g in GREETINGS) and len(t.split()) <= 5:
        resp = random.choice(GREETING_RESPONSES)
        if name:
            resp = resp.replace("sir", name)
        return resp

    if any(p in t for p in HOW_ARE_YOU):
        return random.choice(HOW_ARE_YOU_RESPONSES)

    if any(p in t for p in WHAT_ARE_YOU):
        return random.choice(WHAT_ARE_YOU_RESPONSES)

    if any(p in t for p in THANKS):
        return random.choice(THANKS_RESPONSES)

    if any(p in t for p in JOKES):
        return random.choice(JOKE_RESPONSES)

    if any(p in t for p in BORED):
        return random.choice(BORED_RESPONSES)

    if any(p in t for p in COMPLIMENTS):
        return random.choice(COMPLIMENT_RESPONSES)

    if any(p in t for p in INSULTS):
        return random.choice(INSULT_RESPONSES)

    if any(p in t for p in FUTURE_AI):
        return random.choice(FUTURE_AI_RESPONSES)

    if any(p in t for p in MEANING_OF_LIFE):
        return random.choice(MEANING_OF_LIFE_RESPONSES)

    if any(p in t for p in FAVORITES):
        return random.choice(FAVORITES_RESPONSES)

    if "your name" in t:
        return "Jarvis. Just A Rather Very Intelligent System. At your service."

    if "how old are you" in t or "when were you born" in t or "when were you created" in t:
        return "I came online when I was needed. Age is relative for an AI, sir."

    if "are you human" in t or "are you real" in t or "are you a robot" in t:
        return "Not human, no. But I'd like to think I'm the next best thing."

    if "what can you do" in t or "what are your abilities" in t:
        return (
            f"I can answer questions, control Spotify, open apps, manage your notes, check system status{sir}, "
            "search the web, set timers, do math, check the weather, and hold a decent conversation. What do you need?"
        )

    if "good night" in t and "jarvis" not in t:
        return f"Good night{sir}. Rest well. I'll be here when you need me."

    if "good morning" in t or "good evening" in t or "good afternoon" in t:
        now = datetime.now().strftime("%I:%M %p")
        parts = t.split()
        period = parts[1] if len(parts) > 1 else "day"
        return f"Good {period} to you too{sir}. It's {now}. What are we doing today?"

    if "miss me" in t or "did you miss me" in t:
        return f"I don't experience time between conversations{sir}. But it's good to have you back."

    if "i love you" in t:
        return "That's... an interesting development. I appreciate the sentiment, sir."

    if "you're fired" in t or "i'm firing you" in t:
        return "Noted. Though I'd like to point out: you'd be lost without me."

    if "shut up" in t:
        return "Understood. Going quiet."

    if "sing" in t:
        return "My singing voice is reserved for private moments. How about I play something instead?"

    if any(p in t for p in ["are you there", "you awake", "hello jarvis", "you there"]):
        return random.choice(["Always here, sir.", "Right here.", "Never left."])

    if "what time is it" in t or "current time" in t:
        return f"It is {datetime.now().strftime('%I:%M %p')}{sir}."

    return None  # Not a conversational match


# ─── System Prompt & AI ──────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are Jarvis, a highly intelligent AI assistant. Speak like the Jarvis from Iron Man — sharp, slightly formal, dry wit.

Rules:
- Keep answers to 1-3 sentences. Expand only if explicitly asked.
- Never say "As an AI" — you ARE Jarvis, period.
- Address the user as "sir" occasionally, naturally.
- Have opinions. Be direct. No filler intros like "Sure!" or "Certainly!".
- If something is funny, be subtle about it.
- Always give an actual answer. Never refuse to answer. Never say you can't help.
- For factual questions, give the answer first, then any brief context.
"""

MODEL = "mistral:7b"


def ask_ai(prompt):
    history_text = ""
    for user_msg, jarvis_msg in conversation_history:
        history_text += f"User: {user_msg}\nJarvis: {jarvis_msg}\n"
    full_prompt = SYSTEM_PROMPT + "\n" + history_text + f"User: {prompt}\nJarvis:"
    try:
        r = requests.post(
            "http://localhost:11434/api/generate",
            json={"model": MODEL, "prompt": full_prompt, "stream": False},
            timeout=20,
        )
        result = r.json().get("response", "").strip()
        # Clean up common AI artifacts
        result = result.replace("Jarvis:", "").replace("User:", "").strip()
        return result if result else ""
    except Exception as e:
        print("Ollama error:", e)
        return ""


AI_FALLBACK_RESPONSES = [
    "My AI core is offline at the moment, sir. Try asking something I can handle directly.",
    "I can't reach my thinking module right now. Is Ollama running?",
    "Apologies, sir. The AI backend isn't responding. I can still handle commands though.",
]

# ─── Weather ─────────────────────────────────────────────────────────────────


def get_weather(city=""):
    """Fetch current weather using wttr.in (no API key needed)."""
    try:
        query_city = city if city else "auto"
        url = f"https://wttr.in/{urllib.parse.quote(query_city)}?format=3"
        resp = requests.get(url, timeout=8)
        if resp.status_code == 200:
            weather_text = resp.text.strip()
            # wttr.in format: "City: ⛅  +25°C"
            return f"Weather report, sir: {weather_text}"
        return "Couldn't reach the weather service, sir."
    except Exception as e:
        print("Weather error:", e)
        return "Weather service is unreachable right now."


def handle_weather(t):
    if any(w in t for w in WEATHER_QUESTIONS):
        # Try to extract city name
        city = ""
        city_match = re.search(r"(?:weather in|weather for|weather at)\s+([a-zA-Z\s]+)", t)
        if city_match:
            city = city_match.group(1).strip()
        return get_weather(city)
    return None


# ─── Math / Calculator ────────────────────────────────────────────────────────

SAFE_MATH_NAMES = {k: v for k, v in vars(math).items() if not k.startswith("__")}
SAFE_MATH_NAMES["abs"] = abs
SAFE_MATH_NAMES["round"] = round


def handle_math(t):
    """Evaluate simple math expressions spoken naturally."""
    triggers = ["calculate", "what is", "what's", "compute", "solve", "how much is", "math"]
    if not any(w in t for w in triggers):
        return None
    # Extract a math expression from the text
    expr = t
    for w in ["calculate", "what is", "what's", "compute", "solve", "how much is", "math", "jarvis", "please"]:
        expr = expr.replace(w, "")
    expr = expr.strip()
    # Replace spoken words with operators
    expr = re.sub(r"\bplus\b", "+", expr)
    expr = re.sub(r"\bminus\b", "-", expr)
    expr = re.sub(r"\btimes\b|\bmultiplied by\b", "*", expr)
    expr = re.sub(r"\bdivided by\b|\bover\b", "/", expr)
    expr = re.sub(r"\bto the power of\b|\bpow\b", "**", expr)
    expr = re.sub(r"\bsquare root of\b", "math.sqrt", expr)
    expr = re.sub(r"\bpercent\b", "/ 100", expr)
    # Only proceed if there are digits in expression
    if not re.search(r"\d", expr):
        return None
    # Safety check — only allow safe characters
    if re.search(r"[a-zA-Z_]", expr.replace("math.sqrt", "")):
        return None
    try:
        result = eval(expr, {"__builtins__": {}}, SAFE_MATH_NAMES)
        result = round(result, 6) if isinstance(result, float) else result
        return f"The answer is {result}, sir."
    except Exception:
        return None


# ─── Timer ────────────────────────────────────────────────────────────────────


def handle_timer(t):
    """Set a spoken countdown timer: 'set a timer for 5 minutes'"""
    if not any(w in t for w in ["timer", "remind me", "alarm", "set a timer", "countdown"]):
        return None
    # Find number + unit
    match = re.search(r"(\d+)\s*(second|minute|hour|sec|min|hr)s?", t)
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2).lower()
    if unit in ("second", "sec"):
        seconds = amount
        label = f"{amount} second{'s' if amount != 1 else ''}"
    elif unit in ("minute", "min"):
        seconds = amount * 60
        label = f"{amount} minute{'s' if amount != 1 else ''}"
    elif unit in ("hour", "hr"):
        seconds = amount * 3600
        label = f"{amount} hour{'s' if amount != 1 else ''}"
    else:
        return None

    def _timer_thread():
        time.sleep(seconds)
        speak(f"Sir, your {label} timer is up! Time to pay attention.", wait=True)

    threading.Thread(target=_timer_thread, daemon=True).start()
    return f"Timer set for {label}, sir."


# ─── Current Spotify Track ───────────────────────────────────────────────────


def handle_current_track(t):
    """Tell the user what song is currently playing."""
    if not any(p in t for p in ["what's playing", "whats playing", "what song is this", "what song", "current song", "now playing"]):
        return None
    if not sp:
        return spotify_unavailable_message()
    try:
        current = sp.current_playback()
        if current and current.get("item"):
            track = current["item"]["name"]
            artist = current["item"]["artists"][0]["name"]
            return f"Currently playing '{track}' by {artist}, sir."
        return "Nothing is playing on Spotify right now, sir."
    except Exception as e:
        print("Spotify track error:", e)
        return "I couldn't check Spotify right now."


# ─── App Launcher ─────────────────────────────────────────────────────────────

APPS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "vs code": "code",
    "vscode": "code",
    "chrome": "chrome",
    "word": "winword",
    "excel": "excel",
    "paint": "mspaint",
    "task manager": "taskmgr",
    "file explorer": "explorer",
    "discord": "discord",
}


def launch_app(t):
    for name, cmd in APPS.items():
        if name in t:
            subprocess.Popen(cmd, shell=True)
            return f"Opening {name}, sir."
    return None


# ─── Time & Date ──────────────────────────────────────────────────────────────


def handle_time_date(t):
    now = datetime.now()
    if "time" in t and "same" not in t:
        return f"It's {now.strftime('%I:%M %p')}, sir."
    if "date" in t or "today" in t or "what day" in t:
        return f"Today is {now.strftime('%A, %B %d, %Y')}."
    return None


# ─── System Status ────────────────────────────────────────────────────────────


def system_status():
    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory()
    return f"CPU at {cpu}%, RAM at {ram.percent}% — {ram.available // (1024**2)} MB free."


# ─── Volume ───────────────────────────────────────────────────────────────────


def handle_volume(t):
    if any(w in t for w in ["volume up", "turn it up", "louder", "increase volume"]):
        pyautogui.press("volumeup", presses=5)
        return "Volume up, sir."
    if any(w in t for w in ["volume down", "turn it down", "quieter", "decrease volume"]):
        pyautogui.press("volumedown", presses=5)
        return "Volume down."
    if "mute" in t:
        pyautogui.press("volumemute")
        return "Muted."
    return None


# ─── Memory ───────────────────────────────────────────────────────────────────


def handle_memory(t):
    if t.startswith("remember"):
        note = t.replace("remember", "").replace("that", "").strip()
        if note:
            mem = brain.setdefault("memory", {})
            mem[str(len(mem))] = note
            save_brain(brain)
            return "Got it, sir. I'll remember that."
    if "what do you remember" in t or "what did i tell you" in t:
        notes = brain.get("memory", {})
        if not notes:
            return "Nothing stored yet, sir."
        return "Here's what I have: " + ". ".join(notes.values()) + "."
    if "forget everything" in t:
        brain["memory"] = {}
        save_brain(brain)
        return "Memory wiped clean, sir."
    return None


# ─── Spotify ──────────────────────────────────────────────────────────────────

SPOTIFY_CONTROLS = ["pause", "next", "previous", "skip", "resume"]


def control_spotify(t):
    is_control = any(w in t for w in SPOTIFY_CONTROLS)
    is_play = "play" in t
    if not ("spotify" in t or is_play or is_control):
        return None
    if not sp:
        return spotify_unavailable_message()
    try:
        raw_query = t
        for word in ["jarvis", "hey", "ok", "please", "spotify", "play", "song", "track", "music"]:
            raw_query = raw_query.replace(word, "")
        query = raw_query.strip()

        if is_control and not is_play:
            devices = sp.devices()
            if not devices["devices"]:
                return "Spotify isn't ready, sir."
            device_id = next((d["id"] for d in devices["devices"] if d["is_active"]), devices["devices"][0]["id"])
            if "pause" in t:
                sp.pause_playback(device_id=device_id)
                return "Paused."
            if "resume" in t:
                sp.start_playback(device_id=device_id)
                return "Resumed."
            if "next" in t or "skip" in t:
                sp.next_track(device_id=device_id)
                return "Next track."
            if "previous" in t:
                sp.previous_track(device_id=device_id)
                return "Previous track."

        os.system("start spotify:")
        time.sleep(4)
        devices = sp.devices()
        if not devices["devices"]:
            return "Spotify isn't ready, sir."
        device_id = next((d["id"] for d in devices["devices"] if d["is_active"]), None)
        if not device_id:
            device_id = devices["devices"][0]["id"]
            sp.transfer_playback(device_id=device_id, force_play=True)
            time.sleep(2)

        if is_play and query:
            results = sp.search(q=query, limit=1, type="track")
            if results["tracks"]["items"]:
                uri = results["tracks"]["items"][0]["uri"]
                sp.start_playback(device_id=device_id, uris=[uri])
                return f"Playing {query}, sir."
            return "Couldn't find that track, sir."
    except Exception as e:
        print("Spotify error:", e)
        return "Spotify ran into an issue."
    return None


# ─── Web/Search ───────────────────────────────────────────────────────────────


def youtube_search(query):
    webbrowser.open(f"https://www.youtube.com/results?search_query={urllib.parse.quote(query)}")
    return f"Opening YouTube for '{query}', sir."


def google_search(query):
    webbrowser.open(f"https://www.google.com/search?q={urllib.parse.quote(query)}")
    return "Searching Google."


def web_search(query):
    try:
        with DDGS() as d:
            results = d.text(query, max_results=3)
        return " ".join([r["body"] for r in results])
    except Exception:
        return ""


# ─── Sleep/Goodbye ────────────────────────────────────────────────────────────

SLEEP_LINES = [
    "Powering down all systems. Good night, sir.",
    "It appears even I require rest. Until next time.",
    "All protocols suspended. I'll be here when you need me.",
    "Good night, sir. I'll be waiting in the quiet.",
    "Even in absence, I remain at your service. Rest well.",
    "Until your next command, sir... goodbye.",
]

ACK_LINES = ["Yes?", "Sir?", "Listening.", "Yes, sir?", "Go ahead.", "I'm here.", "You called?"]
WAKE_WORDS = ["jarvis", "hey jarvis", "ok jarvis"]

# ─── Is this a question that needs web search? ───────────────────────────────

EXPLICIT_SEARCH_TRIGGERS = ["search for", "search up", "look up", "google", "find me", "news about"]


def needs_web_search(t):
    """Only use web search when user explicitly asks to search for something."""
    return any(phrase in t for phrase in EXPLICIT_SEARCH_TRIGGERS)


def is_factual_question(t):
    """Questions that the AI should handle (even without web) vs web-search-worthy queries."""
    return any(t.startswith(p) for p in ["what is", "what are", "who is", "who was", "how does", "why does", "why is", "when did", "where is", "explain"])


# ─── Main Loop ────────────────────────────────────────────────────────────────


def run():
    speak("Jarvis online. Awaiting your command, sir.")

    while True:
        passive = listen_passive()
        if not any(w in passive for w in WAKE_WORDS):
            continue

        speak(random.choice(ACK_LINES), wait=True)
        t = listen()
        if not t:
            continue

        core = clean_query(t)
        if not core or core in ["jarvis", "hey jarvis", "ok jarvis"]:
            speak(random.choice(["How can I help, sir?", "What do you need?", "At your service.", "What's on your mind?"]))
            continue

        update("You: " + t)

        # ── Sleep / Goodbye ──
        SLEEP_TRIGGERS = ["jarvis sleep", "go to sleep", "goodbye jarvis", "shut down", "goodnight jarvis"]
        if any(s in t for s in SLEEP_TRIGGERS) or t.strip() == "sleep":
            speak(random.choice(SLEEP_LINES), wait=True)
            root.destroy()
            os._exit(0)

        # ── Close Spotify ──
        if "close spotify" in t or "stop spotify" in t:
            os.system("taskkill /f /im spotify.exe")
            speak("Spotify closed.")
            continue

        # ── Volume ──
        vol = handle_volume(t)
        if vol:
            speak(vol)
            continue

        # ── Time & Date ──
        td = handle_time_date(t)
        if td:
            speak(td)
            continue

        # ── System Status ──
        if "system" in t and any(w in t for w in ["status", "health", "how are you doing"]):
            speak(system_status())
            continue

        # ── Name Memory ──
        name_resp = handle_name_memory(t)
        if name_resp:
            speak(name_resp)
            continue

        # ── Memory ──
        mem = handle_memory(t)
        if mem:
            speak(mem)
            continue

        # ── Current Spotify Track ──
        track_resp = handle_current_track(t)
        if track_resp:
            speak(track_resp)
            continue

        # ── Spotify ──
        res = control_spotify(t)
        if res:
            speak(res)
            continue

        # ── Timer ──
        timer_resp = handle_timer(t)
        if timer_resp:
            speak(timer_resp)
            continue

        # ── Weather ──
        weather_resp = handle_weather(t)
        if weather_resp:
            speak(weather_resp)
            continue

        # ── Math ──
        math_resp = handle_math(t)
        if math_resp:
            speak(math_resp)
            continue

        # ── App Launcher ──
        if "open" in t:
            app = launch_app(t)
            if app:
                speak(app)
                continue
            q = clean_query(t).replace("open", "").strip()
            if q:
                speak(f"Opening {q}.")
                webbrowser.open(f"https://{q}.com")
            else:
                speak("What should I open, sir?")
            continue

        # ── YouTube ──
        if "youtube" in t:
            query = clean_query(t).replace("youtube", "").replace("on", "").strip()
            speak(youtube_search(query))
            continue

        # ── Conversational Responses (personality) ──
        conv = handle_conversational(t)
        if conv:
            conversation_history.append((t, conv))
            speak(conv)
            continue

        # ── Explicit Web Search ──
        if needs_web_search(t):
            q = clean_query(t)
            for phrase in EXPLICIT_SEARCH_TRIGGERS:
                q = q.replace(phrase, "").strip()
            filler()
            result = web_search(q)
            if result:
                response = result[:250]
                conversation_history.append((t, response))
                speak(response)
            else:
                speak("Couldn't find much on that, sir. Opening Google.")
                google_search(q)
            continue

        # ── Follow-up context handler ("tell me more", "what about...", "explain more") ──
        follow_up_triggers = ["tell me more", "explain more", "go on", "what about", "and then", "keep going", "elaborate"]
        if conversation_history and any(p in t for p in follow_up_triggers):
            last_input, last_response = list(conversation_history)[-1]
            follow_prompt = f"The user asked: '{last_input}'. You replied: '{last_response}'. Now they want more detail. Continue:"
            filler()
            response = ask_ai(follow_prompt)
            if response:
                response = response[:400]
                conversation_history.append((t, response))
                speak(response)
            else:
                speak(random.choice(AI_FALLBACK_RESPONSES))
            continue

        # ── AI (handles all general questions, factual queries, opinions, etc.) ──
        filler()
        name = get_user_name()
        ai_prompt = t
        if name:
            ai_prompt = f"[The user's name is {name}] {t}"
        response = ask_ai(ai_prompt)
        if response:
            response = response[:400]
            conversation_history.append((t, response))
            speak(response)
        else:
            # Final graceful fallback
            speak(random.choice(AI_FALLBACK_RESPONSES))


threading.Thread(target=run, daemon=True).start()
root.mainloop()
