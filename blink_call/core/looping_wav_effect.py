import logging
import wave

from PySide6.QtCore import QIODevice, QObject, Signal, Slot
from PySide6.QtMultimedia import QAudioDevice, QAudioFormat, QAudioSink, QSoundEffect

try:
    from PySide6.QtMultimedia import QtAudio
except ImportError:
    from PySide6.QtMultimedia import QAudio as QtAudio

audio_logger = logging.getLogger("blink_call.audio")


class _LoopingPcmStream(QIODevice):
    def __init__(self, pcm: bytes, parent):
        super().__init__(parent)
        self._pcm = pcm
        self._offset = 0
        self.open(QIODevice.OpenModeFlag.ReadOnly | QIODevice.OpenModeFlag.Unbuffered)

    def isSequential(self):
        return True

    def bytesAvailable(self):
        return len(self._pcm) + super().bytesAvailable()

    def readData(self, maxlen):
        loops, end = divmod(self._offset + maxlen, len(self._pcm))
        if loops:
            data = self._pcm[self._offset :] + self._pcm * (loops - 1) + self._pcm[:end]
        else:
            data = self._pcm[self._offset : end]
        self._offset = end
        return data

    def writeData(self, data, length):
        return -1


class LoopingWavEffect(QObject):
    """Play a looping alarm with a dedicated sink that reports consumed audio."""

    statusChanged = Signal()
    playingChanged = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self._status = QSoundEffect.Status.Null
        self._device = QAudioDevice()
        self._volume = 1.0
        self._format = QAudioFormat()
        self._pcm = b""
        self._sink = None
        self._stream = None

    def setSource(self, url):
        self.stop()
        path = url.toLocalFile()
        try:
            with wave.open(path, "rb") as wav:
                sample_format = {
                    1: QAudioFormat.SampleFormat.UInt8,
                    2: QAudioFormat.SampleFormat.Int16,
                    4: QAudioFormat.SampleFormat.Int32,
                }.get(wav.getsampwidth(), QAudioFormat.SampleFormat.Unknown)
                audio_format = QAudioFormat()
                audio_format.setSampleFormat(sample_format)
                audio_format.setSampleRate(wav.getframerate())
                audio_format.setChannelCount(wav.getnchannels())
                frames = wav.getnframes()
                pcm = wav.readframes(frames)
            if not audio_format.isValid() or not pcm or len(pcm) != frames * audio_format.bytesPerFrame():
                raise ValueError("Expected complete PCM WAV frames in a supported sample format.")
        except (OSError, EOFError, ValueError, wave.Error) as exc:
            self._status = QSoundEffect.Status.Error
            self._pcm = b""
            audio_logger.warning("looping_wav_load_failed source=%s error=%s", path, exc)
        else:
            self._status = QSoundEffect.Status.Ready
            self._format = audio_format
            self._pcm = pcm
        self.statusChanged.emit()

    def setAudioDevice(self, device):
        self._device = device

    def setVolume(self, volume):
        self._volume = volume
        if self._sink is not None:
            self._sink.setVolume(volume)

    def status(self):
        return self._status

    def isLoaded(self):
        return self._status == QSoundEffect.Status.Ready

    def isPlaying(self):
        return self._sink is not None and self._sink.state() in (QtAudio.State.ActiveState, QtAudio.State.IdleState)

    def processedUSecs(self):
        return self._sink.processedUSecs() if self._sink is not None else 0

    def play(self):
        self.stop()
        if not self.isLoaded() or self._device.isNull():
            return
        sink = QAudioSink(self._device, self._format, self)
        self._sink = sink
        self._stream = _LoopingPcmStream(self._pcm, sink)
        sink.setVolume(self._volume)
        sink.stateChanged.connect(self._on_sink_state_changed)
        sink.start(self._stream)

    def stop(self):
        if self._sink is None:
            return
        was_playing = self.isPlaying()
        sink, self._sink = self._sink, None
        sink.reset()
        self._stream.close()
        self._stream = None
        sink.deleteLater()
        if was_playing:
            self.playingChanged.emit()

    @Slot(QtAudio.State)
    def _on_sink_state_changed(self, _state):
        if self.sender() is self._sink:
            self.playingChanged.emit()
