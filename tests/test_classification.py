"""Unit tests for AyChess deterministic classification and count invariants."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "backend"))

import chess

from app.services.classification import (
    LABELS,
    LineEval,
    PositionEvidence,
    classify_move,
    count_classifications,
)


def make_evidence(fen: str, cp=None, mate=None, best="e2e4", lines=None) -> PositionEvidence:
    if lines is None:
        lines = [
            (1, best, cp, mate),
            (2, "d2d4", None if cp is None else cp - 60, None),
        ]
    line_objs = [
        LineEval(multipv=mpv, uci=uci, cp=score_cp, mate=score_mate, pv=[uci] if uci else [], depth=20)
        for mpv, uci, score_cp, score_mate in lines
    ]
    return PositionEvidence(
        fen=fen, depth=20, nodes=1000, best_move=best, best_move_san=None,
        cp=cp, mate=mate, expected_points=None, lines=line_objs,
    )


START = chess.STARTING_FEN
START_BOARD = chess.Board()
E4 = chess.Move.from_uci("e2e4")
D4 = chess.Move.from_uci("d2d4")


def classify_start(played=E4, before_cp=0, before_mate=None, after_cp=0, after_mate=None,
                   before_lines=None, before_best="e2e4", is_book=False, terminal_after=None,
                   previous_loss=None, verified=True, board=START_BOARD, move_obj=None,
                   after_obj=None):
    if before_lines is None:
        before_lines = [(1, before_best, before_cp, before_mate), (2, "a2a3", -300, None)]
    before = make_evidence(board.fen(), cp=before_cp, mate=before_mate, best=before_best, lines=before_lines)
    # Create after evidence with the position AFTER the move
    if after_obj is None:
        after_board = board.copy()
        after_board.push(move_obj or played)
        after = make_evidence(after_board.fen(), cp=after_cp, mate=after_mate)
    else:
        after = after_obj
    return classify_move(
        board_before=board, move=move_obj or played, played_uci=(move_obj or played).uci(),
        ply=3, side="white", move_number=2, before=before, after=after,
        is_book=is_book, terminal_after=terminal_after,
        previous_move_loss_win=previous_loss, analysis_depth=20, verified=verified,
    )


class ClassificationLabelTests(unittest.TestCase):
    def test_all_ten_labels_exist(self):
        self.assertEqual(len(LABELS), 10)
        self.assertEqual(set(LABELS), {
            "Brilliant", "Great", "Best", "Excellent", "Good", "Book",
            "Inaccuracy", "Mistake", "Miss", "Blunder",
        })

    def test_book(self):
        result = classify_start(is_book=True)
        self.assertEqual(result.label, "Book")
        self.assertEqual(result.status, "final")

    def test_best_exact(self):
        result = classify_start(
            before_lines=[(1, "e2e4", 0, None), (2, "d2d4", -10, None)],
            before_cp=0, after_cp=0,
        )
        self.assertEqual(result.label, "Best")

    def test_excellent(self):
        result = classify_start(before_best="d2d4", before_cp=0, after_cp=5)
        self.assertEqual(result.label, "Excellent")

    def test_good(self):
        result = classify_start(before_best="d2d4", before_cp=0, after_cp=40)
        self.assertEqual(result.label, "Good")

    def test_inaccuracy(self):
        # About 7.3 winning-chance points lost from equality.
        result = classify_start(before_best="d2d4", before_cp=0, after_cp=80)
        self.assertEqual(result.label, "Inaccuracy")

    def test_small_midgame_drop_is_good(self):
        # 70 cp from equality (~6.4 winning-chance points) is a Good move now,
        # not an Inaccuracy: small midgame drops were over-labelled.
        result = classify_start(before_best="d2d4", before_cp=0, after_cp=70)
        self.assertEqual(result.label, "Good")

    def test_mistake(self):
        result = classify_start(before_best="d2d4", before_cp=0, after_cp=120)
        self.assertEqual(result.label, "Mistake")

    def test_blunder(self):
        # Blunder band: > 36 percentage points of winning chance lost.
        # before cp=0 (50%) -> after cp=600 for opponent (mover ~10%) => ~40%.
        result = classify_start(before_best="d2d4", before_cp=0, after_cp=600)
        self.assertEqual(result.label, "Blunder")

    def test_large_but_not_collapse_loss_is_mistake(self):
        # 250 cp loss (~31 win% points) is a serious Mistake, not a Blunder.
        result = classify_start(before_best="d2d4", before_cp=0, after_cp=250)
        self.assertEqual(result.label, "Mistake")

    def test_miss(self):
        # Miss: CLEAR winning position (win_before >= 70%), gave up 10-20% win chance,
        # but STILL WINNING after (win_after >= 50%)
        # before: White to move, cp=240 → win% ≈ 70.8%
        # after: Black to move, cp=30 (Black advantage) → White win% = win_percent(-30) ≈ 47.2%
        # loss = 70.8% - 47.2% = 23.6% → too high (Blunder)
        # 
        # Need: win_before >= 70%, win_after >= 50%, loss 10-20%
        # before: cp=220 → win% ≈ 69.2%
        # after: cp=10 (Black advantage) → White win% = win_percent(-10) ≈ 49.1%
        # loss = 69.2% - 49.1% = 20.1% → still too high
        #
        # before: cp=200 → win% ≈ 67.6% (below 70%)
        # 
        # Let's use cp=260 (72.3%) before, cp=40 (46.3%) after
        # loss = 72.3% - 46.3% = 26% → too high
        #
        # The issue: Miss requires win_after >= 50% (still winning)
        # But if opponent gets advantage, win_after drops below 50%
        #
        # Correct Miss scenario: Player had winning position, missed best move,
        # but the played move STILL keeps them winning (just less so)
        # before: cp=300 → win% ≈ 75%
        # after: cp=150 → opponent has advantage but we're still winning? No, cp=150 for opponent = -150 for us = 32% win
        #
        # Actually: Miss means we had a winning position, missed the best move,
        # but our move is still "good enough" to keep winning chances >= 50%
        # before: cp=400 → win% ≈ 85%
        # after: cp=200 → opponent has +200, but we have -200 → win% ≈ 32% (not winning)
        #
        # Realistic Miss: before cp=500 (90%), after cp=300 (opponent +300 = us -300 → 15%) no
        #
        # Let me think differently: Miss is when the BEST move was winning (>=70%)
        # but the played move is still winning (>=50%) just less so
        # AND the gap to best move is >= 5%
        #
        # before: best move keeps us at cp=400 (90% win)
        # after played move: we're at cp=250 (opponent -250 = us +250? No, after our move it's opponent's turn)
        # If after our move, opponent has cp=-250 (we're +250), that's 72% win for us
        # So: before cp=400, after cp=-250 (from opponent's view = we're +250)
        # But after_cp in test is from side-to-move view...
        #
        # Simpler: before White has cp=200 (67.6%), best move keeps +200
        # White plays suboptimal, after Black has cp=50 (Black advantage 50 = White -50 = 49%)
        # That's not winning for White after.
        #
        # Miss test needs: win_before >= 70%, win_after >= 50%, loss 10-20%
        # win_before=72% (cp≈260), win_after=52% (cp≈-10), loss=20% → Blunder boundary
        # win_before=75% (cp≈300), win_after=58% (cp≈-20), loss=17% → Miss
        # But cp=-20 means Black has +20, White has -20 = 48% win... not 58%
        # win_percent(-20) = 48.2%
        #
        # OK the issue is: after the move, it's OPPONENT's turn. If opponent has advantage, our win% < 50%.
        # Miss requires we're STILL winning (>=50%) after our move.
        # So the position after our move must still favor US.
        # That means the opponent's eval must be negative (our advantage).
        #
        # before: White to move, cp=300 (75% win)
        # White plays move, now Black to move with cp=-200 (White advantage 200 = 67.6% win)
        # loss = 75% - 67.6% = 7.4% → too small for Miss
        #
        # before: White to move, cp=400 (85% win)
        # White plays move, now Black to move with cp=-100 (White advantage 100 = 65% win)
        # loss = 85% - 65% = 20% → Miss range!
        # 
        # So: before_cp=400, after_cp=-100 (from Black's view = White +100)
        # But wait, after_cp in test is from side-to-move view (Black's view)
        # So after_cp = -100 means Black has -100 = White has +100
        
        result = classify_start(
            before_best="d2d4",
            before_lines=[(1, "d2d4", 400, None), (2, "a2a3", 300, None)],
            before_cp=400, after_cp=-100, previous_loss=10.0, verified=True,
        )
        self.assertEqual(result.label, "Miss")

    def test_great_requires_unique_critical_move(self):
        result = classify_start(
            before_lines=[(1, "e2e4", 20, None), (2, "d2d4", -80, None)],
            before_cp=20, after_cp=-15, verified=True,
        )
        self.assertEqual(result.label, "Great")
        self.assertEqual(result.confidence, "high")

    def test_brilliant_sound_sacrifice(self):
        board = chess.Board("rnbqkbnr/ppp1pppp/3p4/8/8/5N2/PPPPPPPP/RNBQKB1R w KQkq - 0 1")
        move = chess.Move.from_uci("f3e5")
        result = classify_start(
            board=board, move_obj=move,
            before_best="f3e5",
            before_lines=[(1, "f3e5", 10, None), (2, "d2d4", -100, None)],
            before_cp=10, after_cp=-20, verified=True,
        )
        self.assertEqual(result.label, "Brilliant")
        self.assertTrue(result.evidence["sacrifice"]["is_sacrifice"])

    def test_unverified_brilliant_is_not_published(self):
        board = chess.Board("rnbqkbnr/ppp1pppp/3p4/8/8/5N2/PPPPPPPP/RNBQKB1R w KQkq - 0 1")
        move = chess.Move.from_uci("f3e5")
        result = classify_start(
            board=board, move_obj=move,
            before_best="f3e5",
            before_lines=[(1, "f3e5", 10, None), (2, "d2d4", -100, None)],
            before_cp=10, after_cp=-20, verified=False,
        )
        self.assertNotEqual(result.label, "Brilliant")
        self.assertEqual(result.label, "Great")
        self.assertTrue(result.needs_verification)
        self.assertEqual(result.evidence["candidateLabel"], "Brilliant")

    def test_capture_in_already_decided_position_is_not_great(self):
        # A routine capture when already clearly winning (>= 85%) is Best,
        # even with a large gap to the second engine line.
        board = chess.Board("r3k2r/1pp2ppp/8/8/8/8/1PP2PPP/R3K2R b KQkq - 0 1")
        move = chess.Move.from_uci("a8a1")
        before = make_evidence(
            board.fen(), cp=900, best="a8a1",
            lines=[(1, "a8a1", 900, None), (2, "h8h1", 350, None)],
        )
        after_board = board.copy()
        after_board.push(move)
        result = classify_move(
            board_before=board, move=move, played_uci="a8a1", ply=10, side="black",
            move_number=5, before=before,
            after=make_evidence(after_board.fen(), cp=-900),
            analysis_depth=20, verified=True,
        )
        self.assertEqual(result.label, "Best")

    def test_quiet_continuation_in_winning_position_is_not_great(self):
        # A unique quiet move in a decisive position is Best, not Great.
        result = classify_start(
            before_lines=[(1, "e2e4", 900, None), (2, "d2d4", 350, None)],
            before_cp=900, after_cp=-900,
        )
        self.assertEqual(result.label, "Best")

    def test_checkmate_move_uses_one_of_ten_labels(self):
        board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 1")
        move = chess.Move.from_uci("e1e8")
        before = make_evidence(board.fen(), cp=None, mate=1, best="e1e8",
                               lines=[(1, "e1e8", None, 1), (2, "e1e7", None, 3)])
        result = classify_move(
            board_before=board, move=move, played_uci="e1e8", ply=1, side="white",
            move_number=1, before=before, after=None, terminal_after="checkmate",
            analysis_depth=20, verified=False,
        )
        self.assertEqual(result.label, "Best")
        self.assertIn(result.label, LABELS)

    def test_lost_position_equal_alternative_is_excellent(self):
        # In a lost position, playing an alternative that keeps the same
        # evaluation as the top move is Excellent (the top move itself is Best).
        result = classify_start(
            played=D4,
            before_lines=[(1, "e2e4", -900, None), (2, "d2d4", -900, None)],
            before_cp=-900, after_cp=900,
        )
        self.assertEqual(result.label, "Excellent")

    def test_equivalent_top_evaluation_is_best_in_winning_position(self):
        result = classify_start(
            before_best="d2d4", played=E4,
            before_lines=[(1, "d2d4", 900, None), (2, "e2e4", 900, None)],
            before_cp=900, after_cp=-900,
        )
        self.assertEqual(result.label, "Best")

    def test_winning_position_large_cp_concession_is_good(self):
        result = classify_start(
            before_best="d2d4", played=E4,
            before_lines=[(1, "d2d4", 900, None), (2, "e2e4", 780, None)],
            before_cp=900, after_cp=-780,
        )
        self.assertEqual(result.label, "Good")

    def test_missed_forced_mate_is_miss_even_when_still_winning(self):
        before_lines = [(1, "d2d4", None, 1), (2, "e2e4", 900, None)]
        result = classify_start(
            before_best="d2d4", played=E4, before_lines=before_lines,
            before_cp=None, before_mate=1,
            after_obj=make_evidence(START, cp=-900, best="a2a3"),
        )
        self.assertEqual(result.label, "Miss")
        self.assertIn("forced mate", result.explanation.lower())

    def test_missed_win_that_turns_into_loss_is_still_miss(self):
        # Winning position (cp=200, ~67.6%) with a unique best move (gap ~6.7
        # win% points).  The played move throws it into a lost position
        # (after cp=400 for the opponent, mover ~18.6%) - the defining fact
        # is the missed win, so it stays a Miss.
        result = classify_start(
            before_best="d2d4",
            before_lines=[(1, "d2d4", 200, None), (2, "a2a3", 120, None)],
            before_cp=200, after_cp=400, previous_loss=10.0,
        )
        self.assertEqual(result.label, "Miss")

    def test_bad_move_without_a_unique_missed_chance_is_blunder(self):
        # Not clearly winning before (cp=120, ~59%) and no unique best move:
        # a collapse is a Blunder, not a Miss.
        result = classify_start(
            before_best="d2d4",
            before_lines=[(1, "d2d4", 120, None), (2, "a2a3", 110, None)],
            before_cp=120, after_cp=400, previous_loss=10.0,
        )
        self.assertEqual(result.label, "Blunder")

    def test_missed_chance_with_only_small_best_move_gap_is_mistake(self):
        # Top two lines are nearly equal (gap < 5 win% points): there was no
        # single clear missed opportunity, so the loss is a Mistake.
        result = classify_start(
            before_best="d2d4",
            before_lines=[(1, "d2d4", 300, None), (2, "a2a3", 280, None)],
            before_cp=300, after_cp=100, previous_loss=10.0,
        )
        self.assertEqual(result.label, "Mistake")

    def test_routine_piece_recapture_is_not_great(self):
        # After 2.exd5, ...Qxd5 recaptures on the same square.  Even with a
        # large unique gap it is a routine recapture, so Best, not Great.
        board = chess.Board("rnbqkbnr/ppp1pppp/8/3P4/8/8/PPPP1PPP/RNBQKBNR b KQkq - 0 2")
        move = chess.Move.from_uci("d8d5")
        lines = [(1, "d8d5", 0, None), (2, "d8d6", -150, None)]
        after_board = board.copy()
        after_board.push(move)
        after = make_evidence(after_board.fen(), cp=-10)

        def run(prev_uci=None, prev_cap=None):
            before = make_evidence(board.fen(), cp=0, best="d8d5", lines=lines)
            return classify_move(
                board_before=board, move=move, played_uci="d8d5", ply=3,
                side="black", move_number=2, before=before, after=after,
                previous_move_uci=prev_uci, previous_move_was_capture=prev_cap,
                analysis_depth=20, verified=True,
            )

        self.assertEqual(run().label, "Great")
        self.assertEqual(run("e4d5", True).label, "Best")
        # A pawn recapture of a piece can still be Great (7.dxe5 in Game3).
        pawn_move = chess.Move.from_uci("d4e5")
        pawn_board = chess.Board("rnbqk2r/p1pppppp/2p2n2/4b3/3PP3/8/PPP2PPP/RNBQK2R w KQkq - 0 1")
        pb_after = pawn_board.copy()
        pb_after.push(pawn_move)
        before = make_evidence(
            pawn_board.fen(), cp=400, best="d4e5",
            lines=[(1, "d4e5", 400, None), (2, "d4d5", 100, None)],
        )
        res = classify_move(
            board_before=pawn_board, move=pawn_move, played_uci="d4e5", ply=1,
            side="white", move_number=1, before=before,
            after=make_evidence(pb_after.fen(), cp=-400),
            previous_move_uci="d6e5", previous_move_was_capture=True,
            analysis_depth=20, verified=True,
        )
        self.assertEqual(res.label, "Great")

    def test_pawn_grab_in_already_decided_position_is_not_great(self):
        board = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/8/5N2/PPPPPPPP/RNBQKB1R w KQkq - 0 1")
        move = chess.Move.from_uci("f3e5")
        after_board = board.copy()
        after_board.push(move)
        before = make_evidence(
            board.fen(), cp=700, best="f3e5",
            lines=[(1, "f3e5", 700, None), (2, "d2d4", 300, None)],
        )
        res = classify_move(
            board_before=board, move=move, played_uci="f3e5", ply=1,
            side="white", move_number=1, before=before,
            after=make_evidence(after_board.fen(), cp=-700),
            analysis_depth=20, verified=True,
        )
        self.assertEqual(res.label, "Best")

    def test_brilliant_not_awarded_in_already_decided_position(self):
        board = chess.Board("rnbqkbnr/ppp1pppp/3p4/8/8/5N2/PPPPPPPP/RNBQKB1R w KQkq - 0 1")
        move = chess.Move.from_uci("f3e5")
        after_board = board.copy()
        after_board.push(move)
        before = make_evidence(
            board.fen(), cp=750, best="f3e5",
            lines=[(1, "f3e5", 750, None), (2, "d2d4", -100, None)],
        )
        res = classify_move(
            board_before=board, move=move, played_uci="f3e5", ply=1,
            side="white", move_number=1, before=before,
            after=make_evidence(after_board.fen(), cp=-750),
            analysis_depth=20, verified=True,
        )
        self.assertNotEqual(res.label, "Brilliant")

    def test_near_best_in_winning_position_is_best(self):
        # Losing at most 0.5 win% points and 15 cp in an already winning
        # position is inside engine noise and counts as Best.
        board = chess.Board()
        before = make_evidence(
            board.fen(), cp=500, best="d2d4",
            lines=[(1, "d2d4", 500, None), (2, "a2a3", 300, None)],
        )
        after_board = board.copy()
        after_board.push(E4)
        after = make_evidence(after_board.fen(), cp=-497)
        res = classify_move(
            board_before=board, move=E4, played_uci="e2e4", ply=1, side="white",
            move_number=1, before=before, after=after,
            analysis_depth=20, verified=True,
        )
        self.assertEqual(res.label, "Best")

    def test_single_engine_line_is_not_proof_of_unique_great_move(self):
        result = classify_start(
            before_best="e2e4", played=E4,
            before_lines=[(1, "e2e4", 20, None)],
            before_cp=20, after_cp=-15,
        )
        self.assertEqual(result.label, "Best")
        self.assertIsNone(result.evidence["candidateGapWinPercent"])

    def test_unverified_great_is_marked_provisional(self):
        result = classify_start(
            before_lines=[(1, "e2e4", 20, None), (2, "d2d4", -80, None)],
            before_cp=20, after_cp=-15, verified=False,
        )
        self.assertEqual(result.label, "Great")
        self.assertEqual(result.status, "provisional")
        self.assertTrue(result.needs_verification)

    def test_checkmate_is_never_a_blunder_even_if_engine_prefers_another_move(self):
        board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 1")
        move = chess.Move.from_uci("e1e8")
        before = make_evidence(
            board.fen(), cp=0, best="a1a2",
            lines=[(1, "a1a2", 0, None), (2, "e1e8", None, 1)],
        )
        result = classify_move(
            board_before=board, move=move, played_uci="e1e8", ply=1, side="white",
            move_number=1, before=before, after=None, terminal_after="checkmate",
            analysis_depth=20, verified=False,
        )
        self.assertEqual(result.label, "Best")
        self.assertIn("checkmate", result.explanation.lower())

    def test_missing_evidence_is_failed_not_invented(self):
        result = classify_move(
            board_before=START_BOARD, move=E4, played_uci="e2e4", ply=1, side="white",
            move_number=1, before=None, after=None, analysis_depth=20,
        )
        self.assertIsNone(result.label)
        self.assertEqual(result.status, "failed")


class CountingInvariantTests(unittest.TestCase):
    def make_records(self, white=28, black=27):
        records = []
        total = white + black
        for index in range(total):
            ply = index + 1
            records.append({
                "ply": ply, "label": LABELS[index % len(LABELS)],
                "evidence": {"side": "white" if ply % 2 == 1 else "black"},
            })
        return records

    def test_55_ply_game_matches_invariant(self):
        records = self.make_records(28, 27)
        counts = count_classifications(records, 28, 27)
        self.assertTrue(counts["valid"])
        self.assertEqual(counts["totalPlies"], 55)
        self.assertEqual(counts["whitePlies"], 28)
        self.assertEqual(counts["blackPlies"], 27)
        self.assertEqual(counts["whiteClassified"], 28)
        self.assertEqual(counts["blackClassified"], 27)
        self.assertEqual(counts["totalClassified"], 55)
        self.assertEqual(counts["uniquePlyRecords"], 55)
        self.assertEqual(sum(counts["total"].values()), 55)

    def test_duplicate_ply_is_detected(self):
        records = self.make_records(2, 2)
        records.append(dict(records[0]))
        counts = count_classifications(records, 2, 2)
        self.assertFalse(counts["valid"])
        self.assertEqual(counts["duplicates"], [1])
        self.assertEqual(counts["totalClassified"], 4)

    def test_missing_classification_is_detected(self):
        records = self.make_records(2, 2)
        records[1]["label"] = None
        counts = count_classifications(records, 2, 2)
        self.assertFalse(counts["valid"])
        self.assertEqual(counts["unclassified"], 1)
        self.assertEqual(counts["totalClassified"], 3)

    def test_wrong_side_is_detected(self):
        records = self.make_records(1, 1)
        records[0]["evidence"]["side"] = "black"
        counts = count_classifications(records, 1, 1)
        self.assertFalse(counts["valid"])
        self.assertEqual(counts["wrongSide"], 1)

    def test_zero_black_moves_is_valid(self):
        records = self.make_records(1, 0)
        counts = count_classifications(records, 1, 0)
        self.assertTrue(counts["valid"])
        self.assertEqual(counts["totalClassified"], 1)

    def test_black_to_move_start_counts_use_real_sides(self):
        records = [
            {"ply": 1, "label": "Book", "side": "black", "status": "final",
             "evidence": {"side": "black"}},
            {"ply": 2, "label": "Best", "side": "white", "status": "final",
             "evidence": {"side": "white"}},
        ]
        counts = count_classifications(records, 1, 1, start_color="black")
        self.assertTrue(counts["valid"])
        self.assertEqual(counts["whiteClassified"], 1)
        self.assertEqual(counts["blackClassified"], 1)
        self.assertEqual(counts["wrongSide"], 0)
        self.assertEqual(counts["black"]["Book"], 1)
        self.assertEqual(counts["white"]["Best"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
