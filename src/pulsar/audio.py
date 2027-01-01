import numpy as np

DEVICE_RATE = 48_000
BLOCK_SIZE = 480

# Anything quieter counts as background noise, not as speech.
SPEECH_LEVEL = 0.01
MIN_GAIN, MAX_GAIN = 0.25, 4.0


def lowpass(cutoff, taps=63):
    """Builds a filter that removes everything above the cutoff frequency."""
    position = np.arange(taps) - (taps - 1) / 2
    kernel = np.sinc(2 * cutoff / DEVICE_RATE * position) * np.hamming(taps)
    return (kernel / kernel.sum()).astype(np.float32)


class Resampler:
    """Converts a continuous stream between the device rate and a Gemini rate."""

    def __init__(self, rate):
        self.factor = DEVICE_RATE // rate
        self.kernel = lowpass(rate * 0.45)
        self.history = np.zeros(len(self.kernel) - 1, dtype=np.float32)

    def _filter(self, samples):
        samples = np.concatenate([self.history, samples])
        self.history = samples[-len(self.history) :]
        return np.convolve(samples, self.kernel, mode="valid")

    def down(self, samples):
        return self._filter(samples)[:: self.factor]

    def up(self, samples):
        stretched = np.zeros(len(samples) * self.factor, dtype=np.float32)
        stretched[:: self.factor] = samples * self.factor
        return self._filter(stretched)


class Loudness:
    """Tracks the average loudness of speech over roughly the last second."""

    def __init__(self):
        self.level = None

    def update(self, samples):
        if len(samples) == 0:
            return
        level = float(np.sqrt(np.mean(samples**2)))
        if level < SPEECH_LEVEL:
            return
        if self.level is None:
            self.level = level
        weight = 1 - np.exp(-len(samples) / DEVICE_RATE)
        self.level += weight * (level - self.level)


class LoudnessMatcher:
    """Makes translated speech as loud as the own voice."""

    def __init__(self, voice=None):
        self.voice = voice or Loudness()
        self.translation = Loudness()
        self.gain = None

    def match(self, samples):
        self.translation.update(samples)
        gain = 1.0
        if self.voice.level and self.translation.level:
            gain = self.voice.level / self.translation.level
            gain = float(np.clip(gain, MIN_GAIN, MAX_GAIN))
        previous = gain if self.gain is None else self.gain
        self.gain = gain
        return samples * np.linspace(previous, gain, len(samples), dtype=np.float32)
