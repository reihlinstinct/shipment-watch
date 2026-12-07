#!/usr/bin/env bash
# Fail if tracked files contain tracking-number-like strings or email addresses.
set -euo pipefail
bad=0
if git grep -nE '\b[A-Z]{2}[0-9]{9}[A-Z]{2}\b|\b[A-Z]{2}[0-9]{10}[A-Z]\b' -- . ':!pii_scan.sh' ':!test_watch.py'; then bad=1; fi
if git grep -nEi '[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}' -- . ':!pii_scan.sh' ':!test_watch.py' | grep -v 'users.noreply.github.com'; then bad=1; fi
exit $bad
