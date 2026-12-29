import { useCallback, useMemo, useRef, useState } from 'react';
import { Chess } from 'chess.js';
import type { GameState, PieceColor, PieceType, Position, Square } from '../types/chess';

const typeMap: Record<string, PieceType> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' };
const toPosition = (chess: Chess): Position => {
  const position: Position = {};
  chess.board().forEach((rank, row) => rank.forEach((piece, col) => {
    if (piece) position[`${String.fromCharCode(97 + col)}${8 - row}`] = {
      type: typeMap[piece.type], color: piece.color === 'w' ? 'white' : 'black',
    };
  }));
  return position;
};

export function useChessGame() {
  const chessRef = useRef(new Chess());
  // Starting FEN of the current position/game. Needed because chess.js clears
  // its move history after load(fen), and PGNs can start from a custom FEN.
  const startFenRef = useRef(new Chess().fen());
  const redoStackRef = useRef<{ from: string; to: string; promotion?: string }[]>([]);
  const liveRevisionRef = useRef(0);
  const [revision, setRevision] = useState(0);
  const [selectedSquare, setSelectedSquare] = useState<Square | null>(null);
  const [legalMoves, setLegalMoves] = useState<Square[]>([]);
  const [pendingPromotion, setPendingPromotion] = useState<{ from: Square; to: Square; color: PieceColor } | null>(null);
  const [previewIndex, setPreviewIndex] = useState<number | null>(null);
  const chess = chessRef.current;
  const currentFEN = chess.fen();
  const pgn = chess.pgn();

  const getPositionAtPly = useCallback((ply: number): Position => {
    const tempChess = new Chess(startFenRef.current);
    const history = chessRef.current.history({ verbose: true });
    for (let i = 0; i < Math.min(ply, history.length); i++) {
      tempChess.move({ from: history[i].from, to: history[i].to, promotion: history[i].promotion });
    }
    return toPosition(tempChess);
  }, []);

  const getTurnAtPly = useCallback((ply: number): PieceColor => {
    const tempChess = new Chess(startFenRef.current);
    const history = chessRef.current.history({ verbose: true });
    for (let i = 0; i < Math.min(ply, history.length); i++) {
      tempChess.move({ from: history[i].from, to: history[i].to, promotion: history[i].promotion });
    }
    return tempChess.turn() === 'w' ? 'white' : 'black';
  }, []);

  const getLastMoveAtPly = useCallback((ply: number) => {
    if (ply === 0) return null;
    const history = chessRef.current.history({ verbose: true });
    if (ply > history.length) return null;
    const last = history[ply - 1];
    return { from: last.from, to: last.to };
  }, []);

  const gameState: GameState = useMemo(() => {
    const history = chess.history({ verbose: true });
    const totalPlies = history.length;
    const previewPly = previewIndex !== null ? previewIndex : totalPlies;
    const turn: PieceColor = getTurnAtPly(previewPly);
    return {
      position: getPositionAtPly(previewPly),
      turn,
      moveHistory: history.map(move => ({ from: move.from, to: move.to, san: move.san, promotion: move.promotion ? typeMap[move.promotion] : undefined })),
      selectedSquare, legalMoves, lastMove: getLastMoveAtPly(previewPly),
      isGameOver: chess.isGameOver(),
      result: chess.isCheckmate() ? (chess.turn() === 'w' ? '0-1' : '1-0') : chess.isDraw() ? '1/2-1/2' : null,
    };
  // `revision` changes after every move; the Chess instance is intentionally stable.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [revision, selectedSquare, legalMoves, previewIndex]);

  // Synchronous authoritative-state accessors. Async engine responses read these
  // to verify they still belong to the exact position/game they were asked about.
  const refresh = useCallback(() => { liveRevisionRef.current += 1; setSelectedSquare(null); setLegalMoves([]); setPendingPromotion(null); setRevision(value => value + 1); }, []);
  const getLiveFen = useCallback(() => chessRef.current.fen(), []);
  const getLiveRevision = useCallback(() => liveRevisionRef.current, []);

  const playMove = useCallback((from: Square, to: Square, promotion: PieceType = 'queen') => {
    try {
      const promotionCode: Partial<Record<PieceType, string>> = { queen: 'q', rook: 'r', bishop: 'b', knight: 'n' };
      const moved = chessRef.current.move({ from: from as never, to: to as never, promotion: promotionCode[promotion] || 'q' });
      if (!moved) return false;
      redoStackRef.current = [];
      setPreviewIndex(null);
      refresh();
      return true;
    } catch { return false; }
  }, [refresh]);

  const isPromotionMove = useCallback((from: Square, to: Square) => {
    try {
      return chessRef.current.moves({ square: from as never, verbose: true })
        .some(move => move.to === to && Boolean(move.promotion));
    } catch { return false; }
  }, []);

  const selectSquare = useCallback((square: Square) => {
    const current = chessRef.current;
    if (selectedSquare && legalMoves.includes(square)) {
      if (isPromotionMove(selectedSquare, square)) {
        setPendingPromotion({ from: selectedSquare, to: square, color: current.turn() === 'w' ? 'white' : 'black' });
        setSelectedSquare(null);
        setLegalMoves([]);
        return;
      }
      playMove(selectedSquare, square);
      return;
    }
    const piece = current.get(square as never);
    const turn = current.turn() === 'w' ? 'white' : 'black';
    if (piece && piece.color === (turn === 'white' ? 'w' : 'b')) {
      setSelectedSquare(square);
      setLegalMoves(current.moves({ square: square as never, verbose: true }).map(move => move.to));
    } else { setSelectedSquare(null); setLegalMoves([]); }
  }, [selectedSquare, legalMoves, playMove, isPromotionMove]);

  // Drag and drop goes through the same promotion check so a pawn on the last rank never becomes a queen by itself.
  const dropMove = useCallback((from: Square, to: Square) => {
    if (from === to) return false;
    const current = chessRef.current;
    if (isPromotionMove(from, to)) {
      setPendingPromotion({ from, to, color: current.turn() === 'w' ? 'white' : 'black' });
      setSelectedSquare(null);
      setLegalMoves([]);
      return true;
    }
    return playMove(from, to);
  }, [isPromotionMove, playMove]);

  const completePromotion = useCallback((type: PieceType) => {
    if (!pendingPromotion) return;
    const { from, to } = pendingPromotion;
    setPendingPromotion(null);
    playMove(from, to, type);
  }, [pendingPromotion, playMove]);

  const cancelPromotion = useCallback(() => setPendingPromotion(null), []);

  const resetGame = useCallback(() => { chessRef.current = new Chess(); startFenRef.current = new Chess().fen(); redoStackRef.current = []; setPreviewIndex(null); refresh(); }, [refresh]);
  const loadFen = useCallback((fen: string) => {
    try {
      const next = new Chess();
      next.load(fen.trim());
      chessRef.current = next;
      startFenRef.current = next.fen();
      redoStackRef.current = [];
      setPreviewIndex(null);
      refresh();
      return true;
    } catch { return false; }
  }, [refresh]);
  const loadPgn = useCallback((value: string) => {
    try {
      const next = new Chess();
      next.loadPgn(value);
      // Find the real start position (handles SetUp/FEN PGN headers) by
      // undoing every loaded move on a copy.
      const opener = new Chess();
      opener.loadPgn(value);
      while (opener.undo()) { /* rewind to the start position */ }
      chessRef.current = next;
      startFenRef.current = opener.fen();
      redoStackRef.current = [];
      setPreviewIndex(null);
      refresh();
      return true;
    } catch { return false; }
  }, [refresh]);
  // Replace the board with a list of UCI moves from a start FEN (or the
  // starting position). Used to sync an online game with Lichess state.
  const loadMoves = useCallback((initialFen: string | null, ucis: string[]) => {
    try {
      const next = new Chess();
      if (initialFen && initialFen.trim() && initialFen.trim() !== 'startpos') next.load(initialFen.trim());
      const startFen = next.fen();
      for (const uci of ucis) {
        if (!uci || uci.length < 4) continue;
        const promotion = uci.length >= 5 ? uci[4].toLowerCase() : undefined;
        next.move({ from: uci.slice(0, 2) as never, to: uci.slice(2, 4) as never, promotion: promotion as never });
      }
      chessRef.current = next;
      startFenRef.current = startFen;
      redoStackRef.current = [];
      setPreviewIndex(null);
      refresh();
      return true;
    } catch { return false; }
  }, [refresh]);
  const undoMove = useCallback((plies = 1) => {
    let changed = false;
    for (let index = 0; index < plies; index += 1) {
      const move = chessRef.current.undo();
      if (!move) break;
      redoStackRef.current.push({ from: move.from, to: move.to, promotion: move.promotion });
      changed = true;
    }
    if (changed) {
      setPreviewIndex(null);
      refresh();
    }
  }, [refresh]);
  const redoMove = useCallback((plies = 1) => {
    let restored = 0;
    while (restored < plies && redoStackRef.current.length) {
      const move = redoStackRef.current[redoStackRef.current.length - 1];
      try {
        chessRef.current.move({ from: move.from as never, to: move.to as never, promotion: move.promotion as never });
        redoStackRef.current.pop();
        restored += 1;
      } catch { break; }
    }
    if (restored) refresh();
    return restored;
  }, [refresh]);
  const playUciMove = useCallback((uci: string) => {
    if (uci.length < 4) return false;
    return playMove(uci.slice(0, 2), uci.slice(2, 4), (typeMap[uci[4]] || 'queen'));
  }, [playMove]);

  const previewMoveForward = useCallback(() => {
    const history = chessRef.current.history({ verbose: true });
    const current = previewIndex === null ? history.length : previewIndex;
    if (current < history.length) {
      setPreviewIndex(current + 1);
      setSelectedSquare(null); setLegalMoves([]); setPendingPromotion(null);
      return true;
    }
    return false;
  }, [previewIndex]);

  const previewMoveBackward = useCallback(() => {
    const current = previewIndex === null ? chessRef.current.history({ verbose: true }).length : previewIndex;
    if (current > 0) {
      setPreviewIndex(current - 1);
      setSelectedSquare(null); setLegalMoves([]); setPendingPromotion(null);
      return true;
    }
    return false;
  }, [previewIndex]);

  const previewGoTo = useCallback((target: number) => {
    const total = chessRef.current.history({ verbose: true }).length;
    const next = Math.max(0, Math.min(total, target));
    setPreviewIndex(next >= total ? null : next);
    setSelectedSquare(null); setLegalMoves([]); setPendingPromotion(null);
  }, []);

  const canPreviewForward = previewIndex !== null && previewIndex < chessRef.current.history({ verbose: true }).length;
  const canPreviewBackward = (previewIndex !== null && previewIndex > 0) || (previewIndex === null && chessRef.current.history({ verbose: true }).length > 0);

  return {
    gameState, currentFEN, pgn, selectSquare, dropMove, pendingPromotion, completePromotion, cancelPromotion,
    resetGame, loadFen, loadPgn, loadMoves, undoMove, redoMove, canRedo: redoStackRef.current.length > 0, playUciMove,
    previewMoveForward, previewMoveBackward, previewGoTo, canPreviewForward, canPreviewBackward, previewIndex,
    getLiveFen, getLiveRevision,
  };
}
