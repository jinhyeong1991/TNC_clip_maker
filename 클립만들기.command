#!/bin/bash
cd "$(dirname "$0")"
python3 make_clips.py "$@"
open output
read -p "엔터를 누르면 닫힙니다"
