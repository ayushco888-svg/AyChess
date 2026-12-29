"""Unit tests for the AyChess fact sheet builder."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "backend"))

from app.services.fact_sheet import build_fact_sheet, VALID_LEVELS


class FactSheetTests(unittest.TestCase):
    def _item(self):
        return {
            "ply": 3,
            "side": "white",
            "moveNumber": 2,
            "san": "Nf3",
            "uci": "g1f3",
            "fenBefore": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            "fen": "rnbqkbnr/pppppppp/8/8/8/5N2/PPPPPPPP/RNBQKB1R b KQkq - 1 1",
            "label": "Best",
            "status": "final",
            "confidence": "high",
            "analysisDepth": 20,
            "whiteEvaluation": "+0.20",
            "recommendedMove": "Nf3",
            "openingName": "King's Pawn Game",
            "openingVariation": None,
            "evidence": {
                "side": "white",
                "moveNumber": 2,
                "uci": "g1f3",
                "bestMoveUci": "g1f3",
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
                "verified": True,
                "evaluation": {
                    "beforeCpForMover": 20,
                    "beforeMateForMover": None,
                    "afterCpForMover": 15,
                    "afterMateForMover": None,
                    "winPercentBefore": 52.0,
                    "winPercentAfter": 51.0,
                    "winPercentLoss": 1.0,
                    "centipawnLoss": 5,
                },
                "terminalAfter": None,
                "previousMoveLossWinPercent": None,
            },
            "evidenceBefore": {
                "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                "lines": [
                    {"multipv": 1, "uci": "g1f3", "cp": 20, "mate": None, "pv": ["g1f3", "e7e5", "e2e4"], "depth": 20, "nodes": 1000},
                    {"multipv": 2, "uci": "e2e4", "cp": -5, "mate": None, "pv": ["e2e4", "e7e5"], "depth": 20, "nodes": 1000},
                ],
            },
            "evidenceAfter": {
                "fen": "rnbqkbnr/pppppppp/8/8/8/5N2/PPPPPPPP/RNBQKB1R b KQkq - 1 1",
                "lines": [],
            },
        }

    def test_build_fact_sheet_fields(self):
        fs = build_fact_sheet(self._item(), "intermediate")
        self.assertEqual(fs["ply"], 3)
        self.assertEqual(fs["side"], "white")
        self.assertEqual(fs["san"], "Nf3")
        self.assertEqual(fs["uci"], "g1f3")
        self.assertEqual(fs["fenBefore"], self._item()["fenBefore"])
        self.assertEqual(fs["label"], "Best")
        self.assertEqual(fs["status"], "final")
        self.assertEqual(fs["confidence"], "high")
        self.assertTrue(fs["verified"])
        self.assertEqual(fs["winPercentBefore"], 52.0)
        self.assertEqual(fs["winPercentLoss"], 1.0)
        self.assertEqual(fs["centipawnLoss"], 5)
        self.assertTrue(fs["playedBestMove"])
        self.assertEqual(fs["bestMoveSan"], "Nf3")
        self.assertEqual(fs["topLineUci"], "g1f3")
        self.assertEqual(fs["secondLineUci"], "e2e4")
        self.assertEqual(fs["playerLevel"], "intermediate")
        self.assertEqual(fs["openingName"], "King's Pawn Game")

    def test_invalid_level_defaults(self):
        fs = build_fact_sheet(self._item(), "foo")
        self.assertEqual(fs["playerLevel"], "intermediate")

    def test_item_level_overrides_param(self):
        item = self._item()
        item["playerLevel"] = "grandmaster"
        fs = build_fact_sheet(item, "beginner")
        self.assertEqual(fs["playerLevel"], "grandmaster")

    def test_engine_lines_fallback_to_after(self):
        item = self._item()
        item["evidenceBefore"] = None
        item["evidenceAfter"] = {
            "fen": item["fen"],
            "lines": [{"multipv": 1, "uci": "a2a3", "cp": 0, "mate": None, "pv": ["a2a3"], "depth": 20, "nodes": 1}],
        }
        fs = build_fact_sheet(item, "beginner")
        self.assertEqual(fs["topLineUci"], "a2a3")

    def test_missing_evidence_safe(self):
        item = {"ply": 1, "san": "e4", "fen": "start"}
        fs = build_fact_sheet(item, "novice")
        self.assertEqual(fs["san"], "e4")
        self.assertIsNone(fs["label"])
        self.assertEqual(fs["sacrifice"], {"is_sacrifice": False, "amount": 0})
        self.assertFalse(fs["openingBook"])

    def test_valid_levels(self):
        self.assertEqual(len(VALID_LEVELS), 5)

    def test_you_is_side_that_moved(self):
        from app.services.llm_explainer import build_prompt
        # 1...e5 by Black, with the side field missing on purpose.
        item = {
            "ply": 2, "moveNumber": 1, "san": "e5", "uci": "e7e5",
            "fenBefore": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
            "fen": "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
            "label": "Book", "recommendedMove": "e5", "evidence": {},
        }
        fs = build_fact_sheet(item, "intermediate")
        self.assertEqual(fs["side"], "black")
        self.assertIn("king e8", fs["boardMap"]["you"])
        self.assertIn("king e1", fs["boardMap"]["opponent"])
        prompt = build_prompt(fs, {"why": "draft"}, "intermediate", deep=True)
        self.assertIn("The player is Black. In the note, 'you' means Black and 'the opponent' means White.", prompt)
        self.assertIn("Move played: e5 by Black.", prompt)

    def test_white_fallback_from_ply(self):
        from app.services.llm_explainer import build_prompt
        item = {"ply": 1, "moveNumber": 1, "san": "e4", "uci": "e2e4", "evidence": {}}
        fs = build_fact_sheet(item, "intermediate")
        self.assertEqual(fs["side"], "white")
        prompt = build_prompt(fs, {"why": "draft"}, "intermediate", deep=True)
        self.assertIn("The player is White. In the note, 'you' means White and 'the opponent' means Black.", prompt)


if __name__ == "__main__":
    unittest.main(verbosity=2)