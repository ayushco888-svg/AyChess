"""Regression tests for multi-capture exchange reasoning.

Example position: White plays Ne5, and Black has the exchange
...Bxe5 dxe5 Nxe5.  Black wins only a pawn, not the knight.  The facts, the
verdict, the prompt and the guard must all report the net result.
"""

import chess

from app.services import board_facts, chess_brain, coach_guard, fact_sheet, llm_explainer


FEN_BEFORE = "r2rk3/pppq1ppp/2nbpn2/1N1p4/2NP4/P3P2P/1PPB1PP1/R2Q1RK1 w - - 0 21"


def _item():
    board = chess.Board(FEN_BEFORE)
    move = board.parse_san("Ne5")
    after = board.copy()
    after.push(move)
    return {
        "ply": 41,
        "side": "white",
        "san": "Ne5",
        "uci": "c4e5",
        "fenBefore": FEN_BEFORE,
        "fen": after.fen(),
        "label": "Mistake",
        "recommendedMove": "Qe2",
        "playerLevel": "intermediate",
        "evidence": {
            "bestMoveUci": "d1d2",
            "playedBestMove": False,
            "evaluation": {
                "winPercentBefore": 50.0,
                "winPercentAfter": 42.0,
                "winPercentLoss": 8.0,
                "centipawnLoss": 80,
            },
            "verified": True,
        },
        "evidenceBefore": {"lines": [{"uci": "c4e5", "pv": ["c4e5"]}]},
        "evidenceAfter": {"lines": [{"uci": "d6e5", "pv": ["d6e5", "d4e5", "c6e5"]}]},
    }


def test_exchange_solver_reports_net_pawn_not_knight():
    result = board_facts.analyze(FEN_BEFORE, "c4e5", move_number=21)
    assert result["available"]
    seqs = result.get("exchangeSequences") or []
    assert seqs, "the Bxe5 dxe5 Nxe5 exchange must be detected"
    top = seqs[0]
    assert top["target"] == "e5"
    assert top["targetPiece"] == "knight"
    assert top["net"] == 1
    assert top["line"] == ["Bxe5", "dxe5", "Nxe5"]
    assert "wins a pawn" in top["text"]


def test_fact_sheet_verdict_and_brain_state_the_net_result():
    fs = fact_sheet.build_fact_sheet(_item(), "intermediate")
    assert any("Bxe5 dxe5 Nxe5" in t and "wins a pawn" in t
               for t in (fs.get("exchangeSequences") or []))
    issue = (fs.get("gradeVerdict") or {}).get("issue") or {}
    assert issue.get("kind") == "exchange"
    assert "Bxe5 dxe5 Nxe5" in issue.get("text", "")
    assert "wins a pawn" in issue.get("text", "")
    why = chess_brain.explain(fs)["why"].lower()
    assert "wins a pawn" in why
    assert "wins the knight" not in why


def test_guard_rejects_winning_knight_but_accepts_real_exchange():
    fs = fact_sheet.build_fact_sheet(_item(), "intermediate")
    bad = (
        "You moved your knight to e5. The dark-squared bishop can capture on e5, "
        "winning the knight outright, so the opponent gains a clear material edge."
    )
    assert coach_guard.validate_coach_text(bad, fs, deep=True) == ""
    good = "Careful: the exchange on e5 runs Bxe5 dxe5 Nxe5, and the opponent wins a pawn."
    assert coach_guard.validate_coach_text(good, fs, deep=True) != ""


def test_prompt_contains_exchange_fact_and_rule():
    fs = fact_sheet.build_fact_sheet(_item(), "intermediate")
    brain = chess_brain.explain(fs)
    prompt = llm_explainer.build_prompt(fs, brain, "intermediate", deep=True)
    assert "Capture exchange after this move" in prompt
    assert "Bxe5 dxe5 Nxe5" in prompt
    assert "Never say a piece is won outright" in prompt
