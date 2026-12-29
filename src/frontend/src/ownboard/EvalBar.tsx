import type { OwnEngineResponse } from './types';
import type { PieceColor } from '../types/chess';

// Same winning-chances formula as the review pipeline (Lichess eval.scala).
// White winning chances in percent, in [0, 100]. Black = 100 - White.
const CP_CEILING = 1000;
const WIN_CHANCES_MULTIPLIER = -0.00368208;

export function winPercentFromCp(cp: number): number {
  const ceiled = Math.max(-CP_CEILING, Math.min(CP_CEILING, Math.round(cp)));
  const chances = 2 / (1 + Math.exp(WIN_CHANCES_MULTIPLIER * ceiled)) - 1;
  const clamped = Math.max(-1, Math.min(1, chances));
  return 50 + 50 * clamped;
}

/** White win percent from a Stockfish result whose score is from the side-to-move view. */
export function whiteWinPercentFromResult(result: OwnEngineResponse | null, fen: string): number | null {
  // Never show an evaluation that belongs to a different position.
  if (!result || result.fen !== fen) return null;
  const side = result.side_to_move || (fen.split(' ')[1] === 'b' ? 'black' : 'white');
  const flip = side === 'black' ? -1 : 1;
  const mate = result.evaluation_mate;
  if (mate !== null && mate !== undefined) {
    return mate * flip > 0 ? 100 : 0;
  }
  const cp = result.evaluation_cp;
  if (cp === null || cp === undefined) return null;
  return winPercentFromCp(cp * flip);
}

export interface EvalBarProps {
  result: OwnEngineResponse | null;
  fen: string;
  orientation: PieceColor;
  isCheckmate: boolean;
  isDraw: boolean;
  turn: PieceColor;
}

export function EvalBar({ result, fen, orientation, isCheckmate, isDraw, turn }: EvalBarProps) {
  let whitePct: number | null;
  if (isCheckmate) {
    // The side to move is mated, so the other side wins.
    whitePct = turn === 'black' ? 100 : 0;
  } else if (isDraw) {
    whitePct = 50;
  } else {
    whitePct = whiteWinPercentFromResult(result, fen);
  }
  const hasEval = whitePct !== null;
  const white = Math.max(0, Math.min(100, whitePct === null ? 50 : whitePct));
  const black = 100 - white;

  // Bottom of the bar follows the board orientation, like Chess.com.
  const bottomIsWhite = orientation === 'white';
  const topPct = bottomIsWhite ? black : white;
  const bottomPct = 100 - topPct;
  const topColor = bottomIsWhite ? 'black' : 'white';
  const bottomColor = bottomIsWhite ? 'white' : 'black';

  const label = hasEval
    ? `Evaluation bar: White ${white.toFixed(1)} percent, Black ${black.toFixed(1)} percent.`
    : 'Evaluation bar: waiting for Stockfish.';

  return (
    <div className={`ob-eval-bar${hasEval ? '' : ' pending'}`} role="img" aria-label={label} title={label}>
      <div className={`ob-eval-seg ${topColor}`} style={{ height: `${topPct}%` }} />
      <div className={`ob-eval-seg ${bottomColor}`} style={{ height: `${bottomPct}%` }} />
      <i className="ob-eval-mid" aria-hidden="true" />
    </div>
  );
}
