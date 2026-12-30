# ruff: noqa: E501
"""syft 목록의 Go 모듈마다 proxy.golang.org에서 소스를 받아 모듈 뿌리의 라이선스 파일을 글로 분류한다.

    python3 docs/spikes/control-min/licenses_go.py <syft-json 파일>...

분류는 글에 든 낱말로 한 어림이다. 판독이 아니다.
"""

import collections
import concurrent.futures as cf
import io
import json
import re
import sys
import urllib.request
import zipfile


def esc(p):
    return re.sub(r"[A-Z]", lambda m: "!" + m.group().lower(), p)


def classify(t):
    t = " ".join(t.split())
    pairs = [
        ("GNU AFFERO", "AGPL"),
        ("Server Side Public License", "SSPL"),
        ("Business Source License", "BUSL"),
        ("GNU LESSER", "LGPL"),
        ("GNU GENERAL PUBLIC", "GPL"),
        ("Mozilla Public License", "MPL-2.0"),
        ("Apache License", "Apache-2.0"),
        ("Eclipse Public License", "EPL"),
        ("ISC License", "ISC"),
        ("Permission to use, copy, modify, and/or distribute", "ISC"),
        ("Permission is hereby granted, free of charge", "MIT"),
        ("Redistribution and use in source and binary forms", "BSD"),
        ("CC0", "CC0"),
        ("unlicense", "Unlicense"),
        ("Creative Commons Attribution", "CC-BY"),
        ("Boost Software", "BSL-1.0"),
        ("zlib", "Zlib"),
    ]
    if (
        re.match(r"(?i)\s*(copyright[^M]{0,200})?Mozilla Public License,? Version 2\.0", t)
        and "Business Source" not in t
    ):
        return "MPL-2.0"
    found = [v for k, v in pairs if k.lower() in t.lower()]
    return "+".join(dict.fromkeys(found)) or "UNRECOGNIZED"


def one(mv):
    m, v = mv
    try:
        data = urllib.request.urlopen(
            f"https://proxy.golang.org/{esc(m)}/@v/{esc(v)}.zip", timeout=120
        ).read()
        z = zipfile.ZipFile(io.BytesIO(data))
        root = f"{m}@{v}/"
        names = [
            n
            for n in z.namelist()
            if n.startswith(root)
            and "/" not in n[len(root) :]
            and re.match(r"(?i)(licen[sc]e|copying|unlicense|notice)", n[len(root) :])
        ]
        lic = [n for n in names if not re.match(r"(?i)notice", n[len(root) :])]
        if not lic:
            return m, v, "NO LICENSE FILE AT MODULE ROOT"
        return (
            m,
            v,
            " | ".join(sorted({classify(z.read(n).decode("utf-8", "replace")) for n in lic})),
        )
    except Exception as e:
        return m, v, f"ERROR {type(e).__name__} {e}"


for f in sys.argv[1:]:
    d = json.load(open(f))
    mods = sorted(
        {
            (a["name"], a["version"])
            for a in d["artifacts"]
            if a["type"] == "go-module"
            and a["version"]
            and a["version"].startswith("v")
            and a["name"] != "stdlib"
        }
    )
    skipped = sorted(
        {(a["name"], a["version"]) for a in d["artifacts"] if a["type"] == "go-module"} - set(mods)
    )
    with cf.ThreadPoolExecutor(12) as ex:
        res = list(ex.map(one, mods))
    json.dump(res, open(f.replace(".json", ".golic.json"), "w"), indent=0)
    c = collections.Counter(r[2] for r in res)
    print("==", f, len(mods), "skipped", skipped)
    print(c.most_common())
    for r in res:
        if re.search(r"AGPL|SSPL|BUSL|GPL|UNREC|NO LICENSE|ERROR|EPL|CC-BY", r[2]):
            print("  ", r)
