# ruff: noqa: E501
"""syft가 만든 목록(syft-json)에서 종류별 수와 라이선스 표기를 센다.

python3 docs/spikes/control-min/licenses_sbom.py <syft-json 파일>...
"""

import collections
import json
import re
import sys

for f in sys.argv[1:]:
    d = json.load(open(f))
    arts = d["artifacts"]
    types = collections.Counter(a["type"] for a in arts)
    lic = collections.Counter()
    nolic = collections.Counter()
    flagged = collections.defaultdict(set)
    for a in arts:
        ls = sorted(
            {
                (x.get("spdxExpression") or x.get("value") or "").strip()
                for x in a.get("licenses", [])
            }
            - {""}
        )
        if not ls:
            nolic[a["type"]] += 1
        for one in ls:
            lic[one] += 1
            if re.search(
                r"AGPL|SSPL|BUSL|BSL-1\.1|Business|Commercial|Proprietary|EULA|Elastic|Commons Clause|RSAL|NonCommercial|NC-|LicenseRef|UNKNOWN|GPL",
                one,
                re.I,
            ):
                flagged[one].add(f"{a['name']}@{a['version']}"[:50])
    print("==", f, len(arts), dict(types))
    print("  distro:", d.get("distro", {}).get("prettyName"))
    print("  licenses:", lic.most_common(60))
    print("  no license info:", dict(nolic))
    for name, found in sorted(flagged.items()):
        print("  FLAG", name, len(found), sorted(found)[:8])
