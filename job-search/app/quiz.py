#!/usr/bin/env python3
"""Study quizzes, from any terminal or Claude session:

    python job-search/app/quiz.py <prep folder>                      check a quiz and list its requests
    python job-search/app/quiz.py <prep folder> done <id> [<id> ...]  clear requests that are fulfilled
"""
import sys

from jobboard.features import quiz

if __name__ == "__main__":
    sys.exit(quiz.main(sys.argv))
