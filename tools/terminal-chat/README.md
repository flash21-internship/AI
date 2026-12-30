# 터미널 챗봇

내려받은 모델 가중치로 터미널에서 대화합니다. 기본 모델은 정해져 있지 않습니다.
서비스 코드(`app/`)와는 별개인 실험용 도구입니다.

| 파일 | 역할 |
| --- | --- |
| `setup.sh` | 가상환경 생성과 패키지 설치 (Linux) |
| `download.py` | 가중치를 `models/`에 다운로드 |
| `chat.py` | 터미널 대화 |

## 시작하기 (Linux GPU 서버)

```bash
git clone https://github.com/flash21-internship/AI.git
cd AI/tools/terminal-chat
bash setup.sh                          # 처음 한 번
source .venv/bin/activate              # 접속할 때마다
python download.py <조직/모델이름>      # 예: Qwen/Qwen3-8B
nvidia-smi                             # 비어 있는 GPU 확인
python chat.py --gpu 0
```

## Windows에서 직접 실행

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cu130   # NVIDIA GPU가 있을 때
pip install -r requirements.txt
python download.py <조직/모델이름>
python chat.py
```

NVIDIA GPU가 없으면 `pip install torch` 후 `python chat.py --cpu`로 실행합니다(느립니다).
OneDrive 같은 동기화 폴더에는 가중치를 받지 마세요. 수십 GB가 업로드될 수 있습니다.

## 옵션

| 옵션 | 설명 |
| --- | --- |
| `--model <폴더>` | 모델 폴더 지정 (없으면 `models/`에서 선택) |
| `--gpu <번호>` | GPU 선택 (기본 0, `CUDA_VISIBLE_DEVICES`가 있으면 그 값) |
| `--cpu` | CPU로 실행 |
| `--max-new-tokens <수>` | 답변 최대 길이 (기본 1024) |
| `--no-think` | 생각 모드 끄기 (지원하는 모델만) |

대화 중에는 `/reset`(초기화), `/exit`(종료), `Ctrl+C`(답변 중단)를 씁니다.

## 주의

- 지원 대상: `safetensors` 형식의 텍스트 생성(Instruct/Chat) 모델. GGUF와 이미지 입력은 지원하지 않습니다.
- 공용 서버에서는 설치 허락을 받고, `nvidia-smi`로 다른 사람이 쓰지 않는 GPU를 고르세요.
- 디스크 여유를 `df -h .`로 확인하세요. 8B 모델은 16비트 기준 약 16GB입니다.
- 접근 승인이 필요한 모델은 `HF_TOKEN` 환경 변수를 사용하고, 토큰을 파일이나 커밋에 남기지 마세요.
- 설치한 것을 모두 지우려면 이 폴더를 삭제하면 됩니다.
