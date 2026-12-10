"""Text-to-speech on a dedicated worker thread.

* pyttsx3 is created and used ONLY on the worker thread, one utterance at a
  time, so the engine is never re-entered.
* ``speak(text)`` queues exactly one utterance and returns at once. A failed
  utterance is logged and never retried (a retry could speak twice).
* ``--no-speech``, a missing pyttsx3, or an engine that fails to start all
  give log-only speech: ``available`` is False and texts are only logged.
"""

from __future__ import annotations

import logging
import queue
import threading
from typing import Optional

log = logging.getLogger(__name__)


class LogOnlySpeech:
    available = False

    def __init__(self) -> None:
        self.spoken: list[str] = []

    def speak(self, text: str) -> bool:
        log.info("SPEAK (log only): %s", text)
        self.spoken.append(text)
        return True

    def configure(self, rate=None, volume=None, voice_id=None) -> None:
        pass

    def close(self) -> None:
        pass


class Pyttsx3Speech:
    def __init__(self, rate: int = 160, volume: float = 1.0,
                 voice_id: Optional[str] = None, init_timeout: float = 5.0) -> None:
        self.available = False
        self._q: "queue.Queue[Optional[str]]" = queue.Queue()
        self._config = {"rate": rate, "volume": volume, "voice_id": voice_id}
        self._config_dirty = True
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._worker, name="speech", daemon=True)
        self._thread.start()
        self._ready.wait(init_timeout)

    def speak(self, text: str) -> bool:
        if not self.available:
            log.info("SPEAK (engine unavailable, log only): %s", text)
            return False
        log.info("SPEAK: %s", text)
        self._q.put(text)
        return True

    def configure(self, rate=None, volume=None, voice_id=None) -> None:
        if rate is not None:
            self._config["rate"] = rate
        if volume is not None:
            self._config["volume"] = volume
        self._config["voice_id"] = voice_id
        self._config_dirty = True

    def close(self) -> None:
        self._q.put(None)

    # ------------------------------------------------------------ worker
    def _init_engine(self):
        try:  # SAPI5 needs COM initialised on this thread
            import comtypes  # type: ignore

            comtypes.CoInitialize()
        except Exception:
            pass
        import pyttsx3  # type: ignore

        return pyttsx3.init()

    def _apply_config(self, engine) -> None:
        c = self._config
        try:
            engine.setProperty("rate", int(c["rate"]))
            engine.setProperty("volume", float(c["volume"]))
            if c.get("voice_id"):
                engine.setProperty("voice", c["voice_id"])
        except Exception as exc:
            log.warning("cannot apply voice settings: %s", exc)
        self._config_dirty = False

    def _worker(self) -> None:
        engine = None
        try:
            engine = self._init_engine()
            self.available = True
        except Exception as exc:
            log.warning("speech engine unavailable (%s); speech is log-only", exc)
        finally:
            self._ready.set()
        while True:
            text = self._q.get()
            if text is None:
                break
            if engine is None:
                continue
            try:
                if self._config_dirty:
                    self._apply_config(engine)
                engine.say(text)
                engine.runAndWait()
            except Exception as exc:
                log.error("speech failed for %r: %s (not retried)", text, exc)
                try:  # rebuild the engine for the NEXT utterance
                    engine = self._init_engine()
                    self._config_dirty = True
                except Exception:
                    engine = None
                    self.available = False


def make_speech(enabled: bool, voice: Optional[dict] = None):
    if not enabled:
        return LogOnlySpeech()
    v = voice or {}
    eng = Pyttsx3Speech(v.get("rate", 160), v.get("volume", 1.0), v.get("voice_id"))
    if not eng.available:
        eng.close()
        return LogOnlySpeech()
    return eng
