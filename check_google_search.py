import os

import requests
from dotenv import load_dotenv

from services import _google_error_message


def main() -> int:
    load_dotenv()

    google_key = os.getenv("GOOGLE_API_KEY")
    cse_id = os.getenv("GOOGLE_CSE_ID")

    if not google_key or not cse_id:
        print("FAIL: GOOGLE_API_KEY and GOOGLE_CSE_ID must both be set in .env.")
        return 1

    response = requests.get(
        "https://www.googleapis.com/customsearch/v1",
        params={
            "key": google_key,
            "cx": cse_id,
            "q": "test",
            "num": 1,
        },
        timeout=15,
    )

    if response.ok:
        items = response.json().get("items", [])
        print(f"OK: Google Custom Search is working. Received {len(items)} result(s).")
        return 0

    print(f"FAIL: Google Custom Search returned HTTP {response.status_code}.")
    details = _google_error_message(response).strip()
    if details:
        print(details)
    if response.status_code == 403:
        print(
            "Fix in Google Cloud: enable Custom Search API, allow it in this API key's "
            "API restrictions, relax app restrictions for local testing, and verify GOOGLE_CSE_ID."
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
