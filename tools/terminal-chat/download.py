"""Hugging Face에서 모델 가중치를 models/ 폴더로 내려받는다.

사용법:  python download.py <조직/모델이름>
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="모델 가중치 다운로드")
    parser.add_argument("repo_id", help="Hugging Face 모델 ID (조직/모델이름)")
    args = parser.parse_args()
    if args.repo_id.count("/") != 1:
        parser.error("조직/모델이름 형식으로 입력하세요.")

    os.environ.setdefault("HF_HOME", str(ROOT / ".hf_cache"))  # import 전에 설정
    from huggingface_hub import snapshot_download

    target = ROOT / "models" / args.repo_id.replace("/", "__")
    snapshot_download(
        repo_id=args.repo_id,
        local_dir=target,
        # 실행에 필요한 파일만 받는다(같은 가중치의 다른 형식은 제외).
        allow_patterns=["*.safetensors", "*.json", "*.jinja", "*.model", "*.txt", "*.tiktoken"],
        ignore_patterns=["original/*"],
    )
    if not any(target.glob("*.safetensors")):
        sys.exit(f"safetensors 가중치가 없는 저장소입니다. 다른 모델을 받으세요: {args.repo_id}")
    print(f"완료: {target}\n이제 실행하세요:  python chat.py")


if __name__ == "__main__":
    main()
