"""Read, never regenerate, the B01 registration. No data source or account."""
import json
from pathlib import Path

from .fence import Denied, sha

ROOT = Path(__file__).resolve().parent
LOCK = json.loads((ROOT / 'lock.json').read_text())
PROTOCOL = ROOT / 'protocol.json'
EXPECTED = '33ade68948c7224461753e85134efa77ef7eb8d02ee9118af819db14dcd99d02'
TRIALS = '2450465f127db39d3a6eec67b1e941eb1cfb15105999d479f28eeeeaf9caabde'
if (LOCK['protocol'] != EXPECTED or sha(PROTOCOL) != EXPECTED
        or LOCK['trials'] != TRIALS or sha(ROOT / 'trials.csv') != TRIALS):
    raise Denied('B01 registration changed')
PLAN = json.loads(PROTOCOL.read_text())
stats = PLAN['statistics']
BLOCK, H = stats['block'], stats['lags']
RESAMPLES, SEED = stats['reps'], stats['seed']
OPTIONS = [(r['id'], r['parent'], *r['dte'], r['ideal'], r['name'],
            r['legs'], r['max_quote_age_s'], r['clock'])
           for r in PLAN['trials'] if r['kind'] == 'option']
