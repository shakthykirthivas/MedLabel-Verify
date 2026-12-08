"""Compare our UDI parser (udi.parse_gs1) with the FDA's own parser (AccessGUDID parse_udi).

Run from the backend folder (needs internet):
    python compare_parse_udi.py                  # checks the built-in examples
    python compare_parse_udi.py "(01)...(17)..." # checks any UDI you give it

For each UDI it prints OK or the fields where the two parsers disagree.
This is a manual check, not part of pytest, because it needs the network.
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

import udi

PARSE_URL = "https://accessgudid.nlm.nih.gov/api/v3/parse_udi.json"

EXAMPLES = [
    "(01)08717648200274(17)141120(10)7654321D(21)10",       # the example from the schedule
    "(01)00643169862999(17)230224(10)P00553986X",           # label_03 (Medtronic)
    "(01)08717648200274(17)141100(10)LOT1",                 # expiry with day 00
    "(01)08717648200274(11)200115(17)250630(10)AB-12(21)SN99",
]

# (our key, FDA key)
FIELDS = [
    ("gtin", "di"),
    ("expiry", "expirationDate"),
    ("production_date", "manufacturingDate"),
    ("lot", "lotNumber"),
    ("serial", "serialNumber"),
]


def fda_parse(udi_text):
    url = PARSE_URL + "?" + urllib.parse.urlencode({"udi": udi_text})
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def compare(udi_text, fda=None):
    """Return a list of (field, ours, theirs) for every disagreement."""
    ours = udi.parse_gs1(udi_text)
    fda = fda if fda is not None else fda_parse(udi_text)
    diffs = []
    for our_key, fda_key in FIELDS:
        a, b = ours.get(our_key), fda.get(fda_key)
        if (a or None) != (b or None):
            diffs.append((our_key, a, b))
    return diffs


def main(argv):
    udis = argv[1:] or EXAMPLES
    bad = 0
    for text in udis:
        print(text)
        try:
            diffs = compare(text)
        except urllib.error.HTTPError as exc:
            ours = udi.parse_gs1(text)
            print(f"   FDA rejects this UDI (HTTP {exc.code}). Ours reads: expiry={ours.get('expiry')!r}, "
                  f"lot={ours.get('lot')!r} - fine when the barcode has an expiry day of 00 "
                  f"(GS1 says 00 = end of month, the FDA parser does not accept it).\n")
            continue
        except (urllib.error.URLError, OSError, ValueError) as exc:
            print(f"   could not reach the FDA parser: {exc}\n")
            bad += 1
            continue
        if not diffs:
            print("   OK - same GTIN, dates, lot and serial as the FDA parser\n")
        else:
            bad += 1
            for field, a, b in diffs:
                print(f"   DIFFERENT {field:16s} ours={a!r}   FDA={b!r}")
            print()
    print("All match (or the FDA rejected the UDI - see above)." if not bad else f"{bad} of {len(udis)} need a look - paste this output to Claude.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))