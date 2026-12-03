"""
ground_truth_tool.py - build and check samples/ground_truth.json

Usage (run from the backend folder, venv active):
    python ground_truth_tool.py init     # add a blank entry for every new image in ../samples
    python ground_truth_tool.py check    # report unfilled or invalid entries
    python ground_truth_tool.py peek label_01.jpg   # show what OCR reads (to help YOU read the label; never saved)

Rules for filling values in ground_truth.json:
  * Write what is PRINTED on the label, read by you - not what the app outputs.
  * Field not on the label  -> null   (an empty "" also counts as absent)
  * Dates as YYYY-MM-DD
  * best_match is the country the label is meant for: USA, UK, India or Japan
  * "source" is "web" or "phone"
"""
import json
import re
import sys
from pathlib import Path

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
GT_FILE = SAMPLES / "ground_truth.json"
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}

TEXT_FIELDS = [
    "Device Name", "Manufacturer", "UDI", "Lot Number", "Expiry Date",
    "Warnings", "Storage Conditions", "MAH", "UK Responsible Person",
    "License Numbers", "Rx Only", "UKCA Mark", "CE Mark",
]
COUNTRIES = {"USA", "UK", "India", "Japan"}
SOURCES = {"web", "phone"}
TODO = "TODO"


def load():
    if GT_FILE.exists():
        return json.loads(GT_FILE.read_text(encoding="utf-8"))
    return {}


def save(data):
    GT_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def images():
    return sorted(p.name for p in SAMPLES.iterdir()
                  if p.is_file() and p.suffix.lower() in IMAGE_EXT)


def blank_entry():
    entry = {f: TODO for f in TEXT_FIELDS}
    entry["best_match"] = TODO
    entry["source"] = TODO
    entry["notes"] = ""
    return entry


def cmd_init():
    SAMPLES.mkdir(exist_ok=True)
    data = load()
    added = [n for n in images() if n not in data]
    for name in added:
        data[name] = blank_entry()
    save(data)
    print(f"{len(images())} image(s) found, {len(added)} new entr{'y' if len(added)==1 else 'ies'} added.")
    for n in added:
        print("  +", n)
    print(f"Now open {GT_FILE} and replace every {TODO} with the value printed on the label (or null).")


def cmd_check():
    data = load()
    files = set(images())
    problems = 0
    for name in sorted(files - set(data)):
        print(f"MISSING ENTRY  {name}: image has no entry (run: python ground_truth_tool.py init)")
        problems += 1
    for name in sorted(set(data) - files):
        print(f"MISSING IMAGE  {name}: entry has no image file in samples/")
        problems += 1
    for name in sorted(files & set(data)):
        e = data[name]
        todo = [k for k, v in e.items() if v == TODO]
        if todo:
            print(f"UNFILLED       {name}: {len(todo)} field(s) still TODO ({', '.join(todo[:4])}{'...' if len(todo)>4 else ''})")
            problems += 1
            continue
        for f in TEXT_FIELDS:
            if f not in e:
                print(f"INVALID        {name}: missing key '{f}'")
                problems += 1
        d = e.get("Expiry Date")
        if d and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            print(f"INVALID        {name}: Expiry Date '{d}' is not YYYY-MM-DD")
            problems += 1
        if e.get("best_match") not in COUNTRIES:
            print(f"INVALID        {name}: best_match must be one of {sorted(COUNTRIES)}")
            problems += 1
        if e.get("source") not in SOURCES:
            print(f"INVALID        {name}: source must be 'web' or 'phone'")
            problems += 1
    by_country, by_source = {}, {}
    for n in files & set(data):
        by_country[data[n].get("best_match")] = by_country.get(data[n].get("best_match"), 0) + 1
        by_source[data[n].get("source")] = by_source.get(data[n].get("source"), 0) + 1
    print(f"\n{len(files)} image(s), {len(data)} entr{'y' if len(data)==1 else 'ies'}, {problems} problem(s).")
    print("By country:", dict(sorted(by_country.items(), key=lambda x: str(x[0]))))
    print("By source: ", dict(sorted(by_source.items(), key=lambda x: str(x[0]))))
    return 1 if problems else 0


def cmd_peek(name):
    import ocr_engine
    path = SAMPLES / name
    mime = "application/pdf" if path.suffix.lower() == ".pdf" else "image/" + path.suffix.lower().lstrip(".")
    text = ocr_engine.extract_text(path.read_bytes(), mime)
    print(text)
    print("\n(OCR output is only a reading aid. Do NOT copy it blindly into ground_truth.json.)")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["init"]:
        cmd_init()
    elif args[:1] == ["check"]:
        sys.exit(cmd_check())
    elif args[:1] == ["peek"] and len(args) == 2:
        cmd_peek(args[1])
    else:
        print(__doc__)