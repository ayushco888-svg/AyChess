import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Chess } from 'chess.js';
import { ChessBoard } from './components/ChessBoard';
import type { BoardArrow } from './components/ChessBoard';
import { EnginePanel } from './components/EnginePanel';
import { AccountSearch } from './components/AccountSearch';
import { ReviewInsightPanel, ReviewOpeningPanel } from './components/ReviewInsightPanel';
import { GamePreviewBoard } from './components/GamePreviewBoard';
import type { AccountGame } from './components/AccountSearch';
import { useChessGame } from './hooks/useChessGame';
import { useEngine } from './hooks/useEngine';
import { OwnBoard } from './ownboard/OwnBoard';
import { playGameSound, playPreviewSanIfAny, playSanIfAny, prepareGameAudio, previewSoundForSan } from './utils/gameAudio';
import { onArrowKey } from './utils/boardKeys';
import { BOARD_THEMES, PIECE_SETS, pieceUrl, resetAppSettings, updateAppSetting, useAppSettings } from './utils/appSettings';
import { AVATAR_SRC, type AvatarKind } from './utils/avatars';
import type { PieceColor, PieceType, Square } from './types/chess';

type ClockControl = { id: string; group: string; label: string; baseMs: number; incrementMs: number; perMove?: boolean; timed?: boolean };
const seconds = (value: number) => value * 1000;
const clockPresets: ClockControl[] = [
  { id: 'no-clock', group: 'No clock', label: 'No time limit', baseMs: 0, incrementMs: 0, timed: false },
  { id: 'bullet-30', group: 'Bullet', label: '30 sec', baseMs: seconds(30), incrementMs: 0 },
  { id: 'bullet-1-0', group: 'Bullet', label: '1 + 0', baseMs: seconds(60), incrementMs: 0 },
  { id: 'bullet-1-1', group: 'Bullet', label: '1 + 1', baseMs: seconds(60), incrementMs: seconds(1) },
  { id: 'bullet-2-1', group: 'Bullet', label: '2 + 1', baseMs: seconds(120), incrementMs: seconds(1) },
  { id: 'blitz-3-0', group: 'Blitz', label: '3 + 0', baseMs: seconds(180), incrementMs: 0 },
  { id: 'blitz-3-2', group: 'Blitz', label: '3 + 2', baseMs: seconds(180), incrementMs: seconds(2) },
  { id: 'blitz-5-0', group: 'Blitz', label: '5 + 0', baseMs: seconds(300), incrementMs: 0 },
  { id: 'blitz-5-5', group: 'Blitz', label: '5 + 5', baseMs: seconds(300), incrementMs: seconds(5) },
  { id: 'blitz-10-0', group: 'Blitz', label: '10 + 0', baseMs: seconds(600), incrementMs: 0 },
  { id: 'rapid-10-0', group: 'Rapid', label: '10 + 0', baseMs: seconds(600), incrementMs: 0 },
  { id: 'rapid-10-5', group: 'Rapid', label: '10 + 5', baseMs: seconds(600), incrementMs: seconds(5) },
  { id: 'rapid-15-10', group: 'Rapid', label: '15 + 10', baseMs: seconds(900), incrementMs: seconds(10) },
  { id: 'rapid-30-0', group: 'Rapid', label: '30 + 0', baseMs: seconds(1800), incrementMs: 0 },
  { id: 'rapid-30-20', group: 'Rapid', label: '30 + 20', baseMs: seconds(1800), incrementMs: seconds(20) },
  { id: 'daily-1', group: 'Daily', label: '1 day per move', baseMs: seconds(86_400), incrementMs: 0, perMove: true },
  { id: 'daily-3', group: 'Daily', label: '3 days per move', baseMs: seconds(259_200), incrementMs: 0, perMove: true },
  { id: 'daily-7', group: 'Daily', label: '7 days per move', baseMs: seconds(604_800), incrementMs: 0, perMove: true },
];
const defaultControl = clockPresets.find(control => control.id === 'rapid-10-0')!;
// The Lichess Board API seek only allows Rapid, Classical and Correspondence
// games for third-party apps.  Bullet and Blitz are rejected by Lichess.
const ONLINE_CLOCK_IDS = new Set(['rapid-10-0', 'rapid-10-5', 'rapid-15-10', 'rapid-30-0', 'rapid-30-20', 'daily-1', 'daily-3', 'daily-7', 'custom']);
type Clocks = Record<PieceColor, number>;
type ReviewRecord = { id?: string; fen: string; san: string; ply: number; moveNumber?: number; side?: PieceColor | null; uci?: string | null; evaluation: string; whiteEvaluation?: string; whiteMate?: number | null; recommendedMove?: string | null; label?: string | null; status?: string; confidence?: string | null; explanation?: string; analysisDepth?: number; whiteEval?: number | null; whiteExpectedScore?: number | null; whiteExpectedPoints?: number | null; expectedPointLoss?: number | null; moveAccuracy?: number | null; evidence?: Record<string, unknown> | null; bestLines?: { uci?: string | null; cp?: number | null; mate?: number | null }[] | null; threat?: { uci?: string | null; san?: string | null; cp?: number | null; mate?: number | null } | null };
type ReviewIntegrity = { valid: boolean; complete?: boolean; totalPlies: number; whitePlies: number; blackPlies: number; whiteClassified: number; blackClassified: number; totalClassified: number; uniquePlyRecords: number; duplicatePlies: number[]; unclassifiedPlies: number[]; provisionalPlies?: number[]; failedPositions?: Record<string, string> };
type ReviewCounts = { white: Record<string, number>; black: Record<string, number> };
type FinishedGameSnapshot = { pgn: string; fen: string; orientation: PieceColor; onlinePlayers?: { white: string; black: string } | null };
type OnlinePlayerInfo = { name: string; rating: number | null; title?: string | null };
type OnlineGameState = { moves: string; wtime: number | null; btime: number | null; winc: number | null; binc: number | null; status: string; winner: 'white' | 'black' | null; wdraw: boolean; bdraw: boolean; wtakeback: boolean; btakeback: boolean };
type OnlineGame = { id: string; rated: boolean; speed: string; variant: string; initialFen: string; color: PieceColor; clock: { initial?: number; increment?: number }; white: OnlinePlayerInfo; black: OnlinePlayerInfo; state: OnlineGameState; opponentGone?: boolean; claimWinInSeconds?: number | null };
type OnlineSnapshot = { seeking: boolean; matched?: boolean; error: string; username: string; game: OnlineGame | null };
type OnlineAccountRating = { rating: number | null; games: number; provisional: boolean };
type OnlineAccount = { username: string; title: string | null; ratings: Record<string, OnlineAccountRating> };
const ONLINE_RATINGS: Array<{ key: string; label: string }> = [
  { key: 'rapid', label: 'Rapid' }, { key: 'blitz', label: 'Blitz' }, { key: 'bullet', label: 'Bullet' },
  { key: 'classical', label: 'Classical' }, { key: 'correspondence', label: 'Daily' },
];
const onlineTimeClassLabel = (value: string) => {
  const labels: Record<string, string> = { ultrabullet: 'UltraBullet', bullet: 'Bullet', blitz: 'Blitz', rapid: 'Rapid', classical: 'Classical', correspondence: 'Daily' };
  const key = (value || '').toLowerCase();
  return labels[key] || (value ? value.charAt(0).toUpperCase() + value.slice(1) : 'Chess');
};
// Outcome of one game from the connected account's point of view.
const onlineOutcome = (game: AccountGame, account: string): 'win' | 'lose' | 'draw' | null => {
  const name = account.trim().toLowerCase();
  if (!name) return null;
  const isWhite = game.white.name.trim().toLowerCase() === name;
  const isBlack = game.black.name.trim().toLowerCase() === name;
  if (game.result === '1/2-1/2') return isWhite || isBlack ? 'draw' : null;
  if (game.result === '1-0') return isWhite ? 'win' : isBlack ? 'lose' : null;
  if (game.result === '0-1') return isBlack ? 'win' : isWhite ? 'lose' : null;
  return null;
};
const onlineOutcomeLabel = (outcome: 'win' | 'lose' | 'draw') => (outcome === 'win' ? 'Win' : outcome === 'lose' ? 'Lose' : 'Draw');
const onlineGameDate = (seconds: number) => {
  if (!seconds) return 'Unknown date';
  const date = new Date(seconds * 1000);
  if (Number.isNaN(date.getTime())) return 'Unknown date';
  return date.toLocaleString(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
};
const ONLINE_TERMINAL = new Set(['aborted', 'mate', 'resign', 'stalemate', 'timeout', 'draw', 'outoftime', 'cheat', 'noStart', 'unknownFinish', 'variantEnd']);
const promotionUci: Record<string, string> = { queen: 'q', rook: 'r', bishop: 'b', knight: 'n' };
const ONLINE_STATUS_LABEL: Record<string, string> = { mate: 'checkmate', resign: 'resignation', timeout: 'timeout', outoftime: 'timeout', draw: 'agreement', stalemate: 'stalemate', aborted: 'abort', cheat: 'fair play', noStart: 'no start', unknownFinish: 'game over', variantEnd: 'variant end' };
const initialClocks = (baseMs: number): Clocks => ({ white: baseMs, black: baseMs });

type ReviewFilter = { color: PieceColor | null; label: string | null };
type ReviewOrigin = 'play' | 'pgn' | 'account';
type PhaseAccuracy = { opening: { white: number | null; black: number | null }; middlegame: { white: number | null; black: number | null }; endgame: { white: number | null; black: number | null } };
type SummaryPlayerInfo = { name: string; color: PieceColor; kind: AvatarKind; avatar?: string | null };
type ReviewProgressState = { current: number; total: number; moveCurrent: number; moveTotal: number; kind: 'game' | 'position'; phase?: 'analysing' | 'verifying' };
type ReviewSource = 'pgn' | 'account';
type ReviewState = {
  items: ReviewRecord[];
  counts: ReviewCounts | null;
  accuracy: { white: number | null; black: number | null };
  filter: ReviewFilter;
  mode: boolean;
  index: number;
  perspective: PieceColor;
  perspectiveMode: 'white' | 'black' | 'both';
  progress: ReviewProgressState | null;
  totalPlies: number | null;
  integrity: ReviewIntegrity | null;
  error: string;
  notice: string;
  isGameReview: boolean;
  analyzedDepth: number;
  gameId: string | null;
  retryMode: boolean;
  showCoachDetail: boolean;
  showBestMove: boolean; headers: Record<string, string> | null;
  origin: ReviewOrigin | null;
  phases: PhaseAccuracy | null;
  avatars: { white: string | null; black: string | null } | null;
  platform: 'chess.com' | 'lichess' | null;
};
const emptyReview = (): ReviewState => ({
  items: [], counts: null, accuracy: { white: null, black: null }, filter: { color: null, label: null },
  mode: false, index: 0, perspective: 'white', perspectiveMode: 'white', progress: null, totalPlies: null,
  integrity: null, error: '', notice: '', isGameReview: false, analyzedDepth: 20, gameId: null, headers: null,
  retryMode: false, showCoachDetail: false, showBestMove: false,
  origin: null, phases: null, avatars: null, platform: null,
});
function reviewMoveNotation(item: ReviewRecord) {
  if (item.ply === 0) return item.san;
  const moveNumber = item.moveNumber ?? Math.ceil(item.ply / 2);
  const side = item.side ?? (item.ply % 2 === 1 ? 'white' : 'black');
  return `${moveNumber}${side === 'white' ? '.' : '…'} ${item.san}`;
}
function reviewPlyNotation(item: ReviewRecord) {
  if (item.ply === 0) return item.san;
  return `${item.ply}. ${item.san}`;
}
function movesFromFen(fen: string): number {
  const fields = fen.trim().split(/\s+/);
  const parsedFullmove = Number.parseInt(fields[5] ?? '1', 10);
  const fullmove = Number.isFinite(parsedFullmove) && parsedFullmove > 0 ? parsedFullmove : 1;
  return fullmove - 1 + (fields[1] === 'b' ? 1 : 0);
}
// One move passes the summary filter when its side and grade match the selected filter.
function matchesReviewFilter(item: ReviewRecord, filter: ReviewFilter): boolean {
  if (item.ply <= 0) return false;
  const side = item.side || (item.ply % 2 === 1 ? 'white' : 'black');
  return (!filter.color || side === filter.color) && (!filter.label || item.label === filter.label);
}
function ReviewSummary({ items, ready, onStart, onFilter, activeFilter, analyzedDepth, accuracy, totalPlies, counts, phases, players }: { items: ReviewRecord[]; ready: boolean; onStart: () => void; onFilter: (filter: ReviewFilter) => void; activeFilter: ReviewFilter; analyzedDepth: number; accuracy: { white: number | null; black: number | null }; totalPlies: number; counts: ReviewCounts | null; phases: PhaseAccuracy | null; players: { white: SummaryPlayerInfo; black: SummaryPlayerInfo } }) {
  const moves = items.filter(item => item.ply > 0);
  const grades = ['Brilliant', 'Great', 'Best', 'Excellent', 'Good', 'Book', 'Inaccuracy', 'Mistake', 'Miss', 'Blunder'];
  const phaseRows: { id: 'opening' | 'middlegame' | 'endgame'; label: string }[] = [
    { id: 'opening', label: 'Opening' }, { id: 'middlegame', label: 'Middlegame' }, { id: 'endgame', label: 'Endgame' },
  ];
  const whiteAccuracy = accuracy.white;
  const blackAccuracy = accuracy.black;
  const formatAccuracy = (value: number | null) => value === null ? '—' : `${Math.round(value * 10) / 10}%`;
  const countFor = (color: PieceColor, grade: string) => counts ? (counts[color]?.[grade] ?? 0) : moves.filter(item => (item.side || (item.ply % 2 === 1 ? 'white' : 'black')) === color && item.label === grade).length;
  const filterActive = activeFilter.color !== null || activeFilter.label !== null;
  const canStart = ready && (!filterActive || moves.some(item => matchesReviewFilter(item, activeFilter)));
  const gradeSymbol: Record<string, string> = { Brilliant: '!!', Great: '!', Best: '★', Excellent: '!', Good: '✓', Book: '📖', Inaccuracy: '?!', Mistake: '?', Miss: 'X', Blunder: '??' };
  const evalPoints = items.map(item => item.whiteExpectedScore).filter((value): value is number => value !== undefined && value !== null);
  const points = evalPoints.map((score, index) => {
    const x = evalPoints.length < 2 ? 5 : 5 + index / (evalPoints.length - 1) * 590;
    const y = 82 - Math.max(0, Math.min(1, score)) * 68;
    return `${x},${y}`;
  }).join(' ');
  const playerCell = (color: PieceColor) => {
    const player = players[color];
    const fontSize = Math.max(8.5, Math.min(12.5, 12.5 * 14 / Math.max(14, player.name.length)));
    return <span className={`rs3-cell rs3-playercell${color === 'black' ? ' rs3-black' : ''}`}>
      <span className="rs3-name" title={player.name} style={{ fontSize: `${fontSize}px` }}>{player.name}</span>
      <span className={`rs3-avatar${player.kind !== 'account' ? ' rs3-avatar-baked' : ''}`} aria-hidden="true">
        {player.kind === 'account'
          ? (player.avatar
            ? <img src={player.avatar} alt="" referrerPolicy="no-referrer" />
            : <span className="rs3-fallback">{color === 'white' ? '♔' : '♚'}</span>)
          : <img src={AVATAR_SRC[player.kind]} alt="" />}
      </span>
    </span>;
  };
  return <section className="review-summary summary-analysis-card">
    <div className="review-total-moves" role="group" aria-label="Total moves in the game"><span>Total moves</span><strong>{totalPlies}</strong></div>
    <svg className="review-graph" viewBox="0 0 600 90" preserveAspectRatio="none" role="img" aria-label="Stockfish expected score for White throughout the game"><line x1="0" y1="48" x2="600" y2="48" stroke="#526052" strokeDasharray="4 4"/><polygon points={`0,48 ${points || '0,48 600,48'} 600,48`} fill="#83b94f30"/><polyline points={points || '0,48 600,48'} fill="none" stroke="#9fd773" strokeWidth="2.5" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round"/></svg>
    <div className="rs3-grid" aria-label="Game analysis for each player">
      <span className="rs3-cell rs3-label rs3-rowhead">Players</span>
      {playerCell('white')}
      {playerCell('black')}
      <span className="rs3-cell rs3-label">Accuracy</span>
      <button type="button" aria-label={`White accuracy ${formatAccuracy(whiteAccuracy)} — filter White moves`} className={`rs3-cell rs3-accuracy${activeFilter.color === 'white' && activeFilter.label === null ? ' selected' : ''}`} onClick={() => onFilter({color: activeFilter.color === 'white' && activeFilter.label === null ? null : 'white', label: null})}>{formatAccuracy(whiteAccuracy)}</button>
      <button type="button" aria-label={`Black accuracy ${formatAccuracy(blackAccuracy)} — filter Black moves`} className={`rs3-cell rs3-accuracy rs3-black${activeFilter.color === 'black' && activeFilter.label === null ? ' selected' : ''}`} onClick={() => onFilter({color: activeFilter.color === 'black' && activeFilter.label === null ? null : 'black', label: null})}>{formatAccuracy(blackAccuracy)}</button>
      {grades.map(grade => <Fragment key={grade}>
        <span className="rs3-cell rs3-label rs3-grade-row"><span className={`rs3-grade-icon grade-${grade.toLowerCase()}`} aria-hidden="true">{gradeSymbol[grade]}</span><span className={`review-grade-label grade-${grade.toLowerCase()}`}>{grade}</span></span>
        <button type="button" aria-label={`Filter White ${grade} moves`} className={`rs3-cell rs3-count${activeFilter.color === 'white' && activeFilter.label === grade ? ' selected' : ''}`} onClick={() => onFilter({color: activeFilter.color === 'white' && activeFilter.label === grade ? null : 'white', label: activeFilter.color === 'white' && activeFilter.label === grade ? null : grade})}>{countFor('white', grade)}</button>
        <button type="button" aria-label={`Filter Black ${grade} moves`} className={`rs3-cell rs3-count rs3-black${activeFilter.color === 'black' && activeFilter.label === grade ? ' selected' : ''}`} onClick={() => onFilter({color: activeFilter.color === 'black' && activeFilter.label === grade ? null : 'black', label: activeFilter.color === 'black' && activeFilter.label === grade ? null : grade})}>{countFor('black', grade)}</button>
      </Fragment>)}
      <span className="rs3-cell rs3-label rs3-phase-title">Phase Accuracy</span>
      <span className="rs3-cell rs3-phasefill" aria-hidden="true" />
      <span className="rs3-cell rs3-phasefill rs3-black" aria-hidden="true" />
      {phaseRows.map(({ id, label }) => <Fragment key={id}>
        <span className="rs3-cell rs3-label rs3-phase-row"><span className="rs3-phase-icon" aria-hidden="true">◈</span>{label}</span>
        <span className="rs3-cell rs3-phase-value">{formatAccuracy(phases?.[id]?.white ?? null)}</span>
        <span className="rs3-cell rs3-phase-value rs3-black">{formatAccuracy(phases?.[id]?.black ?? null)}</span>
      </Fragment>)}
    </div>
    <button className="primary-action review-start" onClick={onStart} disabled={!canStart}>{!ready ? 'Analysis incomplete' : canStart ? 'Start Review' : 'No moves match this filter'}</button>
    {!ready && <p className="error-message">The analysis did not finish. Go back and press Retry failed moves.</p>}
    <div className="analysis-summary-meta"><span>Engine: <strong>Stockfish 19</strong></span><span>Depth: <strong>{analyzedDepth}</strong></span></div>
  </section>;
}

function AnalysisEngineSettings({ depth, onDepthChange, onReanalyse, canReanalyse, compact = false }: { depth: number; onDepthChange: (depth: number) => void; onReanalyse: () => void; canReanalyse: boolean; compact?: boolean }) {
  return <section className={`analysis-engine-settings ${compact ? 'compact' : ''}`} aria-label="Analysis engine and depth">
    <div className="analysis-engine-heading"><div><span className="eyebrow">ENGINE SETTINGS</span><strong>Stockfish 19</strong></div><div className="analysis-depth-value">Depth <b>{depth}</b></div></div>
    <label className="analysis-depth-control" htmlFor={compact ? 'review-analysis-depth' : 'analysis-depth'}>
      <span>Search depth</span>
      <input id={compact ? 'review-analysis-depth' : 'analysis-depth'} type="range" min="1" max="99" step="1" value={depth} onChange={event => onDepthChange(Number(event.target.value))} />
      <span className="analysis-depth-range"><span>1 · lowest</span><span>99 · highest in AyChess</span></span>
    </label>
    <div className="analysis-engine-foot"><small>Higher depth can take much longer, especially when analysing a full game.</small>{compact && <button className="review-back-summary" onClick={onReanalyse} disabled={!canReanalyse}>Reanalyse at depth {depth}</button>}</div>
  </section>;
}

// Shows game analysis progress.  The count is exact: it only moves to the next
// move when Stockfish has finished that move.  Between backend events the
// indicator glides with a short, bounded interpolation, so it moves smoothly
// move by move and never shows a count that Stockfish has not reached.
function SmoothReviewProgress({ progress, className = '', withBar = false }: { progress: ReviewProgressState; className?: string; withBar?: boolean }) {
  const [value, setValue] = useState(0);
  const valueRef = useRef(0);
  const confirmedRef = useRef(0);
  const lastEventRef = useRef(0);
  const gapRef = useRef(0);
  useEffect(() => {
    const now = performance.now();
    const current = progress.kind === 'game' ? Math.max(0, progress.moveCurrent) : 0;
    // A count that goes back means a new run or a new phase: start from it.
    if (current < confirmedRef.current) valueRef.current = Math.min(valueRef.current, current);
    if (lastEventRef.current > 0 && now > lastEventRef.current) {
      const gap = now - lastEventRef.current;
      gapRef.current = gapRef.current > 0 ? gapRef.current * 0.65 + gap * 0.35 : gap;
    }
    lastEventRef.current = now;
    confirmedRef.current = current;
    const total = progress.kind === 'game' ? Math.max(0, progress.moveTotal) : 0;
    let frame = 0;
    let last = now;
    const tick = (time: number) => {
      const dt = Math.min(100, Math.max(0, time - last));
      last = time;
      const confirmed = Math.min(total, confirmedRef.current);
      let v = valueRef.current;
      if (v < confirmed - 0.0005) {
        // Stockfish confirmed one or more new moves: ease up to the real count.
        v += (confirmed - v) * (1 - Math.exp(-dt / 90));
        if (confirmed - v < 0.0015) v = confirmed;
      } else if (total > confirmed) {
        // Stockfish is working on the next move: glide toward it, but never
        // pass it.  The pace follows the recent time between finished moves.
        const elapsed = time - lastEventRef.current;
        const gap = Math.max(300, gapRef.current || 900);
        const predicted = confirmed + Math.min(0.94, elapsed / gap);
        v += (predicted - v) * (1 - Math.exp(-dt / 130));
      } else {
        v = confirmed;
      }
      if (Math.abs(v - valueRef.current) > 0.0004) {
        valueRef.current = v;
        setValue(v);
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [progress]);
  const total = progress.kind === 'game' ? Math.max(0, progress.moveTotal) : 0;
  const confirmed = Math.min(total, Math.max(0, progress.moveCurrent));
  const shown = progress.kind === 'game' ? Math.min(confirmed, Math.floor(value + 1e-6)) : 0;
  const text = progress.kind === 'game'
    ? progress.phase === 'verifying'
      ? `Stockfish analysis: verifying candidate moves (${shown} / ${total})…`
      : total > 0
        ? `Stockfish analysis: ${shown} / ${total} plies…`
        : 'Stockfish analysis: reading game…'
    : 'Stockfish analysis: evaluating position…';
  const fraction = progress.kind === 'game'
    ? (total > 0 ? Math.max(0, Math.min(1, value / total)) : 0)
    : 0;
  const percent = Math.round(fraction * 1000) / 10;
  return <div className={`review-progress${className ? ` ${className}` : ''}`}>
    {withBar && progress.kind === 'game' && total > 0 && <div className="review-progress-track" role="progressbar" aria-label="Stockfish game analysis progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(percent)}><span style={{ width: `${percent}%` }} /></div>}
    <p className="progress-message">{text}</p>
  </div>;
}

function ModeCardIcon({ mode }: { mode: 'computer' | 'local' | 'online' }) {
  if (mode === 'online') {
    return <svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="17" fill="#101a35" stroke="#d8b341" strokeWidth="1.6"/><path d="M7 24h34M24 7c5 5 7.5 10 7.5 17S29 36 24 41c-5-5-7.5-10-7.5-17S19 12 24 7Z" fill="none" stroke="#f0d47b" strokeWidth="1.6"/><circle cx="24" cy="24" r="4.4" fill="#f0d47b"/></svg>;
  }
  return mode === 'computer'
    ? <svg viewBox="0 0 48 48" aria-hidden="true"><path d="M24 5 39 11v12c0 10-6 16-15 20C15 39 9 33 9 23V11L24 5Z" fill="#101a35" stroke="#d8b341" strokeWidth="1.6"/><path d="M18 32h12M20 29h8M21 27h6l-1-9-2-3-2 3-1 9ZM21 12h6M22 10h4" fill="none" stroke="#f0d47b" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"/><circle cx="24" cy="14" r="2" fill="#f0d47b"/></svg>
    : <svg viewBox="0 0 48 48" aria-hidden="true"><rect x="7" y="11" width="34" height="26" rx="6" fill="#101a35" stroke="#d8b341" strokeWidth="1.6"/><path d="M12 31h9m-7-3h5m-4-2h3l-.8-7-1.7-2-1.7 2-.8 7Zm16 5h9m-7-3h5m-4-2h3l-.8-7-1.7-2-1.7 2-.8 7Z" fill="none" stroke="#f0d47b" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"/><path d="M24 17v14" stroke="#fff" strokeOpacity=".35" strokeDasharray="2 2"/></svg>;
}

function formatClock(milliseconds: number) {
  const value = Math.max(0, milliseconds);
  if (value < 10_000) return `${Math.floor(value / 1000)}.${Math.floor((value % 1000) / 100)}`;
  const totalSeconds = Math.ceil(value / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const secs = totalSeconds % 60;
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${String(secs).padStart(2, '0')}` : `${minutes}:${String(secs).padStart(2, '0')}`;
}

function evaluationForPerspective(item: ReviewRecord, color: PieceColor) {
  if (color === 'white') return item.whiteEvaluation || item.evaluation;
  if (item.whiteEvaluation?.startsWith('M')) return `- ${item.whiteEvaluation}`;
  if (item.whiteEvaluation?.startsWith('+')) return `-${item.whiteEvaluation.slice(1)}`;
  if (item.whiteEvaluation?.startsWith('-')) return `+${item.whiteEvaluation.slice(1)}`;
  return item.whiteEvaluation || item.evaluation;
}

function App() {
  const { gameState, currentFEN, pgn, selectSquare, dropMove, pendingPromotion, completePromotion, cancelPromotion, resetGame, loadFen, loadPgn, loadMoves, undoMove, playUciMove, previewMoveForward, previewMoveBackward, previewGoTo, canPreviewForward, canPreviewBackward, previewIndex, getLiveFen, getLiveRevision } = useChessGame();
  const { isConnected, isAnalyzing, lastAnalysis, analyse, reviewGame, stopReview, stopAnalysis } = useEngine();
  const [orientation, setOrientation] = useState<PieceColor>('white');
  const [view, setView] = useState<'play' | 'analysis' | 'review' | 'summary' | 'ownboard' | 'settings'>('play');
  const [aiExplanationTrigger, setAiExplanationTrigger] = useState(0);
  const [aiExplanationLoading, setAiExplanationLoading] = useState(false);
  const viewRef = useRef(view);
  viewRef.current = view;
  const [setupStage, setSetupStage] = useState<'mode' | 'options'>('mode');
  const [playStarted, setPlayStarted] = useState(false);
  const [pendingGameExit, setPendingGameExit] = useState<{ message: string; action: () => void } | null>(null);
  const [analysisText, setAnalysisText] = useState('');
  const [analysisTab, setAnalysisTab] = useState<'pgn' | 'account'>('pgn');
  const analysisTabRef = useRef(analysisTab);
  analysisTabRef.current = analysisTab;
  const [reviewSource, setReviewSource] = useState<ReviewSource>('pgn');
  const [accountPage, setAccountPage] = useState<'search' | 'game'>('search');
  const [analysisDepth, setAnalysisDepth] = useState(20);
  const [pgnReview, setPgnReview] = useState<ReviewState>(emptyReview);
  const [accountReview, setAccountReview] = useState<ReviewState>(emptyReview);
  const [postGameSnapshot, setPostGameSnapshot] = useState<FinishedGameSnapshot | null>(null);
  const [resultDialogDismissed, setResultDialogDismissed] = useState(false);
  const postGameAnalysisRef = useRef(false);
  const setReview = useCallback((source: ReviewSource, patch: Partial<ReviewState> | ((state: ReviewState) => Partial<ReviewState>)) => {
    const setter = source === 'pgn' ? setPgnReview : setAccountReview;
    setter(prev => ({ ...prev, ...(typeof patch === 'function' ? patch(prev) : patch) }));
  }, []);
  const settings = useAppSettings();
  const [lichessTokenDraft, setLichessTokenDraft] = useState('');
  const [lichessConnecting, setLichessConnecting] = useState(false);
  const [lichessError, setLichessError] = useState('');
  const [dbStatus, setDbStatus] = useState<{ path: string; sizeBytes: number; tables: { ai_explanations: number } } | null>(null);
  const [dbBusy, setDbBusy] = useState(false);
  const [dbMessage, setDbMessage] = useState('');
  const loadDbStatus = async () => {
    try {
      const response = await fetch('/api/database/status');
      if (response.ok) setDbStatus(await response.json());
    } catch { /* ignore */ }
  };
  type AiProviderInfo = { id: string; name: string; console: string; connected: boolean };
  type AiModelStatus = { provider: 'local' | 'api'; localAvailable: boolean; localState?: 'none' | 'ready' | 'missing'; localModel: string; localModelPath?: string; geminiConnected: boolean; geminiModel: string; apiProvider: string; apiProviderName: string; apiModel: string; apiConnected: boolean; apiProviders: AiProviderInfo[] };
  const [aiModelStatus, setAiModelStatus] = useState<AiModelStatus | null>(null);
  const [apiConnectProvider, setApiConnectProvider] = useState('gemini');
  const [apiKeyDraft, setApiKeyDraft] = useState('');
  const [apiModelList, setApiModelList] = useState<string[]>([]);
  const [apiModelChoice, setApiModelChoice] = useState('');
  const [apiModelSearch, setApiModelSearch] = useState('');
  const [apiModelMenuOpen, setApiModelMenuOpen] = useState(false);
  const [apiModelFilter, setApiModelFilter] = useState<'all' | 'free' | 'paid'>('all');
  const apiModelMenuRef = useRef<HTMLDivElement | null>(null);
  const [apiModelsLoading, setApiModelsLoading] = useState(false);
  const [apiModelsError, setApiModelsError] = useState('');
  const [aiModelBusy, setAiModelBusy] = useState(false);
  const [aiModelError, setAiModelError] = useState('');
  const [aiRefreshMessage, setAiRefreshMessage] = useState('');
  const connectedApiProviders = (aiModelStatus?.apiProviders || []).filter(item => item.connected);
  const connectedApiKey = connectedApiProviders.map(item => item.id).join(',');
  const activeApiProvider = connectedApiProviders.length > 0 ? (aiModelStatus?.apiProvider || '') : '';
  const loadAiModelStatus = async () => {
    try {
      const response = await fetch('/api/settings/ai-model/status');
      if (response.ok) setAiModelStatus(await response.json());
    } catch { /* ignore */ }
  };
  const browseLocalModel = async () => {
    if (aiModelBusy) return;
    setAiModelBusy(true);
    setAiModelError('');
    setAiRefreshMessage('');
    try {
      const response = await fetch('/api/settings/llm/browse', { method: 'POST' });
      const data = await response.json();
      if (!response.ok) { setAiModelError(data?.detail || 'Could not select that model file.'); return; }
      await loadAiModelStatus();
      if (!data?.cancelled) {
        setAiRefreshMessage(data?.model_name ? `Selected local model: ${data.model_name}.` : 'Local model updated.');
      }
    } catch { setAiModelError('Could not reach the AyChess engine. Try again.'); }
    finally { setAiModelBusy(false); }
  };
  const clearLocalModel = async () => {
    if (aiModelBusy) return;
    setAiModelBusy(true);
    setAiModelError('');
    setAiRefreshMessage('');
    try {
      const response = await fetch('/api/settings/llm/clear', { method: 'POST' });
      const data = await response.json();
      if (!response.ok) { setAiModelError(data?.detail || 'Could not clear the selected model.'); return; }
      await loadAiModelStatus();
      setAiRefreshMessage('Local model cleared.');
    } catch { setAiModelError('Could not reach the AyChess engine. Try again.'); }
    finally { setAiModelBusy(false); }
  };
  const refreshAiModel = async () => {
    if (aiModelBusy) return;
    setAiModelBusy(true);
    setAiModelError('');
    setAiRefreshMessage('');
    try {
      if (aiModelStatus?.provider === 'api' && activeApiProvider) {
        setApiModelsLoading(true);
        const response = await fetch(`/api/settings/ai-model/api/models?provider=${encodeURIComponent(activeApiProvider)}`);
        const data = await response.json();
        if (!response.ok) { setApiModelsError((data && data.detail) || 'Could not load the model list for this key.'); return; }
        const models = data?.models || [];
        const saved = data?.selected || '';
        setApiModelList(models);
        if (saved && models.includes(saved)) setApiModelChoice(saved);
        else if (models.length > 0) { setApiModelChoice(models[0]); void saveApiModel(activeApiProvider, models[0]); }
        else setApiModelChoice('');
        await loadAiModelStatus();
        setAiRefreshMessage(`Refreshed. ${models.length} models found. Applied: ${saved || models[0] || 'none'}.`);
        return;
      }
      const response = await fetch('/api/settings/llm/refresh', { method: 'POST' });
      const data = await response.json();
      if (!response.ok) { setAiModelError(data?.detail || 'Could not refresh the AI explanation model.'); return; }
      await loadAiModelStatus();
      if (data?.local_state === 'ready') {
        setAiRefreshMessage(`Refreshed. Applied model: ${data?.model_name || 'ready'}.`);
      } else if (data?.local_state === 'missing') {
        setAiRefreshMessage(`Refreshed. Saved model file was not found: ${data?.saved_path || data?.model_name || 'unknown path'}.`);
      } else {
        setAiRefreshMessage('Refreshed. No local model selected.');
      }
    } catch { setAiModelError('Could not reach the AyChess engine. Try again.'); }
    finally { setAiModelBusy(false); setApiModelsLoading(false); }
  };
  const selectAiModel = async (model: 'local' | 'api') => {
    if (aiModelBusy) return;
    setAiModelBusy(true);
    setAiModelError('');
    try {
      const response = await fetch('/api/settings/ai-model', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model }) });
      if (response.ok) setAiModelStatus(await response.json());
      else setAiModelError('Could not save the AI explanation model.');
    } catch { setAiModelError('Could not reach the AyChess engine. Try again.'); }
    finally { setAiModelBusy(false); }
  };
  const connectApiKey = async () => {
    const key = apiKeyDraft.trim();
    if (!key || aiModelBusy) return;
    setAiModelBusy(true);
    setAiModelError('');
    try {
      const response = await fetch('/api/settings/ai-model/api/connect', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ provider: apiConnectProvider, token: key }) });
      let data: (Partial<AiModelStatus> & { detail?: string }) | null = null;
      try { data = await response.json(); } catch { /* keep default error */ }
      if (!response.ok) { setAiModelError((data && data.detail) || 'Could not connect the API key. Check the key and try again.'); return; }
      setApiKeyDraft('');
      setAiModelStatus(data as AiModelStatus);
    } catch { setAiModelError('Could not reach the AyChess engine. Try again.'); }
    finally { setAiModelBusy(false); }
  };
  const resetApiKey = async (provider: string) => {
    if (aiModelBusy) return;
    setAiModelBusy(true);
    setAiModelError('');
    try {
      const response = await fetch('/api/settings/ai-model/api/reset', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ provider }) });
      let data: (Partial<AiModelStatus> & { detail?: string }) | null = null;
      try { data = await response.json(); } catch { /* keep default error */ }
      if (!response.ok) { setAiModelError((data && data.detail) || 'Could not reset the API key. Try again.'); return; }
      setApiKeyDraft('');
      setAiModelStatus(data as AiModelStatus);
    } catch { setAiModelError('Could not reach the AyChess engine. Try again.'); }
    finally { setAiModelBusy(false); }
  };
  const selectApiProvider = async (provider: string) => {
    if (aiModelBusy || !provider) return;
    setAiModelBusy(true);
    setAiModelError('');
    try {
      const response = await fetch('/api/settings/ai-model/api/select', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ provider }) });
      let data: (Partial<AiModelStatus> & { detail?: string }) | null = null;
      try { data = await response.json(); } catch { /* keep default error */ }
      if (!response.ok) { setAiModelError((data && data.detail) || 'Could not select that AI provider.'); return; }
      setAiModelStatus(data as AiModelStatus);
    } catch { setAiModelError('Could not reach the AyChess engine. Try again.'); }
    finally { setAiModelBusy(false); }
  };
  const saveApiModel = async (provider: string, model: string) => {
    if (aiModelBusy || !provider || !model) return;
    setAiModelBusy(true);
    setAiModelError('');
    try {
      const response = await fetch('/api/settings/ai-model/api/model', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ provider, model }) });
      let data: (Partial<AiModelStatus> & { detail?: string }) | null = null;
      try { data = await response.json(); } catch { /* keep default error */ }
      if (!response.ok) { setAiModelError((data && data.detail) || 'Could not save the AI model.'); return; }
      setAiModelStatus(data as AiModelStatus);
    } catch { setAiModelError('Could not reach the AyChess engine. Try again.'); }
    finally { setAiModelBusy(false); }
  };
  useEffect(() => {
    if (view !== 'settings' || !activeApiProvider) {
      setApiModelList([]);
      setApiModelChoice('');
      setApiModelSearch('');
      setApiModelsError('');
      return;
    }
    let cancelled = false;
    const run = async () => {
      setApiModelsLoading(true);
      setApiModelsError('');
      try {
        const response = await fetch(`/api/settings/ai-model/api/models?provider=${encodeURIComponent(activeApiProvider)}`);
        let data: { models?: string[]; selected?: string; detail?: string } | null = null;
        try { data = await response.json(); } catch { /* keep default error */ }
        if (cancelled) return;
        if (!response.ok) {
          setApiModelList([]);
          setApiModelChoice('');
          setApiModelsError((data && data.detail) || 'Could not load the model list for this key.');
          return;
        }
        const models = data?.models || [];
        const saved = data?.selected || '';
        setApiModelList(models);
        if (saved && models.includes(saved)) setApiModelChoice(saved);
        else if (models.length > 0) { setApiModelChoice(models[0]); void saveApiModel(activeApiProvider, models[0]); }
        else setApiModelChoice('');
      } catch {
        if (!cancelled) { setApiModelList([]); setApiModelChoice(''); setApiModelsError('Could not reach the AyChess engine. Try again.'); }
      } finally {
        if (!cancelled) setApiModelsLoading(false);
      }
    };
    void run();
    return () => { cancelled = true; };
  }, [view, activeApiProvider, connectedApiKey]);
  useEffect(() => { if (view === 'settings') { void loadDbStatus(); void loadAiModelStatus(); } }, [view]);
  useEffect(() => {
    if (!apiModelMenuOpen) return;
    const handler = (event: MouseEvent) => {
      if (apiModelMenuRef.current && !apiModelMenuRef.current.contains(event.target as Node)) setApiModelMenuOpen(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [apiModelMenuOpen]);
  const connectLichess = async () => {
    const token = lichessTokenDraft.trim();
    if (!token || lichessConnecting) return;
    setLichessConnecting(true);
    setLichessError('');
    try {
      const response = await fetch('/api/settings/lichess/connect', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) });
      let data: { detail?: string; username?: string } | null = null;
      try { data = await response.json(); } catch { /* Keep the default error text. */ }
      if (!response.ok) { setLichessError((data && data.detail) || 'Could not connect to Lichess. Check the token and try again.'); return; }
      setLichessTokenDraft('');
      updateAppSetting('lichessUsername', data?.username || '');
      updateAppSetting('lichessConnected', true);
    } catch {
      setLichessError('Could not reach the AyChess engine. Try again.');
    } finally {
      setLichessConnecting(false);
    }
  };
  const resetLichess = async () => {
    if (lichessConnecting) return;
    setLichessConnecting(true);
    setLichessError('');
    try {
      const response = await fetch('/api/settings/lichess/reset', { method: 'POST' });
      if (!response.ok) { setLichessError('Could not reset the Lichess token. Try again.'); return; }
      setLichessTokenDraft('');
      updateAppSetting('lichessUsername', '');
      updateAppSetting('lichessConnected', false);
    } catch {
      setLichessError('Could not reach the AyChess engine. Try again.');
    } finally {
      setLichessConnecting(false);
    }
  };
  const [mode, setMode] = useState<'computer' | 'local' | 'online'>('computer');
  // Play Online (Lichess Board API) state.
  const [onlineRated, setOnlineRated] = useState(false);
  const [onlineColor, setOnlineColor] = useState<'white' | 'black' | 'random'>('random');
  const [onlineRatingMin, setOnlineRatingMin] = useState('');
  const [onlineRatingMax, setOnlineRatingMax] = useState('');
  const [onlineSeeking, setOnlineSeeking] = useState(false);
  const [onlineStarting, setOnlineStarting] = useState(false);
  const [onlineError, setOnlineError] = useState('');
  const [onlineGame, setOnlineGame] = useState<OnlineGame | null>(null);
  const [onlinePendingMove, setOnlinePendingMove] = useState(false);
  const [onlineActionError, setOnlineActionError] = useState('');
  const [onlineSeekLabel, setOnlineSeekLabel] = useState('');
  const [onlineMatched, setOnlineMatched] = useState(false);
  const [onlineAccount, setOnlineAccount] = useState<OnlineAccount | null>(null);
  const [onlineAccountLoading, setOnlineAccountLoading] = useState(false);
  const [onlineAccountError, setOnlineAccountError] = useState('');
  const [onlineRecentGames, setOnlineRecentGames] = useState<AccountGame[]>([]);
  const [onlineRecentLoading, setOnlineRecentLoading] = useState(false);
  const [onlineRecentRefreshing, setOnlineRecentRefreshing] = useState(false);
  const [onlineRecentError, setOnlineRecentError] = useState('');
  const onlineSeqRef = useRef(-1);
  const onlineAppliedMovesRef = useRef('');
  const onlineSendingRef = useRef(false);
  const onlineGameRef = useRef<OnlineGame | null>(null);
  const [playerColor, setPlayerColor] = useState<PieceColor>('white');
  const [engineElo, setEngineElo] = useState(1600);
  const [computerThinking, setComputerThinking] = useState(false);
  const [computerError, setComputerError] = useState<string | null>(null);
  const [computerAttempt, setComputerAttempt] = useState(0);
  const undoLockRef = useRef(false);
  const [controlId, setControlId] = useState(defaultControl.id);
  const [customMinutes, setCustomMinutes] = useState(10);
  const [customSeconds, setCustomSeconds] = useState(0);
  const [customIncrement, setCustomIncrement] = useState(0);
  const customControl = useMemo<ClockControl>(() => ({
    id: 'custom', group: 'Custom',
    label: `${customMinutes}:${String(customSeconds).padStart(2, '0')} + ${customIncrement}`,
    baseMs: Math.max(seconds(1), seconds(customMinutes * 60 + customSeconds)), incrementMs: seconds(customIncrement),
  }), [customMinutes, customSeconds, customIncrement]);
  const timeControl = controlId === 'custom' ? customControl : (clockPresets.find(control => control.id === controlId) || defaultControl);
  // Play Online helpers and state sync.
  const onlineControl = controlId === 'custom' ? customControl : (clockPresets.find(control => control.id === controlId) || defaultControl);
  const onlineIsDailySetup = onlineControl.perMove === true;
  const onlineIsDailyGame = mode === 'online' && onlineGame !== null && (onlineGame.speed === 'correspondence' || (onlineGame.state.wtime === null && onlineGame.state.btime === null));
  const resetOnlineState = () => {
    onlineGameRef.current = null;
    onlineAppliedMovesRef.current = '';
    onlineSendingRef.current = false;
    onlineSeqRef.current = -1;
    setOnlineGame(null);
    setOnlineSeeking(false);
    setOnlineMatched(false);
    setOnlineStarting(false);
    setOnlinePendingMove(false);
    setOnlineError('');
    setOnlineActionError('');
    setOnlineSeekLabel('');
  };
  const leaveOnline = async (resign: boolean) => {
    try { await fetch(`/api/online/leave?resign=${resign ? 'true' : 'false'}`, { method: 'POST' }); } catch { /* Leaving is best effort. */ }
  };
  const cancelOnlineSeek = async () => {
    try { await fetch('/api/online/seek/cancel', { method: 'POST' }); } catch { /* Ignore network errors. */ }
    resetOnlineState();
  };
  const onlineSeekSummary = `${onlineRated ? 'Rated' : 'Casual'} · ${onlineIsDailySetup ? onlineControl.label : `${onlineControl.baseMs / 60000} + ${onlineControl.incrementMs / 1000}`} · ${onlineColor === 'random' ? 'Random color' : onlineColor === 'white' ? 'White' : 'Black'}`;
  const startOnlineSeek = async () => {
    if (onlineStarting || onlineSeeking) return;
    if (!settings.lichessConnected) { setOnlineError('Connect your Lichess account in Settings → Lichess API to play online.'); return; }
    setOnlineError('');
    setOnlineActionError('');
    let ratingRange = '';
    const minText = onlineRatingMin.trim();
    const maxText = onlineRatingMax.trim();
    if (minText || maxText) {
      const low = Number(minText);
      const high = Number(maxText);
      if (!minText || !maxText || !Number.isFinite(low) || !Number.isFinite(high) || low < 600 || high > 3500 || low > high) {
        setOnlineError('Enter both rating limits between 600 and 3500, with the lower number first.');
        return;
      }
      ratingRange = `${Math.round(low)}-${Math.round(high)}`;
    }
    let timePayload: { time?: number; increment?: number; days?: number };
    if (onlineIsDailySetup) {
      const days = onlineControl.id === 'daily-1' ? 1 : onlineControl.id === 'daily-7' ? 7 : 3;
      timePayload = { days };
    } else {
      const timeMinutes = Math.round((onlineControl.baseMs / 60000) * 100) / 100;
      const increment = Math.round(onlineControl.incrementMs / 1000);
      if (timeMinutes <= 0 && increment <= 0) { setOnlineError('Choose a time control with time or increment.'); return; }
      if (timeMinutes < 8 || timeMinutes * 60 + 40 * increment < 480) {
        setOnlineError('Lichess Board API needs Rapid or slower time controls: 8 minutes or more, about 8+0 and up. Bullet and Blitz are not allowed for third-party apps.');
        return;
      }
      timePayload = { time: timeMinutes, increment };
    }
    setOnlineStarting(true);
    try {
      const response = await fetch('/api/online/seek', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ rated: onlineRated, color: onlineColor, variant: 'standard', ratingRange, ...timePayload }),
      });
      let data: { detail?: string } | null = null;
      try { data = await response.json(); } catch { /* Keep the default error text. */ }
      if (!response.ok) { setOnlineError((data && data.detail) || 'Could not start the search. Try again.'); return; }
      onlineSeqRef.current = -1;
      setOnlineGame(null); onlineGameRef.current = null;
      onlineAppliedMovesRef.current = '';
      setOnlineSeekLabel(onlineSeekSummary);
      setOnlineMatched(false);
      setOnlineSeeking(true);
    } catch {
      setOnlineError('Could not reach the AyChess engine. Try again.');
    } finally {
      setOnlineStarting(false);
    }
  };
  const applyOnlineSnapshot = useCallback((snapshot: OnlineSnapshot | null) => {
    if (!snapshot) return;
    setOnlineError(snapshot.error || '');
    setOnlineSeeking(Boolean(snapshot.seeking));
    setOnlineMatched(Boolean(snapshot.matched));
    const incoming = snapshot.game;
    if (!incoming) {
      if (onlineGameRef.current) {
        onlineGameRef.current = null;
        onlineAppliedMovesRef.current = '';
        setOnlineGame(null);
      }
      return;
    }
    const previous = onlineGameRef.current;
    const isNewGame = !previous || previous.id !== incoming.id;
    onlineGameRef.current = incoming;
    setOnlineGame(incoming);
    const serverMoves = incoming.state.moves ? incoming.state.moves.split(' ').filter(Boolean) : [];
    if (isNewGame) {
      setOnlineSeeking(false);
      setOnlineMatched(false);
      setOnlineActionError('');
      setOnlinePendingMove(false);
      onlineSendingRef.current = false;
      setMode('online');
      setOrientation(incoming.color);
      setPostGameSnapshot(null);
      setPgnReview(emptyReview());
      setResultDialogDismissed(false);
      setFlaggedColor(null); setResignedColor(null); setComputerThinking(false);
      const whiteMs = incoming.state.wtime ?? incoming.clock?.initial ?? 0;
      const blackMs = incoming.state.btime ?? incoming.clock?.initial ?? 0;
      const fresh: Clocks = { white: whiteMs, black: blackMs };
      clocksRef.current = fresh; setClocks(fresh); clockSnapshotsRef.current = [fresh];
      moveCountRef.current = 0;
      loadMoves(incoming.initialFen && incoming.initialFen !== 'startpos' ? incoming.initialFen : null, serverMoves);
      onlineAppliedMovesRef.current = serverMoves.join(' ');
      setPlayStarted(true);
      setSetupStage('options');
      return;
    }
    if (typeof incoming.state.wtime === 'number' && typeof incoming.state.btime === 'number') {
      const nextClocks: Clocks = { white: incoming.state.wtime, black: incoming.state.btime };
      clocksRef.current = nextClocks;
      setClocks(nextClocks);
    }
    const joined = serverMoves.join(' ');
    if (joined !== onlineAppliedMovesRef.current) {
      onlineAppliedMovesRef.current = joined;
      onlineSendingRef.current = false;
      setOnlinePendingMove(false);
      loadMoves(incoming.initialFen && incoming.initialFen !== 'startpos' ? incoming.initialFen : null, serverMoves);
    }
    if (ONLINE_TERMINAL.has(incoming.state.status)) {
      setOnlineSeeking(false);
      setOnlinePendingMove(false);
      onlineSendingRef.current = false;
    }
  }, [loadMoves]);
  const sendOnlineAction = async (action: string) => {
    const game = onlineGameRef.current;
    if (!game) return;
    setOnlineActionError('');
    try {
      const response = await fetch(`/api/online/game/${encodeURIComponent(game.id)}/action`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action }),
      });
      let data: { detail?: string } | null = null;
      try { data = await response.json(); } catch { /* Keep the default error text. */ }
      if (!response.ok) setOnlineActionError((data && data.detail) || 'Lichess could not do that action.');
    } catch {
      setOnlineActionError('Could not reach the AyChess engine. Try again.');
    }
  };
  const [clocks, setClocks] = useState<Clocks>(() => initialClocks(defaultControl.baseMs));
  const clocksRef = useRef<Clocks>(initialClocks(defaultControl.baseMs));
  const clockSnapshotsRef = useRef<Clocks[]>([initialClocks(defaultControl.baseMs)]);
  const moveCountRef = useRef(0);
  const [flaggedColor, setFlaggedColor] = useState<PieceColor | null>(null);
  const [resignedColor, setResignedColor] = useState<PieceColor | null>(null);
  const reviewRunsRef = useRef<Record<ReviewSource, number>>({ pgn: 0, account: 0 });
  const reviewAbortRefs = useRef<Record<ReviewSource, AbortController | null>>({ pgn: null, account: null });
  const reviewRequestIdsRef = useRef<Record<ReviewSource, string | null>>({ pgn: null, account: null });
  const reviewMoveStripRef = useRef<HTMLDivElement | null>(null);
  const cancelReview = useCallback((source: ReviewSource) => {
    const previousId = reviewRequestIdsRef.current[source];
    reviewAbortRefs.current[source]?.abort();
    if (previousId) void stopReview(previousId);
    reviewAbortRefs.current[source] = null;
    reviewRequestIdsRef.current[source] = null;
    reviewRunsRef.current[source] += 1;
  }, [stopReview]);
  const stopActiveAnalysis = useCallback((source: ReviewSource) => {
    // Stop the running review or position search at once and clear the progress.
    // No result page opens after a stop.
    cancelReview(source);
    if (source === 'pgn') { stopAnalysis(); postGameAnalysisRef.current = false; }
    setReview(source, { progress: null, error: '', notice: '' });
  }, [cancelReview, setReview, stopAnalysis]);
  const { position, turn, moveHistory, selectedSquare, legalMoves, lastMove, isGameOver, result } = gameState;
  // The live side to move (always the real current position, not a preview position).
  const liveTurn: PieceColor = currentFEN.split(' ')[1] === 'b' ? 'black' : 'white';
  const onlineFinished = mode === 'online' && onlineGame !== null && ONLINE_TERMINAL.has(onlineGame.state.status);
  const gameFinished = (mode === 'online' ? onlineFinished : isGameOver) || flaggedColor !== null || resignedColor !== null;
  const clockTimed = mode === 'online' ? Boolean(onlineGame) && !onlineIsDailyGame : timeControl.timed !== false;
  const soundMoveCountRef = useRef(moveHistory.length);
  const soundGameFinishedRef = useRef(gameFinished);
  // Going back to an ended board from the summary reloads the PGN.  Mute the
  // live-play sounds for that short reload so no move or game-end sound plays.
  const soundSuppressedUntilRef = useRef(0);
  const finalResult = resignedColor ? (resignedColor === 'white' ? '0-1' : '1-0') : flaggedColor ? (flaggedColor === 'white' ? '0-1' : '1-0') : result;

  const startNewGame = useCallback((control: ClockControl = timeControl) => {
    prepareGameAudio();
    setComputerError(null);
    setPostGameSnapshot(null);
    setPgnReview(emptyReview());
    setResultDialogDismissed(false);
    postGameAnalysisRef.current = false;
    const freshClocks = initialClocks(control.baseMs);
    undoLockRef.current = false;
    moveCountRef.current = 0;
    clockSnapshotsRef.current = [freshClocks];
    clocksRef.current = freshClocks;
    setClocks(freshClocks);
    setFlaggedColor(null);
    setResignedColor(null);
    setComputerThinking(false);
    resetGame();
    setPlayStarted(true);
  }, [resetGame, timeControl]);

  const requestGameExit = (action: () => void, message = 'Leaving now will end this match and discard its move history.') => {
    if (view === 'play' && playStarted && !gameFinished) setPendingGameExit({ message, action });
    else action();
  };

  const confirmGameExit = () => {
    const action = pendingGameExit?.action;
    setPendingGameExit(null);
    if (!action) return;
    if (mode === 'online') {
      void leaveOnline(true);
      resetOnlineState();
    }
    const freshClocks = initialClocks(timeControl.baseMs);
    resetGame();
    setComputerError(null); setPostGameSnapshot(null); setResultDialogDismissed(false);
    setFlaggedColor(null); setResignedColor(null); setComputerThinking(false);
    undoLockRef.current = false; moveCountRef.current = 0;
    clockSnapshotsRef.current = [freshClocks]; clocksRef.current = freshClocks; setClocks(freshClocks);
    setPlayStarted(false);
    action();
  };

  const openNewGameSettings = () => {
    if (mode === 'online') {
      if (onlineGame) void leaveOnline(false);
      resetOnlineState();
    }
    setView('play');
    setPlayStarted(false);
    // Start the new-game flow at mode selection so the player can switch
    // between Computer and Two Person before configuring the next match.
    setSetupStage('mode');
    setPostGameSnapshot(null);
    setResultDialogDismissed(false);
  };

  const runGameReview = async (gamePgn: string, depth = analysisDepth, source: ReviewSource = 'pgn', fallbackHeaders: Record<string, string> | null = null) => {
    prepareGameAudio();
    const origin: ReviewOrigin = source === 'account' ? 'account' : (postGameAnalysisRef.current ? 'play' : 'pgn');
    setReview(source, { analyzedDepth: depth });
    if (!isConnected) { setReview(source, { error: 'Stockfish is not connected. Start AyChess again and check that the engine is ready.' }); return; }
    cancelReview(source);
    // Ask the backend to cancel the old engine work, then abort its stream.
    // The run id prevents an old response from changing the new review.
    const runId = reviewRunsRef.current[source];
    const controller = new AbortController();
    reviewAbortRefs.current[source] = controller;
    const reviewId = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `review-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    reviewRequestIdsRef.current[source] = reviewId;
    const parsed = new Chess();
    try { parsed.loadPgn(gamePgn); } catch { /* the backend returns the detailed PGN error */ }
    const allMoves = parsed.history({ verbose: true });
    const expectedPlies = allMoves.length;
    setReview(source, {
      isGameReview: true, totalPlies: expectedPlies, integrity: null, counts: null, items: [], headers: fallbackHeaders,
      origin, phases: null,
      filter: { color: null, label: null },
      progress: { current: 0, total: expectedPlies + 1, moveCurrent: 0, moveTotal: expectedPlies, kind: 'game', phase: 'analysing' },
      error: '', notice: '', mode: false, index: 0, accuracy: { white: null, black: null },
      retryMode: false, showCoachDetail: false, showBestMove: false,
    });
    try {
      const final = await reviewGame(gamePgn, depth, (event) => {
        if (reviewRunsRef.current[source] !== runId) return;
        if (event.type === 'start') {
          setReview(source, {
            totalPlies: Number(event.totalPlies ?? expectedPlies),
            progress: { current: 0, total: Number(event.totalPositions ?? expectedPlies + 1), moveCurrent: 0, moveTotal: Number(event.totalPlies ?? expectedPlies), kind: 'game', phase: 'analysing' },
          });
        } else if (event.type === 'progress') {
          setReview(source, {
            progress: {
              current: Number(event.position ?? 0),
              total: Number(event.totalPositions ?? expectedPlies + 1),
              moveCurrent: Number(event.moveCurrent ?? 0),
              moveTotal: Number(event.moveTotal ?? expectedPlies),
              kind: 'game',
              phase: event.phase === 'verifying' ? 'verifying' : 'analysing',
            },
          });
        }
      }, controller.signal, reviewId);
      if (reviewRunsRef.current[source] !== runId || !final) return;
      const finalItems = (final.items as ReviewRecord[] | undefined) || [];
      const accuracy = (final.accuracy || {}) as { white?: number | null; black?: number | null; phases?: PhaseAccuracy | null };
      const integrity = final.integrity as ReviewIntegrity | undefined;
      if (reviewRunsRef.current[source] === runId) reviewRequestIdsRef.current[source] = null;
      setReview(source, {
        headers: { ...(fallbackHeaders || {}), ...((final.headers as Record<string, string> | undefined) || {}) },
        items: finalItems,
        counts: (final.counts as ReviewCounts | undefined) || null,
        totalPlies: Number(final.totalPlies ?? expectedPlies),
        accuracy: { white: accuracy.white ?? null, black: accuracy.black ?? null },
        phases: accuracy.phases ?? null,
        integrity: integrity || null,
        progress: null,
        ...(integrity && !integrity.valid
          ? { error: `Analysis incomplete: ${integrity.unclassifiedPlies.length} move(s) could not be classified. Click Retry failed moves to try again.` }
          : integrity?.provisionalPlies?.length
            ? { notice: `${integrity.provisionalPlies.length} label(s) are provisional because deeper verification did not finish. Click Retry failed moves to try again.` }
            : {}),
      });
      // The finished game analysis opens on its own page, separate from PGN/FEN and Search Account.
      if (reviewRunsRef.current[source] === runId && analysisTabRef.current === source) {
        const currentView = viewRef.current;
        if (currentView === 'analysis') {
          playGameSound('complete');
          setView(current => current === 'analysis' ? 'summary' : current);
        } else if (currentView === 'play' && postGameAnalysisRef.current) {
          // Game Analysis started from the ended game on the Play screen.
          postGameAnalysisRef.current = false;
          playGameSound('complete');
          setView(current => current === 'play' ? 'summary' : current);
        }
      }
    } catch (error) {
      if (reviewRunsRef.current[source] !== runId) return;
      if (reviewRunsRef.current[source] === runId) reviewRequestIdsRef.current[source] = null;
      postGameAnalysisRef.current = false;
      setReview(source, { progress: null });
      if (error instanceof DOMException && error.name === 'AbortError') return;
      setReview(source, { error: error instanceof Error ? error.message : 'Could not read this PGN.' });
    }
  };

  const importAnalysis = () => {
    const source = analysisText.trim();
    if (!source) return;
    const appearsFen = /^[rnbqkpRNBQKP1-8/]+\s+[wb]\s/.test(source);
    // Pressing Game Analysis always analyses the current input. Cancel any
    // running review first so the old stream can never block or overwrite it.
    cancelReview('pgn');
    setMode('local');
    setReviewSource('pgn');
    setReview('pgn', {
      totalPlies: null, integrity: null, counts: null, notice: '', error: '', items: [],
      filter: { color: null, label: null },
      progress: null, mode: false, index: 0, retryMode: false, showCoachDetail: false, showBestMove: false,
    });
    const loaded = appearsFen ? loadFen(source) : loadPgn(source);
    if (!loaded) { setReview('pgn', { progress: null, error: appearsFen ? 'That FEN is not valid. Check the six FEN fields and try again.' : 'That PGN could not be read. Check the move notation and try again.' }); return; }
    if (appearsFen) void runPositionAnalysis(source, analysisDepth); else void runGameReview(source, analysisDepth, 'pgn');
  };

  const analyseAccountGame = (game: AccountGame, depth = analysisDepth, avatars?: { white: string | null; black: string | null } | null, platform?: 'chess.com' | 'lichess' | null) => {
    const source = game.pgn.trim();
    if (!source) { setReview('account', { error: 'This game has no moves to analyse.' }); return; }
    cancelReview('account');
    setMode('local');
    setOrientation('white');
    setReviewSource('account');
    setReview('account', {
      gameId: game.id, totalPlies: null, integrity: null, counts: null, notice: '', error: '', items: [],
      avatars: avatars ?? null, platform: platform ?? null,
      progress: null, mode: false, index: 0, retryMode: false, showCoachDetail: false, showBestMove: false,
    });
    void runGameReview(source, depth, 'account', { White: game.white.name, Black: game.black.name, ...(game.white.rating ? { WhiteElo: String(game.white.rating) } : {}), ...(game.black.rating ? { BlackElo: String(game.black.rating) } : {}) });
  };

  const runPositionAnalysis = async (fen: string, depth = analysisDepth) => {
    cancelReview('pgn');
    const runId = reviewRunsRef.current.pgn;
    setReview('pgn', {
      integrity: null, counts: null, notice: '', analyzedDepth: depth, isGameReview: false,
      filter: { color: null, label: null },
      accuracy: { white: null, black: null }, mode: false, index: 0, totalPlies: movesFromFen(fen),
      error: '', items: [], progress: { current: 1, total: 1, moveCurrent: 0, moveTotal: 0, kind: 'position' },
    });
    const result = await analyse(fen, { depth });
    if (reviewRunsRef.current.pgn !== runId) return;
    if (!result) setReview('pgn', { progress: null, error: 'Stockfish could not analyse this position.' });
    else setReview('pgn', { progress: null, items: [{ fen, san: 'Position', ply: 0, evaluation: result.evaluationMate !== null ? `Mate ${result.evaluationMate}` : ((result.evaluationCp ?? 0) / 100).toFixed(2), whiteEval: result.evaluationCp === null ? null : result.evaluationCp * (result.sideToMove === 'white' ? 1 : -1) }] });
  };

  const onlineBoardLocked = mode === 'online' && (!onlineGame || onlineFinished || onlineSeeking || onlinePendingMove || onlineGame.color !== turn);
  const handleSquareClick = useCallback((square: Square) => {
    if (previewIndex !== null || pendingPromotion || gameFinished || (mode === 'computer' && (turn !== playerColor || computerThinking)) || onlineBoardLocked) return;
    selectSquare(square);
  }, [previewIndex, pendingPromotion, gameFinished, mode, turn, playerColor, computerThinking, onlineBoardLocked, selectSquare]);

  const handleBoardDrop = useCallback((from: Square, to: Square) => {
    if (previewIndex !== null || pendingPromotion || gameFinished || (mode === 'computer' && (turn !== playerColor || computerThinking)) || onlineBoardLocked) return;
    dropMove(from, to);
  }, [previewIndex, pendingPromotion, gameFinished, mode, turn, playerColor, computerThinking, onlineBoardLocked, dropMove]);
  const canDragPieces = !gameFinished && previewIndex === null && !pendingPromotion && !(mode === 'computer' && (turn !== playerColor || computerThinking)) && !onlineBoardLocked;

  const [perspectiveMenuOpen, setPerspectiveMenuOpen] = useState(false);
  const [arrowsMenuOpen, setArrowsMenuOpen] = useState(false);
  const [arrowsSectionOpen, setArrowsSectionOpen] = useState(false);
  const [explanationSectionOpen, setExplanationSectionOpen] = useState(false);
  const [boardArrowsOn, setBoardArrowsOn] = useState(true);
  const [arrowLineCount, setArrowLineCount] = useState(1);
  const guidedState = reviewSource === 'account' ? accountReview : pgnReview;
  const summaryReview = guidedState;
  const performBack = () => {
    if (view === 'summary') {
      if (postGameSnapshot) {
        soundSuppressedUntilRef.current = performance.now() + 1000;
        loadPgn(postGameSnapshot.pgn);
        setOrientation(postGameSnapshot.orientation);
        setPostGameSnapshot(null);
        setReview('pgn', { mode: false, retryMode: false }); setView('play'); setPlayStarted(true);
        return;
      }
      // PGN/FEN is a separate input method. Do not keep the analysed game in its paste area.
      setAnalysisText('');
      setView('analysis'); setAnalysisTab(reviewSource);
      if (reviewSource === 'account') setAccountPage('game');
      return;
    }
    if (view === 'review') { setReview(reviewSource, { mode: false, retryMode: false }); setView('summary'); return; }
    if (view === 'analysis' && analysisTab === 'account' && accountPage === 'game') { setAccountPage('search'); return; }
    if (postGameSnapshot && (view === 'analysis' || guidedState.mode)) {
      soundSuppressedUntilRef.current = performance.now() + 1000;
      loadPgn(postGameSnapshot.pgn);
      setOrientation(postGameSnapshot.orientation);
      setPostGameSnapshot(null);
      setReview('pgn', { mode: false, retryMode: false }); setView('play'); setPlayStarted(true);
      return;
    }
    if (guidedState.mode) { setReview(reviewSource, { mode: false }); return; }
    if (view !== 'play') { setView('play'); setPlayStarted(false); setSetupStage('mode'); return; }
    if (!playStarted && setupStage === 'options') {
      if (mode === 'online' && (onlineSeeking || onlineStarting)) void cancelOnlineSeek();
      setSetupStage('mode');
      return;
    }
    if (playStarted) {
      if (mode === 'online') {
        if (onlineGame) void leaveOnline(false);
        resetOnlineState();
      }
      setPlayStarted(false);
      setSetupStage('mode');
    }
  };
  const handleBack = () => requestGameExit(performBack);
  const backDisabled = view === 'play' && !playStarted && setupStage === 'mode' && !guidedState.mode;
  const jumpToReview = (index: number) => {
    const state = reviewSource === 'account' ? accountReview : pgnReview;
    const next = Math.max(0, Math.min(state.items.length - 1, index));
    if (next !== state.index) {
      const nextItem = state.items[next];
      prepareGameAudio();
      playPreviewSanIfAny(nextItem && nextItem.ply > 0 ? nextItem.san : '');
    }
    setReview(reviewSource, { index: next, showCoachDetail: false, showBestMove: false, retryMode: false });
    if (state.items[next]) loadFen(state.items[next].fen);
  };
  // Moves the review can step through: every move, or only the moves that match the summary filter.
  const reviewFilterActive = guidedState.filter.color !== null || guidedState.filter.label !== null;
  const reviewNavIndexes = reviewFilterActive
    ? guidedState.items.map((item, index) => (matchesReviewFilter(item, guidedState.filter) ? index : -1)).filter(index => index >= 0)
    : guidedState.items.map((_, index) => index);
  const stepReview = (direction: 1 | -1) => {
    const list = reviewNavIndexes;
    const current = guidedState.index;
    const next = direction > 0
      ? list.find(index => index > current)
      : [...list].reverse().find(index => index < current);
    if (next !== undefined) jumpToReview(next);
  };
  const activeReview = guidedState.items[guidedState.index];
  const reviewBookItems = guidedState.items.filter(item => item.ply > 0 && item.label === 'Book');
  const reviewOpeningFen = (reviewBookItems.length ? reviewBookItems[reviewBookItems.length - 1] : guidedState.items[0])?.fen ?? '';
  const reviewOpeningMoves = guidedState.items.slice(1).map(item => item.uci || '').filter(Boolean);
  const reviewGameKey = `${guidedState.items.length}-${guidedState.items[1]?.fen ?? ''}-${guidedState.items[guidedState.items.length - 1]?.fen ?? ''}`;
  // Board orientation follows the top-bar Flip board button only. Coach
  // perspective changes arrows and text, never the board orientation.
  const displayedReviewPerspective: PieceColor = orientation;
  // Highlight the move that led to the shown review position. The review board
  // is loaded from a FEN, so chess.js history is empty and cannot supply it.
  const reviewLastMove = activeReview?.uci
    ? { from: activeReview.uci.slice(0, 2) as Square, to: activeReview.uci.slice(2, 4) as Square }
    : null;
  // Best-move (green) and threat (red) arrows for the chosen coach perspective.
  const reviewSideToMove: PieceColor = activeReview?.fen.split(' ')[1] === 'b' ? 'black' : 'white';
  // null = "to move" perspective: the picked side is the side to move on each position.
  const reviewPerspectiveSide: PieceColor | null = guidedState.perspectiveMode === 'both' ? null : guidedState.perspectiveMode;
  const reviewBoardArrows: BoardArrow[] = (() => {
    if (!boardArrowsOn || !activeReview || !guidedState.mode) return [];
    const toArrow = (uci?: string | null): { from: Square; to: Square } | null => {
      if (!uci || uci.length < 4) return null;
      return { from: uci.slice(0, 2) as Square, to: uci.slice(2, 4) as Square };
    };
    const arrowsOut: BoardArrow[] = [];
    const lines = activeReview.bestLines || [];
    // Arrows belong to one side only and show only on that side's turn.
    // White picked: White turns only. Black picked: Black turns only.
    // To move ("both"): P is the side whose turn it is on this position.
    const arrowSide: PieceColor = reviewPerspectiveSide ?? reviewSideToMove;
    if (reviewSideToMove !== arrowSide) return arrowsOut;
    const shades: BoardArrow['color'][] = ['green1', 'green2', 'green3'];
    lines.slice(0, arrowLineCount).forEach((line, index) => {
      const move = toArrow(line.uci);
      if (move) arrowsOut.push({ ...move, color: shades[index] || 'green3' });
    });
    const threat = toArrow(activeReview.threat?.uci);
    if (threat) arrowsOut.push({ ...threat, color: 'red' });
    return arrowsOut;
  })();
  const reviewWhitePercent = Math.max(0, Math.min(100, (activeReview?.whiteExpectedScore ?? 0.5) * 100));
  const reviewTopPct = displayedReviewPerspective === 'white' ? 100 - reviewWhitePercent : reviewWhitePercent;
  useEffect(() => {
    if (view !== 'review' || !guidedState.mode || !activeReview) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && perspectiveMenuOpen) setPerspectiveMenuOpen(false);
      if (event.key === 'Escape' && arrowsMenuOpen) { setArrowsMenuOpen(false); setArrowsSectionOpen(false); setExplanationSectionOpen(false); }
      // Press G to get the AI explanation for the current move.
      if ((event.key === 'g' || event.key === 'G') && !event.ctrlKey && !event.metaKey && !event.altKey) {
        const target = event.target as HTMLElement | null;
        const typing = !!target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable);
        if (!typing && settings.explanationMode === 'ai' && !aiExplanationLoading && activeReview.ply > 0) {
          event.preventDefault();
          setAiExplanationTrigger(value => value + 1);
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [view, guidedState.mode, activeReview, perspectiveMenuOpen, arrowsMenuOpen, settings.explanationMode, aiExplanationLoading]);
  // Keep the highlighted move visible in the move list box while stepping through the review.
  useEffect(() => {
    if (view !== 'review' || !guidedState.mode) return;
    const strip = reviewMoveStripRef.current;
    if (!strip) return;
    const scroller = strip.closest('.review-move-section') as HTMLElement | null;
    if (!scroller) return;
    const active = strip.querySelector<HTMLElement>('button.active');
    if (!active) {
      if (guidedState.index === 0) scroller.scrollTop = 0;
      return;
    }
    const view_ = scroller.getBoundingClientRect();
    const row = active.getBoundingClientRect();
    const pad = 8;
    if (row.top < view_.top + pad) {
      scroller.scrollTop -= view_.top + pad - row.top;
    } else if (row.bottom > view_.bottom - pad) {
      scroller.scrollTop += row.bottom - (view_.bottom - pad);
    }
  }, [view, guidedState.mode, guidedState.index, guidedState.items, reviewSource]);
  // Arrow keys step through the game review (PGN/FEN and Search Account).
  useEffect(() => {
    if (view !== 'review' || !guidedState.mode || !activeReview) return;
    return onArrowKey(direction => stepReview(direction));
  }, [view, guidedState.mode, guidedState.index, guidedState.items, guidedState.filter, activeReview, reviewSource]);
  // Arrow keys step through the analysed PGN/FEN move list on the analysis page.
  useEffect(() => {
    if (view !== 'analysis' || analysisTab !== 'pgn' || pgnReview.mode || pgnReview.isGameReview || pgnReview.items.length === 0) return;
    return onArrowKey(direction => {
      const items = pgnReview.items.filter(item => item.ply > 0 && (!pgnReview.filter.color || (item.side || (item.ply % 2 === 1 ? 'white' : 'black')) === pgnReview.filter.color) && (!pgnReview.filter.label || item.label === pgnReview.filter.label));
      if (!items.length) return;
      const index = items.findIndex(item => item.fen === currentFEN);
      const nextIndex = index < 0 ? (direction > 0 ? 0 : items.length - 1) : index + direction;
      if (nextIndex < 0 || nextIndex >= items.length) return;
      const item = items[nextIndex];
      prepareGameAudio();
      playPreviewSanIfAny(item.san);
      loadFen(item.fen);
    });
  }, [view, analysisTab, pgnReview.mode, pgnReview.isGameReview, pgnReview.items, pgnReview.filter, currentFEN, loadFen]);

  // Computer turn: one Stockfish search per live position, tagged with the
  // authoritative game revision and FEN it was requested for. Any move, undo,
  // reset or exit changes that revision, so a late response can never be
  // applied to a different position. Failed searches surface a Retry action.
  useEffect(() => {
    if (view !== 'play' || !playStarted || pendingGameExit || mode !== 'computer' || turn === playerColor || gameFinished) return;
    if (!isConnected) {
      setComputerThinking(false);
      setComputerError('Stockfish is not connected. Start AyChess again, then press Retry Stockfish.');
      return;
    }
    const fen = currentFEN;
    const revision = getLiveRevision();
    let active = true;
    setComputerThinking(true);
    setComputerError(null);
    const timer = window.setTimeout(async () => {
      const analysis = await analyse(fen, { depth: 15, elo: engineElo });
      if (!active || getLiveRevision() !== revision || getLiveFen() !== fen) return;
      if (!analysis?.bestMove) {
        setComputerThinking(false);
        setComputerError('Stockfish could not calculate a move for this position.');
        return;
      }
      const applied = playUciMove(analysis.bestMove);
      if (!applied) {
        setComputerThinking(false);
        setComputerError('Stockfish returned a move that is not legal in this position.');
        return;
      }
      setComputerThinking(false);
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
      setComputerThinking(false);
    };
  }, [view, playStarted, pendingGameExit, mode, turn, playerColor, gameFinished, isConnected, currentFEN, engineElo, computerAttempt, analyse, playUciMove, getLiveFen, getLiveRevision]);

  // Use the clock of the live side to move; pause automatically after checkmate,
  // flag fall, while a dialog is open, or while viewing an earlier position.
  useEffect(() => {
    if (view !== 'play' || !playStarted || gameFinished || pendingGameExit || !clockTimed || previewIndex !== null) return;
    let lastTick = performance.now();
    const timer = window.setInterval(() => {
      const now = performance.now();
      const elapsed = now - lastTick;
      lastTick = now;
      const next = { ...clocksRef.current, [liveTurn]: Math.max(0, clocksRef.current[liveTurn] - elapsed) };
      clocksRef.current = next;
      setClocks(next);
      if (next[liveTurn] === 0 && mode !== 'online') setFlaggedColor(liveTurn);
    }, 100);
    return () => window.clearInterval(timer);
  }, [liveTurn, gameFinished, clockTimed, mode, view, playStarted, pendingGameExit, previewIndex]);

  // Game audio is only emitted for moves in an active play session. PGN loading,
  // analysis, and the guided review never enter this live-play sound path.
  useEffect(() => {
    const livePlay = view === 'play' && playStarted;
    if (!livePlay) {
      soundMoveCountRef.current = moveHistory.length;
      soundGameFinishedRef.current = gameFinished;
      return;
    }
    if (performance.now() < soundSuppressedUntilRef.current) {
      soundMoveCountRef.current = moveHistory.length;
      soundGameFinishedRef.current = gameFinished;
      return;
    }

    const moveCountChanged = moveHistory.length !== soundMoveCountRef.current;
    const newMoveWasMade = moveHistory.length > soundMoveCountRef.current;
    const landedSan = moveHistory[moveHistory.length - 1]?.san || '';
    // Undo lowers the move count: it must stay silent, not play the previous move again.
    if (moveCountChanged && newMoveWasMade) playSanIfAny(landedSan);


    soundMoveCountRef.current = moveHistory.length;
    soundGameFinishedRef.current = gameFinished;
  }, [view, playStarted, moveHistory.length, currentFEN, gameFinished]);

  // Add increment after a move. Save clock snapshots so takebacks restore the previous clock state.
  useEffect(() => {
    if (mode === 'online') { moveCountRef.current = moveHistory.length; return; }
    const oldCount = moveCountRef.current;
    if (moveHistory.length > oldCount) {
      for (let index = oldCount; index < moveHistory.length; index += 1) {
        clockSnapshotsRef.current[index] = { ...clocksRef.current };
        const mover: PieceColor = index % 2 === 0 ? 'white' : 'black';
        const next = timeControl.perMove
          ? { ...clocksRef.current, [liveTurn]: timeControl.baseMs }
          : { ...clocksRef.current, [mover]: clocksRef.current[mover] + timeControl.incrementMs };
        clocksRef.current = next;
        setClocks(next);
      }
    } else if (moveHistory.length < oldCount) {
      const restored = clockSnapshotsRef.current[moveHistory.length] || initialClocks(timeControl.baseMs);
      clocksRef.current = { ...restored };
      setClocks({ ...restored });
      clockSnapshotsRef.current = clockSnapshotsRef.current.slice(0, moveHistory.length + 1);
    }
    moveCountRef.current = moveHistory.length;
  }, [moveHistory.length, timeControl.incrementMs, timeControl.baseMs, liveTurn, mode]);

  // Play Online: long-poll the backend for Lichess events.  The request waits
  // on the backend, so the next update arrives as soon as Lichess sends it.
  useEffect(() => {
    if (mode !== 'online' || view !== 'play') return;
    if (!onlineSeeking && !onlineMatched && !onlineStarting && !(playStarted && onlineGame && !onlineFinished)) return;
    let cancelled = false;
    const sleep = (ms: number) => new Promise(resolve => window.setTimeout(resolve, ms));
    const run = async () => {
      while (!cancelled) {
        try {
          const since = onlineSeqRef.current;
          const response = await fetch(`/api/online/session?since=${since}&timeout=20`, { cache: 'no-store' });
          if (cancelled) return;
          if (!response.ok) { await sleep(700); continue; }
          const data = await response.json();
          if (cancelled) return;
          const nextSeq = typeof data?.seq === 'number' ? data.seq : null;
          if (nextSeq !== null) {
            if (nextSeq === onlineSeqRef.current) continue;
            onlineSeqRef.current = nextSeq;
          }
          applyOnlineSnapshot(data?.state || null);
        } catch {
          await sleep(800);
        }
      }
    };
    void run();
    return () => { cancelled = true; };
  }, [mode, view, onlineSeeking, onlineMatched, onlineStarting, playStarted, onlineGame?.id, onlineGame?.state.status, onlineFinished, applyOnlineSnapshot]);

  // Play Online: load the connected Lichess profile (username and ratings) and
  // the recent games from the Lichess cloud history for the setup page.
  useEffect(() => {
    if (view !== 'play' || mode !== 'online' || setupStage !== 'options' || playStarted || !settings.lichessConnected) {
      if (!settings.lichessConnected) { setOnlineAccount(null); setOnlineRecentGames([]); setOnlineAccountError(''); setOnlineRecentError(''); }
      return;
    }
    let cancelled = false;
    const run = async () => {
      setOnlineAccount(null);
      setOnlineRecentGames([]);
      setOnlineAccountLoading(true);
      setOnlineRecentLoading(true);
      setOnlineAccountError('');
      setOnlineRecentError('');
      let name = '';
      try {
        const response = await fetch('/api/online/account', { cache: 'no-store' });
        const data = await response.json().catch(() => null) as (OnlineAccount & { detail?: string }) | null;
        if (cancelled) return;
        if (response.ok && data && data.username) {
          setOnlineAccount(data);
          name = data.username;
          if (data.username !== settings.lichessUsername) updateAppSetting('lichessUsername', data.username);
        } else {
          setOnlineAccount(null);
          setOnlineAccountError((data && data.detail) || 'Could not load your Lichess profile.');
        }
      } catch {
        if (!cancelled) setOnlineAccountError('Could not reach the AyChess engine. Try again.');
      } finally {
        if (!cancelled) setOnlineAccountLoading(false);
      }
      if (!name) {
        if (!cancelled) { setOnlineRecentGames([]); setOnlineRecentLoading(false); setOnlineRecentError('Connect your Lichess account in Settings → Lichess API to load your games.'); }
        return;
      }
      try {
        const params = new URLSearchParams({ platform: 'lichess', username: name, limit: '10' });
        const response = await fetch(`/api/accounts/games?${params.toString()}`, { cache: 'no-store' });
        const data = await response.json().catch(() => null) as { games?: AccountGame[]; detail?: string } | null;
        if (cancelled) return;
        if (!response.ok) { setOnlineRecentGames([]); setOnlineRecentError((data && data.detail) || 'Could not load your Lichess games.'); }
        else setOnlineRecentGames(Array.isArray(data?.games) ? data!.games : []);
      } catch {
        if (!cancelled) setOnlineRecentError('Could not reach the AyChess engine. Try again.');
      } finally {
        if (!cancelled) setOnlineRecentLoading(false);
      }
    };
    void run();
    return () => { cancelled = true; };
  }, [view, mode, setupStage, playStarted, settings.lichessConnected, settings.lichessUsername]);

  const refreshOnlineGames = async () => {
    if (onlineRecentRefreshing) return;
    const name = onlineAccount?.username || settings.lichessUsername;
    if (!name) return;
    setOnlineRecentRefreshing(true);
    setOnlineRecentError('');
    try {
      const params = new URLSearchParams({ platform: 'lichess', username: name, limit: '10', refresh: 'true', t: String(Date.now()) });
      const response = await fetch(`/api/accounts/games?${params.toString()}`, { cache: 'no-store' });
      const data = await response.json().catch(() => null) as { games?: AccountGame[]; detail?: string } | null;
      if (!response.ok) setOnlineRecentError((data && data.detail) || 'Could not refresh your Lichess games.');
      else setOnlineRecentGames(Array.isArray(data?.games) ? data!.games : []);
    } catch {
      setOnlineRecentError('Could not reach the AyChess engine. Try again.');
    } finally {
      setOnlineRecentRefreshing(false);
    }
  };

  // Play Online: send a move as soon as the player makes it on our board.
  // The move shows at once.  If Lichess rejects it, the board returns to the
  // last state from Lichess and the reason is shown.
  useEffect(() => {
    if (mode !== 'online' || !playStarted || !onlineGame || onlineFinished) return;
    const localMoves = moveHistory.map(move => `${move.from}${move.to}${move.promotion ? promotionUci[move.promotion] || '' : ''}`);
    const joined = localMoves.join(' ');
    if (joined === onlineAppliedMovesRef.current) return;
    const serverMoves = onlineAppliedMovesRef.current ? onlineAppliedMovesRef.current.split(' ') : [];
    const restore = () => {
      const latest = onlineAppliedMovesRef.current ? onlineAppliedMovesRef.current.split(' ') : [];
      loadMoves(onlineGame.initialFen && onlineGame.initialFen !== 'startpos' ? onlineGame.initialFen : null, latest);
    };
    const isOptimistic = localMoves.length === serverMoves.length + 1 && serverMoves.every((move, index) => localMoves[index] === move);
    if (!isOptimistic) { restore(); return; }
    const lastMover: PieceColor = localMoves.length % 2 === 1 ? 'white' : 'black';
    if (lastMover !== onlineGame.color) { restore(); return; }
    if (onlineSendingRef.current) return;
    onlineSendingRef.current = true;
    setOnlinePendingMove(true);
    setOnlineActionError('');
    const uci = localMoves[localMoves.length - 1];
    const gameId = onlineGame.id;
    void (async () => {
      try {
        const response = await fetch(`/api/online/game/${encodeURIComponent(gameId)}/move`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ uci }),
        });
        let data: { detail?: string } | null = null;
        try { data = await response.json(); } catch { /* Keep the default error text. */ }
        if (!response.ok) {
          setOnlineActionError((data && data.detail) || 'Lichess rejected that move.');
          onlineSendingRef.current = false;
          setOnlinePendingMove(false);
          restore();
        }
      } catch {
        setOnlineActionError('Could not send the move. Check your internet connection.');
        onlineSendingRef.current = false;
        setOnlinePendingMove(false);
        restore();
      }
    })();
  }, [mode, playStarted, onlineGame, onlineFinished, moveHistory, loadMoves]);

  // Leaving the play screen (or starting a new game) closes the online session.
  useEffect(() => {
    if (view === 'play' || view === 'summary' || view === 'review' || mode !== 'online') return;
    if (onlineGameRef.current || onlineSeeking || onlineStarting) {
      void leaveOnline(false);
      resetOnlineState();
    }
  }, [view, mode, onlineSeeking, onlineStarting]);

  const handleAnalyse = useCallback(() => { analyse(currentFEN); }, [analyse, currentFEN]);
  const copyFen = async () => { try { await navigator.clipboard.writeText(currentFEN); } catch { /* Clipboard may be unavailable in older WebView2 versions. */ } };
  const downloadPgn = () => {
    const file = new Blob([pgn || '[Event "AyChess game"]\n\n'], { type: 'application/x-chess-pgn' });
    const url = URL.createObjectURL(file);
    const link = document.createElement('a');
    link.href = url; link.download = 'aychess-game.pgn';
    document.body.appendChild(link); link.click(); link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  // Explicit control model for the three board-history buttons:
  //  - computer-active: Backward/Forward disabled; Undo is a real takeback of
  //    the player's last move plus Stockfish's reply, available only on the
  //    player's turn once a human/computer pair exists and never while the
  //    engine is calculating.
  //  - computer-review: completed game, read-only history browsing; Backward
  //    and Forward navigate the stored moves and Undo is disabled.
  //  - local: unchanged two-player behaviour.
  const controlMode: 'computer-active' | 'computer-review' | 'local' | 'online' = mode === 'online' ? 'online' : mode === 'computer' ? (gameFinished ? 'computer-review' : 'computer-active') : 'local';
  const moverAtPly = (index: number): PieceColor => (index % 2 === 0 ? 'white' : 'black');
  const computerCanUndo = controlMode === 'computer-active'
    && playStarted
    && !computerThinking
    && turn === playerColor
    && moveHistory.length >= 2
    && moverAtPly(moveHistory.length - 2) === playerColor
    && moverAtPly(moveHistory.length - 1) !== playerColor;
  const canGoBackward = controlMode === 'online' ? false : controlMode === 'computer-active' ? false : canPreviewBackward;
  const canGoForward = controlMode === 'online' ? false : controlMode === 'computer-active' ? false : canPreviewForward;
  const canUndoNow = controlMode === 'online' ? false : controlMode === 'local' ? (!gameFinished && moveHistory.length > 0) : controlMode === 'computer-active' && computerCanUndo;
  const undoTitle = controlMode === 'online'
    ? 'Use Offer takeback during an online game'
    : controlMode === 'computer-review'
      ? 'Not available after game — use Back/Fwd to review'
      : controlMode === 'computer-active'
        ? (computerThinking || turn !== playerColor ? 'Wait for Stockfish to reply before undoing' : computerCanUndo ? 'Undo your last move and Stockfish’s reply' : 'No move to take back yet')
        : 'Undo last move';
  const displayedPly = previewIndex !== null ? previewIndex : moveHistory.length;
  const handleUndo = () => {
    if (controlMode === 'computer-active') {
      if (!computerCanUndo || undoLockRef.current) return;
      // Short lock so rapid repeated clicks cannot roll back several move pairs at once.
      undoLockRef.current = true;
      window.setTimeout(() => { undoLockRef.current = false; }, 250);
      // Roll back the player's last move and Stockfish's reply through chess.js
      // undo(): the authoritative position, side to move, castling rights,
      // en passant square, counters and repetition history are restored exactly.
      // No engine state is carried over, so the next human move is analysed fresh.
      setComputerError(null);
      setComputerThinking(false);
      undoMove(2);
      setComputerAttempt(value => value + 1);
      return;
    }
    if (controlMode === 'online' || controlMode === 'computer-review' || !moveHistory.length) return;
    // Two-player mode: single-ply undo, unchanged.
    undoMove(1);
    setFlaggedColor(null);
    setResignedColor(null);
  };
  const previewStepSound = (targetPly: number) => {
    prepareGameAudio();
    playPreviewSanIfAny(targetPly > 0 ? moveHistory[targetPly - 1]?.san : '');
  };
  const handlePreviewForward = () => {
    if (!canGoForward || !canPreviewForward) return;
    previewStepSound(displayedPly + 1);
    previewMoveForward();
  };
  const handlePreviewBackward = () => {
    if (!canGoBackward || !canPreviewBackward) return;
    previewStepSound(displayedPly - 1);
    previewMoveBackward();
  };
  // Jump to any move in the finished-game board preview. A move that gives
  // check plays the check sound; all other moves play the normal move (tak) sound.
  const jumpBoardPreview = (target: number) => {
    const total = moveHistory.length;
    const next = Math.max(0, Math.min(total, target));
    const current = previewIndex !== null ? previewIndex : total;
    if (next === current) return;
    prepareGameAudio();
    const san = next > 0 ? moveHistory[next - 1]?.san || '' : '';
    playPreviewSanIfAny(san);
    previewGoTo(next);
  };
  // Arrow keys step through the finished-game board preview.
  useEffect(() => {
    if (view !== 'play' || !gameFinished || !resultDialogDismissed) return;
    return onArrowKey(direction => {
      const current = previewIndex !== null ? previewIndex : moveHistory.length;
      jumpBoardPreview(current + direction);
    });
  }, [view, gameFinished, resultDialogDismissed, previewIndex, moveHistory.length]);
  const topColor: PieceColor = orientation === 'white' ? 'black' : 'white';
  const bottomColor: PieceColor = topColor === 'white' ? 'black' : 'white';
  const onlineSideInfo = (color: PieceColor): OnlinePlayerInfo | null => (mode === 'online' && onlineGame ? onlineGame[color] : null);
  const playerName = (color: PieceColor) => {
    if (mode === 'online') {
      const online = onlineSideInfo(color);
      return online ? online.name : colorWord(color);
    }
    return mode === 'computer' ? (color === playerColor ? `You · ${color === 'white' ? 'White' : 'Black'}` : `Stockfish · ${engineElo} Elo`) : (color === 'white' ? 'Player 1' : 'Player 2');
  };
  // Every place that shows a player uses the same profile picture.
  const playerAvatarSrc = (color: PieceColor) => mode === 'computer'
    ? (color === playerColor ? AVATAR_SRC.you : AVATAR_SRC.computer)
    : (color === 'white' ? AVATAR_SRC['white-rook'] : AVATAR_SRC['black-rook']);
  const colorWord = (color: PieceColor) => color === 'white' ? 'White' : 'Black';
  // In a two-player game, the turn text belongs to the side whose turn it is.
  const localTurnLabel = (color: PieceColor) => turn === color ? `${colorWord(color)} to play` : colorWord(color);
  const onlineRatingLabel = (color: PieceColor) => {
    const online = onlineSideInfo(color);
    if (!online) return colorWord(color);
    const rating = online.rating ? ` · ${online.rating}` : '';
    const you = onlineGame && onlineGame.color === color ? ' · You' : '';
    return `${colorWord(color)}${rating}${you}`;
  };
  const topLabel = mode === 'online' ? onlineRatingLabel(topColor) : mode === 'computer' ? colorWord(topColor) : localTurnLabel(topColor);
  const bottomLabel = playerName(bottomColor);
  const topName = playerName(topColor);
  const winnerColor: PieceColor | null = finalResult === '1-0' ? 'white' : finalResult === '0-1' ? 'black' : null;
  const onlineWinner = onlineGame ? onlineGame.state.winner : null;
  const onlineResultTitle = onlineGame ? (() => {
    const status = onlineGame.state.status;
    if (status === 'aborted') return 'Game aborted';
    if (status === 'draw' || status === 'stalemate') return 'Draw';
    if (!onlineWinner) return 'Game over';
    return onlineWinner === onlineGame.color ? 'You win!' : 'You lose';
  })() : 'Game over';
  const onlineResultText = onlineGame ? (() => {
    const status = onlineGame.state.status;
    if (status === 'aborted') return 'The game was aborted.';
    if (status === 'draw') return 'The players agreed to a draw.';
    if (status === 'stalemate') return 'The game is a draw by stalemate.';
    if (!onlineWinner) return 'The game ended in a draw.';
    const side = onlineWinner === 'white' ? 'White' : 'Black';
    const reason = ONLINE_STATUS_LABEL[status] || 'game over';
    return `${side} won by ${reason}.`;
  })() : 'The game is a draw.';
  const resultTitle = mode === 'online' ? onlineResultTitle : winnerColor === null ? 'Draw' : mode === 'computer' ? winnerColor === playerColor ? 'You win!' : 'You lose' : `${winnerColor === 'white' ? 'White' : 'Black'} wins`;
  const clockText = (color: PieceColor) => {
    if (mode === 'online') {
      if (!onlineGame) return '–';
      if (onlineIsDailyGame) return 'Daily';
      return formatClock(clocks[color]);
    }
    return timeControl.timed === false ? '∞' : formatClock(clocks[color]);
  };
  const renderPlayAvatar = (color: PieceColor) => {
    const active = turn === color ? ' active-avatar' : '';
    if (mode === 'online') {
      const info = onlineSideInfo(color);
      const letter = (info?.name || colorWord(color)).trim().charAt(0).toUpperCase() || colorWord(color).charAt(0);
      return <span className={`avatar play-avatar online-avatar${active}`} aria-hidden="true">{letter}</span>;
    }
    return <img className={`avatar play-avatar${active}`} src={playerAvatarSrc(color)} alt="" aria-hidden="true" />;
  };
  const onlineMyColor = onlineGame ? onlineGame.color : 'white';
  const onlineDrawOfferByMe = mode === 'online' && onlineGame ? (onlineGame.color === 'white' ? onlineGame.state.wdraw : onlineGame.state.bdraw) : false;
  const onlineDrawOfferByOpponent = mode === 'online' && onlineGame ? (onlineGame.color === 'white' ? onlineGame.state.bdraw : onlineGame.state.wdraw) : false;
  const onlineTakebackByMe = mode === 'online' && onlineGame ? (onlineGame.color === 'white' ? onlineGame.state.wtakeback : onlineGame.state.btakeback) : false;
  const onlineTakebackByOpponent = mode === 'online' && onlineGame ? (onlineGame.color === 'white' ? onlineGame.state.btakeback : onlineGame.state.wtakeback) : false;
  const visibleReviewItems = pgnReview.items.filter(item => item.ply > 0 && (!pgnReview.filter.color || (item.side || (item.ply % 2 === 1 ? 'white' : 'black')) === pgnReview.filter.color) && (!pgnReview.filter.label || item.label === pgnReview.filter.label));
  const visibleMoveCount = Math.ceil(visibleReviewItems.length / 2);
  const analyzeFinishedGame = () => {
    // Copy the played PGN into the Analyse Game > PGN/FEN box and start
    // Stockfish at once. The Play screen stays open with progress, then the
    // finished analysis opens its summary page.
    cancelReview('pgn');
    setPostGameSnapshot({
      pgn, fen: currentFEN, orientation,
      onlinePlayers: mode === 'online' && onlineGame ? { white: onlineGame.white.name, black: onlineGame.black.name } : null,
    });
    // Keep the ended-game dialog dismissed.  When the user goes back from the
    // summary, the finished board opens directly without the dialog again.
    setResultDialogDismissed(true);
    setReviewSource('pgn');
    setAnalysisTab('pgn');
    setReview('pgn', { mode: false, retryMode: false, error: '', notice: '' });
    postGameAnalysisRef.current = true;
    void runGameReview(pgn, analysisDepth, 'pgn');
  };

  const startGuidedReview = (source: ReviewSource) => {
    const state = source === 'pgn' ? pgnReview : accountReview;
    const filterActive = state.filter.color !== null || state.filter.label !== null;
    // A review always opens on the starting position, not on White's first move.
    let firstIndex = 0;
    if (filterActive) {
      const match = state.items.findIndex(item => matchesReviewFilter(item, state.filter));
      if (match < 0) return;
      firstIndex = match;
    }
    const firstMove = state.items[firstIndex];
    if (!firstMove) return;
    setReviewSource(source);
    setAnalysisTab(source);
    setReview(source, { mode: true, retryMode: false, index: firstIndex, showCoachDetail: false, showBestMove: false });
    setView('review'); loadFen(firstMove.fen);
  };
  const renderReviewStatus = (source: ReviewSource, withRetry: boolean, withProgress = true): ReactNode => {
    const state = source === 'pgn' ? pgnReview : accountReview;
    return <>
      {state.error && <p className="error-message">{state.error}</p>}
      {state.notice && <p className="progress-message">{state.notice}</p>}
      {withRetry && (state.error || state.notice) && state.items.length > 0 && <div className="analysis-actions"><button type="button" className="review-back-summary" onClick={importAnalysis}>Retry failed moves</button></div>}
      {withProgress && state.progress && <SmoothReviewProgress progress={state.progress} withBar />}
    </>;
  };
  const accountGameStatus: ReactNode = accountReview.progress ? <SmoothReviewProgress progress={accountReview.progress} className="account-game-progress" withBar /> : null;
  const accountReviewSlot: ReactNode = accountReview.gameId ? renderReviewStatus('account', false, false) : null;
  const hasAccountPreviousAnalysis = accountReview.gameId !== null && accountReview.isGameReview && accountReview.progress === null && accountReview.items.length > 0 && !accountReview.mode;
  const openAccountPreviousAnalysis = () => { setReviewSource('account'); setAnalysisTab('account'); setView('summary'); };
  const hasPlayPreviousAnalysis = gameFinished && pgnReview.origin === 'play' && pgnReview.isGameReview && pgnReview.progress === null && pgnReview.items.length > 0 && !pgnReview.mode;
  const openPlayPreviousAnalysis = () => {
    setPostGameSnapshot({
      pgn, fen: currentFEN, orientation,
      onlinePlayers: mode === 'online' && onlineGame ? { white: onlineGame.white.name, black: onlineGame.black.name } : null,
    });
    setReviewSource('pgn');
    setAnalysisTab('pgn');
    setReview('pgn', { mode: false, retryMode: false });
    setView('summary');
  };
  const postgameProgress = pgnReview.progress;
  const summaryPlayers: { white: SummaryPlayerInfo; black: SummaryPlayerInfo } = (() => {
    const headers = summaryReview.headers || {};
    const origin = summaryReview.origin || 'pgn';
    const headerName = (value: string | undefined, fallback: string) => {
      const name = (value || '').trim();
      return !name || name === '?' || name === '-' ? fallback : name;
    };
    if (origin === 'account') {
      return {
        white: { name: headerName(headers.White, 'Player 1'), color: 'white', kind: 'account', avatar: summaryReview.avatars?.white ?? null },
        black: { name: headerName(headers.Black, 'Player 2'), color: 'black', kind: 'account', avatar: summaryReview.avatars?.black ?? null },
      };
    }
    if (origin === 'play') {
      if (mode === 'online') {
        const names = postGameSnapshot?.onlinePlayers || (onlineGame ? { white: onlineGame.white.name, black: onlineGame.black.name } : null);
        if (names) return {
          white: { name: names.white, color: 'white', kind: 'account', avatar: null },
          black: { name: names.black, color: 'black', kind: 'account', avatar: null },
        };
      }
      if (mode === 'computer') {
        const playName = (color: PieceColor) => color === playerColor ? 'You' : 'Computer';
        const playKind = (color: PieceColor): AvatarKind => color === playerColor ? 'you' : 'computer';
        return {
          white: { name: playName('white'), color: 'white', kind: playKind('white') },
          black: { name: playName('black'), color: 'black', kind: playKind('black') },
        };
      }
      return {
        white: { name: 'Player 1', color: 'white', kind: 'white-rook' },
        black: { name: 'Player 2', color: 'black', kind: 'black-rook' },
      };
    }
    // Pasted PGN/FEN games use the two-player pictures. White is always Player 1, Black is always Player 2.
    return {
      white: { name: headerName(headers.White, 'Player 1'), color: 'white', kind: 'white-rook' },
      black: { name: headerName(headers.Black, 'Player 2'), color: 'black', kind: 'black-rook' },
    };
  })();

  return <main className={`app-shell board-${settings.boardTheme} ${settings.pieceAnimation ? 'piece-animate' : ''}`}>
    <header className="topbar">
      <div className="header-leading"><button className="back-button" aria-label="Go back" title="Back" onClick={handleBack} disabled={backDisabled}>←</button><div className="brand"><img className="brand-mark" src="/branding/aychess-logo.png" alt="" /><div><strong>AyChess</strong><small>YOUR CHESS ANALYSER</small></div></div></div>
      <nav className="main-nav" aria-label="Main menu">
        <button className={view === 'play' ? 'active' : ''} onClick={() => requestGameExit(() => { setView('play'); setSetupStage('mode'); setPlayStarted(false); })}>Play Game</button>
        <button className={view === 'analysis' || view === 'review' || view === 'summary' ? 'active' : ''} onClick={() => requestGameExit(() => { if (pgnReview.isGameReview && pgnReview.progress === null && pgnReview.items.length > 0) setAnalysisText(''); setReview('pgn', { mode: false, error: '', notice: '' }); setReview('account', { mode: false }); setView('analysis'); })}>Analyse Game</button>
        <button className={view === 'ownboard' ? 'active' : ''} onClick={() => requestGameExit(() => { setReview('pgn', { mode: false }); setReview('account', { mode: false }); setView('ownboard'); })}>OwnBoard</button>
        <button className={view === 'settings' ? 'active' : ''} onClick={() => requestGameExit(() => setView('settings'))}>Settings</button>
      </nav>
      <div className="topbar-actions">{view !== 'settings' && <button className="icon-button" title="Flip board" onClick={() => setOrientation(value => value === 'white' ? 'black' : 'white')}>⇅</button>}{view === 'play' && playStarted && <button className="new-game-top" onClick={() => requestGameExit(openNewGameSettings)}>＋ New game</button>}</div>
    </header>

    {view === 'settings' ? <section className="settings-page">
      <div className="page-intro ob-style-intro play-setup-intro"><h1>Settings</h1><span className="eyebrow">PREFERENCES</span><p>Personalize your local chess board.</p></div>
      <section className="settings-card"><h2>Board theme</h2><p>Choose the square colors. The change applies to every board at once.</p><div className="theme-choices">{BOARD_THEMES.map(item => <button key={item.id} type="button" className={`theme-choice theme-${item.id} ${settings.boardTheme === item.id ? 'selected' : ''}`} aria-pressed={settings.boardTheme === item.id} onClick={() => updateAppSetting('boardTheme', item.id)}><span /><b>{item.label}</b></button>)}</div></section>
      <section className="settings-card"><h2>Piece style</h2><p>Choose the look of the pieces. Every board, promotion box and study panel uses the same style.</p><div className="piece-choices">{PIECE_SETS.map(item => <button key={item.id} type="button" className={`piece-choice ${settings.pieceSet === item.id ? 'selected' : ''}`} aria-pressed={settings.pieceSet === item.id} onClick={() => updateAppSetting('pieceSet', item.id)}><span className="piece-preview"><img src={pieceUrl(item.id, 'white', 'knight')} alt="" /><img src={pieceUrl(item.id, 'black', 'king')} alt="" /></span><b>{item.label}</b></button>)}</div></section>
      <section className="settings-card"><h2>Board display</h2><p>Control the helpers shown on the board.</p><div className="settings-toggle"><div><h3>Board coordinates</h3><p>Show file and rank labels around the squares.</p></div><input type="checkbox" checked={settings.showCoordinates} onChange={event => updateAppSetting('showCoordinates', event.target.checked)} /></div><div className="settings-toggle"><div><h3>Legal move markers</h3><p>Show dots on the squares a selected piece can move to.</p></div><input type="checkbox" checked={settings.showLegalMoves} onChange={event => updateAppSetting('showLegalMoves', event.target.checked)} /></div><div className="settings-toggle"><div><h3>Last move highlight</h3><p>Tint the from and to squares of the last move.</p></div><input type="checkbox" checked={settings.showLastMove} onChange={event => updateAppSetting('showLastMove', event.target.checked)} /></div><div className="settings-toggle"><div><h3>Piece move animation</h3><p>Play a short pop when a piece lands on a new square.</p></div><input type="checkbox" checked={settings.pieceAnimation} onChange={event => updateAppSetting('pieceAnimation', event.target.checked)} /></div></section>
      <section className="settings-card"><h2>Sound</h2><p>Control the move, capture, check, checkmate and analysis-complete sounds. Use Test to hear each sound.</p><div className="settings-toggle"><div><h3>Sound effects</h3><p>Turn all game sounds on or off.</p></div><input type="checkbox" checked={settings.soundEnabled} onChange={event => updateAppSetting('soundEnabled', event.target.checked)} /></div><div className="settings-volume"><label htmlFor="settings-sound-volume">Volume <strong>{settings.soundVolume}%</strong></label><input id="settings-sound-volume" type="range" min="0" max="100" step="5" value={settings.soundVolume} disabled={!settings.soundEnabled} onChange={event => updateAppSetting('soundVolume', Number(event.target.value))} /></div><div className="settings-sound-list">{([['move', 'Move'], ['capture', 'Capture'], ['check', 'Check'], ['mate', 'Checkmate'], ['complete', 'Analysis complete']] as const).map(([sound, label]) => <div key={sound} className="settings-sound-row"><span>{label}</span><button type="button" className="btn-secondary settings-sound-test" disabled={!settings.soundEnabled} onClick={() => { prepareGameAudio(); playGameSound(sound); }}>Test</button></div>)}</div></section>
      <section className="settings-card"><h2>Lichess API</h2><p>Connect a free Lichess account token to load Lichess Games in OwnBoard and to play online. Create a personal API token at lichess.org/account/oauth/token. Select the <strong>board:play</strong> scope to use Play Online, then paste the token and press Connect. The token stays hidden after connection.</p>{settings.lichessConnected ? <div className="settings-token-row settings-lichess-connected"><span className="settings-lichess-status"><i aria-hidden="true" />Connected{settings.lichessUsername ? ` as ${settings.lichessUsername}` : ''}</span><button type="button" className="btn-secondary" disabled={lichessConnecting} onClick={() => void resetLichess()}>Reset token</button></div> : <div className="settings-token-row"><input id="settings-lichess-token" type="password" autoComplete="off" spellCheck={false} placeholder="Paste Lichess API token" value={lichessTokenDraft} disabled={lichessConnecting} onChange={event => { setLichessTokenDraft(event.target.value); if (lichessError) setLichessError(''); }} onKeyDown={event => { if (event.key === 'Enter') void connectLichess(); }} /><button type="button" className="btn-secondary" disabled={lichessConnecting || !lichessTokenDraft.trim()} onClick={() => void connectLichess()}>{lichessConnecting ? 'Checking…' : 'Connect'}</button></div>}{lichessError && <p className="settings-lichess-error" role="alert">{lichessError}</p>}</section>
      <section className="settings-card"><div className="settings-card-header"><h2>AI explanation model</h2><button type="button" className="btn-secondary settings-refresh-btn" disabled={aiModelBusy} onClick={() => void refreshAiModel()}>Refresh</button></div><p>Choose which model rewrites the Stockfish explanation into natural text. Local runs offline from any .gguf model file on your PC. Connect an API uses a provider key and needs the internet. Keys are saved encrypted and are never shown again after you connect them.</p><div className="settings-model-choices"><button type="button" className={`settings-model-choice ${aiModelStatus?.provider === 'local' ? 'selected' : ''}`} aria-pressed={aiModelStatus?.provider === 'local'} disabled={aiModelBusy} onClick={() => void selectAiModel('local')}><b>Local</b><small>{aiModelStatus?.localState === 'ready' || aiModelStatus?.localAvailable ? 'Ready offline' : aiModelStatus?.localState === 'missing' ? 'Model file missing' : 'No model selected'}</small></button><button type="button" className={`settings-model-choice ${aiModelStatus?.provider === 'api' ? 'selected' : ''}`} aria-pressed={aiModelStatus?.provider === 'api'} disabled={aiModelBusy} onClick={() => void selectAiModel('api')}><b>Connect an API</b><small>{connectedApiProviders.length > 0 ? `${connectedApiProviders.length} key${connectedApiProviders.length === 1 ? '' : 's'} connected` : 'Needs an API key'}</small></button></div>{aiModelStatus?.provider === 'api' && (() => { const providers = aiModelStatus.apiProviders; const connectInfo = providers.find(item => item.id === apiConnectProvider) || providers[0]; if (!connectInfo) return null; const active = providers.find(item => item.id === activeApiProvider); const isFreeModel = (name: string) => { if (/:free$/i.test(name) || /free/i.test(name)) return true; if (activeApiProvider === 'groq' || activeApiProvider === 'gemini') return true; return false; }; const search = apiModelSearch.trim().toLowerCase(); const paidFiltered = apiModelFilter === 'free' ? apiModelList.filter(isFreeModel) : apiModelFilter === 'paid' ? apiModelList.filter(name => !isFreeModel(name)) : apiModelList; const shownModels = search ? paidFiltered.filter(name => name.toLowerCase().includes(search)) : paidFiltered; return <div className="settings-api-grid">
        <div className="settings-api-part"><h3>1 · Connect a provider</h3>
          <div className="settings-token-row"><label className="settings-provider-label" htmlFor="settings-api-connect-provider">Provider</label><select id="settings-api-connect-provider" className="settings-provider-select" value={connectInfo.id} disabled={aiModelBusy} onChange={event => { setApiConnectProvider(event.target.value); setApiKeyDraft(''); if (aiModelError) setAiModelError(''); }}>{providers.map(item => <option key={item.id} value={item.id}>{item.name}{item.connected ? ' ✓' : ''}</option>)}</select></div>
          {connectInfo.connected ? <div className="settings-token-row settings-lichess-connected"><span className="settings-lichess-status"><i aria-hidden="true" />Connected to {connectInfo.name}</span><button type="button" className="btn-secondary" disabled={aiModelBusy} onClick={() => void resetApiKey(connectInfo.id)}>Reset key</button></div> : <><div className="settings-token-row"><input id="settings-api-key" type="password" autoComplete="off" spellCheck={false} placeholder={`Paste ${connectInfo.name} API key`} value={apiKeyDraft} disabled={aiModelBusy} onChange={event => { setApiKeyDraft(event.target.value); if (aiModelError) setAiModelError(''); }} onKeyDown={event => { if (event.key === 'Enter') void connectApiKey(); }} /><button type="button" className="btn-secondary" disabled={aiModelBusy || !apiKeyDraft.trim()} onClick={() => void connectApiKey()}>{aiModelBusy ? 'Checking…' : 'Connect'}</button></div><p className="settings-provider-hint">Get a key at <a href={connectInfo.console} target="_blank" rel="noreferrer">{connectInfo.console}</a></p></>}
        </div>
        <div className="settings-api-part"><h3>2 · Choose the AI explainer</h3>
          {connectedApiProviders.length === 0 ? <p className="settings-provider-hint">No provider is connected. Connect one on the left first. Then pick its provider and model here.</p> : <>
            <div className="settings-token-row"><label className="settings-provider-label" htmlFor="settings-api-use-provider">Provider</label><select id="settings-api-use-provider" className="settings-provider-select" value={activeApiProvider} disabled={aiModelBusy || apiModelsLoading} onChange={event => void selectApiProvider(event.target.value)}>{connectedApiProviders.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></div>
            <div className="settings-token-row settings-model-picker-row"><label className="settings-provider-label">Model</label><div className="settings-model-picker" ref={apiModelMenuRef}>
              <button type="button" className="settings-model-picker-button" disabled={aiModelBusy || apiModelsLoading || apiModelList.length === 0} onClick={() => setApiModelMenuOpen(open => !open)}><span className="settings-model-picker-value">{apiModelChoice || (apiModelsLoading ? 'Loading models…' : apiModelList.length === 0 ? 'No models found' : 'Select a model')}</span><i aria-hidden="true">▾</i></button>
              {apiModelMenuOpen && <div className="settings-model-popover" role="listbox">
                <input className="settings-model-search" type="search" placeholder="Search models" aria-label="Search models" value={apiModelSearch} autoFocus onChange={event => setApiModelSearch(event.target.value)} />
                <div className="settings-model-filter"><button type="button" className={apiModelFilter === 'all' ? 'active' : ''} onClick={() => setApiModelFilter('all')}>All</button><button type="button" className={apiModelFilter === 'free' ? 'active' : ''} onClick={() => setApiModelFilter('free')}>Free</button><button type="button" className={apiModelFilter === 'paid' ? 'active' : ''} onClick={() => setApiModelFilter('paid')}>Paid</button></div>
                <div className="settings-model-list">
                  {shownModels.length === 0 && <p className="settings-model-empty">{apiModelsLoading ? 'Loading models…' : apiModelList.length === 0 ? 'No models found' : (apiModelFilter === 'free' ? 'No free models for this provider' : apiModelFilter === 'paid' ? 'No paid models for this provider' : 'No model matches the search')}</p>}
                  {shownModels.map(name => <button key={name} type="button" role="option" aria-selected={name === apiModelChoice} className={name === apiModelChoice ? 'selected' : ''} onClick={() => { setApiModelChoice(name); void saveApiModel(activeApiProvider, name); setApiModelMenuOpen(false); }}>{name}</button>)}
                </div>
              </div>}
            </div></div>
            {apiModelsLoading && <p className="settings-provider-hint">Loading the model list from {active?.name || 'the provider'}…</p>}
            {apiModelsError && <p className="settings-lichess-error" role="alert">{apiModelsError}</p>}
            {aiRefreshMessage && <p className="settings-provider-hint">{aiRefreshMessage}</p>}
          </>}
        </div>
      </div>; })()}{aiModelStatus?.provider === 'local' && (() => { const localState = aiModelStatus?.localState || (aiModelStatus?.localAvailable ? 'ready' : aiModelStatus?.localModelPath ? 'missing' : 'none'); const savedPath = aiModelStatus?.localModelPath || ''; const modelName = aiModelStatus?.localModel || ''; return <div className="settings-local-box">
        <div className="settings-local-actions">
          <button type="button" className="btn-secondary" disabled={aiModelBusy} onClick={() => void browseLocalModel()}>Select model (.gguf)</button>
          {(localState === 'ready' || localState === 'missing' || savedPath) && <button type="button" className="btn-secondary settings-clear-btn" disabled={aiModelBusy} onClick={() => void clearLocalModel()}>Clear</button>}
        </div>
        <div className="settings-local-selected">
          <span className="settings-provider-label">Selected model</span>
          <span className={`settings-local-name ${localState === 'missing' ? 'is-missing' : ''}`} title={savedPath || undefined}>{modelName || 'None selected'}</span>
        </div>
        {savedPath && <p className="settings-local-path" title={savedPath}>{savedPath}</p>}
        {localState === 'missing' && <p className="settings-lichess-error settings-local-missing" role="alert">Saved model file was moved or deleted: {savedPath}. Select a .gguf file again or click Clear.</p>}
      </div>; })()}{aiModelError && <p className="settings-lichess-error" role="alert">{aiModelError}</p>}{aiRefreshMessage && aiModelStatus?.provider === 'local' && <p className="settings-provider-hint">{aiRefreshMessage}</p>}</section>
      <section className="settings-card"><h2>SQLite database</h2><p>Manage stored data. Cached AI explanations are kept here.</p>{dbStatus && <p className="settings-lichess-error" style={{ color: 'inherit' }}>Path: {dbStatus.path} · Size: {Math.round(dbStatus.sizeBytes / 1024)} KB · Cached explanations: {dbStatus.tables.ai_explanations}</p>}{dbMessage && <p>{dbMessage}</p>}<div className="settings-token-row"><button type="button" className="btn-secondary" disabled={dbBusy} onClick={async () => { setDbBusy(true); setDbMessage(''); try { const response = await fetch('/api/database/clear-explanations', { method: 'POST' }); const data = await response.json(); setDbMessage(`Deleted ${data.deleted} cached explanations.`); await loadDbStatus(); } catch { setDbMessage('Could not clear the cache.'); } finally { setDbBusy(false); } }}>Clear cached AI explanations</button><button type="button" className="btn-secondary" disabled={dbBusy} onClick={async () => { if (!window.confirm('Delete the whole SQLite database file?')) return; setDbBusy(true); setDbMessage(''); try { await fetch('/api/database/reset', { method: 'POST' }); setDbMessage('Database reset.'); await loadDbStatus(); } catch { setDbMessage('Could not reset the database.'); } finally { setDbBusy(false); } }}>Reset database</button></div></section>
      <section className="settings-card settings-reset-card"><div><h2>Reset settings</h2><p>Go back to the default theme, pieces, board helpers and sound level.</p></div><button type="button" className="btn-secondary" onClick={() => resetAppSettings()}>Reset to defaults</button></section>
    </section> : view === 'play' && !playStarted ? <section className="setup-page">
      <div className="setup-identity" key="game-setup"><img className="setup-logo" width={146} height={146} src="/branding/aychess-logo.png" alt="AyChess logo with crown and wordmark" /><div className="page-intro ob-style-intro play-setup-intro"><h1>{setupStage === 'mode' ? 'Play Game' : mode === 'computer' ? 'Play Computer' : mode === 'online' ? 'Play Online' : 'Play Two Person'}</h1><span className="eyebrow">{mode === 'online' && setupStage !== 'mode' ? 'LICHESS · BOARD API' : 'LOCAL CHESS'}</span><p>{setupStage === 'mode' ? 'Choose a game mode to set up your match.' : mode === 'online' ? 'Play a real rated or casual game against a Lichess player.' : 'Choose your match settings, then start the game.'}</p></div></div>
      {setupStage === 'mode' ? <div className="mode-cards"><button className="mode-card" onClick={() => { setMode('computer'); setSetupStage('options'); setOnlineError(''); }}><span className="mode-icon"><ModeCardIcon mode="computer" /></span><strong>Play Computer</strong><small>Play a match against Stockfish.</small><span className="mode-card-arrow">→</span></button><button className="mode-card" onClick={() => { setMode('local'); setSetupStage('options'); setOnlineError(''); }}><span className="mode-icon"><ModeCardIcon mode="local" /></span><strong>Play Two Person</strong><small>Play on this device with another person.</small><span className="mode-card-arrow">→</span></button><button className="mode-card mode-card-online" onClick={() => { setMode('online'); setSetupStage('options'); setOnlineError(''); setOnlineActionError(''); if (!ONLINE_CLOCK_IDS.has(controlId)) setControlId('rapid-10-0'); }}><span className="mode-icon"><ModeCardIcon mode="online" /></span><strong>Play Online</strong><small>Play a rated or casual game against a Lichess player.</small><span className="mode-card-arrow">→</span></button></div> : <>
        <button className="back-link" onClick={() => { if (mode === 'online' && (onlineSeeking || onlineStarting)) void cancelOnlineSeek(); setOnlineError(''); setSetupStage('mode'); }}>← Change game mode</button>
        {mode === 'online' ? (onlineSeeking || onlineStarting) ? (
          <div className="setup-card online-setup-card online-seeking-card">
            <div className="online-seeking-visual" aria-hidden="true"><span className="online-seeking-ring" /><span className="online-seeking-icon"><ModeCardIcon mode="online" /></span></div>
            <h2>{onlineMatched ? 'Opponent found!' : 'Searching for an opponent…'}</h2>
            <p>{onlineMatched ? 'Opening the game on your board…' : 'Lichess is matching you with a player for these settings. Keep this screen open.'}</p>
            <div className="online-seek-summary">{onlineSeekLabel || onlineSeekSummary}</div>
            <button type="button" className="btn-secondary online-cancel-seek" onClick={() => void cancelOnlineSeek()}>Cancel search</button>
          </div>
        ) : !settings.lichessConnected ? (
          <div className="setup-card online-setup-card online-connect-card">
            <div className="online-connect-head"><span className="online-account-avatar">L</span><div><strong>Connect Lichess to play online</strong><span>Play Online uses your Lichess account and the Board API.</span></div></div>
            <ol className="online-connect-steps">
              <li>Open lichess.org/account/oauth/token and create a personal API token.</li>
              <li>Select the <strong>board:play</strong> scope and copy the token.</li>
              <li>Paste the token in Settings → Lichess API and press Connect.</li>
            </ol>
            {onlineError && <p className="online-error" role="alert">{onlineError}</p>}
            <button type="button" className="primary-action start-match" onClick={() => { setOnlineError(''); setView('settings'); }}>Open Settings</button>
          </div>
        ) : (
          <>
          <div className="setup-card online-setup-card">
            <div className="online-profile-card">
              <div className="online-profile-head">
                <span className="online-account-avatar" aria-hidden="true">{(onlineAccount?.username || '').trim().charAt(0).toUpperCase() || 'L'}</span>
                <div className="online-account-text">
                  <strong>{onlineAccount ? `${onlineAccount.username}${onlineAccount.title ? ` · ${onlineAccount.title}` : ''}` : onlineAccountLoading ? 'Checking your Lichess account…' : onlineAccountError ? 'Lichess account' : settings.lichessUsername || 'Checking your Lichess account…'}</strong>
                  <span>{onlineAccount ? 'Connected to Lichess · your current ratings' : 'Account name comes from your saved Lichess token'}</span>
                </div>
                <span className="online-ready-badge"><i aria-hidden="true" />{onlineAccount ? 'Ready' : 'Checking'}</span>
              </div>
              {onlineAccount ? (
                <div className="online-rating-grid">
                  {ONLINE_RATINGS.map(item => {
                    const info = onlineAccount.ratings ? onlineAccount.ratings[item.key] : undefined;
                    if (!info || info.rating === null) return null;
                    const hasRating = info.games > 0 || !info.provisional;
                    const detail = info.games === 0
                      ? 'Not played yet'
                      : `${info.games} ${info.games === 1 ? 'game' : 'games'}${info.provisional ? ' · provisional' : ''}`;
                    return (
                      <div key={item.key} className="online-rating-tile">
                        <span>{item.label}</span>
                        <strong>{hasRating ? info.rating : '—'}</strong>
                        <small>{detail}</small>
                      </div>
                    );
                  })}
                </div>
              ) : onlineAccountLoading ? <p className="online-profile-note">Loading your Lichess ratings…</p> : onlineAccountError ? <p className="online-error" role="alert">{onlineAccountError}</p> : null}
            </div>
            <div className="online-form-section">
              <div className="online-section-head"><span className="online-section-label">Time control</span><p>Pick the clock and the game type.</p></div>
              <div className="setup-fields">
                <label className="time-control-label">Clock<select value={controlId} onChange={event => setControlId(event.target.value)}>
                  <optgroup label="Rapid">{clockPresets.filter(control => control.id === 'rapid-10-0' || control.id === 'rapid-10-5' || control.id === 'rapid-15-10').map(control => <option key={control.id} value={control.id}>{control.label}</option>)}</optgroup>
                  <optgroup label="Classical">{clockPresets.filter(control => control.id === 'rapid-30-0' || control.id === 'rapid-30-20').map(control => <option key={control.id} value={control.id}>{control.label}</option>)}</optgroup>
                  <optgroup label="Daily">{clockPresets.filter(control => control.group === 'Daily').map(control => <option key={control.id} value={control.id}>{control.label}</option>)}</optgroup>
                  <option value="custom">Custom…</option>
                </select></label>
                <label>Game type<div className="online-segmented" role="group" aria-label="Game type"><button type="button" className={!onlineRated ? 'selected' : ''} aria-pressed={!onlineRated} onClick={() => setOnlineRated(false)}>Casual</button><button type="button" className={onlineRated ? 'selected' : ''} aria-pressed={onlineRated} onClick={() => setOnlineRated(true)}>Rated</button></div></label>
              </div>
              {controlId === 'custom' && <div className="custom-clock"><label>Minutes<input type="number" min="0" max="180" value={customMinutes} onChange={event => setCustomMinutes(Math.max(0, Math.min(180, Math.floor(Number(event.target.value) || 0))))} /></label><label>Seconds<input type="number" min="0" max="59" value={customSeconds} onChange={event => setCustomSeconds(Math.max(0, Math.min(59, Math.floor(Number(event.target.value) || 0))))} /></label><label>Increment<input type="number" min="0" max="180" value={customIncrement} onChange={event => setCustomIncrement(Math.max(0, Math.min(180, Math.floor(Number(event.target.value) || 0))))} /></label></div>}
              <p className="online-time-note">Lichess allows Rapid, Classical and Daily games for apps. Bullet and Blitz are not available on this page.</p>
            </div>
            <div className="online-form-section">
              <div className="online-section-head"><span className="online-section-label">Opponent and color</span><p>Choose your side and the rating range you want to face.</p></div>
              <div className="setup-fields">
                <label>Play as<div className="online-segmented online-segmented-3" role="group" aria-label="Play as">{([['white', 'White'], ['random', 'Random'], ['black', 'Black']] as const).map(([value, label]) => <button key={value} type="button" className={onlineColor === value ? 'selected' : ''} aria-pressed={onlineColor === value} onClick={() => setOnlineColor(value)}>{label}</button>)}</div></label>
                <label>Opponent rating range <span className="online-optional">optional</span><div className="online-rating-range"><input type="number" inputMode="numeric" min="600" max="3500" placeholder="Min" aria-label="Minimum opponent rating" value={onlineRatingMin} onChange={event => setOnlineRatingMin(event.target.value)} /><span>to</span><input type="number" inputMode="numeric" min="600" max="3500" placeholder="Max" aria-label="Maximum opponent rating" value={onlineRatingMax} onChange={event => setOnlineRatingMax(event.target.value)} /></div></label>
              </div>
            </div>
            {onlineError && <div className="online-error-row" role="alert"><p>{onlineError}</p>{/token|Settings/i.test(onlineError) && <button type="button" onClick={() => { setOnlineError(''); setView('settings'); }}>Open Settings</button>}</div>}
            <div className="online-summary-row">
              <span><small>Game type</small><strong>{onlineRated ? 'Rated' : 'Casual'}</strong></span>
              <span><small>Clock</small><strong>{onlineIsDailySetup ? onlineControl.label : `${onlineControl.baseMs / 60000} + ${onlineControl.incrementMs / 1000}`}</strong></span>
              <span><small>You play</small><strong>{onlineColor === 'random' ? 'Random color' : onlineColor === 'white' ? 'White' : 'Black'}</strong></span>
            </div>
            <div className="online-fairplay"><strong>Fair play</strong><p>Engine help and analysis are off while you play online. They come back when the game ends.</p></div>
            <button type="button" className="primary-action start-match" disabled={onlineStarting} onClick={() => void startOnlineSeek()}>{onlineStarting ? 'Starting…' : 'Find opponent'}</button>
          </div>
          <section className="online-recent-card">
            <div className="online-recent-head">
              <div>
                <span className="online-section-label">Recent games</span>
                <h2>Your recent Lichess games</h2>
                <p>Your last 10 games from Lichess, newest first. Press Refresh to load the latest list.</p>
              </div>
              <button type="button" className="btn-secondary online-recent-refresh" disabled={onlineRecentLoading || onlineRecentRefreshing} onClick={() => void refreshOnlineGames()}>{onlineRecentRefreshing ? 'Refreshing…' : 'Refresh'}</button>
            </div>
            {onlineRecentError && <p className="online-error" role="alert">{onlineRecentError}</p>}
            {onlineRecentLoading ? <p className="online-recent-note">Loading your games from Lichess…</p> : onlineRecentGames.length === 0 ? (onlineRecentError ? null : <p className="online-recent-note">No games yet in your Lichess history.</p>) : (
              <div className="online-recent-list">
                {[...onlineRecentGames].sort((a, b) => b.endTime - a.endTime).map(game => {
                  const me = onlineAccount?.username || settings.lichessUsername || '';
                  const outcome = onlineOutcome(game, me);
                  return (
                    <div key={`${game.id}-${game.endTime}`} className="account-game-row online-recent-row">
                      <span className="account-game-date">{onlineGameDate(game.endTime)}</span>
                      <span className="account-game-players"><b>{game.white.name}</b>{game.white.rating ? ` (${game.white.rating})` : ''} vs <b>{game.black.name}</b>{game.black.rating ? ` (${game.black.rating})` : ''}</span>
                      {outcome
                        ? <span className={`account-game-result account-game-outcome outcome-${outcome}`}><span className="account-game-outcome-box" aria-hidden="true" />{onlineOutcomeLabel(outcome)}</span>
                        : <span className="account-game-result">{game.result}</span>}
                      <span className="account-game-meta">{onlineTimeClassLabel(game.timeClass)}{game.timeControl ? ` (${game.timeControl})` : ''}{game.rated ? ' · Rated' : ' · Casual'}{game.opening ? ` · ${game.opening}` : ''}</span>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
          </>
        ) : (
        <div className="setup-card play-setup-card">
          <div className="play-form-section">
            <div className="online-section-head"><span className="online-section-label">Time control</span><p>Pick the clock for this game.</p></div>
            <div className={`setup-fields play-setup-fields${mode === 'local' ? ' single-column' : ''}`}>
              <label className="time-control-label">Time control<select value={controlId} onChange={event => setControlId(event.target.value)}>{['No clock', 'Bullet', 'Blitz', 'Rapid', 'Daily'].map(group => <optgroup key={group} label={group}>{clockPresets.filter(control => control.group === group).map(control => <option key={control.id} value={control.id}>{control.label}</option>)}</optgroup>)}<option value="custom">Custom…</option></select></label>
              {mode === 'computer' && <label>Play as<select value={playerColor} onChange={event => setPlayerColor(event.target.value as PieceColor)}><option value="white">White</option><option value="black">Black</option></select></label>}
            </div>
            {controlId === 'custom' && <div className="custom-clock"><label>Minutes<input type="number" min="0" max="180" value={customMinutes} onChange={event => setCustomMinutes(Math.max(0, Math.min(180, Math.floor(Number(event.target.value) || 0))))} /></label><label>Seconds<input type="number" min="0" max="59" value={customSeconds} onChange={event => setCustomSeconds(Math.max(0, Math.min(59, Math.floor(Number(event.target.value) || 0))))} /></label><label>Increment<input type="number" min="0" max="180" value={customIncrement} onChange={event => setCustomIncrement(Math.max(0, Math.min(180, Math.floor(Number(event.target.value) || 0))))} /></label></div>}
          </div>
          {mode === 'computer' && <div className="play-form-section engine-elo-control"><div className="online-section-head"><span className="online-section-label">Computer strength</span><p>Choose how strong Stockfish plays.</p></div><label htmlFor="setup-engine-elo">Stockfish target Elo <strong>{engineElo}</strong></label><input id="setup-engine-elo" type="range" min="100" max="3190" step="10" value={engineElo} onChange={event => setEngineElo(Number(event.target.value))} /><div className="elo-range-labels"><span>100</span><span>Stockfish 19 max · 3190</span></div><small>Changes the computer’s strength without restarting. Below 1320, AyChess weakens its move choices further; ratings are approximate.</small></div>}
          <div className="play-summary-row">
            <span><small>Mode</small><strong>{mode === 'computer' ? 'Play Computer' : 'Play Two Person'}</strong></span>
            <span><small>Clock</small><strong>{controlId === 'custom' ? timeControl.label : timeControl.label}</strong></span>
            {mode === 'computer' && <span><small>You play</small><strong>{playerColor === 'white' ? 'White' : 'Black'}</strong></span>}
          </div>
          <button className="primary-action start-match" onClick={() => { setView('play'); setOrientation(mode === 'computer' ? playerColor : 'white'); startNewGame(timeControl); }}>Start game</button>
        </div>
        )}
      </>}
    </section> : view === 'analysis' || view === 'review' || view === 'summary' ? <>
      <section hidden={view !== 'analysis'} className={`analysis-import-page${analysisTab === 'account' && accountPage === 'game' ? ' account-game-open' : ''}`}>
      <div className="page-intro ob-style-intro"><h1>Analyse a game or position</h1><span className="eyebrow">STOCKFISH REVIEW</span><p>Paste a PGN game or FEN position, or search your Chess.com or Lichess account and pick a game.</p></div>
      <div className="analysis-submenu" role="tablist" aria-label="Analysis source"><button type="button" role="tab" aria-selected={analysisTab === 'pgn'} className={analysisTab === 'pgn' ? 'active' : ''} onClick={() => { if (pgnReview.isGameReview && pgnReview.progress === null && pgnReview.items.length > 0) setAnalysisText(''); setReview('pgn', { error: '', notice: '' }); setAnalysisTab('pgn'); }}>PGN / FEN</button><button type="button" role="tab" aria-selected={analysisTab === 'account'} className={analysisTab === 'account' ? 'active' : ''} onClick={() => setAnalysisTab('account')}>Search Account</button></div>
      <div hidden={analysisTab !== 'pgn'}><div className="analysis-import-card"><div className="analysis-import-row"><div className="analysis-pgn-field"><label htmlFor="analysis-source">PGN or FEN</label><textarea id="analysis-source" value={analysisText} onChange={event => { setAnalysisText(event.target.value); if (pgnReview.error || pgnReview.notice) setReview('pgn', { error: '', notice: '' }); }} placeholder={'Paste a complete PGN game or FEN position here…\n\nExample FEN:\nrnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'} /></div></div><AnalysisEngineSettings depth={analysisDepth} onDepthChange={setAnalysisDepth} onReanalyse={importAnalysis} canReanalyse={true} />{pgnReview.error && !pgnReview.isGameReview && <p className="error-message analysis-inline-error">{pgnReview.error}</p>}<div className="analysis-actions"><button className="primary-action" onClick={importAnalysis}>Game Analysis</button><button type="button" className="stop-analysis-button" onClick={() => stopActiveAnalysis('pgn')} disabled={pgnReview.progress === null}>Stop Analysis</button></div>
      {pgnReview.progress && <SmoothReviewProgress progress={pgnReview.progress} className="analysis-action-progress" withBar />}
      </div></div>
      <div hidden={analysisTab !== 'account'}><AccountSearch keyboardActive={view === 'analysis'} depth={analysisDepth} onDepthChange={setAnalysisDepth} onAnalyseGame={analyseAccountGame} onStopAnalysis={() => stopActiveAnalysis('account')} analysisGameId={accountReview.gameId} analysisSlot={accountReviewSlot} analysisStatus={accountGameStatus} hasPreviousAnalysis={hasAccountPreviousAnalysis} onOpenPreviousAnalysis={openAccountPreviousAnalysis} analysing={accountReview.progress !== null} page={accountPage} onPageChange={setAccountPage} /></div>
      {guidedState.mode && guidedState.items[guidedState.index] && <section className="guided-review"><div className="guided-review-top"><div><span className="eyebrow">MOVE-BY-MOVE REVIEW</span><h2>{reviewPlyNotation(guidedState.items[guidedState.index])}</h2><p>Move {guidedState.items[guidedState.index].ply} of {guidedState.totalPlies ?? guidedState.items.filter(item => item.ply > 0).length} · {guidedState.items[guidedState.index].side === 'white' ? 'Black' : 'White'} to move next</p></div><div className="guided-review-controls"><button disabled={guidedState.index <= 0} onClick={() => jumpToReview(guidedState.index - 1)}>← Previous</button><button disabled={guidedState.index >= guidedState.items.length - 1} onClick={() => jumpToReview(guidedState.index + 1)}>Next →</button></div></div><div className="guided-verdict"><span className={`grade-${(guidedState.items[guidedState.index].label || 'pending').toLowerCase()}`}>{guidedState.items[guidedState.index].label || (guidedState.items[guidedState.index].status === 'failed' ? 'Unavailable' : 'Evaluating')}</span><b>Stockfish evaluation: {guidedState.items[guidedState.index].evaluation}</b></div><div className="coach-placeholder"><span className="coach-emblem">✦</span><div><strong>AyChess Coach</strong><p>{guidedState.items[guidedState.index].ply === 0 ? 'The starting position of the game.' : guidedState.items[guidedState.index].explanation || 'Stockfish evaluation and classification for this move.'}</p></div></div><button className="review-back-summary" onClick={() => setReview(reviewSource, { mode: false })}>← Back to game summary</button></section>}
      {pgnReview.items.length > 0 && !pgnReview.isGameReview && <div hidden={analysisTab !== 'pgn'} className="analysis-review-layout"><div className="analysis-board-column"><div className="analysis-board-stage"><ChessBoard position={position} selectedSquare={selectedSquare} legalMoves={legalMoves} lastMove={lastMove} onSquareClick={handleSquareClick} orientation={orientation} showCoordinates={settings.showCoordinates} /></div><EnginePanel analysis={lastAnalysis} isAnalyzing={isAnalyzing} onAnalyse={handleAnalyse} currentFEN={currentFEN} /></div><div className="review-results"><div className="section-heading"><h2>{pgnReview.filter.label ? `${pgnReview.filter.color === 'white' ? 'White' : 'Black'} · ${pgnReview.filter.label}` : pgnReview.filter.color ? `${pgnReview.filter.color === 'white' ? 'White' : 'Black'} half moves` : 'Stockfish analysis'}</h2><span>{visibleReviewItems.length === 0 && !pgnReview.filter.color && !pgnReview.filter.label ? 'Position' : `${visibleMoveCount} half moves`}</span>{(pgnReview.filter.color || pgnReview.filter.label) && <button className="review-clear-filter" onClick={() => setReview('pgn', { filter: { color: null, label: null } })}>Show all</button>}</div><div className="review-total-moves compact" role="group" aria-label="Total moves in the game"><span>Total moves</span><strong>{pgnReview.totalPlies ?? 0}</strong></div>{visibleReviewItems.map(item => <button key={`${item.ply}-${item.fen}`} className={`review-row ${pgnReview.mode && pgnReview.items[pgnReview.index] === item ? 'active-review-row' : ''}`} onClick={() => { if (item.ply > 0) { prepareGameAudio(); playGameSound(previewSoundForSan(item.san)); } loadFen(item.fen); }}><span>{reviewMoveNotation(item)}<small>{item.label || 'Evaluating'}</small></span><b>{item.evaluation}</b></button>)}</div></div>}
      </section>
      {view === 'review' && activeReview && <section className="game-review-page">
      <div className="game-review-heading"><div className="page-intro ob-style-intro game-review-intro"><h1>Game review</h1><span className="eyebrow">MOVE BY MOVE AI REVIEW</span></div></div>
<div className="review-board-layout"><div className="review-board-column"><div className="review-board-row"><div className={`ob-eval-bar review-eval-rail${activeReview.whiteExpectedScore === undefined || activeReview.whiteExpectedScore === null ? ' pending' : ''}`} role="img" aria-label={`Evaluation ${evaluationForPerspective(activeReview, displayedReviewPerspective)}`} title={`Evaluation ${evaluationForPerspective(activeReview, displayedReviewPerspective)}`}><div className={`ob-eval-seg ${displayedReviewPerspective === 'white' ? 'black' : 'white'}`} style={{ height: `${reviewTopPct}%` }} /><div className={`ob-eval-seg ${displayedReviewPerspective === 'white' ? 'white' : 'black'}`} style={{ height: `${100 - reviewTopPct}%` }} /><i className="ob-eval-mid" aria-hidden="true" /></div><div className="review-board-stage"><ChessBoard position={position} selectedSquare={selectedSquare} legalMoves={legalMoves} lastMove={reviewLastMove} onSquareClick={() => undefined} canDrag={false} orientation={displayedReviewPerspective} showCoordinates={settings.showCoordinates} arrows={reviewBoardArrows}/></div></div><div className="account-preview-controls review-preview-controls"><button type="button" onClick={() => jumpToReview(reviewNavIndexes[0] ?? 0)} disabled={guidedState.index <= (reviewNavIndexes[0] ?? 0)} title={reviewFilterActive ? 'First matching move' : 'Starting position'} aria-label={reviewFilterActive ? 'First matching move' : 'Starting position'}>⏮</button><button type="button" onClick={() => stepReview(-1)} disabled={!reviewNavIndexes.some(index => index < guidedState.index)}>← Previous</button><span className="account-preview-ply">{activeReview.ply === 0 ? 'Starting position' : `${reviewPlyNotation(activeReview)} · move ${guidedState.index} / ${guidedState.totalPlies ?? guidedState.items.filter(item => item.ply > 0).length}`}</span><button type="button" onClick={() => stepReview(1)} disabled={!reviewNavIndexes.some(index => index > guidedState.index)}>Next →</button><button type="button" onClick={() => jumpToReview(reviewNavIndexes[reviewNavIndexes.length - 1] ?? guidedState.items.length - 1)} disabled={guidedState.index >= (reviewNavIndexes[reviewNavIndexes.length - 1] ?? guidedState.items.length - 1)} title="Final position" aria-label="Final position">⏭</button></div></div><div className="review-explainer-column"><div className="review-explainer-head"><button type="button" className="review-back-summary" disabled={settings.explanationMode !== 'ai' || aiExplanationLoading} onClick={() => { if (settings.explanationMode === 'ai') setAiExplanationTrigger(value => value + 1); }} style={{ opacity: settings.explanationMode === 'ai' ? 1 : 0.4, cursor: settings.explanationMode === 'ai' ? 'pointer' : 'not-allowed' }}>{aiExplanationLoading ? 'Getting AI explanation…' : 'Get AI explanation'}</button></div><ReviewInsightPanel item={activeReview} notation={reviewPlyNotation(activeReview)} evaluation={evaluationForPerspective(activeReview, displayedReviewPerspective)} trigger={aiExplanationTrigger} onLoadingChange={setAiExplanationLoading} explanationMode={settings.explanationMode} /></div><div className="review-side-column"><div className="review-moves-head"><div className="review-perspective-dropdown"><span>Coach perspective</span><button type="button" className="review-perspective-toggle" aria-haspopup="listbox" aria-expanded={perspectiveMenuOpen} onClick={() => setPerspectiveMenuOpen(open => !open)}><b>{guidedState.perspectiveMode === 'white' ? '♙ White' : guidedState.perspectiveMode === 'black' ? '♟ Black' : 'Both'}</b><i aria-hidden="true">▾</i></button>{perspectiveMenuOpen && <div className="review-perspective-menu" role="listbox" aria-label="Coach perspective"><button type="button" role="option" aria-selected={guidedState.perspectiveMode === 'white'} className={guidedState.perspectiveMode === 'white' ? 'active' : ''} onClick={() => { setReview(reviewSource, { perspectiveMode: 'white', perspective: 'white' }); setPerspectiveMenuOpen(false); }}>♙ White</button><button type="button" role="option" aria-selected={guidedState.perspectiveMode === 'black'} className={guidedState.perspectiveMode === 'black' ? 'active' : ''} onClick={() => { setReview(reviewSource, { perspectiveMode: 'black', perspective: 'black' }); setPerspectiveMenuOpen(false); }}>♟ Black</button><button type="button" role="option" aria-selected={guidedState.perspectiveMode === 'both'} className={guidedState.perspectiveMode === 'both' ? 'active' : ''} onClick={() => { setReview(reviewSource, { perspectiveMode: 'both' }); setPerspectiveMenuOpen(false); }}>Both</button></div>}</div><div className="review-arrows-menu"><button type="button" className="review-arrows-button" aria-haspopup="menu" aria-expanded={arrowsMenuOpen} aria-label="Board arrows" title="Board arrows" onClick={() => { setArrowsMenuOpen(!arrowsMenuOpen); setArrowsSectionOpen(false); setExplanationSectionOpen(false); }}><span aria-hidden="true" /><span aria-hidden="true" /><span aria-hidden="true" /></button>{arrowsMenuOpen && <div className="review-arrows-panel" role="menu" aria-label="Review settings"><button type="button" role="menuitem" aria-expanded={arrowsSectionOpen} className={`review-menu-group ${arrowsSectionOpen ? 'active' : ''}`} onClick={() => setArrowsSectionOpen(open => !open)}><span>Arrows settings</span><span className="review-menu-caret" aria-hidden="true">{arrowsSectionOpen ? '▾' : '▸'}</span></button>{arrowsSectionOpen && <><button type="button" role="menuitemcheckbox" aria-checked={boardArrowsOn} className={boardArrowsOn ? 'active' : ''} onClick={() => setBoardArrowsOn(on => !on)}><i aria-hidden="true" className={boardArrowsOn ? 'on' : ''} />Arrows on board</button><div className="review-arrows-lines"><span>Best move lines</span><div className="review-arrows-choices">{[1, 2, 3].map(n => <button key={n} type="button" role="menuitemradio" aria-checked={arrowLineCount === n} className={arrowLineCount === n ? 'active' : ''} onClick={() => setArrowLineCount(n)}>{n}</button>)}</div></div><div className="review-arrows-depth">Computed at depth <b>{guidedState.analyzedDepth}</b></div></>}<button type="button" role="menuitem" aria-expanded={explanationSectionOpen} className={`review-menu-group ${explanationSectionOpen ? 'active' : ''}`} onClick={() => setExplanationSectionOpen(open => !open)}><span>Explanation</span><span className="review-menu-caret" aria-hidden="true">{explanationSectionOpen ? '▾' : '▸'}</span></button>{explanationSectionOpen && <><button type="button" role="menuitemradio" aria-checked={settings.explanationMode === 'ai'} className={settings.explanationMode === 'ai' ? 'active' : ''} onClick={() => { updateAppSetting('explanationMode', 'ai'); setArrowsMenuOpen(false); setExplanationSectionOpen(false); }}><i aria-hidden="true" className={settings.explanationMode === 'ai' ? 'on' : ''} />AI explanation</button><button type="button" role="menuitemradio" aria-checked={settings.explanationMode === 'stockfish'} className={settings.explanationMode === 'stockfish' ? 'active' : ''} onClick={() => { updateAppSetting('explanationMode', 'stockfish'); setArrowsMenuOpen(false); setExplanationSectionOpen(false); }}><i aria-hidden="true" className={settings.explanationMode === 'stockfish' ? 'on' : ''} />Stockfish explanation</button></>}</div>}</div></div><aside className="review-move-panel"><section className="review-move-section"><div className="section-heading"><h2>Moves</h2><span>{guidedState.totalPlies ?? guidedState.items.filter(item => item.ply > 0).length} moves</span>{reviewFilterActive && <button type="button" className="review-clear-filter" onClick={() => setReview(reviewSource, { filter: { color: null, label: null } })}>Show all moves</button>}</div><div className="review-move-strip" ref={reviewMoveStripRef}>{reviewNavIndexes.filter(index => index > 0).map(index => { const item = guidedState.items[index]; return <button key={item.id || `ply-${item.ply}`} className={guidedState.index === index ? 'active' : ''} onClick={() => jumpToReview(index)}><span>{reviewPlyNotation(item)}</span><small className={`grade-${(item.label || 'pending').toLowerCase()}`}>{item.label || (item.status === 'failed' ? 'Unavailable' : 'Evaluating')}</small></button>; })}</div></section></aside><ReviewOpeningPanel openingFen={reviewOpeningFen} openingMoves={reviewOpeningMoves} gameKey={reviewGameKey} /></div></div>
      </section>}
      {view === 'summary' && summaryReview.isGameReview && summaryReview.items.length > 0 && <section className="game-summary-page">
        <div className="game-review-heading game-summary-head"><div className="page-intro ob-style-intro game-review-intro"><h1>Game Analysis</h1><span className="eyebrow">CHECK YOUR GAME</span></div></div>
        <div className="game-summary-layout">
          <div className="game-summary-board-col">
            <GamePreviewBoard items={summaryReview.items} orientation={orientation} players={summaryPlayers} />
          </div>
          <div className="game-summary-analysis">
            <ReviewSummary items={summaryReview.items} ready={summaryReview.progress === null && summaryReview.integrity?.valid !== false} activeFilter={summaryReview.filter} onFilter={filter => setReview(reviewSource, { filter })} analyzedDepth={summaryReview.analyzedDepth} accuracy={summaryReview.accuracy} totalPlies={summaryReview.totalPlies ?? summaryReview.items.filter(item => item.ply > 0).length} counts={summaryReview.counts} phases={summaryReview.phases} players={summaryPlayers} onStart={() => startGuidedReview(reviewSource)} />
          </div>
        </div>
      </section>}
    </> : view === 'ownboard' ? <OwnBoard orientation={orientation} onFlip={() => setOrientation(value => value === 'white' ? 'black' : 'white')} showCoordinates={settings.showCoordinates} /> : <div className="workspace">
      <section className="play-area">
        <div className="opponent-strip">
          {renderPlayAvatar(topColor)}
          <div className="player-meta"><strong>{topName}</strong><span>{topLabel}{mode === 'computer' ? ` · ${timeControl.group}` : ''}</span></div>
          <span className={`player-clock ${liveTurn === topColor && !gameFinished && previewIndex === null ? 'clock-active' : ''} ${flaggedColor === topColor ? 'clock-flagged' : ''}`}>{clockText(topColor)}</span>
        </div>
        <div className="board-stage" key="active-game-board">
          <ChessBoard position={position} selectedSquare={selectedSquare} legalMoves={legalMoves} lastMove={lastMove} onSquareClick={handleSquareClick} onMoveDrop={handleBoardDrop} canDrag={canDragPieces} orientation={orientation} showCoordinates={settings.showCoordinates} />
          {pendingPromotion && (
            <div className="ob-promotion" role="dialog" aria-label="Choose promotion piece">
              <span>Promote to</span>
              <div className="ob-promo-row">
                {(['queen', 'rook', 'bishop', 'knight'] as PieceType[]).map(type => (
                  <button
                    key={type}
                    type="button"
                    onClick={() => completePromotion(type)}
                    title={`Promote to ${type}`}
                    aria-label={`Promote to ${type}`}
                  >
                    <img src={pieceUrl(settings.pieceSet, pendingPromotion.color, type)} alt="" draggable={false} />
                    <small>{type}</small>
                  </button>
                ))}
              </div>
              <button type="button" className="ob-promo-cancel" onClick={cancelPromotion}>Cancel</button>
            </div>
          )}
        </div>
        {gameFinished ? <div className="account-preview-controls board-preview-controls">
          <button type="button" onClick={() => jumpBoardPreview(0)} disabled={displayedPly <= 0} title="Starting position" aria-label="Starting position">⏮</button>
          <button type="button" onClick={() => jumpBoardPreview(displayedPly - 1)} disabled={displayedPly <= 0}>← Previous</button>
          <span className="account-preview-ply">{displayedPly === 0 ? 'Starting position' : `${Math.ceil(displayedPly / 2)}${displayedPly % 2 === 1 ? '.' : '…'} ${moveHistory[displayedPly - 1]?.san || ''}`} · move {displayedPly} / {moveHistory.length}</span>
          <button type="button" onClick={() => jumpBoardPreview(displayedPly + 1)} disabled={displayedPly >= moveHistory.length}>Next →</button>
          <button type="button" onClick={() => jumpBoardPreview(moveHistory.length)} disabled={displayedPly >= moveHistory.length} title="Final position" aria-label="Final position">⏭</button>
        </div> : <div className="board-action-row">
          <button type="button" onClick={handlePreviewBackward} disabled={!canGoBackward} title="Go back one move (preview)"><span className="btn-icon">←</span></button>
          <button type="button" onClick={handlePreviewForward} disabled={!canGoForward} title="Go forward one move (preview)"><span className="btn-icon">→</span></button>
          <button type="button" onClick={handleUndo} disabled={!canUndoNow} title={undoTitle}>↶</button>
        </div>}
        <div className="player-strip">
          {renderPlayAvatar(bottomColor)}
          <div className="player-meta"><strong>{bottomLabel}</strong><span>{previewIndex !== null && !gameFinished ? 'Viewing an earlier position' : gameFinished ? 'Game over' : mode === 'online' ? onlineRatingLabel(bottomColor) : mode === 'computer' ? colorWord(bottomColor) : localTurnLabel(bottomColor)}</span></div>
          <span className={`player-clock ${liveTurn === bottomColor && !gameFinished && previewIndex === null ? 'clock-active' : ''} ${flaggedColor === bottomColor ? 'clock-flagged' : ''}`}>{clockText(bottomColor)}</span>
        </div>
      </section>

      <aside className="side-panel">
        {mode === 'online' && onlineGame && <section className="online-game-card" aria-label="Online game controls">
          <div className="section-heading"><h2>Online game</h2><span>{onlineGame.rated ? 'Rated' : 'Casual'} · {onlineGame.variant}</span></div>
          <div className="online-game-meta">
            <span>You play <strong>{colorWord(onlineMyColor)}</strong></span>
            <span>{onlineGame.speed ? onlineGame.speed.charAt(0).toUpperCase() + onlineGame.speed.slice(1) : onlineGame.variant}{!onlineIsDailyGame && onlineGame.clock?.initial ? ` · ${Math.round((onlineGame.clock.initial / 60000) * 100) / 100} + ${Math.round((onlineGame.clock.increment || 0) / 1000)}` : ''}</span>
          </div>
          {onlineGame.opponentGone && !onlineFinished && <div className="online-offer-banner"><span>Opponent left the game.</span><button type="button" onClick={() => void sendOnlineAction('claim-victory')}>Claim win</button></div>}
          {onlineDrawOfferByOpponent && !onlineFinished && <div className="online-offer-banner"><span>Opponent offers a draw.</span><span className="online-offer-actions"><button type="button" onClick={() => void sendOnlineAction('draw-yes')}>Accept</button><button type="button" onClick={() => void sendOnlineAction('draw-no')}>Decline</button></span></div>}
          {onlineTakebackByOpponent && !onlineFinished && <div className="online-offer-banner"><span>Opponent asks for a takeback.</span><span className="online-offer-actions"><button type="button" onClick={() => void sendOnlineAction('takeback-yes')}>Accept</button><button type="button" onClick={() => void sendOnlineAction('takeback-no')}>Decline</button></span></div>}
          {onlineDrawOfferByMe && !onlineDrawOfferByOpponent && !onlineFinished && <p className="online-offer-note">Draw offer sent.</p>}
          {onlineTakebackByMe && !onlineTakebackByOpponent && !onlineFinished && <p className="online-offer-note">Takeback offer sent.</p>}
          {onlinePendingMove && !onlineFinished && <p className="online-offer-note">Sending move to Lichess…</p>}
          {onlineActionError && <p className="online-error" role="alert">{onlineActionError}</p>}
          {!onlineFinished && <div className="online-actions">
            {moveHistory.length < 2
              ? <button type="button" className="online-action-danger" onClick={() => { if (window.confirm('Abort this online game?')) void sendOnlineAction('abort'); }}>Abort</button>
              : <button type="button" className="online-action-danger" onClick={() => { if (window.confirm('Resign this online game?')) void sendOnlineAction('resign'); }}>Resign</button>}
            <button type="button" disabled={onlineDrawOfferByMe || onlineDrawOfferByOpponent || onlinePendingMove} onClick={() => void sendOnlineAction('draw-yes')}>Offer draw</button>
            <button type="button" disabled={onlineTakebackByMe || onlineTakebackByOpponent || onlinePendingMove} onClick={() => void sendOnlineAction('takeback-yes')}>Offer takeback</button>
          </div>}
          <p className="online-fairplay-note">Fair play: engine help is off while you play online.</p>
        </section>}
        <section className="moves-section"><div className="section-heading"><h2>Moves</h2><span>{Math.ceil(moveHistory.length / 2)} moves</span></div><div className="move-list">{moveHistory.length ? Array.from({ length: Math.ceil(moveHistory.length / 2) }, (_, row) => <div className="move-row" key={row}><span className="move-index">{row + 1}.</span><span className={displayedPly === row * 2 + 1 ? 'current-move' : ''}>{moveHistory[row * 2]?.san}{moveHistory[row * 2]?.san?.endsWith('#') && <small className="checkmate-move-label">Checkmate</small>}</span><span className={displayedPly === row * 2 + 2 ? 'current-move' : ''}>{moveHistory[row * 2 + 1]?.san || ''}{moveHistory[row * 2 + 1]?.san?.endsWith('#') && <small className="checkmate-move-label">Checkmate</small>}</span></div>) : <div className="empty-moves">Your game moves will appear here.</div>}</div></section>
        <div className="fen-row"><code title={currentFEN}>{currentFEN}</code><button onClick={copyFen}>Copy FEN</button><button onClick={downloadPgn}>Export PGN</button></div>
        {controlMode === 'computer-active' && computerError && !computerThinking && turn !== playerColor && <div className="turn-banner"><span className="turn-indicator flag-indicator" />{computerError}<button onClick={() => { setComputerError(null); setComputerAttempt(value => value + 1); }}>Retry Stockfish</button></div>}
        {view === 'play' && gameFinished && <div className="postgame-card"><AnalysisEngineSettings depth={analysisDepth} onDepthChange={setAnalysisDepth} onReanalyse={analyzeFinishedGame} canReanalyse={moveHistory.length > 0 && pgnReview.progress === null} /><div className="postgame-actions"><button className="primary-action" onClick={analyzeFinishedGame} disabled={!moveHistory.length || pgnReview.progress !== null}>Game Analysis</button><button type="button" className="stop-analysis-button" onClick={() => stopActiveAnalysis('pgn')} disabled={pgnReview.progress === null}>Stop Analysis</button></div>{hasPlayPreviousAnalysis && <button type="button" className="review-back-summary postgame-previous-analysis" onClick={openPlayPreviousAnalysis}>See Previous Analysis</button>}{postgameProgress && <SmoothReviewProgress progress={postgameProgress} className="postgame-progress" withBar />}{pgnReview.error && <p className="error-message">{pgnReview.error}</p>}</div>}
      </aside>
    </div>}
    {view === 'play' && playStarted && gameFinished && !resultDialogDismissed && <div className="game-result-overlay"><section className="game-result-dialog" role="dialog" aria-modal="true" aria-labelledby="game-result-title"><span className="eyebrow">GAME ENDED</span><h2 id="game-result-title">{resultTitle}</h2><p>{mode === 'online' ? onlineResultText : winnerColor === null ? 'The game is a draw.' : mode === 'computer' ? `${winnerColor === playerColor ? 'You' : 'Stockfish'} won as ${winnerColor}.` : `${winnerColor === 'white' ? 'White' : 'Black'} won.`}</p><div className="game-result-actions"><button className="primary-action" onClick={() => setResultDialogDismissed(true)}>Back to board</button><button className="quiet-action" onClick={openNewGameSettings}>New game</button></div></section></div>}
    {pendingGameExit && <div className="game-exit-overlay"><section className="game-exit-dialog" role="alertdialog" aria-modal="true" aria-labelledby="game-exit-title" aria-describedby="game-exit-message"><span className="eyebrow">MATCH IN PROGRESS</span><h2 id="game-exit-title">Leave this game?</h2><p id="game-exit-message">{pendingGameExit.message}</p><div className="game-exit-actions"><button className="game-exit-confirm" onClick={confirmGameExit}>Exit</button><button className="primary-action" autoFocus onClick={() => setPendingGameExit(null)}>Play</button></div></section></div>}
  </main>;
}

export default App;