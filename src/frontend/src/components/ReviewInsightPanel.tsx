import { useEffect, useRef, useState } from 'react';
import { ownboardApi } from '../ownboard/api';
import type { OpeningRecognition } from '../ownboard/types';

type InsightMove = {
  fen: string;
  ply: number;
  san: string;
  label?: string | null;
  status?: string;
  evaluation: string;
  whiteEvaluation?: string;
  recommendedMove?: string | null;
  explanation?: string;
  brainSummary?: string | null;
  brainWhy?: string | null;
  brainBetterMove?: string | null;
};

export function ReviewInsightPanel({ item, notation, evaluation, trigger = 0, onLoadingChange, explanationMode = 'stockfish' }: { item: InsightMove; notation: string; evaluation: string; trigger?: number; onLoadingChange?: (loading: boolean) => void; explanationMode?: 'ai' | 'stockfish' }) {
  const gradeText = item.label || (item.status === 'failed' ? 'Unavailable' : 'Evaluating');
  const gradeClass = `grade-${(item.label || 'pending').toLowerCase()}`;
  const brainText = item.brainWhy?.trim() || item.brainSummary?.trim();
  const [aiText, setAiText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const sequenceRef = useRef(0);
  const lastTriggerRef = useRef(0);

  // Clear a previous AI rewrite when the user moves to another position.
  useEffect(() => {
    setAiText(null);
    setError(null);
    setNotice(null);
    setLoading(false);
  }, [item.ply, item.san]);

  const loadAiExplanation = async () => {
    if (item.ply === 0) return;
    const sequence = ++sequenceRef.current;
    onLoadingChange?.(true);
    setError(null);
    setNotice(null);
    setLoading(true);
    try {
      await fetch('/api/settings/llm/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: true }),
      });
      const response = await fetch('/api/explain-move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ item, playerLevel: 'intermediate', enableLlm: true }),
      });
      const data = await response.json();
      if (sequence !== sequenceRef.current) return;
      const fallbackNote = data?.apiError || data?.localError;
      if (fallbackNote) setNotice(String(fallbackNote));
      if (data?.explanation) setAiText(String(data.explanation));
      else setError('No AI explanation available.');
    } catch {
      if (sequence !== sequenceRef.current) return;
      setError('Could not get AI explanation.');
    } finally {
      if (sequence === sequenceRef.current) {
        setLoading(false);
        onLoadingChange?.(false);
      }
    }
  };

  useEffect(() => {
    if (trigger <= 0 || trigger === lastTriggerRef.current) return;
    lastTriggerRef.current = trigger;
    void loadAiExplanation();
  }, [trigger]); // eslint-disable-line react-hooks/exhaustive-deps

  const isAiMode = explanationMode === 'ai';
  const explanation = isAiMode ? (aiText || '') : (brainText || '');
  const coachRole = isAiMode ? 'AI coach' : 'Chess coach';
  const coachLine = loading
    ? 'AyBot is thinking…'
    : explanation || error || notice || (isAiMode ? 'Press Get AI explanation and I will tell you about this move.' : 'No explanation for this move yet.');
  const coachNote = !loading && explanation && notice ? notice : null;

  return <aside className="review-empty-panel" aria-label="AI explainer">
    <section className="review-insight-section review-insight-explainer" aria-label="AI explainer">
      <h3 className="review-insight-title">AI explainer</h3>
      <div className="review-insight-move">
        <strong>{notation}</strong>
        <span className={`review-insight-grade ${gradeClass}`}>{gradeText}</span>
      </div>
      <div className="review-insight-facts">
        <span className="review-insight-fact">Stockfish evaluation <b>{evaluation}</b></span>
        {item.recommendedMove && <span className="review-insight-fact best">Best move <b>{item.recommendedMove}</b></span>}
      </div>
      <div className="aybot-card">
        <div className="aybot-card-head">
          <span className="aybot-avatar"><img src="/branding/aybot.webp" alt="AyBot, the AyChess coach" /></span>
          <div className="aybot-name">
            <strong>AyBot</strong>
            <small>{coachRole}</small>
          </div>
        </div>
        <p className={`aybot-text${(loading || error || explanation) ? '' : ' is-empty'}`} aria-live="polite">{coachLine}</p>
        {coachNote && <p className="aybot-note">{coachNote}</p>}
      </div>
    </section>
  </aside>;
}

export function ReviewOpeningPanel({ openingFen, openingMoves, gameKey }: { openingFen: string; openingMoves: string[]; gameKey: string }) {
  const [opening, setOpening] = useState<OpeningRecognition | null>(null);
  const [openingError, setOpeningError] = useState<string | null>(null);
  const [openingLoading, setOpeningLoading] = useState(false);
  const sequenceRef = useRef(0);
  const movesKey = openingMoves.join(' ');

  // The opening is the name of the deepest position in this game that the
  // opening database knows. It is looked up once per game, so the last
  // recognised name stays in the box for every move until the review closes.
  useEffect(() => {
    const sequence = ++sequenceRef.current;
    setOpening(null);
    setOpeningError(null);
    setOpeningLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        let result: OpeningRecognition | null = null;
        if (openingMoves.length) {
          result = await ownboardApi.opening(openingMoves, '');
          if (sequence !== sequenceRef.current) return;
        }
        if ((!result || !result.recognised) && openingFen) {
          const fallback = await ownboardApi.opening([], openingFen);
          if (sequence !== sequenceRef.current) return;
          result = result && result.available === false ? result : fallback;
        }
        if (!result) result = { available: true, recognised: false, eco: null, name: null, matchedPly: null, bookMoves: [] };
        setOpening(result);
        setOpeningError(result.available ? null : (result.error || 'Opening database unavailable.'));
      } catch (error) {
        if (sequence !== sequenceRef.current) return;
        setOpening(null);
        setOpeningError(error instanceof Error ? error.message : 'Opening lookup failed.');
      } finally {
        if (sequence === sequenceRef.current) setOpeningLoading(false);
      }
    }, 100);
    return () => window.clearTimeout(timer);
  }, [gameKey, movesKey, openingFen]);

  const openingName = opening?.recognised ? opening.name || '' : '';
  const [baseName, ...restName] = openingName.split(': ');
  const variation = restName.join(': ');

  return <section className="review-insight-section review-insight-opening" aria-label="Opening">
    <h3 className="review-insight-title">Opening</h3>
    {openingLoading ? <p className="review-opening-note">Looking up opening…</p>
      : openingName ? <div className="review-opening-body">
          <span className="review-opening-name">{baseName}</span>
          {variation && <span className="review-opening-variation">{variation}</span>}
        </div>
      : openingError ? <p className="review-opening-note">{opening?.available === false ? 'Opening database unavailable.' : 'No opening found'}</p>
      : <p className="review-opening-note">No opening found</p>}
  </section>;
}