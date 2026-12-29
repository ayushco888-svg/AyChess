"""Unit tests for the book-move helper logic."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "backend"))

import chess

from app.services.book import uci_variants


class BookUciTests(unittest.TestCase):
    def test_castling_matches_lichess_chess960_form(self):
        board = chess.Board("r1bqk2r/ppp2ppp/2np1n2/2b1p3/2B1P3/2PP1N2/PP3PPP/RNBQK2R w KQkq - 0 6")
        move = chess.Move.from_uci("e1g1")  # O-O
        self.assertEqual(set(uci_variants(board, move)), {"e1g1", "e1h1"})

    def test_queenside_castling_matches_lichess_form(self):
        board = chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        move = chess.Move.from_uci("e1c1")  # O-O-O
        self.assertEqual(set(uci_variants(board, move)), {"e1c1", "e1a1"})

    def test_normal_move_has_one_name(self):
        board = chess.Board()
        move = chess.Move.from_uci("e2e4")
        self.assertEqual(uci_variants(board, move), ("e2e4",))


if __name__ == "__main__":
    unittest.main()
