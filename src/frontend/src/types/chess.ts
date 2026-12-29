export type PieceColor = 'white' | 'black';
export type PieceType = 'pawn' | 'knight' | 'bishop' | 'rook' | 'queen' | 'king';

export interface Piece {
  type: PieceType;
  color: PieceColor;
}

export type Square = string; // e.g., 'e4', 'a1'

export interface Position {
  [square: string]: Piece | null;
}

export interface Move {
  from: Square;
  to: Square;
  promotion?: PieceType;
  san?: string; // Standard Algebraic Notation
}

export interface GameState {
  position: Position;
  turn: PieceColor;
  moveHistory: Move[];
  selectedSquare: Square | null;
  legalMoves: Square[];
  lastMove: Move | null;
  isGameOver: boolean;
  result: string | null; // '1-0', '0-1', '1/2-1/2', or null
}

export interface EngineLine {
  depth: number;
  scoreCp: number | null;
  scoreMate: number | null;
  pv: string[]; // UCI moves
  multipv: number;
}

export interface AnalysisResult {
  fen: string;
  bestMove: string | null;
  bestMoveSan: string | null;
  evaluationCp: number | null;
  evaluationMate: number | null;
  principalVariation: string[];
  depth: number;
  timeMs: number;
  nodes: number;
  allLines: EngineLine[];
  sideToMove: 'white' | 'black';
  evaluationForSide: number | null;
  expectedPoints: number | null;
}

export const INITIAL_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

export const PIECE_IMAGE_MAP: Record<string, string> = {
  'white-king': '/pieces/wK.svg',
  'white-queen': '/pieces/wQ.svg',
  'white-rook': '/pieces/wR.svg',
  'white-bishop': '/pieces/wB.svg',
  'white-knight': '/pieces/wN.svg',
  'white-pawn': '/pieces/wP.svg',
  'black-king': '/pieces/bK.svg',
  'black-queen': '/pieces/bQ.svg',
  'black-rook': '/pieces/bR.svg',
  'black-bishop': '/pieces/bB.svg',
  'black-knight': '/pieces/bN.svg',
  'black-pawn': '/pieces/bP.svg',
};

export function squareToCoords(square: Square): { file: number; rank: number } {
  const file = square.charCodeAt(0) - 97; // 'a' = 0
  const rank = 8 - parseInt(square[1]); // '1' = 7, '8' = 0
  return { file, rank };
}

export function coordsToSquare(file: number, rank: number): Square {
  return String.fromCharCode(97 + file) + (8 - rank);
}

export function isValidSquare(square: string): boolean {
  return /^[a-h][1-8]$/.test(square);
}

export function getOppositeColor(color: PieceColor): PieceColor {
  return color === 'white' ? 'black' : 'white';
}

export function getPieceImageKey(piece: Piece | null): string | null {
  return piece ? `${piece.color}-${piece.type}` : null;
}
