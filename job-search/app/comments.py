#!/usr/bin/env python3
"""Comments on the board's documents, from any terminal or Claude session:

    python job-search/app/comments.py                    list every comment
    python job-search/app/comments.py tp-icap            only documents whose path contains this
    python job-search/app/comments.py reply <id> "text"  add an answer to a thread (or @file for several lines)
"""
import sys

from jobboard.features import comments

if __name__ == "__main__":
    sys.exit(comments.main(sys.argv))
