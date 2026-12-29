import { useCallback, useEffect, useRef, useState } from 'react';
import { ownboardApi } from './api';
import type { OwnEngineResponse } from './types';

const DEBOUNCE_MS = 380;

export function useOwnBoardEngine(fen: string, active: boolean) {
  const [enabled, setEnabled] = useState(true);
  const [auto, setAuto] = useState(true);
  const [depth, setDepth] = useState(18);
  const [multipv, setMultipv] = useState(3);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [result, setResult] = useState<OwnEngineResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState<string>('');

  const sequenceRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  // True while a request is actually waiting on Stockfish, so we only ask the backend to stop when there is work to cancel.
  const inFlightRef = useRef(false);
  const fenRef = useRef(fen);
  fenRef.current = fen;
  const mountedRef = useRef(true);

  /**
   * Discard whatever is in flight: bump the sequence so any late response is ignored, abort the fetch,
   * and tell the backend to stop Stockfish so the engine lock is freed for the next request straight away.
   */
  const invalidate = useCallback(() => {
    sequenceRef.current += 1;
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    if (inFlightRef.current) {
      inFlightRef.current = false;
      void ownboardApi.stop();
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      invalidate();
    };
  }, [invalidate]);

  const requestAnalysis = useCallback(async (targetFen: string, targetDepth: number, targetMultipv: number) => {
    if (targetFen !== fenRef.current) return;
    invalidate();
    const sequence = sequenceRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    inFlightRef.current = true;
    setIsAnalyzing(true);
    setError(null);
    setStatusNote('');
    const release = () => {
      // Only the request that still owns the abort slot may clear the in-flight flag.
      if (abortRef.current === controller) {
        abortRef.current = null;
        inFlightRef.current = false;
      }
    };
    try {
      const response = await ownboardApi.analyze(targetFen, targetDepth, targetMultipv, controller.signal);
      release();
      if (!mountedRef.current) return;
      if (sequence !== sequenceRef.current) return; // stale response from an older position/setting
      if (targetFen !== fenRef.current) return;
      setResult(response);
      setIsAnalyzing(false);
    } catch (err: any) {
      release();
      if (!mountedRef.current) return;
      if (err?.name === 'AbortError') return;
      if (sequence !== sequenceRef.current) return;
      setError(err?.message || 'Stockfish analysis failed.');
      setIsAnalyzing(false);
    }
  }, [invalidate]);

  const runAnalysis = useCallback(() => {
    if (!enabled) return;
    void requestAnalysis(fen, depth, multipv);
  }, [enabled, fen, depth, multipv, requestAnalysis]);

  const stopAnalysis = useCallback(() => {
    const hadWork = inFlightRef.current;
    invalidate();
    // If nothing was running yet (for example during the debounce), still make sure the engine is quiet.
    if (!hadWork) void ownboardApi.stop();
    setIsAnalyzing(false);
    setStatusNote('Analysis stopped.');
  }, [invalidate]);

  // Automatic analysis: debounce position / setting changes and discard stale work.
  useEffect(() => {
    if (!active || !enabled || !auto) {
      invalidate();
      setIsAnalyzing(false);
      return undefined;
    }
    invalidate();
    setIsAnalyzing(false);
    setError(null);
    setStatusNote('');
    const timer = window.setTimeout(() => {
      void requestAnalysis(fen, depth, multipv);
    }, DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [active, enabled, auto, fen, depth, multipv, requestAnalysis, invalidate]);

  return {
    enabled, setEnabled, auto, setAuto, depth, setDepth, multipv, setMultipv,
    isAnalyzing, result, error, statusNote, runAnalysis, stopAnalysis,
  };
}
