#!/usr/bin/env python3
"""Start the job board:  python job-search/app/board.py   (opens http://127.0.0.1:8765)
                         python job-search/app/board.py --port 9000 --no-open
The server itself is jobboard/server.py."""
from jobboard import server

if __name__ == "__main__":
    server.main()
