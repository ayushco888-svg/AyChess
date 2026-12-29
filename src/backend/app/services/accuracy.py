"""Lichess accuracy calculation for AyChess.

This mirrors the official Lichess implementation:
- scalachess `eval.scala` (WinPercent)
- lila `AccuracyPercent.scala` (move and game accuracy)
- scalalib `Maths.scala` (standardDeviation, weightedMean, harmonicMean)
"""
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import chess

# Lichess caps evaluations at +/- 10 pawns (Eval.Cp.CEILING) before
# converting them to winning chances. Mate scores use the same cap.
CP_CEILING = 1000
WIN_CHANCES_MULTIPLIER = -0.00368208
ACCURACY_A = 103.1668100711649
ACCURACY_K = -0.04354415386753951
ACCURACY_B = -3.166924740191411

# One position evaluation from White's point of view.
# cp: centipawns for White. mate: forced mate for White (positive = White mates).
WhiteEval = Tuple[Optional[int], Optional[int]]


@dataclass
class AccuracyResult:
    """Game accuracy per color (0-100) and per-move accuracy from the mover's view."""
    white: Optional[float] = None
    black: Optional[float] = None
    moves: List[Optional[float]] = field(default_factory=list)
    white_win_percent: List[Optional[float]] = field(default_factory=list)


def win_percent_from_cp(cp: int) -> float:
    """Convert White centipawns to winning chances in [0, 100]."""
    ceiled = max(-CP_CEILING, min(CP_CEILING, int(cp)))
    winning_chances = 2.0 / (1.0 + math.exp(WIN_CHANCES_MULTIPLIER * ceiled)) - 1.0
    winning_chances = max(-1.0, min(1.0, winning_chances))
    return 50.0 + 50.0 * winning_chances


def win_percent_from_eval(cp: Optional[int], mate: Optional[int]) -> Optional[float]:
    """Convert a White-perspective evaluation to winning chances."""
    if mate is not None:
        return win_percent_from_cp(CP_CEILING if mate > 0 else -CP_CEILING)
    if cp is None:
        return None
    return win_percent_from_cp(cp)


def accuracy_from_win_percents(before: float, after: float) -> float:
    """Accuracy of one move from the mover's winning chances before and after."""
    if after >= before:
        return 100.0
    drop = before - after
    raw = ACCURACY_A * math.exp(ACCURACY_K * drop) + ACCURACY_B + 1.0
    return max(0.0, min(100.0, raw))


def _standard_deviation(values: Sequence[float]) -> float:
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return math.sqrt(variance)


def _weighted_mean(pairs: Sequence[Tuple[float, float]]) -> Optional[float]:
    if not pairs:
        return None
    total_weight = sum(weight for _, weight in pairs)
    if total_weight == 0:
        return None
    return sum(value * weight for value, weight in pairs) / total_weight


def _harmonic_mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return len(values) / sum(1.0 / max(1.0, value) for value in values)


def game_accuracy(
    evals: Sequence[WhiteEval],
    start_color: str = "white",
) -> AccuracyResult:
    """Calculate Lichess-style game accuracy and per-move accuracy.

    `evals` must contain the evaluation of every position, starting with the
    starting position and followed by one evaluation after each move.
    """
    white_first = start_color != "black"
    win_percents = [win_percent_from_eval(cp, mate) for cp, mate in evals]
    result = AccuracyResult(white_win_percent=win_percents)

    count = len(win_percents)
    if count < 2:
        return result

    window_size = max(2, min(8, (count - 1) // 10))

    # Lichess pads the start with copies of the first window, then slides.
    windows: List[List[Optional[float]]] = []
    actual_window = min(window_size, count)
    for _ in range(max(0, actual_window - 2)):
        windows.append(win_percents[:window_size])
    for start in range(0, count - window_size + 1):
        windows.append(win_percents[start:start + window_size])

    weights: List[Optional[float]] = []
    for window in windows:
        if any(value is None for value in window):
            weights.append(None)
        else:
            deviation = _standard_deviation([value for value in window if value is not None])
            weights.append(max(0.5, min(12.0, deviation)))

    weighted_by_color: dict[str, List[Tuple[float, float]]] = {"white": [], "black": []}
    plain_by_color: dict[str, List[float]] = {"white": [], "black": []}

    for index in range(count - 1):
        previous = win_percents[index]
        following = win_percents[index + 1]
        weight = weights[index] if index < len(weights) else None
        mover_is_white = (index % 2 == 0) == white_first
        color = "white" if mover_is_white else "black"

        if previous is None or following is None:
            result.moves.append(None)
            continue

        if mover_is_white:
            before, after = previous, following
        else:
            before, after = following, previous

        move_accuracy = accuracy_from_win_percents(before, after)
        result.moves.append(move_accuracy)

        if weight is not None:
            weighted_by_color[color].append((move_accuracy, weight))
            plain_by_color[color].append(move_accuracy)

    def color_accuracy(color: str) -> Optional[float]:
        weighted = _weighted_mean(weighted_by_color[color])
        harmonic = _harmonic_mean(plain_by_color[color])
        if weighted is None or harmonic is None:
            return None
        return (weighted + harmonic) / 2.0

    white = color_accuracy("white")
    black = color_accuracy("black")
    # Lichess returns no game accuracy until both sides have moved.
    if white is not None and black is not None:
        result.white = white
        result.black = black
    return result


# ---------------------------------------------------------------------------
# Accuracy by game phase (opening / middlegame / endgame).
# Mirrors lila `AccuracyPercent.phaseAccuracies` and scalachess `Divider`.
# ---------------------------------------------------------------------------

ALL_OCCUPIED = (1 << 64) - 1
SMALL_SQUARE = 0x0303
MIXEDNESS_REGIONS = [
    (SMALL_SQUARE << (x + 8 * y)) & ALL_OCCUPIED
    for y in range(7)
    for x in range(7)
]


def _mixed_score(y: int, white: int, black: int) -> int:
    if white == 0:
        if black == 1:
            return 1 + y
        if black == 2:
            return 2 + (6 - y) if y < 6 else 0
        if black == 3:
            return 3 + (7 - y) if y < 7 else 0
        if black == 4:
            return 3 + (7 - y) if y < 7 else 0
        return 0
    if white == 1:
        if black == 0:
            return 1 + (8 - y)
        if black == 1:
            return 5 + abs(4 - y)
        if black == 2:
            return 4 + (7 - y)
        if black == 3:
            return 5 + (7 - y)
        return 0
    if white == 2:
        if black == 0:
            return 2 + (y - 2) if y > 2 else 0
        if black == 1:
            return 4 + (y - 1)
        if black == 2:
            return 7
        return 0
    if white == 3:
        if black == 0:
            return 3 + (y - 1) if y > 1 else 0
        if black == 1:
            return 5 + (y - 1)
        return 0
    if white == 4:
        if black == 0:
            return 3 + (y - 1) if y > 1 else 0
        return 0
    return 0


def _majors_and_minors(board: chess.Board) -> int:
    pieces = board.occupied & ~(board.kings | board.pawns)
    return int(pieces).bit_count()


def _backrank_sparse(board: chess.Board) -> bool:
    white_back = int(board.occupied_co[chess.WHITE] & chess.BB_RANK_1).bit_count()
    black_back = int(board.occupied_co[chess.BLACK] & chess.BB_RANK_8).bit_count()
    return white_back < 4 or black_back < 4


def _mixedness(board: chess.Board) -> int:
    white = int(board.occupied_co[chess.WHITE])
    black = int(board.occupied_co[chess.BLACK])
    total = 0
    for index, region in enumerate(MIXEDNESS_REGIONS):
        y = index // 7 + 1
        total += _mixed_score(y, (white & region).bit_count(), (black & region).bit_count())
    return total


def division_from_boards(boards: Sequence[chess.Board]) -> Tuple[Optional[int], Optional[int]]:
    """Return (middle_ply, end_ply) using the scalachess Divider rules."""
    middle: Optional[int] = None
    for index, board in enumerate(boards):
        if (
            _majors_and_minors(board) <= 10
            or _backrank_sparse(board)
            or _mixedness(board) > 150
        ):
            middle = index
            break
    end: Optional[int] = None
    if middle is not None:
        for index, board in enumerate(boards):
            if _majors_and_minors(board) <= 6:
                end = index
                break
    if end is not None and middle is not None and not middle < end:
        middle = None
    return middle, end


def phase_accuracies(
    evals: Sequence[WhiteEval],
    start_color: str,
    middle: Optional[int],
    end: Optional[int],
) -> Dict[str, Dict[str, Optional[float]]]:
    """Accuracy per color inside opening, middlegame and endgame.

    Same slicing as lila `AccuracyPercent.phaseAccuracies`: a position info
    belongs to a phase when its own ply or the next ply is in that phase,
    then the normal game accuracy is computed on that slice.
    """
    empty = {"white": None, "black": None}
    phases: Dict[str, Dict[str, Optional[float]]] = {
        "opening": dict(empty), "middlegame": dict(empty), "endgame": dict(empty),
    }
    if middle is None or len(evals) < 2:
        return phases

    def phase_of(ply: int) -> str:
        if ply < middle:
            return "opening"
        if end is not None and end <= ply:
            return "endgame"
        return "middlegame"

    last_index = len(evals) - 1
    for phase in ("opening", "middlegame", "endgame"):
        indexes = [
            i for i in range(len(evals))
            if phase_of(i) == phase or phase_of(min(i + 1, last_index + 1)) == phase
        ]
        if not indexes:
            continue
        first = indexes[0]
        last = indexes[-1]
        slice_evals = list(evals[first:last + 1])
        slice_start = start_color if first % 2 == 0 else ("black" if start_color == "white" else "white")
        result = game_accuracy(slice_evals, slice_start)
        phases[phase] = {"white": result.white, "black": result.black}
    return phases
