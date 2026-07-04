"""Pytest bootstrap.

Ensures the project root is on ``sys.path`` so absolute imports such as
``from nlp.numbers_ar import number_to_arabic_words`` resolve both when running
the app (``python main.py``) and under pytest, on Windows and POSIX alike.
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
