import type { Square as SquareType, Piece } from '../types/chess';
import type { DragEvent } from 'react';
import { ChessPiece } from './ChessPiece';

interface SquareProps {
  square: SquareType;
  piece: Piece | null;
  isSelected: boolean;
  isLegalMove: boolean;
  isLastMove: boolean;
  coordinateFile?: string | null;
  coordinateRank?: string | null;
  onClick: () => void;
  isDragging?: boolean;
  draggable?: boolean;
  onDragStart?: (event: DragEvent<HTMLDivElement>) => void;
  onDragEnd?: () => void;
  onDragOver?: (event: DragEvent<HTMLDivElement>) => void;
  onDrop?: (event: DragEvent<HTMLDivElement>) => void;
}

export function Square({
  square,
  piece,
  isSelected,
  isLegalMove,
  isLastMove,
  coordinateFile,
  coordinateRank,
  onClick,
  isDragging = false,
  draggable = false,
  onDragStart,
  onDragEnd,
  onDragOver,
  onDrop,
}: SquareProps) {
  const file = square.charCodeAt(0) - 97;
  const rank = 8 - parseInt(square[1]);
  const isLight = (file + rank) % 2 === 0;

  return (
    <div
      className={`square ${isLight ? 'light' : 'dark'} ${isSelected ? 'selected' : ''} ${isLegalMove ? 'legal-move' : ''} ${isLastMove ? 'last-move' : ''} ${isDragging ? 'dragging' : ''}`}
      onClick={onClick}
      draggable={draggable}
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      onDragOver={onDragOver}
      onDrop={onDrop}
      data-square={square}
    >
      {piece && <ChessPiece piece={piece} />}
      {coordinateRank && <span className="square-coordinate rank-coordinate">{coordinateRank}</span>}
      {coordinateFile && <span className="square-coordinate file-coordinate">{coordinateFile}</span>}
    </div>
  );
}
