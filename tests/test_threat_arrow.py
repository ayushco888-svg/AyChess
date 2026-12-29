"""Unit tests for concrete threat detection used by Game review arrows."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "backend"))

import chess

from app.services.game_review import (
    _analyse_position,
    _compute_arrows,
    _concrete_threat,
    _see,
)
from app.services.stockfish_engine import StockfishEngine

ROOT = Path(__file__).resolve().parents[1]
STOCKFISH = ROOT / "stockfish.exe"


def board(fen: str) -> chess.Board:
    return chess.Board(fen)


class ThreatArrowTests(unittest.TestCase):
    def test_hanging_piece_capture_is_threat(self):
        b = board("4k3/8/8/4p3/3N4/8/8/4K3 b - - 0 1")
        self.assertTrue(_concrete_threat(b, chess.Move.from_uci("e5d4")))

    def test_quiet_move_is_not_threat(self):
        b = board("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR b KQkq - 0 1")
        self.assertFalse(_concrete_threat(b, chess.Move.from_uci("e7e5")))

    def test_checking_fork_is_threat(self):
        b = board("7k/8/8/2n5/8/2R5/3K4/8 b - - 0 1")
        self.assertTrue(_concrete_threat(b, chess.Move.from_uci("c5e4")))

    def test_back_rank_checkmate_is_threat(self):
        b = board("4r3/k7/8/8/8/8/5PPP/6K1 b - - 0 1")
        self.assertTrue(_concrete_threat(b, chess.Move.from_uci("e8e1")))

    def test_see_wins_undefended_knight(self):
        b = board("4k3/8/8/4p3/3N4/8/8/4K3 b - - 0 1")
        self.assertEqual(_see(b.copy(stack=False), chess.Move.from_uci("e5d4")), 320)

    def test_see_losing_capture_is_negative(self):
        b = board("4k3/8/3p4/4p3/8/5N2/8/4K3 w - - 0 1")
        self.assertLess(_see(b.copy(stack=False), chess.Move.from_uci("f3e5")), 0)


class ArrowSymmetryTests(unittest.TestCase):
    """"To move" perspective must give a threat arrow for both colours."""

    @unittest.skipUnless(STOCKFISH.exists(), "Stockfish not found")
    def test_threat_arrow_for_black_and_white_to_move(self):
        engine = StockfishEngine(str(STOCKFISH))
        engine.start()
        try:
            # Same position with colours swapped: the bishop threatens to win
            # the knight on g8.  Both sides to move must get the red threat.
            boards = [
                board(chess.STARTING_FEN),
                board("4k1n1/6p1/8/8/2B5/6P1/8/4K3 b - - 0 1"),
                board("4K1N1/8/6p1/8/2b5/8/6P1/4k3 w - - 0 1"),
            ]
            analyses = [_analyse_position(engine, b, 10) for b in boards]
            arrows = _compute_arrows(engine, boards, analyses, [None, None, None], 10)
            self.assertIsNone(arrows[0]["threat"])
            for entry in (arrows[1], arrows[2]):
                self.assertIsNotNone(entry["threat"])
                self.assertEqual(entry["threat"]["uci"], "c4g8")
        finally:
            engine.stop()


if __name__ == "__main__":
    unittest.main()
