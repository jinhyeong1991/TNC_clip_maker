#!/bin/bash
cd "$(dirname "$0")"
python3 -m pip install --user -r requirements.txt
echo "설치 완료"
read -p "엔터를 누르면 닫힙니다"
