import { getAppSettings } from './appSettings';

type GameSound = 'move' | 'capture' | 'check' | 'mate' | 'complete';

/** Pick the sound for a move from its SAN: mate, check, capture or normal move. */
export function moveSoundForSan(san: string | null | undefined): GameSound {
  if (!san) return 'move';
  if (san.endsWith('#')) return 'mate';
  if (san.endsWith('+')) return 'check';
  if (san.includes('x')) return 'capture';
  return 'move';
}

/**
 * Pick the sound for a move when the board moves through a preview or review.
 * A checkmating move plays the checkmate sound.
 */
export function previewSoundForSan(san: string | null | undefined): GameSound {
  if (!san) return 'move';
  if (san.endsWith('#')) return 'mate';
  if (san.endsWith('+')) return 'check';
  if (san.includes('x')) return 'capture';
  return 'move';
}

/** Sound for moving to a node. The starting position plays no sound. */
export function playSanIfAny(san: string | null | undefined) {
  if (!san) return;
  playGameSound(moveSoundForSan(san));
}

/** Sound for moving to a node in a preview or review. The starting position is silent. */
export function playPreviewSanIfAny(san: string | null | undefined) {
  if (!san) return;
  playGameSound(previewSoundForSan(san));
}

let context: AudioContext | null = null;
let master: GainNode | null = null;

function output(audio: AudioContext) {
  if (!master) {
    master = audio.createGain();
    master.gain.value = 1;
    master.connect(audio.destination);
  }
  return master;
}

function getContext() {
  if (typeof window === 'undefined') return null;
  const AudioContextType = window.AudioContext;
  if (!AudioContextType) return null;
  context ??= new AudioContextType();
  return context;
}

/** Call directly from the Start Game click to unlock audio in WebView2/browser. */
export function prepareGameAudio() {
  const audio = getContext();
  if (audio?.state === 'suspended') void audio.resume().catch(() => undefined);
}

function tone(audio: AudioContext, frequency: number, start: number, duration: number, volume = 0.12) {
  const oscillator = audio.createOscillator();
  const gain = audio.createGain();
  oscillator.type = 'sine';
  oscillator.frequency.setValueAtTime(frequency, start);
  gain.gain.setValueAtTime(0.001, start);
  gain.gain.linearRampToValueAtTime(volume, start + 0.012);
  gain.gain.exponentialRampToValueAtTime(0.001, start + duration);
  oscillator.connect(gain).connect(output(audio));
  oscillator.start(start);
  oscillator.stop(start + duration + 0.01);
}

function moveClick(audio: AudioContext) {
  const start = audio.currentTime;
  const oscillator = audio.createOscillator();
  const gain = audio.createGain();
  const filter = audio.createBiquadFilter();
  const noiseBuffer = audio.createBuffer(1, Math.ceil(audio.sampleRate * 0.012), audio.sampleRate);
  const noiseData = noiseBuffer.getChannelData(0);
  for (let index = 0; index < noiseData.length; index += 1) noiseData[index] = Math.random() * 2 - 1;
  const noise = audio.createBufferSource();
  const noiseFilter = audio.createBiquadFilter();
  const noiseGain = audio.createGain();
  noise.buffer = noiseBuffer;
  noiseFilter.type = 'bandpass';
  noiseFilter.frequency.setValueAtTime(1550, start);
  noiseFilter.Q.setValueAtTime(0.8, start);
  noiseGain.gain.setValueAtTime(0.16, start);
  noiseGain.gain.exponentialRampToValueAtTime(0.001, start + 0.016);
  noise.connect(noiseFilter).connect(noiseGain).connect(output(audio));
  noise.start(start);
  noise.stop(start + 0.018);

  oscillator.type = 'triangle';
  oscillator.frequency.setValueAtTime(250, start);
  oscillator.frequency.exponentialRampToValueAtTime(105, start + 0.026);
  filter.type = 'lowpass';
  filter.frequency.setValueAtTime(1500, start);
  gain.gain.setValueAtTime(0.001, start);
  gain.gain.linearRampToValueAtTime(0.15, start + 0.002);
  gain.gain.exponentialRampToValueAtTime(0.001, start + 0.032);
  oscillator.connect(filter).connect(gain).connect(output(audio));
  oscillator.start(start);
  oscillator.stop(start + 0.036);
}

function captureClick(audio: AudioContext) {
  const start = audio.currentTime;
  // Same "tak" shape as a normal move, but lower and a little longer,
  // with a soft second tap: a piece is taken, not only placed.
  const noiseBuffer = audio.createBuffer(1, Math.ceil(audio.sampleRate * 0.014), audio.sampleRate);
  const noiseData = noiseBuffer.getChannelData(0);
  for (let index = 0; index < noiseData.length; index += 1) noiseData[index] = Math.random() * 2 - 1;
  const noise = audio.createBufferSource();
  const noiseFilter = audio.createBiquadFilter();
  const noiseGain = audio.createGain();
  noise.buffer = noiseBuffer;
  noiseFilter.type = 'bandpass';
  noiseFilter.frequency.setValueAtTime(1180, start);
  noiseFilter.Q.setValueAtTime(0.9, start);
  noiseGain.gain.setValueAtTime(0.11, start);
  noiseGain.gain.exponentialRampToValueAtTime(0.001, start + 0.018);
  noise.connect(noiseFilter).connect(noiseGain).connect(output(audio));
  noise.start(start);
  noise.stop(start + 0.02);

  const body = audio.createOscillator();
  const bodyGain = audio.createGain();
  const bodyFilter = audio.createBiquadFilter();
  body.type = 'triangle';
  body.frequency.setValueAtTime(215, start);
  body.frequency.exponentialRampToValueAtTime(88, start + 0.034);
  bodyFilter.type = 'lowpass';
  bodyFilter.frequency.setValueAtTime(1300, start);
  bodyGain.gain.setValueAtTime(0.001, start);
  bodyGain.gain.linearRampToValueAtTime(0.17, start + 0.002);
  bodyGain.gain.exponentialRampToValueAtTime(0.001, start + 0.042);
  body.connect(bodyFilter).connect(bodyGain).connect(output(audio));
  body.start(start);
  body.stop(start + 0.046);

  const tap = audio.createOscillator();
  const tapGain = audio.createGain();
  tap.type = 'triangle';
  tap.frequency.setValueAtTime(150, start + 0.045);
  tap.frequency.exponentialRampToValueAtTime(72, start + 0.085);
  tapGain.gain.setValueAtTime(0.001, start + 0.045);
  tapGain.gain.linearRampToValueAtTime(0.11, start + 0.048);
  tapGain.gain.exponentialRampToValueAtTime(0.001, start + 0.095);
  tap.connect(tapGain).connect(output(audio));
  tap.start(start + 0.045);
  tap.stop(start + 0.1);
}

export function playGameSound(sound: GameSound) {
  const settings = getAppSettings();
  if (!settings.soundEnabled || settings.soundVolume <= 0) return;
  const audio = getContext();
  if (!audio) return;
  if (audio.state === 'suspended') void audio.resume().catch(() => undefined);
  output(audio).gain.value = Math.max(0, Math.min(100, settings.soundVolume)) / 100;
  const now = audio.currentTime + 0.015;

  if (sound === 'move') {
    moveClick(audio);
  } else if (sound === 'capture') {
    captureClick(audio);
  } else if (sound === 'check') {
    tone(audio, 660, now, 0.11, 0.11);
    tone(audio, 880, now + 0.1, 0.14, 0.11);
  } else if (sound === 'mate') {
    // Falling chord with a low final note: checkmate.
    const notes: [number, number, number, number][] = [
      [783.99, 0, 0.18, 0.12], [622.25, 0.13, 0.18, 0.12], [523.25, 0.26, 0.22, 0.12],
      [130.81, 0.42, 0.9, 0.2], [261.63, 0.42, 0.9, 0.12], [392, 0.42, 0.9, 0.09],
    ];
    for (const [frequency, delay, duration, volume] of notes) tone(audio, frequency, now + delay, duration, volume);
  } else if (sound === 'complete') {
    // Warm bell chime when the game analysis finishes and the summary opens.
    const notes: [number, number, number][] = [[523.25, 0, 0.4], [659.25, 0.11, 0.44], [783.99, 0.22, 0.48], [1046.5, 0.34, 0.72]];
    tone(audio, 261.63, now, 0.8, 0.06);
    for (const [frequency, delay, duration] of notes) {
      tone(audio, frequency, now + delay, duration, 0.11);
      tone(audio, frequency * 2, now + delay, duration * 0.55, 0.032);
    }
  } else {
    tone(audio, 784, now, 0.16, 0.13);
    tone(audio, 587, now + 0.16, 0.17, 0.13);
    tone(audio, 440, now + 0.33, 0.25, 0.14);
  }
}
