"""Unit tests for the deterministic chess brain."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "backend"))

from app.services.chess_brain import explain


def fs(**overrides):
    base = {
        "ply": 3,
        "side": "white",
        "moveNumber": 2,
        "san": "Nf3",
        "uci": "g1f3",
        "fenBefore": None,
        "fenAfter": None,
        "label": "Best",
        "status": "final",
        "confidence": "high",
        "analysisDepth": 20,
        "verified": True,
        "winPercentBefore": 52.0,
        "winPercentAfter": 51.0,
        "winPercentLoss": 1.0,
        "centipawnLoss": 5,
        "beforeCp": 20,
        "beforeMate": None,
        "afterCp": 15,
        "afterMate": None,
        "whiteEvaluation": "+0.20",
        "terminalAfter": None,
        "bestMoveUci": "g1f3",
        "bestMoveSan": "Nf3",
        "playedBestMove": True,
        "playedEngineRank": 1,
        "candidateGapWinPercent": 4.2,
        "candidateGapCp": 35,
        "onlyEngineLine": False,
        "isCapture": False,
        "givesCheck": False,
        "sacrifice": {"is_sacrifice": False, "amount": 0},
        "openingBook": False,
        "book": None,
        "previousMoveLossWinPercent": None,
        "topLineUci": "g1f3",
        "topLinePv": ["g1f3", "e7e5"],
        "topLineCp": 20,
        "topLineMate": None,
        "secondLineUci": "e2e4",
        "secondLineCp": -5,
        "openingName": None,
        "openingVariation": None,
        "playerLevel": "intermediate",
    }
    base.update(overrides)
    return base


class ChessBrainTests(unittest.TestCase):
    def test_best_move_concepts(self):
        out = explain(fs())
        self.assertIn("best-move", out["concepts"])
        self.assertEqual(out["betterMove"], None)
        # The Best-move note is a short praise line like "Exactly right."
        # followed by a concrete fact when one exists.
        self.assertTrue(out["why"].strip())

    def test_blunder_has_better_move(self):
        out = explain(fs(label="Blunder", playedBestMove=False, bestMoveSan="Qh5",
                         winPercentLoss=25.0, winPercentBefore=60.0, winPercentAfter=35.0,
                         confidence="high", verified=True,
                         gradeVerdict={
                             "label": "Blunder", "code": "blunder",
                             "before": "better", "after": "worse",
                             "issue": None, "credit": "", "missed": "", "best": "Qh5",
                             "reason": "It hands the opponent a winning position.",
                             "consequence": "You were better, and now you are worse.",
                         }))
        self.assertIn("blunder", out["concepts"])
        self.assertEqual(out["betterMove"], "Qh5")
        # The note says what the move cost ("...and now you are worse") and
        # offers the better move.
        self.assertIn("worse", (out["why"] + out["summary"]).lower())

    def test_checkmate_summary(self):
        out = explain(fs(terminalAfter="checkmate", label="Best", san="Qh5#"))
        self.assertEqual(out["summary"], "Qh5# delivers checkmate.")
        self.assertIn("checkmate", out["concepts"])

    def test_sacrifice_concept(self):
        out = explain(fs(label="Brilliant", sacrifice={"is_sacrifice": True, "amount": 3},
                         candidateGapWinPercent=5.0, verified=True, confidence="high",
                         playerLevel="grandmaster"))
        self.assertIn("brilliant-sacrifice", out["concepts"])
        self.assertIn("sacrifice", out["concepts"])
        self.assertTrue(out["verified"])

    def test_unverified_brilliant_not_verified(self):
        out = explain(fs(label="Brilliant", sacrifice={"is_sacrifice": True, "amount": 3},
                         candidateGapWinPercent=5.0, verified=False, confidence="medium"))
        self.assertFalse(out["verified"])

    def test_opening_book(self):
        out = explain(fs(label="Book", openingBook=True, openingName="Sicilian Defense"))
        self.assertIn("opening-book", out["concepts"])
        self.assertIn("Sicilian Defense", out["why"])

    def test_gives_check(self):
        out = explain(fs(givesCheck=True))
        self.assertIn("check", out["concepts"])
        self.assertIn("check", out["why"].lower())

    def test_missed_opportunity(self):
        out = explain(fs(label="Miss", playedBestMove=False, bestMoveSan="Qh5",
                         winPercentLoss=15.0, winPercentBefore=75.0, winPercentAfter=60.0,
                         confidence="medium", verified=False))
        self.assertIn("missed-opportunity", out["concepts"])
        self.assertEqual(out["betterMove"], "Qh5")

    def test_beginner_filters_advanced_concepts(self):
        out = explain(fs(playerLevel="beginner", givesCheck=True, sacrifice={"is_sacrifice": True, "amount": 3},
                         label="Brilliant", candidateGapWinPercent=5.0, verified=True))
        # beginner should not include grandmaster-only concepts
        self.assertNotIn("candidate-move", out["concepts"])
        self.assertNotIn("brilliant-sacrifice", out["concepts"])  # not in beginner allow list

    def test_grandmaster_includes_more(self):
        out = explain(fs(playerLevel="grandmaster", givesCheck=True, sacrifice={"is_sacrifice": True, "amount": 3},
                         label="Brilliant", candidateGapWinPercent=5.0, verified=True))
        self.assertIn("candidate-move", out["concepts"])
        self.assertIn("brilliant-sacrifice", out["concepts"])

    def test_neutral_fallback(self):
        out = explain(fs(label=None, playedBestMove=False, bestMoveSan=None,
                         winPercentLoss=0.0, winPercentBefore=50.0, winPercentAfter=50.0,
                         confidence="medium"))
        self.assertTrue(len(out["why"]) > 0)
        self.assertTrue(len(out["summary"]) > 0)

    def test_reasons_limited(self):
        out = explain(fs(givesCheck=True, sacrifice={"is_sacrifice": True, "amount": 2},
                         playedBestMove=True, label="Best"))
        # why should be at most 3 sentences
        self.assertLessEqual(out["why"].count("."), 4)

    def test_invalid_level_defaults(self):
        out = explain(fs(playerLevel="foo"))
        self.assertTrue(isinstance(out["concepts"], list))


if __name__ == "__main__":
    unittest.main(verbosity=2)