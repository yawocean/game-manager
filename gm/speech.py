"""Yak's voice. Piper (local, offline once downloaded) when a voice is installed, else the male
Windows voice. Nothing you say or hear leaves the computer."""
import queue, subprocess, sys, threading

from . import appstate
from .util import read_json, write_json

# male voices from the rhasspy/piper-voices set; each has its own licence
VOICES = {"en_US-ryan-high": "American, deep and clear",
          "en_GB-alan-medium": "British, calm and bookish",
          "en_US-joe-medium": "American, relaxed",
          "en_GB-northern_english_male-medium": "Northern English, warm"}
DEFAULT = "en_GB-northern_english_male-medium"


def folder():
    return appstate.home() / "voices"


def chosen():
    return read_json(appstate.home() / "speech.json", {}).get("voice", DEFAULT)


def installed(name):
    return (folder() / f"{name}.onnx").is_file()


def use(name, download=None):
    if name not in VOICES:
        raise ValueError(f"voices: {', '.join(VOICES)}")
    if not installed(name):
        folder().mkdir(parents=True, exist_ok=True)
        (download or (lambda n: subprocess.run(
            [sys.executable, "-m", "piper.download_voices", n, "--data-dir", str(folder())], check=True)))(name)
    write_json(appstate.home() / "speech.json", {"voice": name})
    return name


class PiperSpeaker:
    """Speaks sentence by sentence on its own thread; hush() cuts it off mid-word."""

    def __init__(self, name, voice=None, output=None):
        if voice is None:
            from piper import PiperVoice
            import sounddevice
            voice = PiperVoice.load(folder() / f"{name}.onnx")
            output = lambda rate: sounddevice.RawOutputStream(samplerate=rate, channels=1, dtype="int16")
        self.voice, self.output, self.options = voice, output, {}
        try:  # a touch slower and less even than the default reads as a person
            from piper import SynthesisConfig
            self.options = {"syn_config": SynthesisConfig(length_scale=1.08, noise_scale=0.75, noise_w_scale=1.05)}
        except ImportError:
            pass
        self.lines, self.turn = queue.Queue(), 0
        threading.Thread(target=self._run, daemon=True).start()

    def say(self, text):
        self.lines.put((self.turn, text))

    def hush(self):
        self.turn += 1

    def _run(self):
        stream, rate = None, 0
        while True:
            turn, text = self.lines.get()
            if turn != self.turn:
                continue
            try:
                for chunk in self.voice.synthesize(text, **self.options):
                    if chunk.sample_rate != rate:
                        rate, stream = chunk.sample_rate, self.output(chunk.sample_rate)
                        stream.start()
                    data = chunk.audio_int16_bytes
                    for i in range(0, len(data), 4096):  # small blocks, so hush is immediate
                        if turn != self.turn:
                            break
                        stream.write(data[i:i + 4096])
                if rate and turn == self.turn:  # a breath: longer after a sentence than a clause
                    seconds = 0.34 if text.rstrip().endswith((".", "!", "?")) else 0.14
                    stream.write(bytes(int(rate * seconds) * 2))
            except Exception as e:
                print(f"speech failed: {e}", file=sys.stderr, flush=True)
