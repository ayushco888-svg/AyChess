import { useCallback, useEffect, useMemo, useState } from 'react';
import { Chess } from 'chess.js';
import { ownboardApi } from './api';
import {
  ANNOTATION_TO_NAG,
  NAG_TO_ANNOTATION,
  OWN_START_FEN,
  PIECE_CODES,
  moveLabel,
  type Annotation,
  type OwnNode,
  type OwnTree,
  type PaletteSelection,
  type PgnNode,
  type PgnParseResponse,
} from './types';
import type { PieceColor, PieceType, Position, Square } from '../types/chess';
import { moveSoundForSan, playGameSound, playSanIfAny } from '../utils/gameAudio';

const STORAGE_KEY = 'aychess.ownboard.v1';

const CODE_TO_TYPE: Record<string, PieceType> = {
  p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king',
};

const PROMO_CODE_TO_TYPE: Record<string, PieceType> = {
  q: 'queen', r: 'rook', b: 'bishop', n: 'knight',
};

// chess.js expects a one-letter promotion code (q/r/b/n), not the PieceType name.
const TYPE_TO_PROMO_CODE: Record<PieceType, string> = {
  queen: 'q', rook: 'r', bishop: 'b', knight: 'n', pawn: 'p', king: 'k',
};

// Lichess explorer writes castling as the king taking its own rook
// (e1h1 / e1a1). chess.js needs the king's real destination (e1g1 / e1c1).
const CASTLE_UCI: Record<string, string> = {
  e1h1: 'e1g1', e1a1: 'e1c1', e8h8: 'e8g8', e8a8: 'e8c8',
};

let nodeCounter = 0;
const nextNodeId = () => `n${(++nodeCounter).toString(36)}_${Date.now().toString(36)}`;

export interface CastlingRights {
  K: boolean;
  Q: boolean;
  k: boolean;
  q: boolean;
}

const START_CASTLING: CastlingRights = { K: true, Q: true, k: true, q: true };
const NO_CASTLING: CastlingRights = { K: false, Q: false, k: false, q: false };

// Keep castling rights in line with the board: a right turns off when the king or rook is not on its start square.
function pruneCastling(board: Position, castling: CastlingRights): CastlingRights {
  const has = (square: Square, color: PieceColor, type: PieceType) =>
    board[square]?.color === color && board[square]?.type === type;
  return {
    K: castling.K && has('e1', 'white', 'king') && has('h1', 'white', 'rook'),
    Q: castling.Q && has('e1', 'white', 'king') && has('a1', 'white', 'rook'),
    k: castling.k && has('e8', 'black', 'king') && has('h8', 'black', 'rook'),
    q: castling.q && has('e8', 'black', 'king') && has('a8', 'black', 'rook'),
  };
}

export function fenToPosition(fen: string): Position {
  try {
    const chess = new Chess(fen);
    const out: Position = {};
    chess.board().forEach((rank, row) => rank.forEach((piece, col) => {
      if (piece) {
        out[`${String.fromCharCode(97 + col)}${8 - row}`] = {
          type: CODE_TO_TYPE[piece.type] || 'pawn',
          color: piece.color === 'w' ? 'white' : 'black',
        };
      }
    }));
    return out;
  } catch {
    return {};
  }
}

export function buildFen(
  position: Position,
  turn: PieceColor,
  castling: CastlingRights,
  ep: string,
  half: number,
  full: number,
): string {
  const rows: string[] = [];
  for (let rank = 8; rank >= 1; rank -= 1) {
    let row = '';
    let empty = 0;
    for (let file = 0; file < 8; file += 1) {
      const square = `${String.fromCharCode(97 + file)}${rank}`;
      const piece = position[square];
      if (!piece) { empty += 1; continue; }
      if (empty) { row += empty; empty = 0; }
      const code = PIECE_CODES[piece.type];
      row += piece.color === 'white' ? code : code.toLowerCase();
    }
    if (empty) row += empty;
    rows.push(row || '8');
  }
  const castlingText = (['K', 'Q', 'k', 'q'] as const).filter(flag => castling[flag]).join('') || '-';
  const halfmove = Math.max(0, Math.floor(Number.isFinite(half) ? half : 0));
  const fullmove = Math.max(1, Math.floor(Number.isFinite(full) ? full : 1));
  const epText = ep && ep !== '-' ? ep : '-';
  return `${rows.join('/')} ${turn === 'white' ? 'w' : 'b'} ${castlingText} ${epText} ${halfmove} ${fullmove}`;
}

export function createRootTree(fen: string, headers: Record<string, string> = {}): OwnTree {
  const root: OwnNode = {
    id: 'root', parentId: null, san: '', uci: '', fen, ply: 0,
    children: [], comment: '', annotation: '',
  };
  return { rootId: 'root', nodes: { root }, headers };
}

function loadSaved(): { tree: OwnTree; currentId: string } | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    const tree = parsed?.tree as OwnTree | undefined;
    if (!tree || typeof tree !== 'object' || !tree.nodes || typeof tree.rootId !== 'string') return null;
    const root = tree.nodes[tree.rootId];
    if (!root || typeof root.fen !== 'string') return null;
    for (const [id, node] of Object.entries(tree.nodes)) {
      if (!node || typeof node.fen !== 'string' || !Array.isArray(node.children)) return null;
      for (const childId of node.children) {
        if (!tree.nodes[childId]) return null;
      }
      if (node.parentId && !tree.nodes[node.parentId]) return null;
      if (id !== tree.rootId && typeof node.uci !== 'string') return null;
    }
    const currentId = typeof parsed.currentId === 'string' && tree.nodes[parsed.currentId] ? parsed.currentId : tree.rootId;
    return {
      tree: { rootId: tree.rootId, nodes: tree.nodes, headers: tree.headers || {} },
      currentId,
    };
  } catch {
    return null;
  }
}

function pgnChildrenToTree(
  children: PgnNode[],
  parentId: string,
  parentPly: number,
  nodes: Record<string, OwnNode>,
): string[] {
  return children.map((child) => {
    const id = nextNodeId();
    let annotation: Annotation = '';
    for (const nag of child.nags || []) {
      const clean = String(nag).replace(/^\$/, '');
      if (NAG_TO_ANNOTATION[clean]) { annotation = NAG_TO_ANNOTATION[clean]; break; }
    }
    const node: OwnNode = {
      id,
      parentId,
      san: child.san || '',
      uci: child.uci || '',
      fen: child.fen,
      ply: parentPly + 1,
      children: [],
      comment: child.comment || '',
      annotation,
    };
    nodes[id] = node;
    node.children = pgnChildrenToTree(child.children || [], id, node.ply, nodes);
    return id;
  });
}

function nodeToPgnChild(node: OwnNode, nodes: Record<string, OwnNode>): PgnNode {
  const nag = node.annotation ? ANNOTATION_TO_NAG[node.annotation] : undefined;
  return {
    san: node.san,
    uci: node.uci,
    fen: node.fen,
    comment: node.comment,
    nags: nag ? [String(nag)] : [],
    children: node.children.map(id => nodes[id]).filter(Boolean).map(child => nodeToPgnChild(child, nodes)),
  };
}

const EMPTY_STATUS = {
  isCheck: false, isCheckmate: false, isStalemate: false,
  isInsufficientMaterial: false, isThreefoldRepetition: false,
  isDrawByFiftyMoves: false, isDraw: false, isGameOver: false,
};

export function useOwnBoard() {
  const initial = useMemo(loadSaved, []);
  const [tree, setTree] = useState<OwnTree>(() => initial?.tree ?? createRootTree(OWN_START_FEN));
  const [currentId, setCurrentId] = useState<string>(() => initial?.currentId ?? 'root');
  const [selectedSquare, setSelectedSquare] = useState<Square | null>(null);
  const [legalMoves, setLegalMoves] = useState<Square[]>([]);
  const [pendingPromotion, setPendingPromotion] = useState<{ from: Square; to: Square } | null>(null);

  // Position editor state
  const [editMode, setEditMode] = useState(false);
  const [editBoard, setEditBoard] = useState<Position>({});
  const [editTurn, setEditTurn] = useState<PieceColor>('white');
  const [editCastling, setEditCastling] = useState<CastlingRights>(START_CASTLING);
  const [editEp, setEditEp] = useState('-');
  const [editHalf, setEditHalf] = useState(0);
  const [editFull, setEditFull] = useState(1);
  const [palette, setPalette] = useState<PaletteSelection>({ color: 'white', type: 'pawn' });
  const [editErrors, setEditErrors] = useState<string[]>([]);
  const [editWarnings, setEditWarnings] = useState<string[]>([]);
  const [editValidated, setEditValidated] = useState(false);
  const [editBusy, setEditBusy] = useState(false);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ tree, currentId }));
    } catch {
      /* local storage may be unavailable in private mode; the study still works in memory */
    }
  }, [tree, currentId]);

  const rootNode = tree.nodes[tree.rootId] ?? createRootTree(OWN_START_FEN).nodes.root;
  const currentNode = tree.nodes[currentId] ?? rootNode;
  const currentFen = currentNode.fen;
  const rootIsStart = rootNode.fen === OWN_START_FEN;
  // Move numbers must follow the root FEN: a custom position can start with Black to move at any move number.
  const rootFields = rootNode.fen.split(' ');
  const rootFullmove = Math.max(1, Number.parseInt(rootFields[5] ?? '1', 10) || 1);
  const rootTurn: PieceColor = rootFields[1] === 'b' ? 'black' : 'white';
  const currentMoveLabel = currentNode.ply > 0 ? moveLabel(currentNode.ply, rootFullmove, rootTurn) : null;
  const currentHalfmove = (rootFullmove - 1) * 2 + (rootTurn === 'black' ? 1 : 0) + currentNode.ply;
  const position = useMemo(() => fenToPosition(currentFen), [currentFen]);
  const turn: PieceColor = currentFen.split(' ')[1] === 'b' ? 'black' : 'white';
  const lastMove = useMemo(() => {
    if (!currentNode.uci || currentNode.uci.length < 4) return null;
    return { from: currentNode.uci.slice(0, 2), to: currentNode.uci.slice(2, 4) };
  }, [currentNode.uci]);

  const pathIds = useMemo(() => {
    const ids: string[] = [];
    const guard = new Set<string>();
    let cursor: string | null = currentId;
    while (cursor && tree.nodes[cursor] && !guard.has(cursor)) {
      guard.add(cursor);
      ids.push(cursor);
      cursor = tree.nodes[cursor].parentId;
    }
    return ids.reverse();
  }, [tree, currentId]);
  const pathUcis = useMemo(() => pathIds.slice(1).map(id => tree.nodes[id]?.uci).filter(Boolean) as string[], [pathIds, tree]);
  const pathKey = pathUcis.join(',');
  const statusKey = `${rootNode.fen}|${pathKey}`;

  const gameStatus = useMemo(() => {
    try {
      const chess = new Chess();
      if (rootNode.fen !== OWN_START_FEN) chess.load(rootNode.fen);
      for (const uci of pathUcis) {
        try { chess.move(uci); } catch { break; }
      }
      const isCheck = chess.isCheck();
      const isCheckmate = chess.isCheckmate();
      const isStalemate = chess.isStalemate();
      const isInsufficientMaterial = chess.isInsufficientMaterial();
      const isThreefoldRepetition = chess.isThreefoldRepetition();
      const isDrawByFiftyMoves = chess.isDrawByFiftyMoves();
      const isDraw = chess.isDraw();
      return {
        isCheck, isCheckmate, isStalemate, isInsufficientMaterial,
        isThreefoldRepetition, isDrawByFiftyMoves, isDraw,
        isGameOver: chess.isGameOver(),
      };
    } catch {
      return EMPTY_STATUS;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusKey]);

  const statusLabel = gameStatus.isCheckmate
    ? 'Checkmate'
    : gameStatus.isStalemate
    ? 'Stalemate'
    : gameStatus.isInsufficientMaterial
    ? 'Draw · insufficient material'
    : gameStatus.isThreefoldRepetition
    ? 'Draw · threefold repetition'
    : gameStatus.isDrawByFiftyMoves
    ? 'Draw · 50-move rule'
    : gameStatus.isCheck
    ? 'Check'
    : `${turn === 'white' ? 'White' : 'Black'} to move`;

  const mainline = useMemo(() => {
    const ids: string[] = [];
    let id = rootNode.children[0];
    const guard = new Set<string>();
    while (id && tree.nodes[id] && !guard.has(id)) {
      guard.add(id);
      ids.push(id);
      id = tree.nodes[id].children[0];
    }
    return ids;
  }, [tree, rootNode]);
  const mainlineIds = useMemo(() => new Set(mainline), [mainline]);
  const isOnMainline = currentId === tree.rootId || mainlineIds.has(currentId);

  const clearSelection = useCallback(() => {
    setSelectedSquare(null);
    setLegalMoves([]);
    setPendingPromotion(null);
  }, []);

  const attemptMove = useCallback((from: Square, to: Square, promotion?: PieceType): boolean => {
    let chess: Chess;
    try {
      chess = new Chess(currentNode.fen);
    } catch {
      return false;
    }
    let legal: { to: string; promotion?: string }[];
    try {
      legal = chess.moves({ square: from as never, verbose: true }) as unknown as { to: string; promotion?: string }[];
    } catch {
      return false;
    }
    legal = legal.filter(move => move.to === to);
    if (!legal.length) return false;
    const isPromotion = legal.some(move => Boolean(move.promotion));
    if (isPromotion && !promotion) {
      setPendingPromotion({ from, to });
      setSelectedSquare(null);
      setLegalMoves([]);
      return false;
    }
    try {
      const input: { from: string; to: string; promotion?: string } = { from, to };
      if (isPromotion) input.promotion = TYPE_TO_PROMO_CODE[promotion || 'queen'];
      const moved = chess.move(input as never);
      if (!moved) return false;
      playGameSound(moveSoundForSan(moved.san));

      const uci = `${moved.from}${moved.to}${moved.promotion || ''}`;
      const parent = tree.nodes[currentId] ?? rootNode;
      const existingId = parent.children.find(childId => tree.nodes[childId]?.uci === uci);
      clearSelection();
      if (existingId) {
        setCurrentId(existingId);
        return true;
      }
      const id = nextNodeId();
      const node: OwnNode = {
        id, parentId: parent.id, san: moved.san, uci, fen: chess.fen(),
        ply: parent.ply + 1, children: [], comment: '', annotation: '',
      };
      setTree({
        ...tree,
        nodes: {
          ...tree.nodes,
          [parent.id]: { ...parent, children: [...parent.children, id] },
          [id]: node,
        },
      });
      setCurrentId(id);
      return true;
    } catch {
      return false;
    }
  }, [currentNode.fen, tree, currentId, rootNode, clearSelection]);

  const playUci = useCallback((rawUci: string): boolean => {
    if (!rawUci || rawUci.length < 4) return false;
    const uci = CASTLE_UCI[rawUci.slice(0, 4).toLowerCase()] ?? rawUci;
    const from = uci.slice(0, 2);
    const to = uci.slice(2, 4);
    const promotion = uci.length >= 5 ? PROMO_CODE_TO_TYPE[uci[4]] : undefined;
    return attemptMove(from, to, promotion);
  }, [attemptMove]);

  const selectSquare = useCallback((square: Square) => {
    if (selectedSquare && legalMoves.includes(square)) {
      attemptMove(selectedSquare, square);
      return;
    }
    try {
      const chess = new Chess(currentNode.fen);
      const piece = chess.get(square as never);
      const side = chess.turn() === 'w' ? 'w' : 'b';
      if (piece && piece.color === side) {
        setSelectedSquare(square);
        setLegalMoves(chess.moves({ square: square as never, verbose: true }).map(move => move.to as string));
      } else {
        setSelectedSquare(null);
        setLegalMoves([]);
      }
    } catch {
      setSelectedSquare(null);
      setLegalMoves([]);
    }
  }, [selectedSquare, legalMoves, attemptMove, currentNode.fen]);

  const completePromotion = useCallback((type: PieceType) => {
    if (!pendingPromotion) return;
    const { from, to } = pendingPromotion;
    setPendingPromotion(null);
    attemptMove(from, to, type);
  }, [pendingPromotion, attemptMove]);

  const cancelPromotion = useCallback(() => setPendingPromotion(null), []);

  const navigate = useCallback((id: string) => {
    const target = tree.nodes[id];
    if (!target) return;
    if (id !== currentId) playSanIfAny(target.san);
    setCurrentId(id);
    clearSelection();
  }, [tree, currentId, clearSelection]);

  const goBack = useCallback(() => {
    const parentId = tree.nodes[currentId]?.parentId;
    if (parentId && tree.nodes[parentId]) {
      // Play the sound of the move that leads to the landed position.
      playSanIfAny(tree.nodes[parentId].san);
      setCurrentId(parentId);
      clearSelection();
    }
  }, [tree, currentId, clearSelection]);

  const goForward = useCallback(() => {
    const childId = tree.nodes[currentId]?.children[0];
    if (childId && tree.nodes[childId]) {
      playSanIfAny(tree.nodes[childId].san);
      setCurrentId(childId);
      clearSelection();
    }
  }, [tree, currentId, clearSelection]);

  const goToMainline = useCallback(() => {
    if (!mainline.length) return;
    let target = mainline[0];
    for (const id of mainline) {
      if (tree.nodes[id].ply <= currentNode.ply) target = id;
    }
    if (target !== currentId) playSanIfAny(tree.nodes[target].san);
    setCurrentId(target);
    clearSelection();
  }, [mainline, tree, currentNode.ply, currentId, clearSelection]);

  const deleteNode = useCallback((nodeId: string) => {
    const target = tree.nodes[nodeId];
    if (!target || !target.parentId || nodeId === tree.rootId) return;
    const parentId = target.parentId;
    const toRemove = new Set<string>();
    const stack = [nodeId];
    while (stack.length) {
      const id = stack.pop() as string;
      if (toRemove.has(id)) continue;
      toRemove.add(id);
      const node = tree.nodes[id];
      if (node) stack.push(...node.children);
    }
    if (toRemove.has(currentId)) setCurrentId(parentId);
    clearSelection();
    setTree(prev => {
      const nodes: Record<string, OwnNode> = {};
      for (const [id, node] of Object.entries(prev.nodes)) {
        if (!toRemove.has(id)) nodes[id] = node;
      }
      const parent = nodes[parentId];
      if (parent) nodes[parentId] = { ...parent, children: parent.children.filter(id => id !== nodeId) };
      return { ...prev, nodes };
    });
  }, [tree, currentId, clearSelection]);

  const promoteNode = useCallback((nodeId: string) => {
    const target = tree.nodes[nodeId];
    if (!target || !target.parentId) return;
    const parentId = target.parentId;
    setTree(prev => {
      const parent = prev.nodes[parentId];
      if (!parent || parent.children[0] === nodeId) return prev;
      const children = [nodeId, ...parent.children.filter(id => id !== nodeId)];
      return { ...prev, nodes: { ...prev.nodes, [parentId]: { ...parent, children } } };
    });
  }, [tree]);

  const setComment = useCallback((nodeId: string, comment: string) => {
    setTree(prev => {
      const node = prev.nodes[nodeId];
      if (!node) return prev;
      return { ...prev, nodes: { ...prev.nodes, [nodeId]: { ...node, comment } } };
    });
  }, []);

  const setAnnotation = useCallback((nodeId: string, annotation: Annotation) => {
    setTree(prev => {
      const node = prev.nodes[nodeId];
      if (!node) return prev;
      return { ...prev, nodes: { ...prev.nodes, [nodeId]: { ...node, annotation } } };
    });
  }, []);

  const resetStudy = useCallback(() => {
    setTree(createRootTree(OWN_START_FEN));
    setCurrentId('root');
    setEditMode(false);
    setEditErrors([]);
    setEditWarnings([]);
    setEditValidated(false);
    clearSelection();
  }, [clearSelection]);

  const loadFen = useCallback(async (fen: string): Promise<{ ok: boolean; errors: string[] }> => {
    try {
      const result = await ownboardApi.validateFen(fen);
      if (!result.valid || !result.fen) return { ok: false, errors: result.errors || ['That FEN is not valid.'] };
      const next = createRootTree(result.fen);
      setTree(next);
      setCurrentId(next.rootId);
      setEditMode(false);
      clearSelection();
      return { ok: true, errors: [] };
    } catch (error: any) {
      return { ok: false, errors: [error?.message || 'Could not validate this FEN.'] };
    }
  }, [clearSelection]);

  const loadPgnTree = useCallback((parsed: PgnParseResponse) => {
    const nodes: Record<string, OwnNode> = {};
    const rootId = 'root';
    const rootFen = parsed.root?.fen || OWN_START_FEN;
    const root: OwnNode = {
      id: rootId, parentId: null, san: '', uci: '', fen: rootFen, ply: 0,
      children: [], comment: '', annotation: '',
    };
    nodes[rootId] = root;
    root.children = pgnChildrenToTree(parsed.root?.children || [], rootId, 0, nodes);
    const next: OwnTree = { rootId, nodes, headers: parsed.headers || {} };
    setTree(next);
    setCurrentId(root.children[0] || rootId);
    setEditMode(false);
    clearSelection();
  }, [clearSelection]);

  const buildPgnPayload = useCallback(() => {
    return {
      root: {
        fen: rootNode.fen,
        children: rootNode.children.map(id => tree.nodes[id]).filter(Boolean).map(child => nodeToPgnChild(child, tree.nodes)),
      },
      headers: tree.headers || {},
    };
  }, [rootNode, tree]);

  // ---- Position editor ----

  const editFen = useMemo(
    () => buildFen(editBoard, editTurn, editCastling, editEp, editHalf, editFull),
    [editBoard, editTurn, editCastling, editEp, editHalf, editFull],
  );

  const enterEditMode = useCallback(() => {
    try {
      const chess = new Chess(currentFen);
      const fields = chess.fen().split(' ');
      setEditBoard(fenToPosition(chess.fen()));
      setEditTurn(fields[1] === 'b' ? 'black' : 'white');
      const castling = fields[2] || '-';
      setEditCastling({
        K: castling.includes('K'), Q: castling.includes('Q'),
        k: castling.includes('k'), q: castling.includes('q'),
      });
      setEditEp(fields[3] && fields[3] !== '-' ? fields[3] : '-');
      setEditHalf(Math.max(0, Number.parseInt(fields[4] ?? '0', 10) || 0));
      setEditFull(Math.max(1, Number.parseInt(fields[5] ?? '1', 10) || 1));
      setEditErrors([]);
      setEditWarnings([]);
      setEditValidated(false);
      setEditMode(true);
      clearSelection();
    } catch {
      /* currentFen is always valid for stored nodes */
    }
  }, [currentFen, clearSelection]);

  const cancelEdit = useCallback(() => {
    setEditMode(false);
    setEditErrors([]);
    setEditWarnings([]);
    setEditValidated(false);
    clearSelection();
  }, [clearSelection]);

  const editSelectSquare = useCallback((square: Square) => {
    const next = { ...editBoard };
    if (palette === 'erase') {
      delete next[square];
    } else {
      next[square] = { type: palette.type, color: palette.color };
    }
    setEditBoard(next);
    setEditCastling(pruneCastling(next, editCastling));
    setEditErrors([]);
    setEditWarnings([]);
    setEditValidated(false);
  }, [editBoard, editCastling, palette]);

  const editDrop = useCallback((from: Square, to: Square) => {
    if (from === to) return;
    const piece = editBoard[from];
    if (!piece) return;
    const next = { ...editBoard };
    delete next[from];
    next[to] = piece;
    setEditBoard(next);
    setEditCastling(pruneCastling(next, editCastling));
    setEditErrors([]);
    setEditWarnings([]);
    setEditValidated(false);
  }, [editBoard, editCastling]);

  const clearEditBoard = useCallback(() => {
    setEditBoard({});
    setEditCastling({ ...NO_CASTLING });
    setEditEp('-');
    setEditHalf(0);
    setEditErrors([]);
    setEditWarnings([]);
    setEditValidated(false);
  }, []);

  const editSetStarting = useCallback(() => {
    setEditBoard(fenToPosition(OWN_START_FEN));
    setEditTurn('white');
    setEditCastling({ ...START_CASTLING });
    setEditEp('-');
    setEditHalf(0);
    setEditFull(1);
    setEditErrors([]);
    setEditWarnings([]);
    setEditValidated(false);
  }, []);

  const applyEditPosition = useCallback(async (): Promise<boolean> => {
    setEditBusy(true);
    try {
      const result = await ownboardApi.validateFen(editFen);
      setEditErrors(result.errors || []);
      setEditWarnings(result.warnings || []);
      setEditValidated(true);
      if (!result.valid || !result.fen) return false;
      const next = createRootTree(result.fen);
      setTree(next);
      setCurrentId(next.rootId);
      setEditMode(false);
      clearSelection();
      return true;
    } catch (error: any) {
      setEditErrors([error?.message || 'Could not validate this position.']);
      setEditValidated(true);
      return false;
    } finally {
      setEditBusy(false);
    }
  }, [editFen, clearSelection]);

  // Setting changes clear old check messages so the panel never shows stale feedback.
  const clearEditFeedback = useCallback(() => {
    setEditErrors([]);
    setEditWarnings([]);
    setEditValidated(false);
  }, []);
  const changeEditTurn = useCallback((value: PieceColor) => { setEditTurn(value); clearEditFeedback(); }, [clearEditFeedback]);
  const changeEditCastling = useCallback((value: CastlingRights) => { setEditCastling(value); clearEditFeedback(); }, [clearEditFeedback]);
  const changeEditEp = useCallback((value: string) => { setEditEp(value); clearEditFeedback(); }, [clearEditFeedback]);
  const changeEditHalf = useCallback((value: number) => { setEditHalf(value); clearEditFeedback(); }, [clearEditFeedback]);
  const changeEditFull = useCallback((value: number) => { setEditFull(value); clearEditFeedback(); }, [clearEditFeedback]);

  const handleSquareClick = useCallback((square: Square) => {
    if (editMode) { editSelectSquare(square); return; }
    selectSquare(square);
  }, [editMode, editSelectSquare, selectSquare]);

  const handleDrop = useCallback((from: Square, to: Square) => {
    if (editMode) { editDrop(from, to); return; }
    attemptMove(from, to);
  }, [editMode, editDrop, attemptMove]);

  const boardPosition = editMode ? editBoard : position;
  const boardLegalMoves = editMode ? [] : legalMoves;
  const boardLastMove = editMode ? null : lastMove;
  const boardSelected = editMode ? null : selectedSquare;

  return {
    tree, nodes: tree.nodes, rootNode, currentNode, currentId, currentFen, currentPly: currentNode.ply,
    rootFullmove, rootTurn, currentMoveLabel, currentHalfmove,
    rootIsStart, position: boardPosition, turn, lastMove: boardLastMove, boardSelected, boardLegalMoves,
    pathUcis, movePathFromStart: rootIsStart ? pathUcis : [], gameStatus, statusLabel,
    mainline, mainlineIds, isOnMainline, canBack: currentNode.parentId !== null, canForward: currentNode.children.length > 0,
    selectedSquare: boardSelected, legalMoves: boardLegalMoves, pendingPromotion,
    handleSquareClick, handleDrop, completePromotion, cancelPromotion, playUci,
    navigate, goBack, goForward, goToMainline, deleteNode, promoteNode, setComment, setAnnotation,
    resetStudy, loadFen, loadPgnTree, buildPgnPayload,
    // editor
    editMode, editFen, editBoard, editTurn, setEditTurn: changeEditTurn, editCastling, setEditCastling: changeEditCastling,
    editEp, setEditEp: changeEditEp, editHalf, setEditHalf: changeEditHalf, editFull, setEditFull: changeEditFull,
    palette, setPalette, editErrors, editWarnings, editValidated, editBusy,
    enterEditMode, cancelEdit, applyEditPosition, editSelectSquare, editDrop, clearEditBoard, editSetStarting,
  };
}
