#!/bin/bash
set -eu
exec python -I /tests/grader.py --key /tests/key.json --answer /episode/workspace/answer.json --output /logs/verifier
