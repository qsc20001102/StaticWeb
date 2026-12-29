import json
import os
import subprocess
import sys
import time
from pathlib import Path


def main():
    folder = Path("artifacts") / os.getenv("MILESTONE", "T18") / str(time.time_ns())
    folder.mkdir(parents=True)
    print(folder, flush=True)
    stages = [
        "doctor",
        "check",
        "test:contracts",
        "test:unit",
        "build",
        "python",
        "test:visual",
        "test:e2e",
        "test:recovery",
        "test:docker",
    ]
    results = {}
    for stage in stages:
        cmd = (
            ["uv", "run", "--frozen", "pytest", "-q"]
            if stage == "python"
            else ["npm.cmd" if os.name == "nt" else "npm", "run", stage]
        )
        try:
            r = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=1200,
                check=False,
            )
            code = r.returncode
            data = r.stdout.decode("utf8", errors="replace")
        except (OSError, subprocess.TimeoutExpired) as e:
            code = 1
            data = str(e)
        (folder / (stage.replace(":", "-") + ".log")).write_text(data, encoding="utf8")
        print(stage, code, flush=True)
        results[stage] = code
        (folder / "results.json").write_text(json.dumps(results, indent=2))
    matrix = {}
    suites = json.loads(Path("tests/matrix.json").read_text(encoding="utf8"))
    for group, count in [("A", 13), ("F-", 15), ("S-", 21)]:
        for i in range(1, count + 1):
            case = f"{group}{i:02}"
            required = suites[case]
            assert required
            failed = [stage for stage in required if results[stage]]
            matrix[case] = {
                "suites": required,
                "status": "未验证，失败阶段 " + ", ".join(failed) if failed else "通过",
            }
    (folder / "cases.json").write_text(
        json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return int(any(results.values()))


if __name__ == "__main__":
    sys.exit(main())
