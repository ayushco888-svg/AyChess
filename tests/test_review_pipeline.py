"""Integration tests for the backend Game Review pipeline.

These tests use the real Stockfish engine at a low depth for fast move-count
and duplicate checks, plus deterministic fake engines for failure/retry and
depth-verification scenarios.
"""
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "backend"))

import chess

from app.services import game_review
from app.services.classification import LABELS
from app.services.game_review import ReviewCancelled, review_pgn_game
from app.services.stockfish_engine import AnalysisResult, EngineInfo, StockfishEngine

ROOT = Path(__file__).resolve().parents[1]
STOCKFISH = ROOT / "stockfish.exe"


class FakeEngine:
    """Small UCI-engine stand-in returning legal top moves for a FEN/depth."""
    def __init__(self, mode="ok", target_fen=None):
        self.mode = mode
        self.target_fen = target_fen
        self.calls = []

    def is_alive(self):
        return True

    def start(self):
        return True

    def stop(self):
        return None

    def _result(self, fen, depth, best=None, top_cp=0, second_cp=-50):
        board = chess.Board(fen)
        legal = [move.uci() for move in board.legal_moves]
        if not legal:
            return AnalysisResult(fen=fen, depth=depth)
        chosen = best if best in legal else legal[0]
        second = next((uci for uci in legal if uci != chosen), chosen)
        return AnalysisResult(
            fen=fen,
            best_move=chosen,
            evaluation_cp=top_cp,
            depth=depth,
            nodes=100,
            time_ms=1,
            all_lines=[
                EngineInfo(multipv=1, score_cp=top_cp, pv=[chosen], depth=depth, nodes=100),
                EngineInfo(multipv=2, score_cp=second_cp, pv=[second], depth=depth, nodes=100),
            ],
        )

    def analyse_position(self, fen, depth=None, time_ms=None, multipv=1, elo=None):
        depth = depth or 10
        self.calls.append((fen, depth))
        if self.mode == "fail":
            raise RuntimeError("simulated engine failure")
        if self.mode == "empty":
            return AnalysisResult(fen=fen, depth=depth)
        if self.mode == "depth" and self.target_fen and fen == self.target_fen:
            if depth <= 10:
                # Provisional: huge gap makes Nh3-g1 look like a Great candidate.
                return self._result(fen, depth, best="h3g1", top_cp=20, second_cp=-100)
            # Deeper verification: near-equal line, so it is only Best.
            return self._result(fen, depth, best="h3g1", top_cp=20, second_cp=18)
        return self._result(fen, depth)


class FakeEngineTests(unittest.TestCase):
    def setUp(self):
        game_review._clear_cache()

    def test_failure_preserves_plies_and_retry_does_not_duplicate(self):
        pgn = "1. e4 e5 2. Nf3 Nc6 *"
        failed = review_pgn_game(pgn, 8, FakeEngine("fail"))
        self.assertEqual(failed["totalPlies"], 4)
        self.assertFalse(failed["integrity"]["valid"])
        self.assertEqual(len(failed["integrity"]["unclassifiedPlies"]), 4)
        self.assertTrue(all(item["label"] is None for item in failed["items"] if item["ply"] > 0))
        self.assertTrue(all(item["status"] == "failed" for item in failed["items"] if item["ply"] > 0))

        game_review._clear_cache()
        retried = review_pgn_game(pgn, 8, FakeEngine("ok"))
        self.assertTrue(retried["integrity"]["valid"])
        self.assertEqual(retried["counts"]["totalClassified"], 4)
        self.assertEqual(retried["counts"]["whiteClassified"], 2)
        self.assertEqual(retried["counts"]["blackClassified"], 2)
        plies = [item["ply"] for item in retried["items"] if item["ply"] > 0]
        self.assertEqual(plies, [1, 2, 3, 4])
        self.assertEqual(len(set(plies)), 4)

    def test_empty_engine_result_is_failure_and_not_cached(self):
        pgn = "1. e4 e5 *"
        failed = review_pgn_game(pgn, 8, FakeEngine("empty"))
        self.assertFalse(failed["integrity"]["valid"])
        self.assertEqual(len(failed["integrity"]["unclassifiedPlies"]), 2)
        # No cache clear between these calls: a bad result must not be reused.
        retried = review_pgn_game(pgn, 8, FakeEngine("ok"))
        self.assertTrue(retried["integrity"]["valid"])
        self.assertEqual(retried["integrity"]["totalClassified"], 2)

    def test_cancelled_review_stops_before_analysis(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(ReviewCancelled):
            review_pgn_game("1. e4 e5 *", 8, FakeEngine("ok"), cancel_event=cancel)

    def test_deeper_verification_updates_label_without_duplicate(self):
        fen = "rnbqkbnr/pppppppp/8/8/8/7N/PPPPPPPP/RNBQKB1R w KQkq - 0 1"
        pgn = f'[SetUp "1"]\n[FEN "{fen}"]\n\n1. Ng1 *'
        fake = FakeEngine("depth", target_fen=fen)
        result = review_pgn_game(pgn, 10, fake)
        self.assertIn((fen, 12), fake.calls)
        first = next(item for item in result["items"] if item["ply"] == 1)
        self.assertEqual(first["label"], "Best")
        self.assertEqual(first["analysisDepth"], 12)
        self.assertTrue(first["evidence"]["verified"])
        self.assertTrue(result["integrity"]["valid"])
        self.assertEqual(result["counts"]["totalClassified"], 1)
        self.assertNotEqual(first["label"], "Great")


class EngineParserTests(unittest.TestCase):
    def test_currmove_progress_lines_do_not_hide_deep_scores(self):
        engine = StockfishEngine(str(STOCKFISH), threads=2, hash_mb=128)
        fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
        lines = [
            "info depth 29 seldepth 40 multipv 1 score cp 24 wdl 40 952 8 nodes 100 nps 10 time 100 pv e2e4 e7e5",
            "info depth 30 currmove h2h4 currmovenumber 18",
            "info depth 30 seldepth 35 multipv 1 score cp 21 wdl 42 950 8 nodes 15539795 nps 1024714 time 15165 pv g1f3 d7d5",
            "info depth 30 currmove a2a3 currmovenumber 20",
            "info depth 30 seldepth 46 multipv 2 score cp 21 wdl 42 950 8 nodes 15539795 nps 1024714 time 15165 pv d2d4 d7d5",
            "info depth 30 seldepth 55 multipv 3 score cp 20 wdl 41 951 8 nodes 100 nps 10 time 15165 pv e2e4 e7e5",
            "bestmove g1f3 ponder d7d5",
        ]
        result = engine._parse_analysis(fen, lines, 3)
        self.assertEqual(result.best_move, "g1f3")
        self.assertEqual(result.evaluation_cp, 21)
        self.assertEqual(len(result.all_lines), 3)
        self.assertEqual([line.score_cp for line in result.all_lines], [21, 21, 20])

    def test_equal_depth_newer_scored_line_replaces_older_line(self):
        engine = StockfishEngine(str(STOCKFISH), threads=2, hash_mb=128)
        fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
        lines = [
            "info depth 20 multipv 1 score cp 30 pv e2e4 e7e5",
            "info depth 20 multipv 1 score cp 27 pv g1f3 d7d5",
            "bestmove g1f3 ponder d7d5",
        ]
        result = engine._parse_analysis(fen, lines, 3)
        self.assertEqual(result.evaluation_cp, 27)
        self.assertEqual(result.principal_variation[:2], ["g1f3", "d7d5"])


class RealEngineReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not STOCKFISH.exists():
            raise unittest.SkipTest("stockfish.exe is not available")
        cls.engine = StockfishEngine(str(STOCKFISH), threads=2, hash_mb=128)
        cls.engine.start()

    @classmethod
    def tearDownClass(cls):
        cls.engine.stop()

    def setUp(self):
        game_review._clear_cache()

    def assert_counts(self, result, white, black, total_moves=None):
        self.assertEqual(result["whitePlies"], white)
        self.assertEqual(result["blackPlies"], black)
        self.assertEqual(result["totalPlies"], white + black)
        self.assertEqual(result["totalMoves"], total_moves if total_moves is not None else (white + black + 1) // 2)
        integrity = result["integrity"]
        self.assertTrue(integrity["valid"], integrity)
        self.assertEqual(integrity["whiteClassified"], white)
        self.assertEqual(integrity["blackClassified"], black)
        self.assertEqual(integrity["totalClassified"], white + black)
        self.assertEqual(integrity["uniquePlyRecords"], white + black)
        self.assertEqual(integrity["duplicatePlies"], [])
        self.assertEqual(integrity["unclassifiedPlies"], [])
        self.assertEqual(sum(result["counts"]["white"].values()), white)
        self.assertEqual(sum(result["counts"]["black"].values()), black)
        self.assertEqual(sum(result["counts"]["total"].values()), white + black)
        moves = [item for item in result["items"] if item["ply"] > 0]
        self.assertEqual(len(moves), white + black)
        self.assertEqual(len({item["id"] for item in moves}), white + black)
        for item in moves:
            self.assertIn(item["label"], LABELS)
            self.assertEqual(item["status"], "final")
            first_side = "black" if result["startColor"] == "black" else "white"
            expected_side = first_side if item["ply"] % 2 == 1 else ("black" if first_side == "white" else "white")
            self.assertEqual(item["side"], expected_side)
        # No duplicate class label may be attached to a different ply key.
        self.assertEqual(len({(item["ply"], item["label"]) for item in moves}), white + black)

    def test_move_counts_short_odd_and_even_games(self):
        cases = [
            ("1. e4 e5 *", 1, 1),
            ("1. e4 *", 1, 0),
            ("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 1-0", 3, 3),
            ("1. e4 d5 2. exd5 Qxd5 0-1", 2, 2),
        ]
        for pgn, white, black in cases:
            with self.subTest(pgn=pgn):
                result = review_pgn_game(pgn, 4, self.engine)
                self.assert_counts(result, white, black)

    def test_white_checkmate_and_ten_labels_only(self):
        result = review_pgn_game("1. e4 f6 2. d4 g5 3. Qh5# 1-0", 4, self.engine)
        self.assert_counts(result, 3, 2)
        last = next(item for item in result["items"] if item["ply"] == 5)
        self.assertIn(last["label"], LABELS)
        self.assertEqual(last["evaluation"], "Checkmate")
        self.assertTrue(last["explanation"])

    def test_stalemate_draw(self):
        pgn = ("1. e3 a5 2. Qh5 Ra6 3. Qxa5 h5 4. Qxc7 Rah6 5. h4 f6 "
               "6. Qxd7+ Kf7 7. Qxb7 Qd3 8. Qxb8 Qh7 9. Qxc8 Kg6 10. Qe6 1/2-1/2")
        result = review_pgn_game(pgn, 4, self.engine)
        self.assert_counts(result, 10, 9)
        last = next(item for item in result["items"] if item["ply"] == 19)
        self.assertEqual(last["evaluation"], "Draw")

    def test_pgn_variations_use_mainline_only(self):
        result = review_pgn_game("1. e4 (1. d4 d5 2. c4) e5 2. Nf3 *", 4, self.engine)
        self.assert_counts(result, 2, 1)
        self.assertEqual([item["san"] for item in result["items"] if item["ply"] > 0], ["e4", "e5", "Nf3"])

    def test_reanalysis_returns_same_unique_records(self):
        pgn = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 *"
        first = review_pgn_game(pgn, 4, self.engine)
        second = review_pgn_game(pgn, 4, self.engine)
        self.assert_counts(first, 3, 3)
        self.assert_counts(second, 3, 3)
        self.assertEqual(first["counts"], second["counts"])
        self.assertEqual(
            [(item["ply"], item["san"], item["label"]) for item in first["items"]],
            [(item["ply"], item["san"], item["label"]) for item in second["items"]],
        )

    def test_regression_opera_game_and_fools_mate(self):
        opera = (
            "1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 "
            "6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 "
            "11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6 "
            "15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0"
        )
        result = review_pgn_game(opera, 4, self.engine)
        self.assert_counts(result, 17, 16)
        self.assertEqual(result["items"][-1]["evaluation"], "Checkmate")

        fools = "1. f3 e5 2. g4 Qh4# 0-1"
        result = review_pgn_game(fools, 4, self.engine)
        self.assert_counts(result, 2, 2)
        self.assertEqual(result["items"][-1]["evaluation"], "Checkmate")
        self.assertIn(result["items"][-1]["label"], LABELS)

    def test_custom_fen_start_counts_and_move_numbers(self):
        fen = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
        pgn = f'[SetUp "1"]\n[FEN "{fen}"]\n\n2. Nf3 *'
        result = review_pgn_game(pgn, 4, self.engine)
        self.assert_counts(result, 1, 0, total_moves=2)
        first = next(item for item in result["items"] if item["ply"] == 1)
        self.assertEqual(first["side"], "white")
        self.assertEqual(first["moveNumber"], 2)
        self.assertEqual(result["totalMoves"], 2)

        black_fen = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 2"
        black_pgn = f'[SetUp "1"]\n[FEN "{black_fen}"]\n\n2... Nc6 *'
        black_result = review_pgn_game(black_pgn, 4, self.engine)
        self.assert_counts(black_result, 0, 1, total_moves=2)
        black_first = next(item for item in black_result["items"] if item["ply"] == 1)
        self.assertEqual(black_first["side"], "black")
        self.assertEqual(black_first["moveNumber"], 2)
        self.assertEqual(black_result["totalMoves"], 2)

    def test_illegal_pgn_move_is_reported(self):
        with self.assertRaises(ValueError):
            review_pgn_game("1. e4 e5 2. Ke3 *", 4, self.engine)

    def test_book_only_for_actual_opening_continuation(self):
        result = review_pgn_game("1. e4 d5 2. f3 *", 4, self.engine)
        labels = [item["label"] for item in result["items"] if item["ply"] > 0]
        self.assertEqual(labels[0], "Book")   # 1. e4
        self.assertEqual(labels[1], "Book")   # 1... d5
        self.assertNotEqual(labels[2], "Book")  # 2. f3 is not a named book continuation


if __name__ == "__main__":
    unittest.main(verbosity=2)
