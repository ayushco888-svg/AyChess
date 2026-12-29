import { useSyncExternalStore } from 'react';
import type { PieceColor, PieceType } from '../types/chess';

export type BoardTheme = 'classic' | 'tournament' | 'blue' | 'walnut' | 'midnight';
export type PieceSet = 'cburnett' | 'staunty' | 'anarcandy' | 'california' | 'maestro' | 'merida';

export interface AppSettings {
  boardTheme: BoardTheme;
  pieceSet: PieceSet;
  showCoordinates: boolean;
  showLegalMoves: boolean;
  showLastMove: boolean;
  pieceAnimation: boolean;
  soundEnabled: boolean;
  soundVolume: number;
  lichessConnected: boolean;
  lichessUsername: string;
  explanationMode: ExplanationMode;
}

export type ExplanationMode = 'ai' | 'stockfish';

export const BOARD_THEMES: { id: BoardTheme; label: string }[] = [
  { id: 'classic', label: 'Classic' },
  { id: 'tournament', label: 'Tournament' },
  { id: 'blue', label: 'Blue' },
  { id: 'walnut', label: 'Walnut' },
  { id: 'midnight', label: 'Midnight' },
];

export const PIECE_SETS: { id: PieceSet; label: string }[] = [
  { id: 'cburnett', label: 'Classic' },
  { id: 'staunty', label: 'Staunty' },
  { id: 'anarcandy', label: 'Anarcandy' },
  { id: 'california', label: 'California' },
  { id: 'maestro', label: 'Maestro' },
  { id: 'merida', label: 'Merida' },
];

export const DEFAULT_SETTINGS: AppSettings = {
  boardTheme: 'classic',
  pieceSet: 'cburnett',
  showCoordinates: true,
  showLegalMoves: true,
  showLastMove: true,
  pieceAnimation: true,
  soundEnabled: true,
  soundVolume: 100,
  lichessConnected: false,
  lichessUsername: '',
  explanationMode: 'stockfish',
};

const STORAGE_KEY = 'aychess.settings.v1';

function sanitize(raw: unknown): AppSettings {
  const value = (raw && typeof raw === 'object' ? raw : {}) as Partial<Record<keyof AppSettings, unknown>>;
  const theme = BOARD_THEMES.some(item => item.id === value.boardTheme) ? value.boardTheme as BoardTheme : DEFAULT_SETTINGS.boardTheme;
  const pieces = PIECE_SETS.some(item => item.id === value.pieceSet) ? value.pieceSet as PieceSet : DEFAULT_SETTINGS.pieceSet;
  const bool = (key: keyof AppSettings) => (typeof value[key] === 'boolean' ? value[key] as boolean : DEFAULT_SETTINGS[key] as boolean);
  const rawVolume = typeof value.soundVolume === 'number' && Number.isFinite(value.soundVolume) ? value.soundVolume : DEFAULT_SETTINGS.soundVolume;
  return {
    boardTheme: theme,
    pieceSet: pieces,
    showCoordinates: bool('showCoordinates'),
    showLegalMoves: bool('showLegalMoves'),
    showLastMove: bool('showLastMove'),
    pieceAnimation: bool('pieceAnimation'),
    soundEnabled: bool('soundEnabled'),
    soundVolume: Math.max(0, Math.min(100, Math.round(rawVolume))),
    lichessConnected: value.lichessConnected === true,
    lichessUsername: typeof value.lichessUsername === 'string' ? value.lichessUsername : '',
    explanationMode: value.explanationMode === 'ai' || value.explanationMode === 'stockfish'
      ? value.explanationMode
      : (value as Record<string, unknown>).stockfishExplanation === false ? 'ai' : DEFAULT_SETTINGS.explanationMode,
  };
}

function loadSettings(): AppSettings {
  if (typeof window === 'undefined') return { ...DEFAULT_SETTINGS };
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return stored ? sanitize(JSON.parse(stored)) : { ...DEFAULT_SETTINGS };
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

let current: AppSettings = loadSettings();
const listeners = new Set<() => void>();
let touched = false;

function emit() {
  listeners.forEach(listener => listener());
}

function save() {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(current));
  } catch {
    /* Storage can be blocked; the backend file still keeps the settings. */
  }
  try {
    void fetch('/api/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(current),
    }).catch(() => undefined);
  } catch {
    /* Ignore network errors. */
  }
}

/* The app uses a new local port each launch, so browser storage is lost
   between runs. Load the saved settings from the backend file instead. */
if (typeof window !== 'undefined' && typeof fetch === 'function') {
  fetch('/api/settings')
    .then(response => (response.ok ? response.json() : null))
    .then(raw => {
      if (!raw || typeof raw !== 'object' || Array.isArray(raw) || Object.keys(raw).length === 0) return;
      if (touched) return;
      current = sanitize(raw);
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(current));
      } catch {
        /* Ignore storage errors. */
      }
      emit();
    })
    .catch(() => undefined);
}

export function getAppSettings(): AppSettings {
  return current;
}

export function updateAppSetting<K extends keyof AppSettings>(key: K, value: AppSettings[K]) {
  touched = true;
  current = sanitize({ ...current, [key]: value });
  save();
  emit();
}

export function resetAppSettings() {
  touched = true;
  current = { ...DEFAULT_SETTINGS };
  save();
  emit();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function useAppSettings(): AppSettings {
  return useSyncExternalStore(subscribe, getAppSettings, getAppSettings);
}

const PIECE_CODE: Record<PieceType, string> = {
  king: 'K', queen: 'Q', rook: 'R', bishop: 'B', knight: 'N', pawn: 'P',
};

export function pieceUrl(set: PieceSet, color: PieceColor, type: PieceType) {
  return `/pieces/${set}/${color === 'white' ? 'w' : 'b'}${PIECE_CODE[type]}.svg`;
}
