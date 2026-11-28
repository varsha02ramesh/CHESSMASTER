import json
import os
import random
import sqlite3
from datetime import datetime, timezone
from functools import wraps

import chess
from flask import Flask, flash, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "chessmaster.db")
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("CHESSMASTER_SECRET", "change-this-secret-before-deploying")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS players (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL COLLATE NOCASE UNIQUE,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            rating INTEGER NOT NULL DEFAULT 1000,
            wins INTEGER NOT NULL DEFAULT 0,
            losses INTEGER NOT NULL DEFAULT 0,
            draws INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS games (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            white_id INTEGER NOT NULL REFERENCES players(id),
            black_id INTEGER REFERENCES players(id),
            mode TEXT NOT NULL CHECK(mode IN ('pvp','ai')),
            fen TEXT NOT NULL,
            moves_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'active',
            result TEXT,
            winner_id INTEGER REFERENCES players(id),
            created_at TEXT NOT NULL,
            finished_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_games_players ON games(white_id, black_id);
        """)
init_db()


def current_player():
    if "player_id" not in session:
        return None
    with db() as con:
        return con.execute("SELECT id, username, email, rating, wins, losses, draws FROM players WHERE id=?", (session["player_id"],)).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_player():
            if request.path.startswith("/api/"):
                return jsonify(error="Please log in first."), 401
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def player_json(row):
    return {k: row[k] for k in ("id", "username", "rating", "wins", "losses", "draws")}


def game_access(con, game_id, player_id):
    g = con.execute("""SELECT g.*, w.username AS white_name, b.username AS black_name
                       FROM games g JOIN players w ON w.id=g.white_id
                       LEFT JOIN players b ON b.id=g.black_id
                       WHERE g.id=?""", (game_id,)).fetchone()
    if not g or player_id not in (g["white_id"], g["black_id"]):
        return None
    return g


def board_for(g):
    board = chess.Board()
    for uci in json.loads(g["moves_json"]):
        board.push_uci(uci)
    return board


def game_payload(g, viewer_id):
    board = board_for(g)
    moves = json.loads(g["moves_json"])
    legal = []
    if g["status"] == "active":
        is_turn = (board.turn == chess.WHITE and viewer_id == g["white_id"]) or (
            board.turn == chess.BLACK and (viewer_id == g["black_id"] or (g["mode"] == "ai" and viewer_id == g["white_id"]))
        )
        if is_turn:
            legal = [m.uci() for m in board.legal_moves]
    return {
        "id": g["id"], "mode": g["mode"], "status": g["status"], "result": g["result"],
        "white": g["white_name"], "black": g["black_name"] or "CHESSMASTER AI",
        "fen": board.fen(), "turn": "white" if board.turn else "black",
        "check": board.is_check(), "checkmate": board.is_checkmate(),
        "stalemate": board.is_stalemate(), "draw": board.is_game_over() and not board.is_checkmate(),
        "moves": moves, "san": san_history(moves), "legal_moves": legal,
        "viewer_color": "white" if viewer_id == g["white_id"] else "black",
        "can_move": bool(legal), "last_move": moves[-1] if moves else None
    }


def san_history(ucis):
    board = chess.Board()
    out = []
    for uci in ucis:
        move = chess.Move.from_uci(uci)
        out.append(board.san(move))
        board.push(move)
    return out


def ai_move(board):
    # Lightweight built-in opponent: one-ply material evaluation with a small random tie-break.
    values = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
              chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}
    candidates = []
    for move in list(board.legal_moves):
        board.push(move)
        if board.is_checkmate():
            score = 100000
        elif board.is_stalemate() or board.is_insufficient_material():
            score = 0
        else:
            score = 0
            for piece_type, value in values.items():
                score += len(board.pieces(piece_type, chess.BLACK)) * value
                score -= len(board.pieces(piece_type, chess.WHITE)) * value
            if board.is_check():
                score += 35
        board.pop()
        candidates.append((score + random.random() * 4, move))
    if not candidates:
        return None
    # AI is black: maximize black's material advantage.
    return max(candidates, key=lambda item: item[0])[1]


def finish_game(con, game_id, board, white_id, black_id):
    if not board.is_game_over(claim_draw=True):
        return
    outcome = board.outcome(claim_draw=True)
    if outcome is None:
        return
    result = outcome.result()
    winner_id = white_id if result == "1-0" else black_id if result == "0-1" else None
    con.execute("UPDATE games SET status='finished', result=?, winner_id=?, finished_at=? WHERE id=?",
                (result, winner_id, datetime.now(timezone.utc).isoformat(), game_id))
    if result == "1-0":
        con.execute("UPDATE players SET wins=wins+1, rating=rating+15 WHERE id=?", (white_id,))
        if black_id:
            con.execute("UPDATE players SET losses=losses+1, rating=MAX(100,rating-10) WHERE id=?", (black_id,))
    elif result == "0-1":
        if black_id:
            con.execute("UPDATE players SET wins=wins+1, rating=rating+15 WHERE id=?", (black_id,))
        con.execute("UPDATE players SET losses=losses+1, rating=MAX(100,rating-10) WHERE id=?", (white_id,))
    else:
        con.execute("UPDATE players SET draws=draws+1 WHERE id IN (?,?)", (white_id, black_id or white_id))


@app.route("/")
def home():
    if current_player():
        return redirect(url_for("dashboard"))
    return render_template("index.html", page="landing")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if len(username) < 3 or len(username) > 20 or not username.replace("_", "").isalnum():
            flash("Username must be 3–20 characters (letters, numbers or underscore).", "error")
        elif "@" not in email or len(email) > 120:
            flash("Enter a valid email address.", "error")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
        else:
            try:
                with db() as con:
                    cur = con.execute("INSERT INTO players(username,email,password_hash,created_at) VALUES(?,?,?,?)",
                                      (username, email, generate_password_hash(password), datetime.now(timezone.utc).isoformat()))
                    session.clear()
                    session["player_id"] = cur.lastrowid
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                flash("That username or email is already registered.", "error")
    return render_template("index.html", page="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identity = request.form.get("identity", "").strip()
        password = request.form.get("password", "")
        with db() as con:
            row = con.execute("SELECT * FROM players WHERE username=? COLLATE NOCASE OR email=? COLLATE NOCASE",
                              (identity, identity)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            session.clear()
            session["player_id"] = row["id"]
            return redirect(url_for("dashboard"))
        flash("Incorrect username/email or password.", "error")
    return render_template("index.html", page="login")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required
def dashboard():
    p = current_player()
    with db() as con:
        games = con.execute("""SELECT g.*, w.username white_name, b.username black_name
            FROM games g JOIN players w ON w.id=g.white_id
            LEFT JOIN players b ON b.id=g.black_id
            WHERE g.white_id=? OR g.black_id=? ORDER BY g.id DESC LIMIT 6""", (p["id"], p["id"])).fetchall()
        leaders = con.execute("SELECT username,rating,wins,losses,draws FROM players ORDER BY rating DESC,wins DESC LIMIT 5").fetchall()
    return render_template("index.html", page="dashboard", player=p, games=games, leaders=leaders)


@app.route("/game/<int:game_id>")
@login_required
def game_page(game_id):
    p = current_player()
    with db() as con:
        g = game_access(con, game_id, p["id"])
    if not g:
        flash("Game not found or you do not have access.", "error")
        return redirect(url_for("dashboard"))
    return render_template("index.html", page="game", game_id=game_id, player=p)


@app.route("/history")
@login_required
def history():
    p = current_player()
    with db() as con:
        games = con.execute("""SELECT g.*, w.username white_name, b.username black_name
            FROM games g JOIN players w ON w.id=g.white_id LEFT JOIN players b ON b.id=g.black_id
            WHERE g.white_id=? OR g.black_id=? ORDER BY g.id DESC""", (p["id"], p["id"])).fetchall()
    return render_template("index.html", page="history", player=p, games=games)


@app.route("/leaderboard")
@login_required
def leaderboard():
    with db() as con:
        players = con.execute("SELECT username,rating,wins,losses,draws FROM players ORDER BY rating DESC,wins DESC LIMIT 100").fetchall()
    return render_template("index.html", page="leaderboard", player=current_player(), leaders=players)


@app.route("/api/profile")
@login_required
def api_profile():
    p = current_player()
    return jsonify(player=player_json(p))


@app.route("/api/games", methods=["POST"])
@login_required
def create_game():
    p = current_player()
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "ai")
    if mode not in ("ai", "pvp"):
        return jsonify(error="Unknown game mode."), 400
    opponent_id = None
    if mode == "pvp":
        opponent = (data.get("opponent") or "").strip()
        if not opponent:
            return jsonify(error="Enter the opponent's registered username."), 400
        with db() as con:
            row = con.execute("SELECT id FROM players WHERE username=? COLLATE NOCASE", (opponent,)).fetchone()
        if not row:
            return jsonify(error="No registered player has that username."), 404
        if row["id"] == p["id"]:
            return jsonify(error="You cannot play against yourself."), 400
        opponent_id = row["id"]
    with db() as con:
        cur = con.execute("""INSERT INTO games(white_id,black_id,mode,fen,created_at)
                             VALUES(?,?,?,?,?)""",
                          (p["id"], opponent_id, mode, chess.Board().fen(), datetime.now(timezone.utc).isoformat()))
        gid = cur.lastrowid
        g = game_access(con, gid, p["id"])
        payload = game_payload(g, p["id"])
    return jsonify(game=payload)


@app.route("/api/games/<int:game_id>")
@login_required
def api_game(game_id):
    p = current_player()
    with db() as con:
        g = game_access(con, game_id, p["id"])
        if not g:
            return jsonify(error="Game not found."), 404
        return jsonify(game=game_payload(g, p["id"]))


@app.route("/api/games/<int:game_id>/move", methods=["POST"])
@login_required
def make_move(game_id):
    p = current_player()
    data = request.get_json(silent=True) or {}
    uci = data.get("uci", "")
    with db() as con:
        g = game_access(con, game_id, p["id"])
        if not g:
            return jsonify(error="Game not found."), 404
        if g["status"] != "active":
            return jsonify(error="This game has ended."), 409
        board = board_for(g)
        player_turn = (board.turn == chess.WHITE and p["id"] == g["white_id"]) or (
            board.turn == chess.BLACK and p["id"] == g["black_id"])
        if not player_turn:
            return jsonify(error="It is not your turn. The opponent must log in to play."), 403
        try:
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                raise ValueError()
            board.push(move)
        except (ValueError, chess.InvalidMoveError):
            return jsonify(error="That is not a legal chess move."), 400
        moves = json.loads(g["moves_json"])
        moves.append(uci)
        con.execute("UPDATE games SET fen=?,moves_json=? WHERE id=?", (board.fen(), json.dumps(moves), game_id))
        finish_game(con, game_id, board, g["white_id"], g["black_id"])
        g = game_access(con, game_id, p["id"])
        # AI responds immediately after the human's white move.
        if g["mode"] == "ai" and g["status"] == "active" and board.turn == chess.BLACK:
            reply = ai_move(board)
            if reply:
                board.push(reply)
                moves.append(reply.uci())
                con.execute("UPDATE games SET fen=?,moves_json=? WHERE id=?", (board.fen(), json.dumps(moves), game_id))
                finish_game(con, game_id, board, g["white_id"], g["black_id"])
                g = game_access(con, game_id, p["id"])
        return jsonify(game=game_payload(g, p["id"]))


@app.route("/api/games/<int:game_id>/resign", methods=["POST"])
@login_required
def resign(game_id):
    p = current_player()
    with db() as con:
        g = game_access(con, game_id, p["id"])
        if not g or g["status"] != "active":
            return jsonify(error="Active game not found."), 404
        winner = g["black_id"] if p["id"] == g["white_id"] else g["white_id"]
        result = "0-1" if p["id"] == g["white_id"] else "1-0"
        con.execute("UPDATE games SET status='finished',result=?,winner_id=?,finished_at=? WHERE id=?",
                    (result, winner, datetime.now(timezone.utc).isoformat(), game_id))
        con.execute("UPDATE players SET losses=losses+1 WHERE id=?", (p["id"],))
        if winner:
            con.execute("UPDATE players SET wins=wins+1,rating=rating+15 WHERE id=?", (winner,))
        g = game_access(con, game_id, p["id"])
        return jsonify(game=game_payload(g, p["id"]))


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
