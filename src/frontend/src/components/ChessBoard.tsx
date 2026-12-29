import { useEffect, useMemo, useRef, useState } from 'react';
import type { Square as SquareType, Position } from '../types/chess';
import type { DragEvent } from 'react';
import { Square } from './Square';
import { useAppSettings } from '../utils/appSettings';

export interface BoardArrow {
  from: SquareType;
  to: SquareType;
  color: 'green1' | 'green2' | 'green3' | 'red';
}

// Simple solid arrow colours: green for best moves, red for the threat.
const ARROW_COLORS: Record<BoardArrow['color'], string> = {
  green1: '#0a5423',
  green2: '#1f8a3c',
  green3: '#46b85a',
  red: '#e53935',
};

// Arrow geometry is drawn on an 800x800 grid (one square = 100 units).
const ARROW_UNIT = 100;
const ARROW_START_OFFSET = 16;
const ARROW_TIP_OFFSET = 4;
const ARROW_HEAD_LENGTH = 56;
const ARROW_HEAD_HALF_WIDTH = 44;
const ARROW_SHAFT_WIDTH = 24;

type ArrowShape = {
  shaft: [number, number][];
  head: [number, number][];
  color: string;
};

interface ChessBoardProps {
  position: Position;
  selectedSquare: SquareType | null;
  legalMoves: SquareType[];
  lastMove: { from: SquareType; to: SquareType } | null;
  onSquareClick: (square: SquareType) => void;
  orientation: 'white' | 'black';
  showCoordinates?: boolean;
  canDrag?: boolean;
  onMoveDrop?: (from: SquareType, to: SquareType) => void;
  arrows?: BoardArrow[];
}

const FILES = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'];
const RANKS = ['8', '7', '6', '5', '4', '3', '2', '1'];

export function ChessBoard({
  position,
  selectedSquare,
  legalMoves,
  lastMove,
  onSquareClick,
  orientation = 'white',
  showCoordinates = true,
  canDrag = false,
  onMoveDrop,
  arrows,
}: ChessBoardProps) {
  const [draggedSquare, setDraggedSquare] = useState<SquareType | null>(null);
  const arrowCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const { showLegalMoves, showLastMove } = useAppSettings();
  const squares = useMemo(() => {
    const result: SquareType[] = [];
    const files = orientation === 'white' ? FILES : [...FILES].reverse();
    const ranks = orientation === 'white' ? RANKS : [...RANKS].reverse();

    for (const rank of ranks) {
      for (const file of files) {
        result.push(`${file}${rank}` as SquareType);
      }
    }
    return result;
  }, [orientation]);

  const isLastMoveFrom = (square: SquareType) => lastMove?.from === square;
  const isLastMoveTo = (square: SquareType) => lastMove?.to === square;

  const center = (square: string): [number, number] => {
    const file = square.charCodeAt(0) - 97;
    const rank = parseInt(square[1], 10) - 1;
    const x = orientation === 'white' ? file + 0.5 : 8 - file - 0.5;
    const y = orientation === 'white' ? 8 - rank - 0.5 : rank + 0.5;
    return [x * ARROW_UNIT, y * ARROW_UNIT];
  };

  const arrowShapes = useMemo<ArrowShape[]>(() => {
    if (!arrows || arrows.length === 0) return [];
    return arrows.map((arrow) => {
      const [fx, fy] = center(arrow.from);
      const [tx, ty] = center(arrow.to);
      const dx = tx - fx;
      const dy = ty - fy;
      const absX = Math.round(Math.abs(dx) / ARROW_UNIT);
      const absY = Math.round(Math.abs(dy) / ARROW_UNIT);
      const isKnight = (absX === 1 && absY === 2) || (absX === 2 && absY === 1);
      // Knight arrows bend like the knight move: first the long leg, then the short leg.
      let points: [number, number][];
      if (isKnight) {
        const bend: [number, number] = absY === 2 ? [fx, ty] : [tx, fy];
        const firstDx = bend[0] - fx;
        const firstDy = bend[1] - fy;
        const firstLength = Math.hypot(firstDx, firstDy) || 1;
        const lastDx = tx - bend[0];
        const lastDy = ty - bend[1];
        const lastLength = Math.hypot(lastDx, lastDy) || 1;
        points = [
          [fx + (firstDx / firstLength) * ARROW_START_OFFSET, fy + (firstDy / firstLength) * ARROW_START_OFFSET],
          bend,
          [tx - (lastDx / lastLength) * ARROW_TIP_OFFSET, ty - (lastDy / lastLength) * ARROW_TIP_OFFSET],
        ];
      } else {
        const length = Math.hypot(dx, dy) || 1;
        const ux = dx / length;
        const uy = dy / length;
        points = [
          [fx + ux * ARROW_START_OFFSET, fy + uy * ARROW_START_OFFSET],
          [tx - ux * ARROW_TIP_OFFSET, ty - uy * ARROW_TIP_OFFSET],
        ];
      }
      const tip = points[points.length - 1];
      const prev = points[points.length - 2];
      const lastDx = tip[0] - prev[0];
      const lastDy = tip[1] - prev[1];
      const lastLength = Math.hypot(lastDx, lastDy) || 1;
      const ux = lastDx / lastLength;
      const uy = lastDy / lastLength;
      const baseX = tip[0] - ux * ARROW_HEAD_LENGTH;
      const baseY = tip[1] - uy * ARROW_HEAD_LENGTH;
      const left: [number, number] = [baseX - uy * ARROW_HEAD_HALF_WIDTH, baseY + ux * ARROW_HEAD_HALF_WIDTH];
      const right: [number, number] = [baseX + uy * ARROW_HEAD_HALF_WIDTH, baseY - ux * ARROW_HEAD_HALF_WIDTH];
      // The shaft ends at the middle of the arrow head base.
      const shaft = [...points.slice(0, -1), [baseX, baseY] as [number, number]];
      return { shaft, head: [tip, left, right], color: ARROW_COLORS[arrow.color] };
    });
  }, [arrows, orientation]);

  // Draw arrows on a canvas sized to the real device pixels, so the lines stay
  // clean and sharp at every board size and display scale.
  useEffect(() => {
    const canvas = arrowCanvasRef.current;
    if (!canvas) return;
    let frame = 0;
    const draw = () => {
      frame = 0;
      const rect = canvas.getBoundingClientRect();
      const width = Math.round(rect.width);
      const height = Math.round(rect.height);
      if (!width || !height) return;
      const dpr = window.devicePixelRatio || 1;
      const pixelWidth = Math.round(width * dpr);
      const pixelHeight = Math.round(height * dpr);
      if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
        canvas.width = pixelWidth;
        canvas.height = pixelHeight;
      }
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, pixelWidth, pixelHeight);
      if (arrowShapes.length === 0) return;
      ctx.setTransform(pixelWidth / (ARROW_UNIT * 8), 0, 0, pixelHeight / (ARROW_UNIT * 8), 0, 0);
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      const trace = (points: [number, number][], close = false) => {
        ctx.beginPath();
        points.forEach(([x, y], index) => {
          if (index === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        if (close) ctx.closePath();
      };
      // Solid fill, full opacity, no outline.
      ctx.globalAlpha = 1;
      for (const shape of arrowShapes) {
        ctx.strokeStyle = shape.color;
        ctx.fillStyle = shape.color;
        ctx.lineWidth = ARROW_SHAFT_WIDTH;
        trace(shape.shaft);
        ctx.stroke();
        trace(shape.head, true);
        ctx.fill();
      }
    };
    const schedule = () => {
      if (frame) return;
      frame = window.requestAnimationFrame(draw);
    };
    schedule();
    const observer = new ResizeObserver(schedule);
    observer.observe(canvas);
    window.addEventListener('resize', schedule);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', schedule);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [arrowShapes]);

  return (
    <div className="board-container">
      <div className="chess-board">
        {squares.map((square) => {
          const piece = position[square] || null;
          const isSelected = selectedSquare === square;
          const isLegal = showLegalMoves && legalMoves.includes(square);
          const isLast = showLastMove && (isLastMoveFrom(square) || isLastMoveTo(square));

          return (
            <Square
              key={square}
              square={square}
              piece={piece}
              isSelected={isSelected}
              isLegalMove={isLegal}
              isLastMove={isLast}
              coordinateFile={showCoordinates && square[1] === (orientation === 'white' ? '1' : '8') ? square[0] : null}
              coordinateRank={showCoordinates && square[0] === (orientation === 'white' ? 'h' : 'a') ? square[1] : null}
              onClick={() => onSquareClick(square)}
              draggable={Boolean(canDrag && piece)}
              isDragging={draggedSquare === square}
              onDragStart={(event: DragEvent<HTMLDivElement>) => {
                if (!canDrag || !piece) { event.preventDefault(); return; }
                setDraggedSquare(square);
                event.dataTransfer.effectAllowed = 'move';
                event.dataTransfer.setData('text/plain', square);
              }}
              onDragEnd={() => setDraggedSquare(null)}
              onDragOver={(event: DragEvent<HTMLDivElement>) => { if (canDrag && draggedSquare) event.preventDefault(); }}
              onDrop={(event: DragEvent<HTMLDivElement>) => {
                event.preventDefault();
                const from = (event.dataTransfer.getData('text/plain') || draggedSquare) as SquareType | null;
                if (canDrag && from && from !== square) onMoveDrop?.(from, square);
                setDraggedSquare(null);
              }}
            />
          );
        })}
      </div>
      <canvas ref={arrowCanvasRef} className="board-arrows" aria-hidden="true" />
    </div>
  );
}
