"""Run the same questions against a team adapter or a no-data chatbot."""
import argparse
import csv
import importlib
import json
import os
import sqlite3
from pathlib import Path

import requests
from dotenv import load_dotenv

from common import llm
from common.sqlite_log import SqliteToolLog, new_run


def chatbot(*, question, **context):
    key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("EVALUATION_MODEL") or llm.model()
    if not key or key.startswith("your_"):
        raise ValueError("Set OPENAI_API_KEY to run the chatbot baseline")
    prompt = "Answer the following question. Explain any data limitations.\n\n" + question
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": model, "messages": [{"role": "user", "content": prompt}],
              "max_completion_tokens": 2000},
        timeout=90,
    )
    response.raise_for_status()
    return {"answer": response.json()["choices"][0]["message"]["content"]}


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", help="chatbot or module:callable")
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("key", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--questions", type=Path)
    parser.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    snapshot = json.loads((args.snapshot / "manifest.json").read_text(encoding="utf-8"))
    key = json.loads(args.key.read_text(encoding="utf-8"))
    if not snapshot["ready"] or key["as_of"] != snapshot["as_of"]:
        parser.error("The key must match a sealed snapshot")
    os.environ.update(EVALUATION_AS_OF=snapshot["as_of"], EVALUATION_CACHE=str(args.snapshot))
    os.environ.pop("EVALUATION_CAPTURE", None)
    if args.system == "chatbot":
        if not llm.available():
            parser.error("The chatbot baseline needs an enabled OPENAI_API_KEY")
        system = chatbot
    else:
        module, attr = args.system.split(":", 1)
        system = getattr(importlib.import_module(module), attr)
    with (args.questions or args.snapshot / "questions.csv").open(newline="", encoding="utf-8") as source:
        questions = list(csv.DictReader(source))
    if args.ids and set(args.ids) - {q["id"] for q in questions}:
        parser.error("Unknown question ID")

    if {q["id"]: q["question"] for q in questions} != {
        qid: label["question"] for qid, label in key["labels"].items()
    }:
        parser.error("Question IDs and wording must match the answer key")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    db_path = args.output.with_suffix(".sqlite")
    if args.output.suffix != ".jsonl" or args.output.exists() or db_path.exists():
        parser.error("Choose a new output path with a .jsonl extension")
    log = SqliteToolLog(str(db_path))
    with args.output.open("x", encoding="utf-8") as output:
        for q in questions:
            if args.ids and q["id"] not in args.ids:
                continue
            with sqlite3.connect(log.db_path) as connection:
                connection.execute("DELETE FROM briefings")
            rid = new_run()
            try:
                result = system(question=q["question"], portfolio=q["portfolio"] or None,
                                log=log)
                rid = result.get("run_id", rid)
                if not isinstance(result.get("answer"), str):
                    raise TypeError("Adapter must return an answer string")
                record = {field: result[field] for field in ("answer", "numbers", "agents", "resolution") if field in result}
            except Exception as exc:
                record = {"answer": "", "error": f"{type(exc).__name__}: {exc}"}
            rows = log.for_run(rid)
            record.update(id=q["id"], run_id=rid, system=args.system, as_of=snapshot["as_of"],
                          model=(os.getenv("EVALUATION_MODEL") or llm.model()) if args.system == "chatbot"
                          else llm.model() if llm.available() and args.system == "evaluation.systems:committee"
                          else None,
                          tool_log=rows, tools=sorted({row["tool"] for row in rows}))
            output.write(json.dumps(record, allow_nan=False) + "\n")
            output.flush()


if __name__ == "__main__":
    main()
