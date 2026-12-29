"""Export a coach training set (JSONL) from saved game-review items.

Each line: {"instruction": ..., "facts": [...], "output": "<AyBot note>"}
Use it later to fine-tune a small local model (LoRA) on AyBot's simple-English
style.  The facts come from the fact sheet; the output is the approved AyBot
text (the deterministic brain note, or a text a human marked as good).

Usage:
    python build/export_coach_dataset.py tmp/test_games_review.json out.jsonl
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "backend"))


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: python build/export_coach_dataset.py <review.json> <out.jsonl>")
        return 1
    from app.services.fact_sheet import build_fact_sheet
    from app.services.chess_brain import explain
    from app.services.llm_explainer import build_prompt

    data = json.load(open(sys.argv[1], encoding="utf-8"))
    count = 0
    with open(sys.argv[2], "w", encoding="utf-8") as out:
        games = data.values() if isinstance(data, dict) else [data]
        for game in games:
            for item in (game.get("items") or []):
                if not item.get("ply"):
                    continue
                fs = build_fact_sheet(item)
                brain = explain(fs)
                text = (brain.get("why") or "").strip()
                if not text:
                    continue
                out.write(json.dumps({
                    "prompt": build_prompt(fs, brain),
                    "output": text,
                    "label": item.get("label"),
                }, ensure_ascii=False) + "\n")
                count += 1
    print(f"wrote {count} examples to {sys.argv[2]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
