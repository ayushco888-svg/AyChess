import type { Piece } from '../types/chess';
import { pieceUrl, useAppSettings } from '../utils/appSettings';

export function ChessPiece({ piece }: { piece: Piece }) {
  const { pieceSet } = useAppSettings();
  return (
    <img
      className={`piece-svg ${piece.color}`}
      src={pieceUrl(pieceSet, piece.color, piece.type)}
      alt={`${piece.color} ${piece.type}`}
      draggable={false}
    />
  );
}
