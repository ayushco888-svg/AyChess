import { useState, useCallback, useEffect, useRef } from 'react';
import type { AnalysisResult } from '../types/chess';

interface EngineState {
  isConnected: boolean;
  isAnalyzing: boolean;
  lastAnalysis: AnalysisResult | null;
  error: string | null;
}

export interface GameAccuracyResult {
  white: number | null;
  black: number | null;
  moves: (number | null)[];
  white_win_percent: (number | null)[];
}

export interface GameReviewEvent {
  type: 'start' | 'progress' | 'final' | 'error' | 'cancelled';
  reviewId?: string;
  phase?: 'analysing' | 'verifying';
  totalPlies?: number;
  whitePlies?: number;
  blackPlies?: number;
  totalPositions?: number;
  position?: number;
  moveCurrent?: number;
  moveTotal?: number;
  depth?: number;
  message?: string;
  [key: string]: unknown;
}

export function useEngine() {
  const [state, setState] = useState<EngineState>({
    isConnected: false,
    isAnalyzing: false,
    lastAnalysis: null,
    error: null,
  });

  const abortControllerRef = useRef<AbortController | null>(null);

  const checkConnection = useCallback(async () => {
    try {
      const response = await fetch('/api/health');
      const data = await response.json();
      setState(prev => ({ ...prev, isConnected: data.stockfish === 'connected' }));
    } catch {
      setState(prev => ({ ...prev, isConnected: false }));
    }
  }, []);

  const analyse = useCallback(async (fen: string, options?: { depth?: number; timeMs?: number; multipv?: number; elo?: number }) => {
    // Cancel any ongoing analysis
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    abortControllerRef.current = new AbortController();

    setState(prev => ({ ...prev, isAnalyzing: true, error: null }));

    try {
      const response = await fetch('/api/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          fen,
          depth: options?.depth ?? 15,
          time_ms: options?.timeMs,
          multipv: options?.multipv ?? 1,
          elo: options?.elo,
        }),
        signal: abortControllerRef.current.signal,
      });

      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Analysis failed');
      }

      const raw = await response.json();
      const data: AnalysisResult = {
        fen: raw.fen,
        bestMove: raw.best_move ?? null,
        bestMoveSan: raw.best_move_san ?? null,
        evaluationCp: raw.evaluation_cp ?? null,
        evaluationMate: raw.evaluation_mate ?? null,
        principalVariation: raw.principal_variation ?? [],
        depth: raw.depth ?? 0,
        timeMs: raw.time_ms ?? 0,
        nodes: raw.nodes ?? 0,
        sideToMove: raw.side_to_move === 'black' ? 'black' : 'white',
        evaluationForSide: raw.evaluation_for_side ?? null,
        expectedPoints: raw.expected_points ?? null,
        allLines: (raw.all_lines ?? []).map((line: any) => ({
          depth: line.depth ?? 0,
          scoreCp: line.score_cp ?? null,
          scoreMate: line.score_mate ?? null,
          pv: line.pv ?? [],
          multipv: line.multipv ?? 1,
        })),
      };
      setState(prev => ({ ...prev, lastAnalysis: data, isAnalyzing: false }));
      return data;
    } catch (err: any) {
      if (err.name !== 'AbortError') {
        setState(prev => ({ ...prev, isAnalyzing: false, error: err.message }));
      }
      return null;
    }
  }, []);

  const reviewGame = useCallback(async (
    pgn: string,
    depth: number,
    onEvent: (event: GameReviewEvent) => void,
    signal?: AbortSignal,
    reviewId?: string,
  ): Promise<GameReviewEvent | null> => {
    const response = await fetch('/api/review-game', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pgn, depth, reviewId }),
      signal,
    });
    if (!response.ok) {
      let detail = 'Game review failed';
      try { detail = (await response.json()).detail || detail; } catch { /* non-JSON error */ }
      throw new Error(detail);
    }
    if (!response.body) throw new Error('The review stream is not available.');
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let finalEvent: GameReviewEvent | null = null;
    const consume = (line: string) => {
      const trimmed = line.trim();
      if (!trimmed) return;
      const event = JSON.parse(trimmed) as GameReviewEvent;
      if (event.type === 'error') throw new Error(event.message || 'Game review failed.');
      if (event.type === 'cancelled') {
        throw new DOMException(event.message || 'Game review cancelled.', 'AbortError');
      }
      if (event.type === 'final') finalEvent = event;
      onEvent(event);
    };
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let newline = buffer.indexOf('\n');
      while (newline >= 0) {
        consume(buffer.slice(0, newline));
        buffer = buffer.slice(newline + 1);
        newline = buffer.indexOf('\n');
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) consume(buffer);
    if (!finalEvent) throw new Error('Stockfish review ended without a result.');
    return finalEvent;
  }, []);

  const stopReview = useCallback(async (reviewId: string) => {
    try {
      await fetch('/api/review-game/stop', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reviewId }),
        keepalive: true,
      });
    } catch {
      // Stopping is best-effort; the request id prevents late results from applying.
    }
  }, []);

  const calculateAccuracy = useCallback(async (
    positions: { cp: number | null; mate: number | null }[],
    startColor: 'white' | 'black',
  ): Promise<GameAccuracyResult | null> => {
    try {
      const response = await fetch('/api/accuracy', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ start_color: startColor, positions }),
      });
      if (!response.ok) return null;
      return await response.json();
    } catch {
      return null;
    }
  }, []);

  const stopAnalysis = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
      setState(prev => ({ ...prev, isAnalyzing: false }));
    }
    // Ask the backend to stop the Stockfish search right away, so the engine
    // lock is free again without waiting for the search depth to finish.
    fetch('/api/analyze/stop', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
      keepalive: true,
    }).catch(() => undefined);
  }, []);

  useEffect(() => {
    checkConnection();
    const interval = setInterval(checkConnection, 30000);
    return () => clearInterval(interval);
  }, [checkConnection]);

  return {
    ...state,
    analyse,
    reviewGame,
    stopReview,
    calculateAccuracy,
    stopAnalysis,
    checkConnection,
  };
}
