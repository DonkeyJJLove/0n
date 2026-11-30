"""Portable entry point: python run_demo.py --output run-output"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from lion_polyhedral.demo import main

if __name__ == '__main__':
    main()
