#!/bin/zsh
cd "/Users/kimyeonju/Desktop/창업공고 인스타" || exit 1
.venv/bin/python main.py run >> logs/daily.log 2>&1
