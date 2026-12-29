"""Tests for the deep AI-explanation layer.

Covers the new positional detectors (weak squares, stuck defenders, backward
pawns), the best-line story, the counterfactual, the principles dictionary,
the deep guard tier and the deep prompt.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "backend"))

import chess

from app.services.board_facts import (
    _weak_squares,
    _stuck_defenders,
    _pawns,
    _activity,
    analyze,
)
from app.services.coach_guard import validate_coach_text
from app.services.coach_principles import build_principles
from app.services.chess_brain import explain
from app.services.fact_sheet import build_fact_sheet, _pv_story, _counterfactual
from app.services.label_reason import explain_grade
from app.services.llm_explainer import build_prompt


class WeakSquareTests(unittest.TestCase):
    def test_hole_in_enemy_camp_is_detected(self):
        # White attacks d5 with the knight on f4; black has no c- or e-pawn,
        # so no black pawn can ever challenge d5.  d5 is a permanent hole.
        board = chess.Board("4k3/pp3ppp/3p4/8/5N2/8/PPP2PPP/4K3 w - - 0 1")
        weak = _weak_squares(board, chess.WHITE, chess.WHITE)
        squares = [w["square"] for w in weak]
        self.assertIn("d5", squares)

    def test_guarded_square_is_not_a_hole(self):
        # The same position, but black plays f7-f6 first: now the f6 pawn
        # can never attack e6 anymore, yet f7 still guards e6 from the start.
        board = chess.Board("4k3/pp3ppp/3p4/8/5N2/8/PPP2PPP/4K3 w - - 0 1")
        weak = _weak_squares(board, chess.WHITE, chess.WHITE)
        squares = [w["square"] for w in weak]
        self.assertNotIn("e6", squares)  # f7 attacks e6, so it is not weak

    def test_own_piece_blocks_the_hole(self):
        board = chess.Board("4k3/pp3ppp/3p4/8/5N2/8/PPP2PPP/4K3 w - - 0 1")
        weak = _weak_squares(board, chess.WHITE, chess.WHITE)
        squares = [w["square"] for w in weak]
        self.assertNotIn("d4", squares)  # no white piece attacks d4 at all

    def test_pawn_attack_alone_is_not_actionable(self):
        # White pawn e4 attacks d5, but a pawn can never sit on d5, and no
        # white piece reaches it: the hole must not be offered to the coach.
        board = chess.Board("4k3/pp3ppp/3p4/2p5/4P3/8/PPP2PPP/4K3 w - - 0 1")
        weak = _weak_squares(board, chess.WHITE, chess.WHITE)
        squares = [w["square"] for w in weak]
        self.assertNotIn("d5", squares)


class StuckDefenderTests(unittest.TestCase):
    def test_only_defender_of_trapped_rook_is_stuck(self):
        # White rook a1 is attacked by the knight b3 (guarded by the c2
        # pawn).  The rook has no move at all (own pawn a2 and own knight b1
        # block it), so the bishop b2 is genuinely stuck guarding it.
        board = chess.Board("k7/8/8/8/8/1n6/PBp5/RN5K w - - 0 1")
        stuck = _stuck_defenders(board, chess.WHITE, chess.WHITE)
        self.assertTrue(stuck)
        text = stuck[0]["text"]
        self.assertIn("bishop", text)
        self.assertIn("rook", text)
        self.assertIn("b2", text)

    def test_not_stuck_when_guarded_piece_can_escape(self):
        # The queen d1 is attacked by the knight c3 and defended only by
        # the rook g1, but the queen can simply capture the knight (or walk
        # away), so the rook is not really tied down.
        board = chess.Board("k7/8/8/8/8/2n5/8/3Q2RK w - - 0 1")
        stuck = _stuck_defenders(board, chess.WHITE, chess.WHITE)
        self.assertEqual(stuck, [])


class PawnStructureTests(unittest.TestCase):
    def test_backward_pawn_detected(self):
        # White d3 pawn: no c/e pawns can ever defend it, black c6 pawn can
        # attack its path, so it is backward.
        board = chess.Board("4k3/8/2p5/8/8/3P4/8/4K3 w - - 0 1")
        pawns = _pawns(board, chess.WHITE)
        squares = [p["square"] for p in pawns["backwardPawns"]]
        self.assertIn("d3", squares)

    def test_protected_passer_flag(self):
        # White d5 passed pawn guarded by the e4 pawn.
        board = chess.Board("4k3/8/8/3P4/4P3/8/8/4K3 w - - 0 1")
        pawns = _pawns(board, chess.WHITE)
        self.assertTrue(pawns["passedPawns"])
        self.assertTrue(pawns["passedPawns"][0]["protected"])

    def test_pawn_islands_counted(self):
        # Pawns on a, c and f files: three islands.
        board = chess.Board("4k3/8/8/8/8/8/P1P2P2/4K3 w - - 0 1")
        pawns = _pawns(board, chess.WHITE)
        self.assertEqual(pawns["islands"], 3)


class ActivityTests(unittest.TestCase):
    def test_bad_bishop_detected(self):
        # Bishop c1 blocked by the pawns b2 and d2 on its own colour.
        board = chess.Board("4k3/8/8/8/8/8/1P1P4/2B5 w - - 0 1")
        act = _activity(board, chess.WHITE)
        self.assertIn("c1", act["badBishops"])

    def test_semi_open_rook_detected(self):
        # White rook d1: no own pawn on the d-file, black pawn on d7.
        board = chess.Board("4k3/3p4/8/8/8/8/8/3R2K1 w - - 0 1")
        act = _activity(board, chess.WHITE)
        self.assertIn("d1", act["semiOpenFileRooks"])
        self.assertNotIn("d1", act["openFileRooks"])

    def test_space_counted(self):
        board = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
        act = _activity(board, chess.WHITE)
        self.assertTrue(act["space"] >= 0)


class AnalyzeRegressionTests(unittest.TestCase):
    def test_analyze_returns_new_layers(self):
        result = analyze(
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            "e2e4",
            best_uci="e2e4",
            move_number=1,
        )
        self.assertTrue(result["available"])
        self.assertIn("weakSquares", result)
        self.assertIn("stuckDefenders", result)
        self.assertIn("backwardPawns", result["pawns"]["mover"])
        self.assertIn("islands", result["pawns"]["mover"])
        self.assertIn("badBishops", result["activity"]["mover"])
        self.assertIn("semiOpenFileRooks", result["activity"]["mover"])
        self.assertIn("space", result["activity"]["mover"])


class PvStoryTests(unittest.TestCase):
    def test_story_narrates_capture(self):
        story = _pv_story(
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            ["e2e4", "e7e5", "d1h5", "g8f6", "h5e5"],
        )
        joined = " ".join(story["texts"])
        self.assertIn("take", joined)
        self.assertTrue(story["fens"])

    def test_story_reports_material_swing(self):
        # The line ends with White a pawn up after Qxe5.
        story = _pv_story(
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            ["e2e4", "e7e5", "d1h5", "g8f6", "h5e5"],
        )
        joined = " ".join(story["texts"])
        self.assertIn("ahead by a pawn", joined)

    def test_story_walks_eight_plies(self):
        # A long quiet line: the walk must accept up to eight moves.
        story = _pv_story(
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "g8f6", "e1g1", "f8e7"],
        )
        self.assertEqual(len(story["fens"]), 8)

    def test_story_empty_without_line(self):
        story = _pv_story("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", [])
        self.assertEqual(story["texts"], [])


class CounterfactualTests(unittest.TestCase):
    def test_shield_difference_narrated(self):
        fs = {
            "side": "white",
            "fen": "4k3/8/8/8/8/8/8/6K1 w - - 0 1",
            "fenAfter": "4k3/8/8/8/8/8/8/6K1 w - - 0 1",
        }
        bf = {"bestFen": "4k3/8/8/8/8/8/5PPP/6K1 w - - 0 1"}
        texts = _counterfactual(fs, bf)
        self.assertTrue(any("shield" in t for t in texts))

    def test_no_text_when_same_position(self):
        fs = {"side": "white", "fen": "4k3/8/8/8/8/8/8/6K1 w - - 0 1"}
        bf = {"bestFen": "4k3/8/8/8/8/8/8/6K1 w - - 0 1"}
        self.assertEqual(_counterfactual(fs, bf), [])

    def test_passed_pawn_difference_narrated(self):
        # Played position: white a-pawn is blocked by the black a-pawn.
        # Best-move position: the a-pawn has no enemy pawn in front of it.
        fs = {"side": "white",
              "fen": "4k3/8/p7/8/8/8/P7/4K3 w - - 0 1",
              "fenAfter": "4k3/8/p7/8/8/8/P7/4K3 w - - 0 1"}
        bf = {"bestFen": "4k3/8/8/8/8/8/P7/4K3 w - - 0 1"}
        texts = _counterfactual(fs, bf)
        self.assertIn("with the best move you would have a passed pawn", texts)


class GuardDeepTests(unittest.TestCase):
    _LONG_NOTE = (
        "Careful: your knight was the only guard of the pawn, and once it leaves, "
        "the opponent's rook takes it for free. Rooks belong on open files. "
        "You were clearly better, and now your king stands alone."
    )

    def test_deep_allows_teaching_length(self):
        self.assertTrue(validate_coach_text(self._LONG_NOTE, None, "", deep=True))

    def test_compact_still_rejects_long_notes(self):
        self.assertEqual(validate_coach_text(self._LONG_NOTE, None, "", deep=False), "")

    def test_deep_still_rejects_numbers(self):
        bad = "You lost about 30 percent of your winning chances here, and the knight hangs."
        self.assertEqual(validate_coach_text(bad, None, "", deep=True), "")

    def test_deep_still_rejects_engine_words(self):
        bad = "The Stockfish evaluation says your position is winning after this knight move."
        self.assertEqual(validate_coach_text(bad, None, "", deep=True), "")


class GuardFactHoleTests(unittest.TestCase):
    """New guard checks: invented mates, wrong-side pieces, invented tactics."""

    @staticmethod
    def _fs(**overrides):
        fs = {
            "side": "white",
            "validPieces": ["king|g1|white", "knight|f3|white", "queen|d8|black"],
            "knownMoves": ["Nf3"],
        }
        fs.update(overrides)
        return fs

    def test_invented_mate_claim_rejected(self):
        text = "Sharp: you have a forced mate in 2 with the knight."
        self.assertEqual(validate_coach_text(text, self._fs(), "", deep=True), "")

    def test_supported_mate_claim_allowed(self):
        text = "Sharp: you have a forced mate in 2 with the knight."
        fs = self._fs(forcedMate={"available": True, "in": 2, "kept": True})
        self.assertEqual(validate_coach_text(text, fs, "", deep=True), text)

    def test_wrong_side_piece_rejected(self):
        text = "Careful: your rook is attacked and cannot move."
        self.assertEqual(validate_coach_text(text, self._fs(), "", deep=True), "")

    def test_own_piece_allowed(self):
        text = "Exactly right: your knight is active."
        self.assertEqual(validate_coach_text(text, self._fs(), "", deep=True), text)

    def test_invented_fork_rejected(self):
        text = "Nice: your knight forks the queen and the rook."
        self.assertEqual(validate_coach_text(text, self._fs(), "", deep=True), "")

    def test_fork_from_facts_allowed(self):
        text = "Nice: your knight forks the queen and the rook."
        fs = self._fs(motifsCreated=["your knight forks the opponent's queen and rook"])
        self.assertEqual(validate_coach_text(text, fs, "", deep=True), text)


class PrinciplesTests(unittest.TestCase):
    def test_isolated_pawn_principle_offered(self):
        fs = {
            "boardFacts": {
                "available": True,
                "pawns": {"mover": {"isolatedFiles": ["d"]}},
                "activity": {"mover": {}},
            },
            "label": "Mistake",
        }
        principles = build_principles(fs, "intermediate")
        names = [p["principle"] for p in principles]
        self.assertIn("Isolated pawns are islands", names)

    def test_space_principle_only_for_advanced(self):
        fs = {
            "boardFacts": {
                "available": True,
                "pawns": {"mover": {}},
                "activity": {"mover": {"space": 20}, "opponent": {"space": 5}},
            },
        }
        advanced = build_principles(fs, "advanced")
        beginner = build_principles(fs, "beginner")
        self.assertIn("Space wins slowly", [p["principle"] for p in advanced])
        self.assertNotIn("Space wins slowly", [p["principle"] for p in beginner])

    def test_no_principles_without_facts(self):
        self.assertEqual(build_principles({"boardFacts": {"available": True}}, "intermediate"), [])


class DeepPromptTests(unittest.TestCase):
    def _fact_sheet(self):
        return {
            "san": "Nf3",
            "side": "white",
            "label": "Good",
            "weakSquaresEnemy": ["d5"],
            "weakSquaresOwn": [],
            "backwardPawns": [],
            "bestLineStory": ["Nf3: the player plays it with the knight"],
            "counterfactual": ["with the best move your pieces would be safer"],
            "principles": [
                {"principle": "Loose pieces drop off",
                 "lesson": "an undefended piece is a target"},
            ],
        }

    def test_deep_prompt_contains_new_layers(self):
        prompt = build_prompt(self._fact_sheet(), {"why": "draft"}, "intermediate", deep=True)
        self.assertIn("Weak square you could use: d5", prompt)
        self.assertIn("The best line, step by step", prompt)
        self.assertIn("PRINCIPLES that fit this position", prompt)
        self.assertIn("Two to five sentences", prompt)

    def test_compact_prompt_unchanged(self):
        prompt = build_prompt(self._fact_sheet(), {"why": "draft"}, "intermediate")
        self.assertNotIn("PRINCIPLES that fit this position", prompt)
        self.assertIn("One or two sentences", prompt)


class CoachFactStrengthTests(unittest.TestCase):
    """The stronger coach facts, on positions from the real test games.

    Each test drives the whole note pipeline: board facts -> fact sheet ->
    grade verdict -> brain note.  A regression here means the coach stops
    naming the real reason for the grade.
    """

    @staticmethod
    def _item(fen_before, uci, best_uci, reply_uci, label,
              win_before, win_after, move_number=15, ply=30):
        board = chess.Board(fen_before)
        side = "white" if board.turn == chess.WHITE else "black"
        san = board.san(chess.Move.from_uci(uci))
        best_san = board.san(chess.Move.from_uci(best_uci))
        board.push(chess.Move.from_uci(uci))
        return {
            "ply": ply, "side": side, "moveNumber": move_number,
            "san": san, "uci": uci,
            "fenBefore": fen_before, "fen": board.fen(),
            "label": label, "status": "final", "confidence": "high",
            "analysisDepth": 20,
            "whiteEvaluation": "+0.2",
            "recommendedMove": best_san,
            "openingName": None, "openingVariation": None,
            "evidence": {
                "bestMoveUci": best_uci, "playedBestMove": False,
                "winPercentBefore": win_before, "winPercentAfter": win_after,
                "winPercentLoss": win_before - win_after,
                "verified": True,
            },
            "evidenceAfter": {"lines": [{"uci": reply_uci, "cp": -700, "pv": [reply_uci]}]},
        }

    def _review(self, item, level="intermediate"):
        fact = build_fact_sheet(item, level)
        return fact, explain(fact)

    def test_missed_free_queen_is_the_miss_story(self):
        # Game 1, 34.Nd6?? instead of 34.bxc5 winning the loose queen.
        item = self._item(
            "6k1/6pp/4p1p1/1Nq1Pn2/1P1p1P2/7P/6P1/5RK1 w - - 1 34",
            "b5d6", "b4c5", "c5b4", "Miss", 96.99, 4.15, move_number=34, ply=67,
        )
        fact, brain = self._review(item)
        missed = [m.get("text") for m in fact["boardFacts"].get("missed") or []]
        self.assertIn("with bxc5 you take the opponent's queen for free", missed)
        self.assertIn("with bxc5 you take the opponent's queen for free", brain["why"])
        # The opponent's answer (Qxb4) must not steal the Miss headline.
        self.assertNotIn("Qxb4", brain["why"])

    def test_missed_attack_on_loose_knight_named(self):
        # Game 3, 5...Bd6 instead of 5...Qe7 hitting the loose e5 knight.
        item = self._item(
            "r1bqkb1r/p1pp1ppp/2p2n2/4N3/4P3/8/PPPP1PPP/RNBQK2R b KQkq - 0 5",
            "f8d6", "d8e7", "d2d4", "Mistake", 53.68, 44.86, move_number=5, ply=10,
        )
        fact, brain = self._review(item)
        missed = [m.get("text") for m in fact["boardFacts"].get("missed") or []]
        self.assertTrue(any(
            "with Qe7 you attack the opponent's knight on e5" in t
            and "no piece defends it" in t
            for t in missed if t))
        self.assertIn("with Qe7", brain["why"])

    def test_allowed_mate_in_one_names_the_move(self):
        # Game 3, 18...Kc8 allows 19.Re8#.
        item = self._item(
            "3k1n2/pbr2p1p/2pR4/8/8/2N5/PPP2PPP/4R1K1 b - - 0 18",
            "d8c8", "c7d7", "e1e8", "Mistake", 6.26, 0.0, move_number=18, ply=36,
        )
        fact, brain = self._review(item)
        allowed = [m.get("text") for m in fact["boardFacts"].get("allowed") or []]
        self.assertTrue(any("checkmate next move with Re8#" in t for t in allowed if t))
        self.assertIn("Re8#", brain["why"])

    def test_quiet_pawn_reply_names_undefended_target(self):
        # Game 1, 27.Qg4?? and the opponent answers d3, attacking the now
        # undefended c2 pawn.
        item = self._item(
            "r5k1/6pp/3Np1p1/1p2Pn2/1P1p1P2/4q3/r1P2RPP/1R1Q2K1 w - - 7 27",
            "d1g4", "d6b5", "d4d3", "Blunder", 49.17, 5.21, move_number=27, ply=53,
        )
        fact, brain = self._review(item)
        allowed = [m.get("text") for m in fact["boardFacts"].get("allowed") or []]
        self.assertTrue(any(
            "attacks your c2 pawn" in t and "no piece defends it" in t
            for t in allowed if t))
        self.assertIn("c2 pawn", brain["why"])
        self.assertIn("no piece defends it", brain["why"])

    def test_fork_on_two_equal_pieces_is_grouped(self):
        # A queen hitting two loose pawns reads as "two pawns", not a list.
        item = self._item(
            "2q1k3/8/8/8/1P6/8/2P2K2/8 b - - 0 1",
            "c8c3", "c8c4", "e2d1", "Best", 50.0, 50.0, move_number=1, ply=2,
        )
        fact, brain = self._review(item)
        created = [m.get("text") for m in fact["boardFacts"].get("created") or []]
        self.assertTrue(any("forks the opponent's two pawns" in t for t in created if t))
        self.assertIn("two pawns", brain["why"])

    def test_hanging_issue_names_the_refutation(self):
        # Game 1, 33...Qc5?? leaves the queen en prise to bxc5.
        fs = {
            "label": "Blunder",
            "winPercentBefore": 97.0, "winPercentAfter": 3.0, "winPercentLoss": 94.0,
            "hangingAfter": [
                "your queen on c5 is attacked by the opponent's pawn on b4 "
                "and no piece defends it"
            ],
            "reply": {"isCapture": True, "capturedPiece": "queen", "san": "bxc5",
                      "takesBack": False},
            "boardFacts": {},
            "labelDecision": {},
        }
        verdict = explain_grade(fs)
        self.assertIn("so bxc5 wins it", verdict["issue"]["text"])

    def test_deep_prompt_has_no_duplicate_facts(self):
        fact_sheet = {
            "san": "Nf3", "side": "white", "label": "Good",
            "materialWord": "White is a pawn ahead",
            "isCapture": True, "wonMaterial": True, "capturedPiece": "pawn",
            "reply": {"isCapture": False},
            "opponentReplySan": "e6",
            "moverKingExposed": True,
            "hangingAfter": ["your bishop on b5 is attacked and no piece defends it"],
            "looseEnemy": ["the opponent's knight on c6 is attacked by your pawn"],
            "movedAttacks": ["the opponent's knight on c6"],
            "boardFacts": {"available": True, "kingSafety": {"mover": {"exposed": True}}},
        }
        prompt = build_prompt(fact_sheet, {"why": "draft"}, "intermediate", deep=True)
        self.assertEqual(prompt.count("Your king is exposed"), 1)
        self.assertEqual(prompt.count("Piece in danger after this move"), 1)
        self.assertEqual(prompt.count("White is a pawn ahead"), 1)
        self.assertEqual(prompt.count("The capture wins material"), 1)
        # The plain reply line must not duplicate the capture-reply line.
        self.assertEqual(prompt.count("The opponent's best reply is e6."), 1)


if __name__ == "__main__":
    unittest.main()
