#!/usr/bin/env bash
# Linux 서버용 설치. sudo를 쓰지 않고 이 폴더 안(.venv, .pip-cache)에만 설치한다.
set -euo pipefail                 # 중간에 실패하면 즉시 중단
cd "$(dirname "$0")"              # 어디서 실행하든 이 폴더 기준
export PIP_CACHE_DIR="$PWD/.pip-cache"
TORCH_INDEX="${TORCH_INDEX:-https://download.pytorch.org/whl/cu130}"

if ! python3 -m venv .venv; then
    # python3-venv 패키지가 없는 경우: pip 없이 환경을 만들고 pip 공식 설치 스크립트를 사용
    echo "venv 기본 생성에 실패해 다른 방법으로 만듭니다."
    python3 -m venv --clear --without-pip .venv
    python3 -c "import urllib.request as u; u.urlretrieve('https://bootstrap.pypa.io/get-pip.py', '.get-pip.py')"
    .venv/bin/python .get-pip.py
    rm .get-pip.py
fi

.venv/bin/python -m pip install torch --index-url "$TORCH_INDEX"
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -c "import torch; print('GPU 사용 가능:', torch.cuda.is_available())"
echo "설치 완료. 다음: source .venv/bin/activate"
