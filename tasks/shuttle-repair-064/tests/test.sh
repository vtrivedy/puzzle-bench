#!/bin/bash
set -eu
exec python -I /tests/grader.py --key /tests/key.json --answer /logs/artifacts/answer.json --output /logs/verifier
