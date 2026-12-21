"""One checklist edit. Only eligible lines, miss counts and the incumbent arrive here."""
import json
import sys


def propose(current, remaining, missed):
    # Break ties in the frozen export order. The supervisor checks the edit.
    key = max(remaining, key=lambda k: missed.get(k, 0))
    return {"key": key, "skill": current + remaining[key]}


if __name__ == "__main__":
    print(json.dumps(propose(**json.load(sys.stdin))))
