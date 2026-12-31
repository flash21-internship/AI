"""내려받은 모델 가중치로 터미널에서 대화한다.

사용법:  python chat.py                 (models/ 안의 모델을 자동으로 찾음)
         python chat.py --model <폴더>  (모델 폴더 직접 지정)
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent   # 이 파일이 있는 폴더
MODELS_DIR = ROOT / "models"             # download.py가 가중치를 받는 곳


def is_model_dir(path):
    """설정 파일(config.json)과 가중치(*.safetensors)가 모두 있어야 모델 폴더로 본다."""
    return (path / "config.json").is_file() and any(path.glob("*.safetensors"))


def choose_model(given):
    """--model이 있으면 그것을, 없으면 models/에서 찾는다. 기본 모델은 정하지 않는다."""
    if given:
        path = Path(given).expanduser()
        if not is_model_dir(path):
            sys.exit(f"모델 폴더가 아닙니다(config.json, *.safetensors 필요): {path}")
        return path

    found = []
    if MODELS_DIR.is_dir():
        found = sorted(p for p in MODELS_DIR.iterdir() if is_model_dir(p))
    if not found:
        sys.exit("내려받은 모델이 없습니다. 먼저 실행하세요:  python download.py <조직/모델이름>")
    if len(found) == 1:
        return found[0]

    for number, path in enumerate(found, 1):
        print(f"  {number}. {path.name}")
    answer = input("사용할 모델 번호: ").strip()
    if not (answer.isdecimal() and 1 <= int(answer) <= len(found)):
        sys.exit("잘못된 번호입니다.")
    return found[int(answer) - 1]


def main():
    parser = argparse.ArgumentParser(description="로컬 모델 터미널 대화")
    parser.add_argument("--model", help="모델 폴더 경로")
    parser.add_argument("--gpu", help="사용할 GPU 번호 (nvidia-smi 기준, 기본 0)")
    parser.add_argument("--cpu", action="store_true", help="GPU 없이 CPU로 실행")
    parser.add_argument("--max-new-tokens", type=int, default=1024, help="답변 최대 토큰 수")
    parser.add_argument("--no-think", action="store_true",
                        help="생각(thinking) 모드 끄기 (지원하는 모델만)")
    args = parser.parse_args()

    # GPU 설정은 torch를 import하기 전에 해야 적용된다.
    os.environ["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"       # 번호를 nvidia-smi와 맞춤
    if args.gpu is not None:
        os.environ["CUDA_VISIBLE_DEVICES"] = args.gpu
    else:
        os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")
    os.environ.setdefault("HF_HOME", str(ROOT / ".hf_cache"))  # 캐시도 이 폴더 안에

    model_path = choose_model(args.model)

    try:
        import readline  # noqa: F401  입력 중 방향키·백스페이스 편집 (Linux/macOS)
    except ImportError:
        pass
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, TextStreamer

    if args.cpu:
        device = "cpu"
    elif torch.cuda.is_available():
        device = "cuda"
    else:
        # 공용 서버의 CPU를 실수로 오래 점유하지 않도록, 자동 전환하지 않는다.
        sys.exit("GPU를 찾지 못했습니다. --gpu 번호를 확인하거나, CPU로 돌리려면 --cpu를 붙이세요.")

    print(f"모델 불러오는 중: {model_path.name} ({device})")
    tokenizer = AutoTokenizer.from_pretrained(model_path)
    if not tokenizer.chat_template:
        sys.exit("대화 형식(chat template)이 없는 모델입니다. Instruct/Chat 모델을 받으세요.")
    # dtype="auto": 저장된 정밀도 그대로 로드. device_map: 바로 해당 장치에 올림.
    model = AutoModelForCausalLM.from_pretrained(model_path, dtype="auto", device_map=device)
    model.eval()

    streamer = TextStreamer(tokenizer, skip_prompt=True, skip_special_tokens=True)
    pad_id = tokenizer.pad_token_id
    if pad_id is None:
        pad_id = tokenizer.eos_token_id
    template_options = {"enable_thinking": False} if args.no_think else {}

    history = []  # 모델은 기억이 없으므로, 지난 대화를 매번 다시 넣어 준다.
    print("대화를 시작합니다.  /reset: 대화 초기화   /exit: 종료   Ctrl+C: 답변 중단")
    while True:
        try:
            text = input("\n나> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            continue
        if text == "/exit":
            break
        if text == "/reset":
            history.clear()
            print("대화를 초기화했습니다.")
            continue

        history.append({"role": "user", "content": text})
        try:
            # 대화 기록을 모델이 학습한 형식의 토큰으로 변환
            inputs = tokenizer.apply_chat_template(
                history, add_generation_prompt=True, return_tensors="pt",
                return_dict=True, **template_options,
            ).to(model.device)
            print("모델> ", end="", flush=True)
            output = model.generate(
                **inputs, streamer=streamer,  # streamer가 생성되는 대로 출력
                max_new_tokens=args.max_new_tokens, pad_token_id=pad_id,
            )
        except KeyboardInterrupt:
            history.pop()
            print("\n[답변을 중단했습니다]")
            continue
        except torch.cuda.OutOfMemoryError:
            history.pop()
            print("\nGPU 메모리가 부족합니다. /reset 하거나 nvidia-smi로 사용량을 확인하세요.")
            continue

        # 출력에는 입력 토큰도 포함되므로, 새로 생성된 부분만 잘라 저장한다.
        new_tokens = output[0, inputs["input_ids"].shape[1]:]
        reply = tokenizer.decode(new_tokens, skip_special_tokens=True)
        history.append({"role": "assistant", "content": reply})


if __name__ == "__main__":
    main()
