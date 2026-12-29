"""Explorer response tests: Lichess castling moves use the standard UCI form."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "backend"))

from app.services.explorer import _normalise


def _raw(moves):
    return {
        "white": 10, "draws": 5, "black": 8,
        "moves": [
            {"uci": uci, "san": san, "white": 3, "draws": 2, "black": 1}
            for uci, san in moves
        ],
    }


class ExplorerCastlingUciTests(unittest.TestCase):
    def test_white_castling_both_sides(self):
        data = _normalise(_raw([("e1h1", "O-O"), ("e1a1", "O-O-O")]), "lichess", "fen")
        self.assertEqual([m["uci"] for m in data["moves"]], ["e1g1", "e1c1"])

    def test_black_castling_both_sides(self):
        data = _normalise(_raw([("e8h8", "O-O"), ("e8a8", "O-O-O")]), "masters", "fen")
        self.assertEqual([m["uci"] for m in data["moves"]], ["e8g8", "e8c8"])

    def test_normal_and_promotion_moves_change(self):
        data = _normalise(_raw([("e2e4", "e4"), ("a7a8q", "a8=Q+")]), "lichess", "fen")
        self.assertEqual([m["uci"] for m in data["moves"]], ["e2e4", "a7a8q"])


if __name__ == "__main__":
    unittest.main()
