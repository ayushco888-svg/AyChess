import { useEffect, useRef, useState } from 'react';
import { ownboardApi } from './api';
import type { OpeningRecognition } from './types';

export function useOpeningRecognition(fen: string, moves: string[], rootIsStart: boolean) {
  const [opening, setOpening] = useState<OpeningRecognition | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sequenceRef = useRef(0);
  const movesKey = moves.join(',');

  // Warm the local opening database once when the workspace opens.
  useEffect(() => {
    void ownboardApi.openingStats();
  }, []);

  useEffect(() => {
    const sequence = ++sequenceRef.current;
    // Drop the previous position's result straight away so the panel never shows a stale opening name.
    setOpening(null);
    setError(null);
    setLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        const result = await ownboardApi.opening(rootIsStart ? moves : [], fen);
        if (sequence !== sequenceRef.current) return;
        setOpening(result);
        setError(result.available ? null : (result.error || 'Opening database unavailable.'));
      } catch (err: any) {
        if (sequence !== sequenceRef.current) return;
        setOpening(null);
        setError(err?.message || 'Opening recognition failed.');
      } finally {
        if (sequence === sequenceRef.current) setLoading(false);
      }
    }, 140);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fen, movesKey, rootIsStart]);

  return { opening, loading, error };
}
