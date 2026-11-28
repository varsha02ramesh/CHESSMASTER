# CHESSMASTER — Python Chess Web Application

A local Flask + SQLite chess web app with player registration/login, legal chess rules, player-vs-player games, a built-in computer opponent, match history, statistics and leaderboard.

## Requirements
- Python 3.10 or newer
- VS Code
- Internet connection for the first install (Python packages and Google Fonts)

## Setup in VS Code (Windows)
1. Extract `CHESSMASTER.zip`.
2. Open VS Code → **File → Open Folder** → choose the `CHESSMASTER` folder.
3. Open **Terminal → New Terminal**.
4. Create a virtual environment:
   ```powershell
   py -m venv .venv
   ```
5. Activate it:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
   If PowerShell blocks activation, run this once in that terminal:
   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\.venv\Scripts\Activate.ps1
   ```
6. Install packages:
   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```
7. Start the app:
   ```powershell
   python app.py
   ```
8. Open **http://127.0.0.1:5000** in your browser.
9. Register two accounts to test Player vs Player. Open a second browser/incognito window, sign in as the other account and open the same game URL to take turns.

## How to play
- Register a unique username and email. Passwords are stored as secure password hashes, not plain text.
- **VS COMPUTER:** You play White; the built-in lightweight AI plays Black.
- **VS PLAYER:** Enter the exact username of an already registered player. The creator plays White. The opponent must sign in to their own account and open the game URL from their browser/history to play Black.
- Click a piece, then a highlighted legal destination. Promotions ask which piece to choose.
- The game engine validates legal moves, check, checkmate, stalemate, castling, en passant, promotion and draw conditions.
- Completed games update wins/losses/draws and the leaderboard.

## Database
`chessmaster.db` is created automatically on first run in the project folder. It contains:
- `players`: accounts, password hashes, rating and statistics
- `games`: participants, mode, move list, current position, status and result

To reset all local data, stop the server and delete `chessmaster.db`. It will be recreated on next launch.

## Important notes
- This is a local development project, not yet hardened for public internet deployment.
- Before deployment, set a long random `CHESSMASTER_SECRET` environment variable, add CSRF protection, HTTPS, rate limiting and production server configuration.
- The built-in AI is a simple material-aware opponent, not a grandmaster-strength chess engine.
- Player-vs-player is turn-based through accounts and a shared game URL; it is not real-time socket multiplayer.
