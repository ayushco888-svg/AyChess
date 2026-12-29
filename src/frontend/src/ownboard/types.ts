import type { PieceColor, PieceType } from '../types/chess';

export const OWN_START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

export type Perspective = 'side' | 'white' | 'black';

export const PERSPECTIVE_LABELS: Record<Perspective, string> = {
  side: 'the side to move',
  white: 'White',
  black: 'Black',
};

export const PERSPECTIVE_OPTIONS: { value: Perspective; label: string }[] = [
  { value: 'white', label: 'White' },
  { value: 'black', label: 'Black' },
  { value: 'side', label: 'Both' },
];

export type Annotation = '' | '!!' | '!' | '!?' | '?!' | '?' | '??';

export const ANNOTATIONS: Annotation[] = ['!!', '!', '!?', '?!', '?', '??'];

export const ANNOTATION_TO_NAG: Record<Exclude<Annotation, ''>, number> = {
  '!': 1,
  '?': 2,
  '!!': 3,
  '??': 4,
  '!?': 5,
  '?!': 6,
};

export const NAG_TO_ANNOTATION: Record<string, Annotation> = {
  '1': '!',
  '2': '?',
  '3': '!!',
  '4': '??',
  '5': '!?',
  '6': '?!',
};

export interface OwnNode {
  id: string;
  parentId: string | null;
  san: string;
  uci: string;
  fen: string;
  ply: number;
  children: string[];
  comment: string;
  annotation: Annotation;
}

export interface OwnTree {
  rootId: string;
  nodes: Record<string, OwnNode>;
  headers: Record<string, string>;
}

export interface OwnBookMove {
  uci: string;
  san: string;
  count: number;
  eco: string;
  name: string;
}

export interface OpeningRecognition {
  available: boolean;
  recognised: boolean;
  eco: string | null;
  name: string | null;
  matchedPly: number | null;
  bookMoves: OwnBookMove[];
  entries?: number;
  error?: string;
}

export interface ExplorerOpening {
  eco?: string;
  name?: string;
}

export interface ExplorerMove {
  uci: string;
  san: string;
  white: number;
  draws: number;
  black: number;
  total: number;
  averageRating: number | null;
  opening: ExplorerOpening | null;
}

export interface ExplorerResponse {
  available: boolean;
  source: 'masters' | 'lichess' | string;
  fen: string;
  opening: ExplorerOpening | null;
  white: number;
  draws: number;
  black: number;
  total: number;
  averageRating: number | null;
  moves: ExplorerMove[];
  cached: boolean;
  error?: string;
  errorKind?: string;
  errorStatus?: number | null;
}

export interface ExplorerFilters {
  moves: number;
  since: number | null;
  until: number | null;
  ratings: number[];
  speeds: string[];
}

export interface OwnEngineLine {
  multipv: number;
  depth: number;
  seldepth: number | null;
  nodes: number | null;
  score_cp: number | null;
  score_mate: number | null;
  pv: string[];
  pv_san: string[];
}

export interface OwnEngineResponse {
  fen: string;
  best_move: string | null;
  best_move_san: string | null;
  evaluation_cp: number | null;
  evaluation_mate: number | null;
  principal_variation: string[];
  depth: number;
  time_ms: number;
  nodes: number;
  side_to_move: PieceColor;
  multipv: number;
  lines: OwnEngineLine[];
  bestLines?: { uci: string; cp: number | null; mate: number | null }[];
  threat?: { uci: string; san: string | null; cp: number | null; mate: number | null } | null;
}

export interface PgnNode {
  san: string;
  uci: string;
  fen: string;
  comment: string;
  nags: string[];
  children: PgnNode[];
}

export interface PgnParseResponse {
  headers: Record<string, string>;
  root: { fen: string; children: PgnNode[] };
  warnings: string[];
}

export interface ValidateFenResponse {
  valid: boolean;
  errors: string[];
  warnings: string[];
  fen: string | null;
  sideToMove?: PieceColor;
  isCheck?: boolean;
  isCheckmate?: boolean;
  isStalemate?: boolean;
  isInsufficientMaterial?: boolean;
}

export interface PalettePiece {
  color: PieceColor;
  type: PieceType;
}

export type PaletteSelection = PalettePiece | 'erase';

export const PIECE_ORDER: PieceType[] = ['king', 'queen', 'rook', 'bishop', 'knight', 'pawn'];

/** Move number and prefix ("12." / "12…") for a node, starting from the root FEN. */
export function moveLabel(ply: number, startFullmove: number, startTurn: PieceColor): { number: number; isWhite: boolean; prefix: string } {
  const fullmove = Math.max(1, Math.floor(Number.isFinite(startFullmove) ? startFullmove : 1));
  const isWhite = startTurn === 'white' ? ply % 2 === 1 : ply % 2 === 0;
  const number = startTurn === 'white'
    ? fullmove + Math.floor((ply - 1) / 2)
    : fullmove + Math.floor(ply / 2);
  return { number, isWhite, prefix: `${number}${isWhite ? '.' : '…'}` };
}

export const PIECE_CODES: Record<PieceType, string> = {
  king: 'K',
  queen: 'Q',
  rook: 'R',
  bishop: 'B',
  knight: 'N',
  pawn: 'P',
};
