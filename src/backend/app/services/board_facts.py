"""Board facts layer for the AyChess coach.

Reads a position with python-chess (no engine) and returns plain chess facts:
tactics (fork, pin, skewer, discovered attack, hanging pieces, back-rank
check, overloaded defender, decoy, trapped piece), threats, king safety,
pawn structure, piece activity, development and material.

Every fact carries a short simple-English text with the real squares, written
from the player's point of view: "your" for the player's pieces and "the
opponent's" for the other side.  The brain and the LLM can then talk about the
concrete thing on the board without guessing whose piece it is.

The data is derived only from the board, the played move and the engine's
best line.  Nothing is invented: when a scan fails or is unsure, the fact is
left out.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import chess

PIECE_NAMES = {
    chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop",
    chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king",
}
PIECE_VALUES = {
    chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
    chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0,
}
MINOR_PIECES = (chess.KNIGHT, chess.BISHOP)
SLIDERS = (chess.BISHOP, chess.ROOK, chess.QUEEN)


def _name(sq: int) -> str:
    return chess.square_name(sq)


def _pname(board: chess.Board, sq: int) -> str:
    piece = board.piece_at(sq)
    if piece is None:
        return "piece"
    return PIECE_NAMES.get(piece.piece_type, "piece")


def _val(board: chess.Board, sq: int) -> int:
    piece = board.piece_at(sq)
    return PIECE_VALUES.get(piece.piece_type, 0) if piece else 0


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _owner(owner_color: bool, mover_color: bool) -> str:
    return "your" if owner_color == mover_color else "the opponent's"


def _square_color_name(sq: int) -> str:
    """'light' or 'dark' square color using standard chessboard parity."""
    return "light" if (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1 else "dark"


def _bishop_color_label(sq: int) -> str:
    """'light-squared bishop' or 'dark-squared bishop'."""
    return f"{_square_color_name(sq)}-squared bishop"


def _detailed_piece_name(board: chess.Board, sq: int) -> str:
    piece = board.piece_at(sq)
    if piece is None:
        return "piece"
    if piece.piece_type == chess.BISHOP:
        return _bishop_color_label(sq)
    return PIECE_NAMES.get(piece.piece_type, "piece")


def _detailed_piece_ref(board: chess.Board, sq: int, mover_color: bool) -> str:
    """Like _piece_ref, but specifies light-squared/dark-squared for bishops."""
    piece = board.piece_at(sq)
    if piece is None:
        return f"the piece on {_name(sq)}"
    return f"{_owner(piece.color, mover_color)} {_detailed_piece_name(board, sq)} on {_name(sq)}"


def _ray_direction_name(dx: int, dy: int) -> str:
    if dx != 0 and dy != 0:
        return "diagonal"
    if dx == 0:
        return "file"
    return "rank"


def _blocked_rays(before: chess.Board, after: chess.Board, color: bool,
                  move: chess.Move, mover_color: bool) -> List[Dict[str, Any]]:
    """Detect when a move places a piece between an enemy slider and a target.

    A knight jumps and can never be blocked; only bishops, rooks, and queens
    produce rays that a blocker can shield against.
    """
    out: List[Dict[str, Any]] = []
    blocker_sq = move.to_square
    blocker_piece = after.piece_at(blocker_sq)
    if blocker_piece is None or blocker_piece.color != color:
        return out
    enemy = not color
    blocker_name = _detailed_piece_name(after, blocker_sq)
    owner = _owner(color, mover_color)
    seen = set()

    for slider_sq, slider in before.piece_map().items():
        if slider.color != enemy or slider.piece_type not in SLIDERS:
            continue
        if slider_sq == blocker_sq:
            continue
        f0, r0 = chess.square_file(slider_sq), chess.square_rank(slider_sq)
        fb, rb = chess.square_file(blocker_sq), chess.square_rank(blocker_sq)
        df, dr = fb - f0, rb - r0
        if df == 0 and dr == 0:
            continue
        if slider.piece_type == chess.BISHOP:
            if abs(df) != abs(dr):
                continue
        elif slider.piece_type == chess.ROOK:
            if df != 0 and dr != 0:
                continue
        else:  # queen
            if df != 0 and dr != 0 and abs(df) != abs(dr):
                continue
        step_x = 0 if df == 0 else (1 if df > 0 else -1)
        step_y = 0 if dr == 0 else (1 if dr > 0 else -1)
        direction = _ray_direction_name(step_x, step_y)

        # Ensure nothing stood between slider and blocker on `before`.
        clear = True
        f, r = f0 + step_x, r0 + step_y
        while (f, r) != (fb, rb):
            if before.piece_at(chess.square(f, r)) is not None:
                clear = False
                break
            f += step_x
            r += step_y
        if not clear:
            continue

        # Walk past blocker_sq to find the first friendly piece shielded on `before`.
        f, r = fb + step_x, rb + step_y
        while 0 <= f <= 7 and 0 <= r <= 7:
            tsq = chess.square(f, r)
            target = before.piece_at(tsq)
            if target is not None:
                if target.color == color and (
                    target.piece_type == chess.KING
                    or target.piece_type in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)
                ):
                    key = (slider_sq, tsq)
                    if key not in seen:
                        seen.add(key)
                        slider_ref = _detailed_piece_ref(before, slider_sq, mover_color)
                        target_ref = _detailed_piece_ref(after, tsq, mover_color)
                        text = (
                            f"{owner} {blocker_name} on {_name(blocker_sq)} blocks "
                            f"{slider_ref} from {target_ref} along the {direction}"
                        )
                        out.append({
                            "type": "blockedRay",
                            "blocker": {"piece": PIECE_NAMES[blocker_piece.piece_type], "square": _name(blocker_sq)},
                            "slider": {
                                "piece": PIECE_NAMES[slider.piece_type],
                                "square": _name(slider_sq),
                                "color": _square_color_name(slider_sq) if slider.piece_type == chess.BISHOP else None,
                            },
                            "target": {"piece": PIECE_NAMES[target.piece_type], "square": _name(tsq)},
                            "direction": direction,
                            "text": text,
                            "moverPiece": True,
                        })
                break
            f += step_x
            r += step_y

    # Put king-shielding rays first.
    out.sort(key=lambda item: 0 if (item.get("target") or {}).get("piece") == "king" else 1)
    return out


def _piece_ref(board: chess.Board, sq: int, mover_color: bool) -> str:
    """'your knight on d4' or 'the opponent's dark-squared bishop on e3'."""
    piece = board.piece_at(sq)
    if piece is None:
        return f"the piece on {_name(sq)}"
    return f"{_owner(piece.color, mover_color)} {_detailed_piece_name(board, sq)} on {_name(sq)}"


def _target_list(board: chess.Board, targets: List[Dict[str, Any]], mover_color: bool) -> str:
    """'the opponent's queen on f5 and rook on e6' with the owner said once."""
    names = [str(t.get("piece") or "") for t in targets]
    if len(targets) >= 2 and len(set(names)) == 1 and names[0]:
        # Two pawns (or two rooks) read much better grouped than as a list.
        first = board.piece_at(targets[0]["sq"])
        owner = _owner(first.color, mover_color) if first is not None else ""
        word = {2: "two", 3: "three", 4: "four"}.get(len(targets), str(len(targets)))
        sq_txt = " and ".join(_name(t["sq"]) for t in targets[:2])
        return f"{owner} {word} {names[0]}s on {sq_txt}".strip()
    parts: List[str] = []
    last_owner = None
    for t in targets:
        sq = t["sq"]
        piece = board.piece_at(sq)
        owner = _owner(piece.color, mover_color) if piece is not None else ""
        name = t["piece"]
        if parts and owner == last_owner:
            parts.append(f"{name} on {_name(sq)}")
        else:
            parts.append(f"{owner} {name} on {_name(sq)}".strip())
        last_owner = owner
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + f" and {parts[-1]}"


def _legal_defenders(board: chess.Board, color: bool, sq: int,
                     legal: Optional[set] = None) -> List[int]:
    """Defenders of `sq` that could legally recapture there.

    A piece pinned to its king cannot step away to defend, unless the
    recapture square lies on the pin line beyond it (it keeps blocking).
    """
    out: List[int] = []
    king = board.king(color)
    for d in board.attackers(color, sq):
        if board.piece_at(d) is None:
            continue
        try:
            pinned = bool(board.is_pinned(color, d))
        except Exception:
            pinned = False
        if not pinned or king is None:
            out.append(d)
            continue
        kf, kr = chess.square_file(king), chess.square_rank(king)
        df_, dr_ = chess.square_file(d) - kf, chess.square_rank(d) - kr
        sf, sr = chess.square_file(sq) - kf, chess.square_rank(sq) - kr
        if (df_ * sr - dr_ * sf) == 0 and (df_ * sf + dr_ * sr) > 0:
            if abs(sf) + abs(sr) > abs(df_) + abs(dr_):
                out.append(d)
    return out


# ---------------------------------------------------------------------------
# Ray helpers
# ---------------------------------------------------------------------------

_DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]


def _pinner_square(board: chess.Board, pinned_sq: int, king_sq: int,
                   pinner_color: bool) -> Optional[int]:
    """The slider that pins the piece on pinned_sq to the king on king_sq."""
    kf, kr = chess.square_file(king_sq), chess.square_rank(king_sq)
    pf, pr = chess.square_file(pinned_sq), chess.square_rank(pinned_sq)
    df, dr = pf - kf, pr - kr
    if df != 0 and dr != 0 and abs(df) != abs(dr):
        return None
    df = (df > 0) - (df < 0)
    dr = (dr > 0) - (dr < 0)
    if df == 0 and dr == 0:
        return None
    f, r = pf + df, pr + dr
    while 0 <= f <= 7 and 0 <= r <= 7:
        sq = chess.square(f, r)
        p = board.piece_at(sq)
        if p is not None:
            if p.color != pinner_color or p.piece_type not in SLIDERS:
                return None
            diagonal = bool(df and dr)
            if p.piece_type == chess.BISHOP and not diagonal:
                return None
            if p.piece_type == chess.ROOK and diagonal:
                return None
            return sq
        f += df
        r += dr
    return None


# ---------------------------------------------------------------------------
# Tactics
# ---------------------------------------------------------------------------

def _fork_targets(board: chess.Board, color: bool, sq: int) -> List[Dict[str, Any]]:
    """Enemy pieces attacked from sq that make a fork worth naming."""
    piece = board.piece_at(sq)
    if piece is None or piece.color != color:
        return []
    own_value = PIECE_VALUES.get(piece.piece_type, 0)
    enemy = not color
    targets: List[Dict[str, Any]] = []
    for target_sq in board.attacks(sq):
        target = board.piece_at(target_sq)
        if target is None or target.color == color:
            continue
        tv = PIECE_VALUES.get(target.piece_type, 0)
        is_king = target.piece_type == chess.KING
        loose = is_king or not board.attackers(enemy, target_sq)
        # If the target itself attacks the forking square, it can capture the
        # forker.  That only fails when the forker is defended and the target
        # is worth more (otherwise the target wins or trades favourably).
        if sq in board.attacks(target_sq):
            if not board.attackers(color, sq) or tv <= own_value:
                continue
        # A fork hits at least two things.  Each target is the king, or a
        # real piece, or worth at least as much as the attacker, or simply
        # undefended (a piece/queen fork on a loose piece wins it).  Pawns
        # and kings do not get extra credit for attacking loose pawns.
        counts = (
            is_king
            or tv >= 3
            or tv >= own_value
            or (loose and piece.piece_type not in (chess.PAWN, chess.KING))
        )
        if counts:
            targets.append({"square": _name(target_sq), "sq": target_sq,
                            "piece": PIECE_NAMES[target.piece_type],
                            "loose": bool(loose)})
    if len(targets) < 2:
        return []
    if piece.piece_type == chess.PAWN and all(t["piece"] in ("pawn", "bishop") for t in targets):
        return []
    return targets


def _attacked_by_color(board: chess.Board, color: bool) -> Dict[int, set]:
    """map: square -> set of attacker squares of `color`."""
    out: Dict[int, set] = {}
    for sq, piece in board.piece_map().items():
        if piece.color != color:
            continue
        for target in board.attacks(sq):
            out.setdefault(target, set()).add(sq)
    return out


def _winnable(board: chess.Board, color: bool, sq: int) -> bool:
    """True if `color` can win the enemy piece on `sq` (simple SEE check)."""
    piece = board.piece_at(sq)
    if piece is None or piece.color == color or piece.piece_type == chess.KING:
        return False
    attackers = board.attackers(color, sq)
    if not attackers:
        return False
    defenders = board.attackers(not color, sq)
    if not defenders:
        return True
    cheapest_att = min(_val(board, a) for a in attackers)
    cheapest_def = min(_val(board, d) for d in defenders)
    return cheapest_att < cheapest_def


def _find_mate_in_one(board: chess.Board, color: bool,
                      back_rank_only: bool = False) -> Optional[chess.Move]:
    """A checkmate in one move for `color` (side to move must be `color`)."""
    if board.turn != color:
        return None
    enemy_king = board.king(not color)
    king_rank = chess.square_rank(enemy_king) if enemy_king is not None else None
    for move in board.legal_moves:
        piece = board.piece_at(move.from_square)
        if piece is None or piece.color != color:
            continue
        if back_rank_only:
            if piece.piece_type not in (chess.ROOK, chess.QUEEN):
                continue
            if king_rank not in (0, 7) or chess.square_rank(move.to_square) != king_rank:
                continue
        if not board.gives_check(move):
            continue
        probe = board.copy(stack=False)
        try:
            probe.push(move)
        except Exception:
            continue
        if probe.is_checkmate():
            return move
    return None


def _promotion_move(board: chess.Board, color: bool) -> Optional[chess.Move]:
    """A legal promotion move for `color` (side to move must be `color`)."""
    if board.turn != color:
        return None
    for move in board.legal_moves:
        if move.promotion:
            piece = board.piece_at(move.from_square)
            if piece is not None and piece.color == color:
                return move
    return None


def _mate_ref_info(board_after: chess.Board, mover: bool) -> Optional[Dict[str, str]]:
    """Name the real mating piece: 'your queen on h7 delivers mate'."""
    king_sq = board_after.king(not mover)
    if king_sq is None:
        return None
    checkers = sorted(board_after.attackers(mover, king_sq))
    if not checkers:
        return None
    sq = checkers[0]
    piece = board_after.piece_at(sq)
    if piece is None:
        return None
    return {
        "square": _name(sq),
        "piece": PIECE_NAMES.get(piece.piece_type, "piece"),
        "text": f"{_piece_ref(board_after, sq, mover)} delivers mate",
    }


def _pawn_can_promote(board: chess.Board, sq: int, color: bool) -> bool:
    """True if the pawn on `sq` (one step from promoting) can promote next move."""
    if board.piece_at(sq) is None or board.piece_at(sq).piece_type != chess.PAWN:
        return False
    try:
        if board.is_pinned(color, sq):
            return False
    except Exception:
        pass
    promo_rank = 7 if color == chess.WHITE else 0
    advance = sq + (8 if color == chess.WHITE else -8)
    if 0 <= advance < 64 and board.piece_at(advance) is None:
        return True
    f = chess.square_file(sq)
    for df in (-1, 1):
        nf = f + df
        if 0 <= nf <= 7:
            target = board.piece_at(chess.square(nf, promo_rank))
            if target is not None and target.color != color:
                return True
    return False


def _backrank_verified(board: chess.Board, color: bool, king_sq: int) -> bool:
    """True when the back-rank check is mate, or every enemy reply still
    allows a rook or queen mate on the same back rank."""
    if board.is_checkmate():
        return True
    try:
        replies = list(board.legal_moves)
    except Exception:
        return False
    if not replies or len(replies) > 6:
        return False
    for reply in replies:
        probe = board.copy(stack=False)
        try:
            probe.push(reply)
        except Exception:
            return False
        if _find_mate_in_one(probe, color, back_rank_only=True) is None:
            return False
    return True


def _tactics_for(board: chess.Board, color: bool, moved_sq: Optional[int],
                 mover_color: bool, reply_san: Optional[str] = None) -> List[Dict[str, Any]]:
    """Tactics that `color` has in the current position.

    Texts are written from `mover_color`'s point of view.  When `color` is
    the mover, the texts say "your ..."; when `color` is the opponent (the
    opponent's reply), the texts say "the opponent's ...".
    """
    motifs: List[Dict[str, Any]] = []
    enemy = not color
    king_sq = board.king(enemy)
    i_am_mover = color == mover_color

    # --- Fork / double attack by the moved piece (or by any knight/pawn when
    # no moved square is given).
    fork_squares: List[int] = [moved_sq] if moved_sq is not None else []
    if moved_sq is None:
        fork_squares += [sq for sq, p in board.piece_map().items()
                         if p.color == color and p.piece_type in (chess.KNIGHT, chess.PAWN)]
    seen_forks = set()
    for sq in fork_squares:
        if sq is None or sq in seen_forks:
            continue
        piece = board.piece_at(sq)
        if piece is None:
            continue
        targets = _fork_targets(board, color, sq)
        if not targets:
            continue
        seen_forks.add(sq)
        all_loose = all(not board.attackers(enemy, t["sq"]) for t in targets)
        is_fork = bool(piece.piece_type in (chess.KNIGHT, chess.PAWN) or all_loose)
        kind = "fork" if is_fork else "doubleAttack"
        verb = "forks" if is_fork else "attacks"
        text = f"{_piece_ref(board, sq, mover_color)} {verb} {_target_list(board, targets, mover_color)}"
        motifs.append({
            "type": kind, "piece": PIECE_NAMES[piece.piece_type], "square": _name(sq),
            "targets": [{"piece": t["piece"], "square": t["square"]} for t in targets],
            "text": text,
            "moverPiece": bool(moved_sq is not None and sq == moved_sq),
        })

    # --- Pin: an enemy piece is pinned to its king by a slider of `color`.
    for sq, piece in board.piece_map().items():
        if piece.color != enemy or piece.piece_type == chess.KING:
            continue
        if king_sq is None:
            continue
        try:
            pinned = board.is_pinned(enemy, sq)
        except Exception:
            pinned = False
        if not pinned:
            continue
        slider = _pinner_square(board, sq, king_sq, color)
        if slider is None:
            continue
        if moved_sq is not None and slider != moved_sq:
            continue
        text = (
            f"{_piece_ref(board, slider, mover_color)} pins "
            f"{_piece_ref(board, sq, mover_color)} to the king on {_name(king_sq)}"
        )
        motifs.append({
            "type": "pin", "piece": PIECE_NAMES.get(board.piece_at(slider).piece_type, "piece"),
            "square": _name(slider),
            "target": {"piece": PIECE_NAMES[piece.piece_type], "square": _name(sq)},
            "text": text,
            "moverPiece": bool(moved_sq is not None and slider == moved_sq),
        })

    # --- Back-rank mate threat: a rook or queen checks the king on its back
    # rank, and the check is mate or every enemy reply still loses to a
    # back-rank mate.  A harmless back-rank check is not reported.
    if king_sq is not None and board.is_check() and board.turn == enemy:
        king_rank = chess.square_rank(king_sq)
        if king_rank in (0, 7):
            for checker_sq in sorted(board.attackers(color, king_sq)):
                cp = board.piece_at(checker_sq)
                if cp is None or cp.piece_type not in (chess.ROOK, chess.QUEEN):
                    continue
                if chess.square_rank(checker_sq) != king_rank:
                    continue
                if moved_sq is not None and checker_sq != moved_sq:
                    continue
                if not _backrank_verified(board, color, king_sq):
                    continue
                f_lo = max(0, chess.square_file(king_sq) - 1)
                f_hi = min(7, chess.square_file(king_sq) + 1)
                front_rank = king_rank + (1 if king_rank == 0 else -1)
                shield = 0
                for f in range(f_lo, f_hi + 1):
                    p = board.piece_at(chess.square(f, front_rank))
                    if p is not None and p.color == enemy and p.piece_type == chess.PAWN:
                        shield += 1
                mate_now = board.is_checkmate()
                if mate_now:
                    tail = ", and it is checkmate"
                elif shield >= 1:
                    tail = ", and the king's own pawns block it"
                else:
                    tail = ", and it is a mate threat"
                text = (
                    f"{_piece_ref(board, checker_sq, mover_color)} checks "
                    f"{_piece_ref(board, king_sq, mover_color)} on the back rank" + tail
                )
                motifs.append({
                    "type": "backRank", "piece": PIECE_NAMES[cp.piece_type],
                    "square": _name(checker_sq), "text": text,
                    "moverPiece": bool(moved_sq is not None and checker_sq == moved_sq),
                })
                break

    # --- Skewer: a slider hits an undefended piece, and a more valuable
    # piece stands behind it on the same line.  If the first piece is
    # defended (including by the piece behind it) the attack just trades, so
    # it is not a skewer.  A piece in front of the king is a pin, not a skewer.
    for sq, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type not in SLIDERS:
            continue
        if moved_sq is not None and sq != moved_sq:
            continue
        if piece.piece_type == chess.BISHOP:
            dirs = [d for d in _DIRS if d[0] and d[1]]
        elif piece.piece_type == chess.ROOK:
            dirs = [d for d in _DIRS if not (d[0] and d[1])]
        else:
            dirs = _DIRS
        f0, r0 = chess.square_file(sq), chess.square_rank(sq)
        for dx, dy in dirs:
            f, r = f0 + dx, r0 + dy
            first_sq = None
            first_piece = None
            while 0 <= f <= 7 and 0 <= r <= 7:
                tsq = chess.square(f, r)
                p = board.piece_at(tsq)
                if p is not None:
                    if p.color == color:
                        break
                    if first_sq is None:
                        first_sq, first_piece = tsq, p
                    else:
                        second_val = PIECE_VALUES.get(p.piece_type, 0)
                        first_val = PIECE_VALUES.get(first_piece.piece_type, 0)
                        king_front = first_piece.piece_type == chess.KING
                        ok = False
                        if king_front:
                            # King in front, a real piece behind: classic skewer.
                            ok = second_val >= 3
                        elif p.piece_type != chess.KING:
                            # An undefended piece in front, a bigger piece behind.
                            ok = (second_val > first_val and first_val >= 3
                                  and not board.attackers(enemy, first_sq))
                        if ok:
                            if king_front:
                                text = (
                                    f"{_piece_ref(board, sq, mover_color)} checks "
                                    f"{_piece_ref(board, first_sq, mover_color)}, and "
                                    f"{_piece_ref(board, tsq, mover_color)} stands behind it"
                                )
                            else:
                                text = (
                                    f"{_piece_ref(board, sq, mover_color)} attacks "
                                    f"{_piece_ref(board, first_sq, mover_color)}, and "
                                    f"{_piece_ref(board, tsq, mover_color)} stands behind it"
                                )
                            motifs.append({
                                "type": "skewer",
                                "piece": PIECE_NAMES[piece.piece_type],
                                "square": _name(sq),
                                "target": {"piece": PIECE_NAMES[first_piece.piece_type],
                                           "square": _name(first_sq)},
                                "behind": {"piece": PIECE_NAMES[p.piece_type], "square": _name(tsq)},
                                "text": text,
                                "moverPiece": bool(moved_sq is not None and sq == moved_sq),
                            })
                        break
                f += dx
                r += dy

    # --- Double check and smothered mate.
    if king_sq is not None and board.is_check() and board.turn == enemy:
        attackers = sorted(board.attackers(color, king_sq))
        if len(attackers) >= 2:
            refs = [f"{_piece_ref(board, a, mover_color)}" for a in attackers[:2]]
            motifs.append({
                "type": "doubleCheck", "square": _name(king_sq),
                "piece": _pname(board, attackers[0]),
                "text": f"{refs[0]} and {refs[1]} both check the king on {_name(king_sq)}",
                "moverPiece": bool(moved_sq is not None and moved_sq in attackers),
            })
        for a in attackers:
            ap = board.piece_at(a)
            if ap is None or ap.piece_type != chess.KNIGHT:
                continue
            if moved_sq is not None and a != moved_sq:
                continue
            kf, kr = chess.square_file(king_sq), chess.square_rank(king_sq)
            blocked = True
            for df in (-1, 0, 1):
                for dr in (-1, 0, 1):
                    if df == 0 and dr == 0:
                        continue
                    nf, nr = kf + df, kr + dr
                    if not (0 <= nf <= 7 and 0 <= nr <= 7):
                        continue
                    np = board.piece_at(chess.square(nf, nr))
                    if np is None or np.color != enemy:
                        blocked = False
                        break
                if not blocked:
                    break
            if blocked:
                motifs.append({
                    "type": "smotheredMate", "piece": "knight", "square": _name(a),
                    "text": (
                        f"{_piece_ref(board, a, mover_color)} checks "
                        f"{_piece_ref(board, king_sq, mover_color)}, and the king is trapped "
                        f"by its own pieces"
                    ),
                    "moverPiece": True,
                })

    # --- Trapped piece: an enemy piece is attacked and has no safe square.
    for sq, piece in board.piece_map().items():
        if piece.color != enemy or piece.piece_type not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            continue
        attackers = board.attackers(color, sq)
        if not attackers:
            continue
        if moved_sq is not None and moved_sq not in attackers:
            continue
        value = PIECE_VALUES.get(piece.piece_type, 0)
        defenders = board.attackers(enemy, sq)
        cheapest = min(_val(board, a) for a in attackers)
        if defenders and cheapest >= value:
            continue
        safe = False
        for d in board.attacks(sq):
            dp = board.piece_at(d)
            if dp is not None and dp.color == color:
                continue
            if dp is not None:
                # Capturing an enemy piece: safe when the square is not
                # defended (or only by something more valuable than this piece).
                defs = board.attackers(enemy, d)
                if not defs or min(_val(board, x) for x in defs) > value:
                    safe = True
                    break
            else:
                atk = board.attackers(color, d)
                if not atk or min(_val(board, x) for x in atk) > value:
                    safe = True
                    break
        if not safe:
            attacker_sq = min(attackers, key=lambda a: _val(board, a))
            motifs.append({
                "type": "trappedPiece", "piece": PIECE_NAMES[piece.piece_type],
                "square": _name(sq),
                "text": (
                    f"{_piece_ref(board, attacker_sq, mover_color)} attacks "
                    f"{_piece_ref(board, sq, mover_color)}, and it has no safe square"
                ),
                "moverPiece": bool(moved_sq is not None and moved_sq in attackers),
            })

    # --- Promotion threat: a pawn of `color` stands one step from promoting
    # and can really promote on the next move (the square is free, a capture
    # promotes, and the pawn is not pinned).
    promo_rank = 6 if color == chess.WHITE else 1
    for sq, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type != chess.PAWN:
            continue
        if chess.square_rank(sq) != promo_rank:
            continue
        if not _pawn_can_promote(board, sq, color):
            continue
        motifs.append({
            "type": "promotion", "piece": "pawn", "square": _name(sq),
            "text": f"{_piece_ref(board, sq, mover_color)} is one step from promotion",
            "moverPiece": bool(moved_sq is not None and sq == moved_sq),
        })

    # --- Overloaded defender: one enemy piece guards two valuable pieces,
    # and it is under pressure: the defender itself is attacked and one of
    # the pieces it guards is attacked too.
    for sq, piece in board.piece_map().items():
        if piece.color != enemy or piece.piece_type in (chess.PAWN, chess.KING):
            continue
        guarded = []
        for t in board.attacks(sq):
            tp = board.piece_at(t)
            if tp is None or tp.color != enemy or tp.piece_type == chess.KING:
                continue
            if PIECE_VALUES.get(tp.piece_type, 0) >= 3:
                guarded.append((t, tp))
        if len(guarded) < 2:
            continue
        if not board.attackers(color, sq):
            continue
        if not any(board.attackers(color, t) for t, _tp in guarded):
            continue
        if moved_sq is not None:
            moved_reaches = moved_sq in board.attackers(color, sq) or any(
                moved_sq in board.attackers(color, t) for t, _tp in guarded
            )
            if not moved_reaches:
                continue
        gparts = [f"the {PIECE_NAMES[tp.piece_type]} on {_name(t)}" for t, tp in guarded[:2]]
        attacked_guarded = [t for t, _tp in guarded if board.attackers(color, t)]
        if attacked_guarded:
            g_sq = attacked_guarded[0]
            g_piece = PIECE_NAMES[board.piece_at(g_sq).piece_type]
            atk_sq = min(board.attackers(color, g_sq), key=lambda a: _val(board, a))
            suffix = f", and {_piece_ref(board, atk_sq, mover_color)} attacks the {g_piece} on {_name(g_sq)}"
        else:
            atk_sq = min(board.attackers(color, sq), key=lambda a: _val(board, a))
            suffix = f", and {_piece_ref(board, atk_sq, mover_color)} attacks {_piece_ref(board, sq, mover_color)}"
        # When the overloaded defender is itself attacked and has no real
        # defender, the simple "attacks that piece, and no piece defends it"
        # fact is clearer than the overload story.
        if board.attackers(color, sq) and not _legal_defenders(board, enemy, sq):
            continue
        motifs.append({
            "type": "overloaded", "piece": PIECE_NAMES[piece.piece_type], "square": _name(sq),
            "text": (
                f"{_piece_ref(board, sq, mover_color)} guards both "
                f"{gparts[0]} and {gparts[1]}{suffix}"
            ),
            "moverPiece": bool(moved_sq is not None and moved_sq == sq),
        })

    return motifs


def _deflection(before: chess.Board, after: chess.Board, color: bool,
                move: chess.Move, mover_color: bool,
                reply_board: Optional[chess.Board] = None,
                reply_move: Optional[chess.Move] = None) -> List[Dict[str, Any]]:
    """Capturing the defender / deflecting a defender.

    The move takes or attacks a piece that guarded another enemy piece.  When
    the opponent's reply is known, the target must be really winnable in the
    position after that reply.
    """
    out: List[Dict[str, Any]] = []
    enemy = not color
    moved_piece = before.piece_at(move.from_square)
    moved_name = PIECE_NAMES.get(moved_piece.piece_type, "piece") if moved_piece else "piece"
    target_sq = move.to_square
    judge = reply_board if reply_board is not None else after
    owner = _owner(color, mover_color)
    enemy_owner = _owner(enemy, mover_color)
    was_capture = before.is_capture(move) or before.is_en_passant(move)

    if was_capture:
        cap_sq = (
            chess.square(chess.square_file(target_sq), chess.square_rank(move.from_square))
            if before.is_en_passant(move)
            else target_sq
        )
        cap_piece = before.piece_at(cap_sq)
        if cap_piece is not None and cap_piece.color == enemy:
            cap_name = PIECE_NAMES[cap_piece.piece_type]
            for t in before.attacks(cap_sq):
                tp = before.piece_at(t)
                if tp is None or tp.color != enemy or tp.piece_type not in (
                        chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
                    continue
                after_tp = after.piece_at(t)
                if after_tp is None or after_tp.color != enemy:
                    continue
                # The target must really fall after the opponent's best reply.
                if not _winnable(judge, color, t):
                    continue
                tgt_name = PIECE_NAMES[tp.piece_type]
                t_sq = _name(t)
                text = (
                    f"{owner} {moved_name} on {_name(target_sq)} takes {enemy_owner} {cap_name}, "
                    f"a guard of {enemy_owner} {tgt_name} on {t_sq}"
                )
                out.append({
                    "type": "capturingDefender", "piece": moved_name, "square": _name(target_sq),
                    "target": {"piece": tgt_name, "square": t_sq},
                    "text": text,
                    "moverPiece": True,
                })
                if not judge.attackers(enemy, t):
                    out.append({
                        "type": "deflection", "piece": moved_name, "square": _name(target_sq),
                        "target": {"piece": tgt_name, "square": t_sq},
                        "text": text + f", and that {tgt_name} is loose now",
                        "moverPiece": True,
                    })
                break

    # The moved piece attacks an enemy piece D that guards another enemy
    # piece V, and V is really winnable after the opponent's reply.
    for d in after.attacks(target_sq):
        dp = after.piece_at(d)
        if dp is None or dp.color != enemy or dp.piece_type in (chess.PAWN, chess.KING):
            continue
        if d == target_sq:
            continue
        for v in after.attacks(d):
            vp = after.piece_at(v)
            if vp is None or vp.color != enemy or vp.piece_type not in (
                    chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
                continue
            if PIECE_VALUES.get(vp.piece_type, 0) <= PIECE_VALUES.get(dp.piece_type, 0):
                continue
            if not _winnable(judge, color, v):
                continue
            defenders = judge.attackers(enemy, v)
            if defenders and defenders != {d}:
                continue
            out.append({
                "type": "deflection", "piece": moved_name, "square": _name(target_sq),
                "target": {"piece": PIECE_NAMES[vp.piece_type], "square": _name(v)},
                "text": (
                    f"your {moved_name} on {_name(target_sq)} attacks "
                    f"{_piece_ref(after, d, mover_color)}, "
                    f"the only guard of the {PIECE_NAMES[vp.piece_type]} on {_name(v)}"
                ),
                "moverPiece": True,
            })
            break

    # The opponent's reply moves a defender away, and the piece it guarded is
    # loose now (for example a check or capture pulls the guard off its post).
    if reply_move is not None and judge is not after:
        d_from = reply_move.from_square
        d_to = reply_move.to_square
        dp = after.piece_at(d_from)
        if (dp is not None and dp.color == enemy and dp.piece_type != chess.KING
                and d_from != target_sq):
            for v in after.attacks(d_from):
                vp = after.piece_at(v)
                if vp is None or vp.color != enemy or vp.piece_type not in (
                        chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
                    continue
                if v == d_to:
                    continue
                if d_to in judge.attackers(enemy, v):
                    continue
                if not _winnable(judge, color, v):
                    continue
                out.append({
                    "type": "deflection", "piece": moved_name, "square": _name(target_sq),
                    "target": {"piece": PIECE_NAMES[vp.piece_type], "square": _name(v)},
                    "text": (
                        f"{owner} {moved_name} on {_name(target_sq)} forces "
                        f"{_piece_ref(after, d_from, mover_color)} away, "
                        f"and {_piece_ref(judge, v, mover_color)} is loose now"
                    ),
                    "moverPiece": True,
                })
                break
    seen = set()
    unique = []
    for m in out:
        if m["text"] in seen:
            continue
        seen.add(m["text"])
        unique.append(m)
    return unique[:3]


def _tactic_hitting(board: chess.Board, color: bool, sq: int,
                    mover_color: bool) -> Optional[Dict[str, Any]]:
    """A tactic for `color` that uses the piece on `sq` as its target."""
    sq_name = _name(sq)
    for motif in _tactics_for(board, color, None, mover_color):
        kind = motif.get("type")
        if kind in ("fork", "doubleAttack"):
            if any(x.get("square") == sq_name for x in (motif.get("targets") or [])):
                return motif
        elif kind in ("skewer", "trappedPiece", "discoveredAttack", "discoveredCheck"):
            if (motif.get("target") or {}).get("square") == sq_name:
                return motif
    return None


def _decoy(after: chess.Board, color: bool, moved_to: Optional[int],
           opponent_reply_uci: Optional[str] = None, was_capture: bool = False,
           mover_color: Optional[bool] = None) -> List[Dict[str, Any]]:
    """Attraction / decoy: the moved piece is offered, the opponent takes it,
    and the mover then has a concrete payoff.

    The payoff must be one of: a tactic that hits the lured piece, a mate in
    one, or a promotion.  A plain recapture or an equal trade is not a decoy.
    Without the opponent's reply, only an offer made with check is reported.
    """
    if moved_to is None:
        return []
    if mover_color is None:
        mover_color = color
    piece = after.piece_at(moved_to)
    if piece is None or piece.color != color or piece.piece_type == chess.KING:
        return []
    enemy = not color
    i_am_mover = color == mover_color
    moved_name = PIECE_NAMES[piece.piece_type]
    moved_sq_name = _name(moved_to)
    if opponent_reply_uci:
        try:
            reply = chess.Move.from_uci(str(opponent_reply_uci))
        except ValueError:
            return []
        if reply not in after.legal_moves or reply.to_square != moved_to:
            return []
        if not (after.is_capture(reply) or after.is_en_passant(reply)):
            return []
        rp = after.piece_at(reply.from_square)
        if rp is None or rp.color != enemy:
            return []
        reply_board = after.copy()
        reply_board.push(reply)
        if reply_board.turn != color:
            return []
        payoff = None
        tactic = _tactic_hitting(reply_board, color, moved_to, mover_color)
        if tactic is not None:
            payoff = tactic.get("text")
        if not payoff:
            mate_move = _find_mate_in_one(reply_board, color)
            if mate_move is not None:
                payoff = "checkmate follows"
        if not payoff:
            promo = _promotion_move(reply_board, color)
            if promo is not None:
                payoff = f"your pawn on {chess.square_name(promo.from_square)} promotes next"
        if not payoff:
            return []
        if i_am_mover:
            text = (
                f"you offer your {moved_name} on {moved_sq_name}, the opponent's "
                f"{PIECE_NAMES[rp.piece_type]} on {_name(reply.from_square)} takes it, "
                f"and {payoff}"
            )
        else:
            text = (
                f"the opponent offers their {moved_name} on {moved_sq_name}, your "
                f"{PIECE_NAMES[rp.piece_type]} on {_name(reply.from_square)} takes it, "
                f"and {payoff}"
            )
        return [{
            "type": "decoy", "piece": moved_name, "square": moved_sq_name,
            "text": text, "moverPiece": True,
        }]
    # No reply line: only an offer made with check is safe to report.
    enemy_king = after.king(enemy)
    if enemy_king is None or not (after.is_check() and after.turn == enemy):
        return []
    if after.is_checkmate():
        return []
    # Only a legal capture can take the offer.
    legal_caps = [m for m in after.legal_moves
                  if m.to_square == moved_to
                  and (after.is_capture(m) or after.is_en_passant(m))]
    if not legal_caps:
        return []
    cap_move = min(legal_caps, key=lambda m: _val(after, m.from_square))
    cheapest_sq = cap_move.from_square
    if _val(after, cheapest_sq) >= PIECE_VALUES.get(piece.piece_type, 0):
        return []
    if not after.attackers(color, moved_to):
        return []
    a_name = _pname(after, cheapest_sq)
    if i_am_mover:
        text = (
            f"you offer your {moved_name} on {moved_sq_name}, and the opponent's "
            f"{a_name} on {_name(cheapest_sq)} can take it"
        )
    else:
        text = (
            f"the opponent offers their {moved_name} on {moved_sq_name}, and your "
            f"{a_name} on {_name(cheapest_sq)} can take it"
        )
    return [{
        "type": "decoy", "piece": moved_name, "square": moved_sq_name,
        "text": text, "moverPiece": True,
    }]


def _discovered_attack(before: chess.Board, after: chess.Board, color: bool,
                       moved_from: int, moved_to: int,
                       mover_color: bool) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    moved_piece = before.piece_at(moved_from)
    moved_name = _detailed_piece_name(before, moved_from) if moved_piece else "piece"
    pre = _attacked_by_color(before, color)
    post = _attacked_by_color(after, color)
    for sq, attackers in post.items():
        target = after.piece_at(sq)
        if target is None or target.color == color:
            continue
        if target.piece_type not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING):
            continue
        for a in attackers:
            if a in (moved_from, moved_to):
                continue
            ap = after.piece_at(a)
            if ap is None or ap.piece_type not in SLIDERS:
                continue
            if a in pre.get(sq, set()):
                continue
            is_check = target.piece_type == chess.KING
            out.append({
                "type": "discoveredCheck" if is_check else "discoveredAttack",
                "piece": PIECE_NAMES[ap.piece_type], "square": _name(a),
                "target": {"piece": PIECE_NAMES[target.piece_type], "square": _name(sq)},
                "text": (
                    f"{_owner(color, mover_color)} {moved_name} left {_name(moved_from)} and "
                    f"opened the line for {_piece_ref(after, a, mover_color)}, which now "
                    + (f"checks the king on {_name(sq)}" if is_check
                       else f"attacks {_piece_ref(after, sq, mover_color)}")
                ),
                "moverPiece": False,
            })
            break
    return out


def _hanging(board: chess.Board, color: bool, mover_color: Optional[bool] = None) -> List[Dict[str, Any]]:
    """Pieces of `color` that the enemy can win right now.

    `mover_color` controls the wording ("your ..." vs "the opponent's ...").
    When not given, pieces of `color` are called "your" pieces.
    """
    if mover_color is None:
        mover_color = color
    enemy = not color
    out: List[Dict[str, Any]] = []
    for sq, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type == chess.KING:
            continue
        attackers = [a for a in board.attackers(enemy, sq)
                     if board.piece_at(a) is not None
                     and board.piece_at(a).piece_type != chess.KING]
        if not attackers:
            continue
        cheapest = min(_val(board, a) for a in attackers)
        # A defender pinned to the king cannot recapture, so it does not save
        # the piece.
        defenders = _legal_defenders(board, color, sq)
        value = PIECE_VALUES.get(piece.piece_type, 0)
        attacker_sq = min(attackers, key=lambda a: _val(board, a))
        # The attacked piece can simply take the attacker when that attacker
        # is worth at least as much, so it is not really loose.
        try:
            pinned = board.is_pinned(color, sq)
        except Exception:
            pinned = False
        if not pinned and attacker_sq in board.attacks(sq) and _val(board, attacker_sq) >= value:
            continue
        if not defenders:
            if piece.piece_type == chess.PAWN and cheapest > 1:
                continue
            gain = value
        elif cheapest < value:
            gain = value - cheapest
        else:
            continue
        if gain < 2:
            continue
        own = _owner(color, mover_color)
        other = _owner(enemy, mover_color)
        out.append({
            "piece": PIECE_NAMES[piece.piece_type], "square": _name(sq),
            "attacker": _pname(board, attacker_sq), "attackerSquare": _name(attacker_sq),
            "gain": gain, "defended": bool(defenders),
            "text": (
                f"{own} {PIECE_NAMES[piece.piece_type]} on {_name(sq)} is attacked by "
                f"{other} {_pname(board, attacker_sq)} on {_name(attacker_sq)}"
                + ("" if defenders else " and no piece defends it")
            ),
        })
    out.sort(key=lambda h: -h["gain"])
    return out


def _moved_attacks(board: chess.Board, color: bool, sq: Optional[int],
                   mover_color: Optional[bool] = None) -> List[Dict[str, Any]]:
    if sq is None:
        return []
    if mover_color is None:
        mover_color = color
    out: List[Dict[str, Any]] = []
    for target_sq in board.attacks(sq):
        target = board.piece_at(target_sq)
        if target is None or target.color == color:
            continue
        ref = _piece_ref(board, target_sq, mover_color)
        out.append({
            "piece": PIECE_NAMES[target.piece_type], "square": _name(target_sq),
            "text": ref,
        })
    return out


# ---------------------------------------------------------------------------
# Position facts
# ---------------------------------------------------------------------------

def _material(board: chess.Board) -> Dict[str, Any]:
    white = black = 0
    for piece in board.piece_map().values():
        v = PIECE_VALUES.get(piece.piece_type, 0)
        if piece.color == chess.WHITE:
            white += v
        else:
            black += v
    return {"white": white, "black": black, "diffWhite": white - black}


def _material_word(diff: int) -> Optional[str]:
    if diff == 0:
        return "material is equal"
    side = "White" if diff > 0 else "Black"
    n = abs(diff)
    if n >= 9:
        return f"{side} is a queen ahead"
    if n >= 5:
        return f"{side} is a rook ahead"
    if n >= 3:
        return f"{side} is a piece ahead"
    if n >= 2:
        return f"{side} is two pawns ahead"
    return f"{side} is a pawn ahead"


def _king_safety(board: chess.Board, color: bool) -> Dict[str, Any]:
    king_sq = board.king(color)
    out: Dict[str, Any] = {"kingSquare": None, "shieldPawns": 0, "openFiles": [], "exposed": False}
    if king_sq is None:
        return out
    enemy = not color
    out["kingSquare"] = _name(king_sq)
    kf, kr = chess.square_file(king_sq), chess.square_rank(king_sq)
    out["castled"] = bool((color == chess.WHITE and kr == 0 and kf in (6, 2)) or
                          (color == chess.BLACK and kr == 7 and kf in (6, 2)))
    if out["castled"] or kr in (0, 7):
        front = kr + (1 if kr == 0 else -1)
        shield = 0
        for f in range(max(0, kf - 1), min(7, kf + 1) + 1):
            p = board.piece_at(chess.square(f, front))
            if p is not None and p.color == color and p.piece_type == chess.PAWN:
                shield += 1
        out["shieldPawns"] = shield
        for f in range(max(0, kf - 1), min(7, kf + 1) + 1):
            own_pawn = any(
                board.piece_at(chess.square(f, r)) is not None
                and board.piece_at(chess.square(f, r)).color == color
                and board.piece_at(chess.square(f, r)).piece_type == chess.PAWN
                for r in range(8)
            )
            if not own_pawn:
                out["openFiles"].append(chess.FILE_NAMES[f])
        out["exposed"] = bool(
            (out["castled"] and shield < 2 and out["openFiles"])
            or (not out["castled"] and shield == 0 and len(out["openFiles"]) >= 2)
        )
    near = board.attacks(king_sq) | {king_sq}
    attackers = 0
    for sq, piece in board.piece_map().items():
        if piece.color != enemy or piece.piece_type in (chess.PAWN, chess.KING):
            continue
        if board.attacks(sq) & near:
            attackers += 1
    out["attackersNearKing"] = attackers
    return out


def _pawns(board: chess.Board, color: bool) -> Dict[str, Any]:
    pawns = [sq for sq, p in board.piece_map().items() if p.color == color and p.piece_type == chess.PAWN]
    files: Dict[int, List[int]] = {}
    for sq in pawns:
        files.setdefault(chess.square_file(sq), []).append(chess.square_rank(sq))
    enemy = not color
    enemy_files: Dict[int, List[int]] = {}
    for sq, p in board.piece_map().items():
        if p.color == enemy and p.piece_type == chess.PAWN:
            enemy_files.setdefault(chess.square_file(sq), []).append(chess.square_rank(sq))

    doubled = [chess.FILE_NAMES[f] for f, ranks in files.items() if len(ranks) > 1]
    isolated = []
    for f in files:
        if (f - 1) not in files and (f + 1) not in files:
            isolated.append(chess.FILE_NAMES[f])
    passed: List[Dict[str, Any]] = []
    backward: List[Dict[str, Any]] = []
    for sq in pawns:
        f, r = chess.square_file(sq), chess.square_rank(sq)
        direction = 1 if color == chess.WHITE else -1
        blocked = False
        for ef, eranks in enemy_files.items():
            if abs(ef - f) > 1:
                continue
            for er in eranks:
                if (er - r) * direction > 0:
                    blocked = True
                    break
            if blocked:
                break
        if not blocked:
            dist = (7 - r) if color == chess.WHITE else r
            if dist <= 4:
                # Protected passer: a friendly pawn on an adjacent file sits
                # one step behind it, so it defends the pawn's next square.
                protected = False
                for df in (-1, 1):
                    defender_sq = chess.square(f + df, r - direction)
                    dp = board.piece_at(defender_sq)
                    if dp is not None and dp.color == color and dp.piece_type == chess.PAWN:
                        protected = True
                        break
                passed.append({"square": _name(sq), "steps": dist, "protected": protected})
        else:
            # Backward pawn: no friendly pawn on an adjacent file behind it can
            # ever defend it, while an enemy pawn ahead on an adjacent file can
            # attack it.  It is a permanent weakness on a semi-open file.
            defended_later = False
            for df in (-1, 1):
                for dr in range(1, 4):
                    behind = r - direction * dr
                    if behind < 0 or behind > 7:
                        break
                    if (f + df) in files and behind in files[f + df]:
                        defended_later = True
                        break
                if defended_later:
                    break
            attacked_later = False
            for df in (-1, 1):
                for er in enemy_files.get(f + df, []):
                    if (er - r) * direction > 0:
                        attacked_later = True
                        break
            if not defended_later and attacked_later:
                backward.append({"square": _name(sq), "file": chess.FILE_NAMES[f]})
    # Pawn islands: groups of neighbour files that hold own pawns.  More than
    # two islands means the pawns cannot defend each other across the board.
    islands = 0
    prev = None
    for f in sorted(files):
        if prev is None or f - prev > 1:
            islands += 1
        prev = f
    return {
        "doubledFiles": doubled,
        "isolatedFiles": isolated,
        "passedPawns": passed,
        "backwardPawns": backward,
        "islands": islands,
    }


def _activity(board: chess.Board, color: bool) -> Dict[str, Any]:
    enemy = not color
    out: Dict[str, Any] = {
        "bishopPair": False, "outposts": [], "openFileRooks": [],
        "semiOpenFileRooks": [], "badBishops": [], "undeveloped": 0,
        "space": 0,
    }
    bishops = [sq for sq, p in board.piece_map().items()
               if p.color == color and p.piece_type == chess.BISHOP]
    out["bishopPair"] = len(bishops) >= 2
    enemy_pawns = [sq for sq, p in board.piece_map().items()
                   if p.color == enemy and p.piece_type == chess.PAWN]
    enemy_pawn_attack_squares = set()
    for psq in enemy_pawns:
        enemy_pawn_attack_squares |= set(board.attacks(psq))
    # Space: how many squares in the enemy half this side attacks.  The
    # comparison between the two sides tells who controls more room.
    enemy_half = range(4, 8) if color == chess.WHITE else range(0, 4)
    attacked = set()
    for sq, p in board.piece_map().items():
        if p.color != color:
            continue
        attacked |= set(board.attacks(sq))
    out["space"] = sum(1 for sq in attacked if chess.square_rank(sq) in enemy_half)
    # Mobility: how many legal moves this side has in the position.  More
    # moves means more active pieces and more freedom to choose a plan.
    mobility = 0
    try:
        probe = board.copy(stack=False)
        probe.turn = color
        mobility = min(60, len(list(probe.legal_moves)))
    except Exception:
        mobility = 0
    out["mobility"] = mobility
    # Center control: central squares this side attacks (pawns and pieces).
    out["centerControl"] = sum(
        1 for sq in (chess.D4, chess.E4, chess.D5, chess.E5)
        if board.is_attacked_by(color, sq)
    )
    for sq, p in board.piece_map().items():
        if p.color != color:
            continue
        if p.piece_type == chess.KNIGHT:
            rank = chess.square_rank(sq)
            own_half = rank <= 3 if color == chess.WHITE else rank >= 4
            if own_half or sq in enemy_pawn_attack_squares:
                continue
            if any(board.piece_at(d) is not None and board.piece_at(d).color == color
                   and board.piece_at(d).piece_type == chess.PAWN for d in board.attackers(color, sq)):
                out["outposts"].append(_name(sq))
        if p.piece_type == chess.ROOK:
            f = chess.square_file(sq)
            own_pawn_here = any(
                board.piece_at(chess.square(f, r)) is not None
                and board.piece_at(chess.square(f, r)).color == color
                and board.piece_at(chess.square(f, r)).piece_type == chess.PAWN
                for r in range(8)
            )
            enemy_pawn_here = any(
                board.piece_at(chess.square(f, r)) is not None
                and board.piece_at(chess.square(f, r)).color == enemy
                and board.piece_at(chess.square(f, r)).piece_type == chess.PAWN
                for r in range(8)
            )
            if not own_pawn_here and not enemy_pawn_here:
                out["openFileRooks"].append(_name(sq))
            elif not own_pawn_here and enemy_pawn_here:
                out["semiOpenFileRooks"].append(_name(sq))
        if p.piece_type == chess.BISHOP:
            # Bad bishop: own pawns sit on its colour in front of it and block
            # its diagonals.  Two or more blockers make it clearly bad.
            light = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1
            blockers = 0
            for esq, ep in board.piece_map().items():
                if ep.color != color or ep.piece_type != chess.PAWN:
                    continue
                e_light = (chess.square_file(esq) + chess.square_rank(esq)) % 2 == 1
                if e_light != light:
                    continue
                ahead = (chess.square_rank(esq) - chess.square_rank(sq)) * (1 if color == chess.WHITE else -1)
                if ahead > 0:
                    blockers += 1
            if blockers >= 2:
                out["badBishops"].append(_name(sq))
    back = 0 if color == chess.WHITE else 7
    for sq, p in board.piece_map().items():
        if p.color == color and p.piece_type in (chess.KNIGHT, chess.BISHOP, chess.QUEEN):
            if chess.square_rank(sq) == back:
                out["undeveloped"] += 1
    return out


def _weak_squares(board: chess.Board, color: bool, mover_color: bool) -> List[Dict[str, Any]]:
    """Holes in the enemy camp: squares no enemy pawn can ever challenge.

    A square is weak when it sits in the enemy half, the side to move has a
    piece that can reach it, and no enemy pawn on a neighbour file can ever
    advance to attack it.  Such a square stays weak for the rest of the game
    unless a piece sits on it, so it is a long-term home for a knight.
    """
    enemy = not color
    out: List[Dict[str, Any]] = []
    # Holes that matter sit deep in the enemy camp: ranks 4-6 for White's
    # targets, ranks 3-5 for Black's targets.
    zone = [3, 4, 5] if color == chess.WHITE else [2, 3, 4]
    enemy_pawns = [sq for sq, p in board.piece_map().items()
                   if p.color == enemy and p.piece_type == chess.PAWN]
    attacked_by_color = set()
    for sq, p in board.piece_map().items():
        # A pawn can capture something standing on the hole, but it can
        # never sit there itself, so a pawn attack alone does not make the
        # hole actionable.  Only pieces that can occupy it count.
        if p.color == color and p.piece_type not in (chess.PAWN,):
            attacked_by_color |= set(board.attacks(sq))
    for rank in zone:
        for file in range(8):
            sq = chess.square(file, rank)
            piece = board.piece_at(sq)
            if piece is not None and piece.color == color:
                continue  # our own piece already sits there
            if sq not in attacked_by_color:
                continue  # we cannot reach it, so it is not actionable
            challengeable = False
            for psq in enemy_pawns:
                pf, pr = chess.square_file(psq), chess.square_rank(psq)
                if abs(pf - file) != 1:
                    continue
                # The pawn marches toward higher ranks when White, lower when
                # Black.  It can attack this square at some point only if it
                # starts behind the square on its march (pr beyond 'rank').
                enemy_dir = 1 if enemy == chess.WHITE else -1
                if (rank - pr) * enemy_dir > 0:
                    challengeable = True
                    break
            if not challengeable:
                out.append({"square": _name(sq)})
    return out[:3]


def _stuck_defenders(board: chess.Board, color: bool, mover_color: bool) -> List[Dict[str, Any]]:
    """Pieces tied to guarding a friendly piece they cannot leave.

    A piece is stuck when it is the only defender of a more valuable friendly
    piece that an enemy piece attacks.  Moving the defender loses material, so
    it has no freedom until the attack is resolved.
    """
    out: List[Dict[str, Any]] = []
    for qsq, qp in board.piece_map().items():
        if qp.color != color or qp.piece_type in (chess.PAWN, chess.KING):
            continue
        enemy_attackers = [a for a in board.attackers(not color, qsq)
                            if board.piece_at(a) is not None]
        if not enemy_attackers:
            continue
        cheapest_enemy = min(
            (PIECE_VALUES.get(board.piece_at(a).piece_type, 0) for a in enemy_attackers),
            default=0,
        )
        friendly_defenders = [d for d in board.attackers(color, qsq)
                              if d != qsq and board.piece_at(d) is not None
                              and board.piece_at(d).piece_type not in (chess.PAWN, chess.KING)]
        if len(friendly_defenders) != 1:
            continue
        dsq = friendly_defenders[0]
        if dsq in enemy_attackers:
            continue  # the defender would have to sit still through a trade
        dp = board.piece_at(dsq)
        if cheapest_enemy >= PIECE_VALUES.get(qp.piece_type, 0):
            continue  # the attack does not really threaten material
        # The defender is only truly stuck when the guarded piece has no
        # safe escape of its own.  Try every move of the guarded piece on a
        # flipped-turn copy (the snapshot is often the opponent's turn) and
        # keep the fact only when each destination stays under attack.
        try:
            probe = board.copy(stack=False)
            probe.turn = color
            escaped = False
            for esc in probe.generate_legal_moves(from_mask=chess.BB_SQUARES[qsq]):
                probe.push(esc)
                safe = not probe.is_attacked_by(not color, esc.to_square)
                probe.pop()
                if safe:
                    escaped = True
                    break
        except Exception:
            escaped = False
        if escaped:
            continue
        out.append({
            "defenderSquare": _name(dsq),
            "defenderPiece": PIECE_NAMES.get(dp.piece_type, "piece"),
            "guardedSquare": _name(qsq),
            "guardedPiece": PIECE_NAMES.get(qp.piece_type, "piece"),
            "text": (
                f"{_owner(color, mover_color)} {PIECE_NAMES.get(dp.piece_type, 'piece')} on {_name(dsq)} "
                f"is stuck guarding the {PIECE_NAMES.get(qp.piece_type, 'piece')} on {_name(qsq)}"
            ),
        })
    return out[:2]


def _phase(board: chess.Board, move_number: int) -> str:
    pieces = list(board.piece_map().values())
    non_pawn = sum(1 for p in pieces if p.piece_type not in (chess.PAWN, chess.KING))
    if non_pawn <= 6:
        return "endgame"
    if move_number <= 10 and non_pawn >= 12:
        return "opening"
    return "middlegame"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _text_list(items: List[Dict[str, Any]], limit: int = 3) -> List[Dict[str, Any]]:
    """Drop exact duplicate texts, keep the first (strongest) `limit`."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        text = item.get("text")
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(item)
        if len(out) >= limit:
            break
    return out


def _attack_is_real(board: chess.Board, mover: bool, h: Dict[str, Any]) -> bool:
    """True when a `_hanging` attack is not just answered by taking the attacker."""
    try:
        tgt_sq = chess.parse_square(str(h.get("square")))
        atk_sq = chess.parse_square(str(h.get("attackerSquare")))
    except Exception:
        return False
    target = board.piece_at(tgt_sq)
    if target is None:
        return False
    if atk_sq in board.attacks(tgt_sq):
        # The target can capture its attacker.  That only fails when the
        # attacker is defended and the target is worth more than it.
        if not board.attackers(mover, atk_sq):
            return False
        if _val(board, tgt_sq) <= _val(board, atk_sq):
            return False
    return True


_SEE_DEPTH = 8


def _gain_word(value: int) -> str:
    """Plain words for a material gain in pawn points (no digits)."""
    if value <= 0:
        return "material"
    if value == 1:
        return "a pawn"
    if value == 2:
        return "two pawns"
    if value <= 4:
        return "a piece"
    if value == 5:
        return "a rook"
    if value <= 8:
        return "a rook and more"
    return "a queen"


def _see_capture_line(board: chess.Board, target_sq: int,
                      depth: int = _SEE_DEPTH):
    """Best legal capture sequence on `target_sq` for the side to move.

    Every move in the line is a real legal capture on the same square, so a
    recapture that is pinned or illegal is never counted.  Returns
    `(net_gain, san_line)` for the side to move; standing pat gives 0.
    """
    piece = board.piece_at(target_sq)
    if piece is None or piece.piece_type == chess.KING:
        return 0, []
    best_net = 0
    best_line: List[str] = []
    for move in board.legal_moves:
        if move.to_square != target_sq:
            continue
        victim = board.piece_at(target_sq)
        if victim is None or victim.piece_type == chess.KING:
            continue
        gained = PIECE_VALUES.get(victim.piece_type, 0)
        if move.promotion is not None:
            gained += PIECE_VALUES.get(move.promotion, 0) - PIECE_VALUES[chess.PAWN]
        try:
            san = board.san(move)
        except Exception:
            san = str(move)
        board.push(move)
        if depth > 1:
            reply_net, reply_line = _see_capture_line(board, target_sq, depth - 1)
        else:
            reply_net, reply_line = 0, []
        board.pop()
        net = gained - reply_net
        if net > best_net:
            best_net = net
            best_line = [san] + reply_line
    return best_net, best_line


def _exchange_sequences(board: chess.Board, side: bool, mover_color: bool,
                        limit: int = 2) -> List[Dict[str, Any]]:
    """Multi-capture exchanges that win material for `side` in `board`.

    A one-move free capture is left to the hanging-piece facts; here we keep
    exchanges with at least one recapture so the whole line and its net
    result are stated (for example Bxe5 dxe5 Nxe5 wins a pawn, not a knight).
    """
    if board.turn != side:
        return []
    enemy = not side
    actor = "you" if side == mover_color else "the opponent"
    out: List[Dict[str, Any]] = []
    for sq, piece in board.piece_map().items():
        if piece.color != enemy or piece.piece_type == chess.KING:
            continue
        try:
            net, line = _see_capture_line(board, sq)
        except Exception:
            continue
        if net < 1 or len(line) < 2:
            continue
        line_txt = " ".join(line)
        out.append({
            "side": "you" if side == mover_color else "opponent",
            "target": _name(sq),
            "targetPiece": PIECE_NAMES.get(piece.piece_type, "piece"),
            "net": net,
            "gainWord": _gain_word(net),
            "line": list(line),
            "lineSan": line_txt,
            "text": (
                f"the exchange on {_name(sq)} runs {line_txt}, "
                f"and {actor} wins {_gain_word(net)}"
            ),
        })
    out.sort(key=lambda e: (-int(e.get("net") or 0), int(len(e.get("line") or []))))
    return out[:limit]


def _capture_wins_material(before: chess.Board, after: chess.Board,
                           move: chess.Move, mover: bool) -> bool:
    """True when `move` captures something and the whole exchange wins material."""
    if not (before.is_capture(move) or before.is_en_passant(move)):
        return False
    sq = move.to_square
    target = after.piece_at(sq)
    if target is None or target.piece_type == chess.KING:
        return False
    captured_piece = target
    captured_value = PIECE_VALUES.get(captured_piece.piece_type, 0)
    # It is the opponent's turn after the capture.  Follow the recapture
    # sequence on that square and keep only a real net gain.
    try:
        opp_gain, _line = _see_capture_line(after, sq)
    except Exception:
        return False
    return captured_value - opp_gain > 0


def analyze(
    fen_before: Optional[str],
    played_uci: Optional[str],
    best_uci: Optional[str] = None,
    opponent_reply_uci: Optional[str] = None,
    move_number: int = 20,
) -> Dict[str, Any]:
    """Return board facts for one played move.  Never raises."""
    empty: Dict[str, Any] = {"available": False}
    try:
        if not fen_before or not played_uci:
            return empty
        board = chess.Board(str(fen_before))
        try:
            move = chess.Move.from_uci(str(played_uci))
        except ValueError:
            return empty
        if move not in board.legal_moves:
            return empty
        mover = board.turn
        mover_is_white = mover == chess.WHITE
        moved_piece = board.piece_at(move.from_square)
        moved_from = move.from_square

        after = board.copy()
        after.push(move)
        moved_to = move.to_square
        was_capture = board.is_capture(move) or board.is_en_passant(move)

        # --- The opponent's reply (if the engine gave one)
        reply_board = after.copy()
        reply_move = None
        reply_uci_str = None
        reply_san = None
        reply_fen = None
        if opponent_reply_uci:
            try:
                reply = chess.Move.from_uci(str(opponent_reply_uci))
                if reply in reply_board.legal_moves:
                    reply_move = reply
                    reply_uci_str = str(opponent_reply_uci)
                    reply_san = after.san(reply)
                    reply_board.push(reply)
                    reply_fen = reply_board.fen()
                else:
                    reply_board = after.copy()
            except ValueError:
                reply_board = after.copy()

        # --- Tactics created by the played move (texts from mover's view)
        created: List[Dict[str, Any]] = []
        created += _tactics_for(after, mover, moved_to, mover)
        created += _discovered_attack(board, after, mover, moved_from, moved_to, mover)
        reply_judge = reply_board if reply_move is not None else None
        created += _deflection(board, after, mover, move, mover, reply_judge, reply_move)
        created += _decoy(after, mover, moved_to, reply_uci_str, was_capture=was_capture)
        blocked_rays = _blocked_rays(board, after, mover, move, mover)
        # An existing pin also counts when this move now attacks the pinned
        # piece, or when the move itself uncovers the pin.
        for m in _tactics_for(after, mover, None, mover):
            if m.get("type") != "pin":
                continue
            tsq = (m.get("target") or {}).get("square")
            if not tsq:
                continue
            try:
                sq_idx = chess.parse_square(tsq)
                pinned_before = board.is_pinned(not mover, sq_idx)
                attacked_by_moved = moved_to in after.attackers(mover, sq_idx)
            except Exception:
                continue
            if (not pinned_before) or attacked_by_moved:
                created.append(m)
        if move.promotion is not None:
            promo_name = PIECE_NAMES.get(move.promotion, "queen")
            created.append({
                "type": "promotion", "piece": "pawn", "square": _name(moved_to),
                "text": f"{_owner(mover, mover)} pawn promotes to a {promo_name} on {_name(moved_to)}",
                "moverPiece": True,
            })
        # --- Forced move: the mover had only one legal move in the position.
        try:
            forced_piece = bool(len(list(board.legal_moves)) == 1)
        except Exception:
            forced_piece = False
        if forced_piece:
            created.insert(0, {
                "type": "forced", "text": "you had only one legal move", "moverPiece": False,
            })
        # --- Mate in one: the played move delivers checkmate.
        mate_in_one = bool(after.is_checkmate())
        if mate_in_one:
            info = _mate_ref_info(after, mover)
            if info:
                created.insert(0, {
                    "type": "mateIn1", "piece": info["piece"], "square": info["square"],
                    "text": info["text"],
                    "moverPiece": bool(info["square"] == _name(moved_to)),
                })
        all_types = sorted({m.get("type") for m in created if m.get("type")})
        created = _text_list(created)

        # --- Capture exchanges: follow every recapture to the end and keep
        # the net material result.  Example: Bxe5 dxe5 Nxe5 only wins a pawn,
        # even though the first capture takes a knight.
        try:
            exchange_sequences = _exchange_sequences(after, not mover, mover)
        except Exception:
            exchange_sequences = []

        # --- What the opponent can do now (their reply's tactics, mover view)
        allowed: List[Dict[str, Any]] = []
        if reply_move is not None and reply_san is not None:
            allowed += _tactics_for(reply_board, not mover, reply_move.to_square, mover,
                                    reply_san=reply_san)
            allowed += _discovered_attack(after, reply_board, not mover,
                                          reply_move.from_square, reply_move.to_square, mover)
            allowed += _deflection(after, reply_board, not mover, reply_move, mover)
            allowed += _decoy(reply_board, not mover, reply_move.to_square, mover_color=mover)
            # A quiet pawn push in the reply can attack something (the start
            # of a pawn fork, a pawn raiding a loose piece, or a passed pawn
            # threat).  Report the direct attack only.
            rp = after.piece_at(reply_move.from_square)
            if (rp is not None and rp.piece_type == chess.PAWN
                    and not (after.is_capture(reply_move) or after.is_en_passant(reply_move))):
                for rt in _moved_attacks(reply_board, not mover, reply_move.to_square, mover)[:2]:
                    if rt.get("piece") == "king":
                        continue
                    # Say "your c2 pawn" so the square survives the plain-text
                    # trim and the reader knows which pawn is attacked.
                    target_txt = rt["text"]
                    m = re.match(r"^(your|the opponent's) (\w+) on ([a-h][1-8])$", target_txt)
                    if m:
                        target_txt = f"{m.group(1)} {m.group(3)} {m.group(2)}"
                    suffix = ""
                    try:
                        rsq = chess.parse_square(rt["square"])
                        rp_target = reply_board.piece_at(rsq)
                        if (rp_target is not None and rp_target.piece_type != chess.KING
                                and not _legal_defenders(reply_board, mover, rsq)):
                            suffix = ", and no piece defends it"
                    except Exception:
                        suffix = ""
                    allowed.append({
                        "type": "pawnAttack", "piece": "pawn",
                        "square": _name(reply_move.to_square),
                        "text": (
                            f"{_piece_ref(reply_board, reply_move.to_square, mover)} "
                            f"attacks {target_txt}{suffix}"
                        ),
                        "moverPiece": False,
                    })
        # The opponent can give checkmate in one on the next move.
        if not mate_in_one:
            opp_mate = _find_mate_in_one(after, not mover)
            if opp_mate is not None:
                op = after.piece_at(opp_mate.from_square)
                oname = PIECE_NAMES.get(op.piece_type, "piece") if op else "piece"
                opp_owner = _owner(not mover, mover)
                try:
                    opp_san = after.san(opp_mate)
                except Exception:
                    opp_san = None
                mate_text = (
                    f"{opp_owner} {oname} on {_name(opp_mate.from_square)} "
                    f"can give checkmate next move"
                )
                if opp_san:
                    mate_text += f" with {opp_san}"
                allowed.insert(0, {
                    "type": "mateIn1", "piece": oname,
                    "square": _name(opp_mate.from_square),
                    "text": mate_text,
                    "moverPiece": False,
                })
        allowed = _text_list(allowed)

        # --- Tactics the best move had (missed by the played move)
        missed: List[Dict[str, Any]] = []
        best_move = None
        best_fen = None
        best_exchange_sequences: List[Dict[str, Any]] = []
        if best_uci and str(best_uci) != str(played_uci):
            try:
                best_move = chess.Move.from_uci(str(best_uci))
                if best_move in board.legal_moves:
                    best_board = board.copy()
                    best_board.push(best_move)
                    best_fen = best_board.fen()
                    try:
                        best_exchange_sequences = _exchange_sequences(
                            best_board, not mover, mover, limit=1
                        )
                    except Exception:
                        best_exchange_sequences = []
                    best_created = _tactics_for(best_board, mover, best_move.to_square, mover)
                    best_created += _discovered_attack(board, best_board, mover,
                                                       best_move.from_square, best_move.to_square, mover)
                    best_created += _deflection(board, best_board, mover, best_move, mover)
                    best_created += _decoy(best_board, mover, best_move.to_square,
                                           was_capture=(board.is_capture(best_move) or board.is_en_passant(best_move)))
                    for m in _tactics_for(best_board, mover, None, mover):
                        if m.get("type") != "pin":
                            continue
                        tsq = (m.get("target") or {}).get("square")
                        if not tsq:
                            continue
                        try:
                            sq_idx = chess.parse_square(tsq)
                            pinned_before = board.is_pinned(not mover, sq_idx)
                            attacked_by_moved = best_move.to_square in best_board.attackers(mover, sq_idx)
                        except Exception:
                            continue
                        if (not pinned_before) or attacked_by_moved:
                            best_created.append(m)
                    # A concrete material gain or threat from the best move:
                    # a free capture, or an attack on a valuable piece that
                    # the played move never made.
                    best_san = None
                    try:
                        best_san = board.san(best_move)
                    except Exception:
                        best_san = None
                    material_fact = None
                    if best_san:
                        if _capture_wins_material(board, best_board, best_move, mover):
                            cap = board.piece_at(best_move.to_square)
                            if board.is_en_passant(best_move):
                                cap = board.piece_at(best_move.to_square + (-8 if mover == chess.WHITE else 8))
                            cap_name = PIECE_NAMES.get(cap.piece_type, "piece") if cap else "piece"
                            material_fact = {
                                "type": "winMaterial", "piece": cap_name,
                                "square": _name(best_move.to_square),
                                "text": f"with {best_san} you take the opponent's {cap_name} for free",
                                "moverPiece": True,
                            }
                        else:
                            best_loose = [
                                h for h in _hanging(best_board, not mover, mover)
                                if _attack_is_real(best_board, mover, h)
                            ]
                            if best_loose:
                                h = best_loose[0]
                                h_text = (
                                    f"with {best_san} you attack the opponent's "
                                    f"{h['piece']} on {h['square']}"
                                )
                                if not h.get("defended"):
                                    h_text += ", and no piece defends it"
                                material_fact = {
                                    "type": "attackPiece", "piece": h["piece"],
                                    "square": h["square"], "text": h_text,
                                    "moverPiece": True,
                                }
                    if material_fact is not None:
                        missed.append(material_fact)
                    played_keys = {m.get("text") for m in created}
                    for m in best_created:
                        if m.get("text") not in played_keys:
                            missed.append(m)
                    # Mate in one that the played move missed.
                    if not mate_in_one:
                        mate_move = best_move if best_board.is_checkmate() else _find_mate_in_one(board, mover)
                        if mate_move is not None:
                            info = _mate_ref_info(best_board, mover) if mate_move == best_move else None
                            mate_san = best_san if mate_move == best_move else None
                            if mate_san is None:
                                try:
                                    mate_san = board.san(mate_move)
                                except Exception:
                                    mate_san = None
                            mate_text = "checkmate in one was available"
                            if mate_san:
                                mate_text += f" with {mate_san}"
                            missed.insert(0, {
                                "type": "mateIn1",
                                "piece": info["piece"] if info else (
                                    PIECE_NAMES.get(board.piece_at(mate_move.from_square).piece_type, "piece")
                                    if board.piece_at(mate_move.from_square) else "piece"
                                ),
                                "square": _name(mate_move.to_square),
                                "text": mate_text,
                                "moverPiece": False,
                            })
                    missed = _text_list(missed)
            except Exception:
                missed = []

        # --- Moved piece: what it attacks now, is it safe?
        moved_attacks = _moved_attacks(after, mover, moved_to, mover)
        hanging_after = _hanging(after, mover, mover)
        moved_hanging = next((h for h in hanging_after if h["square"] == _name(moved_to)), None)
        moved_piece_safe = moved_hanging is None
        loose_enemy = _hanging(after, not mover, mover)
        captured = board.piece_at(move.to_square)
        if board.is_en_passant(move):
            captured = board.piece_at(move.to_square + (-8 if mover == chess.WHITE else 8))
        captured_value = PIECE_VALUES.get(captured.piece_type, 0) if captured else 0
        moved_value = PIECE_VALUES.get(moved_piece.piece_type, 0) if moved_piece else 0
        # The capture wins material only when the opponent cannot take back
        # with a piece that is not more valuable than what was captured.
        # The capture wins material only when the net gain is real: a free
        # capture, or a capture worth more than the cheapest recapture.
        won_material = False
        if captured is not None:
            try:
                opp_gain, _reply_line = _see_capture_line(after, moved_to)
            except Exception:
                opp_gain = 0
            won_material = captured_value - opp_gain > 0
        is_castle = bool(board.is_castling(move))
        back_rank = 0 if mover_is_white else 7
        moved_develops = bool(
            is_castle
            or (moved_piece is not None
                and moved_piece.piece_type in (chess.KNIGHT, chess.BISHOP)
                and chess.square_rank(moved_from) == back_rank)
        )

        # --- Position facts (mover's view and opponent's view)
        material = _material(after)
        diff = material["diffWhite"] if mover_is_white else -material["diffWhite"]
        ks_mover = _king_safety(after, mover)
        ks_opp = _king_safety(after, not mover)
        pawns_mover = _pawns(after, mover)
        pawns_opp = _pawns(after, not mover)
        act_mover = _activity(after, mover)
        act_opp = _activity(after, not mover)
        weak_mover = _weak_squares(after, mover, mover)
        weak_opp = _weak_squares(after, not mover, mover)
        stuck_mover = _stuck_defenders(after, mover, mover)
        stuck_opp = _stuck_defenders(after, not mover, mover)

        return {
            "available": True,
            "side": "white" if mover_is_white else "black",
            "phase": _phase(after, move_number),
            "movedPiece": PIECE_NAMES.get(moved_piece.piece_type) if moved_piece else None,
            "movedFrom": _name(moved_from),
            "movedTo": _name(moved_to),
            "movedValue": moved_value,
            "capturedPiece": PIECE_NAMES.get(captured.piece_type) if captured else None,
            "capturedValue": captured_value,
            "wonMaterial": won_material,
            "isCastle": is_castle,
            "isPromotion": move.promotion is not None,
            "movedDevelops": moved_develops,
            "givesCheck": after.is_check(),
            "forcedMove": forced_piece,
            "mateInOne": mate_in_one,
            "movedAttacks": moved_attacks,
            "movedPieceSafe": moved_piece_safe,
            "hangingAfter": hanging_after[:3],
            "looseEnemy": loose_enemy[:3],
            "blockedRays": blocked_rays[:3],
            "created": created,
            "exchangeSequences": exchange_sequences,
            "bestExchangeSequences": best_exchange_sequences,
            "allMotifTypes": all_types,
            "allowed": allowed,
            "missed": missed,
            "replyUci": reply_uci_str,
            "replySan": reply_san,
            "replyFen": reply_fen,
            "bestFen": best_fen,
            "kingSafety": {"mover": ks_mover, "opponent": ks_opp},
            "pawns": {"mover": pawns_mover, "opponent": pawns_opp},
            "activity": {"mover": act_mover, "opponent": act_opp},
            "weakSquares": {"mover": weak_mover, "opponent": weak_opp},
            "stuckDefenders": {"mover": stuck_mover, "opponent": stuck_opp},
            "material": {
                "diffForMover": diff,
                "word": _material_word(diff),
            },
            "terminal": None,
        }
    except Exception:
        return empty


def best_reply_uci(item: Dict[str, Any]) -> Optional[str]:
    """First move of the opponent's best line after the played move."""
    try:
        ev = item.get("evidenceAfter")
        if not isinstance(ev, dict):
            return None
        lines = ev.get("lines") or []
        if lines and isinstance(lines[0], dict):
            return lines[0].get("uci") or None
    except Exception:
        pass
    return None
