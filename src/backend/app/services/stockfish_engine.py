"""
Stockfish Engine Integration for AyChess.

Communicates with Stockfish via UCI (Universal Chess Interface) protocol.
Provides position analysis, best moves, evaluations, and principal variations.
"""
import subprocess
import threading
import queue
import time
import os
import random
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field
from pathlib import Path
import chess


class AnalysisCancelled(Exception):
    """Raised when a running search is stopped by its caller."""


@dataclass
class EngineInfo:
    """Parsed info from Stockfish 'info' lines."""
    depth: Optional[int] = None
    seldepth: Optional[int] = None
    time_ms: Optional[int] = None
    nodes: Optional[int] = None
    nps: Optional[int] = None
    score_cp: Optional[int] = None  # centipawns from side-to-move perspective
    score_mate: Optional[int] = None  # mate in N moves
    pv: List[str] = field(default_factory=list)  # principal variation (list of UCI moves)
    multipv: int = 1
    wdl: Optional[tuple[int, int, int]] = None


@dataclass
class AnalysisResult:
    """Complete analysis result for a position."""
    fen: str
    best_move: Optional[str] = None  # UCI format (e.g., "e2e4")
    best_move_san: Optional[str] = None  # SAN format (e.g., "e4")
    evaluation_cp: Optional[int] = None  # centipawns from side to move perspective
    evaluation_mate: Optional[int] = None
    principal_variation: List[str] = field(default_factory=list)  # UCI moves
    depth: int = 0
    time_ms: int = 0
    nodes: int = 0
    all_lines: List[EngineInfo] = field(default_factory=list)  # Multi-PV lines
    expected_points: Optional[float] = None


class StockfishEngine:
    """
    Manages a Stockfish subprocess and communicates via UCI protocol.
    
    Usage:
        engine = StockfishEngine("path/to/stockfish.exe")
        engine.start()
        result = engine.analyse_position(fen, depth=15)
        engine.stop()
    """
    
    def __init__(self, stockfish_path: str, threads: int = 2, hash_mb: int = 128):
        self.stockfish_path = Path(stockfish_path)
        self.threads = threads
        self.hash_mb = hash_mb
        self._process: Optional[subprocess.Popen] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._output_queue: queue.Queue[str] = queue.Queue()
        self._running = False
        self._lock = threading.Lock()
        self._active_threads = threads
        # Set by request_stop() so UI "Stop analysis" can interrupt a running
        # search cooperatively without killing the engine process.
        self._cancel_event = threading.Event()
        
    def request_stop(self) -> None:
        """Ask the current (or next) search to stop as soon as possible."""
        self._cancel_event.set()
        
    def is_alive(self) -> bool:
        """Return True when the Stockfish process is running."""
        return bool(self._running and self._process is not None and self._process.poll() is None)

    def start(self) -> bool:
        """Start the Stockfish process and initialize UCI."""
        if self.is_alive():
            return True
            
        if not self.stockfish_path.exists():
            raise FileNotFoundError(f"Stockfish not found at {self.stockfish_path}")
            
        try:
            self._process = subprocess.Popen(
                [str(self.stockfish_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            )
        except Exception as e:
            raise RuntimeError(f"Failed to start Stockfish: {e}")
            
        self._running = True
        self._reader_thread = threading.Thread(target=self._read_output, daemon=True)
        self._reader_thread.start()
        
        # Initialize UCI
        try:
            self._send("uci")
            if not self._wait_for("uciok", timeout=10):
                raise RuntimeError("Stockfish did not answer the UCI handshake")
            
            # Configure engine
            self._send(f"setoption name Threads value {self.threads}")
            self._active_threads = self.threads
            self._send(f"setoption name Hash value {self.hash_mb}")
            self._send("setoption name UCI_ShowWDL value true")
            self._send("setoption name MultiPV value 1")
            self._send("isready")
            if not self._wait_for("readyok", timeout=5):
                raise RuntimeError("Stockfish did not become ready")
        except Exception:
            self.stop()
            raise
        
        return True
    
    def stop(self):
        """Stop the Stockfish process."""
        if not self._running and not self._process:
            return
            
        self._running = False
        if self._process and self._process.stdin:
            try:
                self._process.stdin.write("quit\n")
                self._process.stdin.flush()
            except Exception:
                pass
        
        process = self._process
        if process:
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
            self._process = None
            
        if self._reader_thread:
            self._reader_thread.join(timeout=1)
            self._reader_thread = None

        # Close the pipes explicitly so repeated engine restarts do not leak
        # file handles on Windows.
        if process:
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
    
    def _send(self, command: str):
        """Send a command to Stockfish."""
        if not self.is_alive():
            raise RuntimeError("Stockfish process is not running")
        if self._process and self._process.stdin:
            try:
                self._process.stdin.write(command + "\n")
                self._process.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                self._running = False
                raise RuntimeError(f"Failed to send command to Stockfish: {exc}") from exc
    
    def _read_output(self):
        """Background thread: read stdout and put lines in queue."""
        while self._running and self._process and self._process.stdout:
            try:
                line = self._process.stdout.readline()
                if not line:
                    break
                self._output_queue.put(line.strip())
            except Exception:
                break
    
    def _wait_for(self, expected: str, timeout: float = 5) -> bool:
        """Wait for a specific line from Stockfish."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                line = self._output_queue.get(timeout=0.1)
                if expected in line:
                    return True
            except queue.Empty:
                continue
        return False
    
    def _get_lines_until(self, stop_token: str, timeout: float = 30, cancel_event: Optional[threading.Event] = None) -> List[str]:
        """Collect lines until stop_token is received (or cancellation is requested)."""
        lines = []
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cancel_event is not None and cancel_event.is_set():
                break
            try:
                line = self._output_queue.get(timeout=0.1)
                lines.append(line)
                if stop_token in line:
                    break
            except queue.Empty:
                continue
        return lines
    
    def analyse_position(
        self,
        fen: str,
        depth: Optional[int] = None,
        time_ms: Optional[int] = None,
        multipv: int = 1,
        elo: Optional[int] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> AnalysisResult:
        """
        Analyse a position and return best move + evaluation.
        
        Args:
            fen: Position in FEN notation
            depth: Search depth (e.g., 15). If None, use time_ms.
            time_ms: Time limit in milliseconds. If None, use depth.
            multipv: Number of principal variations to return.
            
        Returns:
            AnalysisResult with best_move, evaluation, PV, etc.
        """
        if not self.is_alive():
            raise RuntimeError("Stockfish is not running. Call start() first.")
        if depth is not None:
            depth = max(1, min(99, int(depth)))
        if time_ms is not None:
            time_ms = max(1, int(time_ms))
        
        with self._lock:
            if cancel_event is not None and cancel_event.is_set():
                raise AnalysisCancelled("Analysis cancelled")
            self._cancel_event.clear()
            # Pure analysis (game review, position analysis, accuracy evals) must
            # be reproducible: the same PGN at the same depth has to produce the
            # exact same numbers every time. Stockfish's multi-threaded Lazy SMP
            # search is timing-dependent and returns slightly different scores
            # (often 5-30 cp) for the same position/depth on each run, which made
            # the Lichess-style accuracy drift by 2-3% between identical reviews.
            # Single-threaded fixed-depth search is fully deterministic.
            # Engine play (elo provided) keeps its configured thread count.
            desired_threads = 1 if elo is None else self.threads
            if desired_threads != self._active_threads:
                self._send(f"setoption name Threads value {desired_threads}")
                self._active_threads = desired_threads

            # Stockfish 19's calibrated Elo mode only covers 1320-3190.
            # Skill Level 0 is its weakest native setting; below 1320 we add
            # a controlled chance of selecting a legal non-engine move so the
            # lower part of AyChess's slider actually plays weaker.
            if elo is None:
                self._send("setoption name UCI_LimitStrength value false")
                self._send("setoption name Skill Level value 20")
            elif elo >= 1320:
                self._send("setoption name Skill Level value 20")
                self._send("setoption name UCI_LimitStrength value true")
                self._send(f"setoption name UCI_Elo value {max(1320, min(3190, int(elo)))}")
            else:
                self._send("setoption name UCI_LimitStrength value false")
                self._send("setoption name Skill Level value 0")
            self._send("setoption name MultiPV value 1")
            self._send("isready")
            self._wait_for("readyok", timeout=5)

            # Set up position.
            # Every position is evaluated from a completely clean engine state
            # (hash, history heuristics, killers, counter-moves, etc.) so earlier
            # positions or previous games can never bias the next evaluation.
            self._send("ucinewgame")
            self._send("isready")
            self._wait_for("readyok", timeout=5)
            self._send(f"position fen {fen}")
            
            # Configure MultiPV
            if multipv > 1:
                self._send(f"setoption name MultiPV value {multipv}")
            
            # Start search
            if depth is not None:
                self._send(f"go depth {depth}")
            elif time_ms is not None:
                self._send(f"go movetime {time_ms}")
            else:
                self._send("go depth 15")  # default
            
            # Collect output until bestmove. If a very deep search runs past
            # the time limit, stop it cleanly so a late bestmove cannot
            # corrupt the next analysis request.
            active_cancel = cancel_event if cancel_event is not None else self._cancel_event
            # Higher search depths need much more time than the old fixed
            # 120 second limit.  A too-early timeout stopped Stockfish in the
            # middle of a deep search and could leave the review with broken
            # or missing evidence, so scale the limit with the requested depth.
            search_timeout = 120.0
            if depth is not None:
                search_timeout = min(600.0, max(120.0, float(depth) * 20.0))
            elif time_ms is not None:
                search_timeout = min(600.0, max(120.0, float(time_ms) / 1000.0 * 10.0))
            lines = self._get_lines_until("bestmove", timeout=search_timeout, cancel_event=active_cancel)
            was_cancelled = bool(cancel_event is not None and cancel_event.is_set())
            if not any(line.startswith("bestmove") for line in lines) or was_cancelled:
                self._send("stop")
                lines.extend(self._get_lines_until("bestmove", timeout=10))
                if not any(line.startswith("bestmove") for line in lines):
                    while True:
                        try:
                            self._output_queue.get_nowait()
                        except queue.Empty:
                            break
            
            # Reset MultiPV if changed
            if multipv > 1:
                self._send("setoption name MultiPV value 1")
            if was_cancelled:
                raise AnalysisCancelled("Analysis cancelled")
            
            result = self._parse_analysis(fen, lines, multipv)
            if elo is not None and int(elo) < 1320 and result.best_move:
                board = chess.Board(fen)
                legal_moves = list(board.legal_moves)
                if legal_moves:
                    rating = max(100, min(1319, int(elo)))
                    weakness = (1320 - rating) / (1320 - 100)
                    random_move_chance = 0.70 * weakness ** 1.1
                    if random.random() < random_move_chance:
                        selected_move = random.choice(legal_moves)
                        result.best_move = selected_move.uci()
                        result.best_move_san = board.san(selected_move)
            return result
    
    def _parse_analysis(self, fen: str, lines: List[str], multipv: int) -> AnalysisResult:
        """Parse Stockfish output into AnalysisResult."""
        result = AnalysisResult(fen=fen)
        all_lines: Dict[int, EngineInfo] = {}
        
        for line in lines:
            if line.startswith("info "):
                info = self._parse_info_line(line)
                # Progress-only lines (for example "info depth 30 currmove h2h4
                # currmovenumber 18") carry no evaluation or PV.  At deeper
                # searches they arrive at the same depth as the last scored
                # line, so storing them hid the real evaluation of line 1.
                if info.score_cp is None and info.score_mate is None and not info.pv:
                    continue
                current = all_lines.get(info.multipv)
                if current is None:
                    all_lines[info.multipv] = info
                elif (info.depth or 0) >= (current.depth or 0):
                    # Keep the deepest/latest scored line for each multipv.
                    # Equal depth keeps the newer line (the final one).
                    all_lines[info.multipv] = info
            
            elif line.startswith("bestmove "):
                parts = line.split()
                # No legal move (checkmate or stalemate): Stockfish prints "bestmove (none)".
                if len(parts) >= 2 and parts[1] != "(none)":
                    result.best_move = parts[1]
        
        # Sort by multipv number
        sorted_lines = [all_lines[i] for i in sorted(all_lines.keys())]
        result.all_lines = sorted_lines
        
        # Primary line (multipv=1)
        if sorted_lines:
            primary = sorted_lines[0]
            result.depth = primary.depth or 0
            result.time_ms = primary.time_ms or 0
            result.nodes = primary.nodes or 0
            result.principal_variation = primary.pv
            result.evaluation_cp = primary.score_cp
            result.evaluation_mate = primary.score_mate
            if primary.wdl:
                wins, draws, _losses = primary.wdl
                result.expected_points = (wins + draws / 2) / 1000

        if result.best_move:
            try:
                board = chess.Board(fen)
                move = chess.Move.from_uci(result.best_move)
                if move in board.legal_moves:
                    result.best_move_san = board.san(move)
            except (ValueError, chess.InvalidMoveError):
                pass
        
        return result
    
    def _parse_info_line(self, line: str) -> EngineInfo:
        """Parse a single 'info' line from Stockfish."""
        info = EngineInfo()
        tokens = line.split()
        
        i = 1  # skip "info"
        while i < len(tokens):
            token = tokens[i]
            
            if token == "depth" and i + 1 < len(tokens):
                info.depth = int(tokens[i + 1])
                i += 2
            elif token == "seldepth" and i + 1 < len(tokens):
                info.seldepth = int(tokens[i + 1])
                i += 2
            elif token == "time" and i + 1 < len(tokens):
                info.time_ms = int(tokens[i + 1])
                i += 2
            elif token == "nodes" and i + 1 < len(tokens):
                info.nodes = int(tokens[i + 1])
                i += 2
            elif token == "nps" and i + 1 < len(tokens):
                info.nps = int(tokens[i + 1])
                i += 2
            elif token == "multipv" and i + 1 < len(tokens):
                info.multipv = int(tokens[i + 1])
                i += 2
            elif token == "score" and i + 1 < len(tokens):
                score_type = tokens[i + 1]
                if score_type == "cp" and i + 2 < len(tokens):
                    info.score_cp = int(tokens[i + 2])
                    i += 3
                elif score_type == "mate" and i + 2 < len(tokens):
                    info.score_mate = int(tokens[i + 2])
                    i += 3
                else:
                    i += 2
            elif token == "wdl" and i + 3 < len(tokens):
                try:
                    info.wdl = (int(tokens[i + 1]), int(tokens[i + 2]), int(tokens[i + 3]))
                except ValueError:
                    info.wdl = None
                i += 4
            elif token == "pv":
                # Rest of line is the PV
                info.pv = tokens[i + 1:]
                break
            else:
                i += 1
        
        return info
    
    def get_evaluation_for_side(self, result: AnalysisResult, side_to_move: str) -> int:
        """
        UCI scores are already from the side-to-move perspective.
        Returns centipawns (positive = good for side_to_move).
        """
        if result.evaluation_mate is not None:
            return result.evaluation_mate * 10000
        
        if result.evaluation_cp is not None:
            return result.evaluation_cp
        
        return 0
    
    def __enter__(self):
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()


# Convenience function for simple analysis
def analyse_fen(
    fen: str,
    stockfish_path: str,
    depth: int = 15,
    multipv: int = 1
) -> AnalysisResult:
    """Quick analysis helper - creates engine, analyses, stops."""
    with StockfishEngine(stockfish_path) as engine:
        return engine.analyse_position(fen, depth=depth, multipv=multipv)
