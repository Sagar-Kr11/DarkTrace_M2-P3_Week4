import json
import os
from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
API_URL = os.environ.get(
    "QUALITY_GATEWAY_API_URL",
    "http://127.0.0.1:8001/api/v1/records/process/batch",
)


def main() -> None:
    records = json.loads(
        (ROOT / "dummy_data" / "sample_records.json").read_text(encoding="utf-8")
    )
    payload = json.dumps({"records": records}).encode("utf-8")
    request = Request(
        API_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=15) as response:
        print(json.dumps(json.loads(response.read()), indent=2))


if __name__ == "__main__":
    main()
