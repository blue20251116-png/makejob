"""Import attributable job opportunities from local JSON, no crawling.
Usage:
  export ADMIN_IMPORT_KEY=...
  python scripts/import_opportunities.py opportunities.json http://localhost:8000
JSON: [{...OpportunityIn fields...}]
"""
import json
import os
import sys
from pathlib import Path
import httpx


def main():
    if len(sys.argv) not in (2, 3):
        raise SystemExit('Usage: python scripts/import_opportunities.py path.json [api_base]')
    key = os.getenv('ADMIN_IMPORT_KEY', '')
    if not key:
        raise SystemExit('Set ADMIN_IMPORT_KEY in environment')
    rows = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    base = sys.argv[2] if len(sys.argv) == 3 else 'http://localhost:8000'
    r = httpx.post(base.rstrip('/') + '/api/admin/opportunities/import', json={'opportunities': rows}, headers={'X-Admin-Key': key}, timeout=30)
    r.raise_for_status()
    print(r.json())


if __name__ == '__main__':
    main()
