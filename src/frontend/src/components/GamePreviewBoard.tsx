import { useEffect, useMemo, useState } from 'react';
import { Chess } from 'chess.js';
import { ChessBoard } from './ChessBoard';
import type { PieceColor, PieceType, Position, Square } from '../types/chess';
import { playPreviewSanIfAny, prepareGameAudio } from '../utils/gameAudio';
import { onArrowKey } from '../utils/boardKeys';
import { useAppSettings } from '../utils/appSettings';
import { AVATAR_SRC, type AvatarKind } from '../utils/avatars';

export type GamePreviewItem = {
  fen: string;
  san: string;
  uci?: string | null;
  ply: number;
};

export type GamePreviewPlayer = {
  name: string;
  color: PieceColor;
  kind?: AvatarKind;
  avatar?: string | null;
};

const typeMap: Record<string, PieceType> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' };

function fenToPosition(fen: string): Position {
  const position: Position = {};
  try {
    const chess = new Chess();
    chess.load(fen);
    chess.board().forEach((rank, row) => rank.forEach((piece, col) => {
      if (piece) position[`${String.fromCharCode(97 + col)}${8 - row}` as Square] = {
        type: typeMap[piece.type],
        color: piece.color === 'w' ? 'white' : 'black',
      };
    }));
  } catch { /* an unreadable FEN shows an empty board */ }
  return position;
}

// Read-only preview board for the Game Analysis page. It shows the analysed
// game and steps through it with the same move sounds as the game preview.
// Player strips above (black) and below (white) match the Search Account game
// preview page, including avatars and names.
export function GamePreviewBoard({ items, orientation, players }: { items: GamePreviewItem[]; orientation: PieceColor; players?: { white: GamePreviewPlayer; black: GamePreviewPlayer } }) {
  const { showCoordinates } = useAppSettings();
  const lastIndex = Math.max(0, items.length - 1);
  const itemsKey = `${items.length}-${items[0]?.fen ?? ''}-${items[lastIndex]?.fen ?? ''}`;
  const [index, setIndex] = useState(lastIndex);
  useEffect(() => { setIndex(Math.max(0, items.length - 1)); }, [itemsKey]);
  const safeIndex = Math.min(index, lastIndex);
  const current = items[safeIndex];
  const position = useMemo(() => fenToPosition(current?.fen || ''), [current?.fen]);
  const lastMove = current?.uci && current.uci.length >= 4
    ? { from: current.uci.slice(0, 2) as Square, to: current.uci.slice(2, 4) as Square }
    : null;
  const goTo = (target: number) => {
    const next = Math.max(0, Math.min(lastIndex, target));
    if (next === safeIndex) return;
    prepareGameAudio();
    playPreviewSanIfAny(next > 0 ? items[next]?.san || '' : '');
    setIndex(next);
  };
  useEffect(() => onArrowKey(direction => goTo(safeIndex + direction)), [safeIndex, itemsKey, lastIndex]);

  const renderAvatar = (color: PieceColor) => {
    const player = players?.[color];
    if (player?.kind === 'account') {
      return player.avatar
        ? <img src={player.avatar} alt="" referrerPolicy="no-referrer" />
        : <span aria-hidden="true">{color === 'white' ? '♔' : '♚'}</span>;
    }
    if (player?.kind) return <img src={AVATAR_SRC[player.kind]} alt="" />;
    return <span aria-hidden="true">{color === 'black' ? '♜' : '♖'}</span>;
  };

  return <>
    <div className="account-players-strip">
      <div className="account-player-block account-player-white">
        <span className={`account-player-icon ${players?.white?.kind ? 'account-player-avatar' : ''}`}>
          {renderAvatar('white')}
        </span>
        <span className="account-player-text">
          <strong>{players?.white?.name || 'White'}</strong>
          <span>White</span>
        </span>
      </div>
      <span className="account-players-vs">vs</span>
      <div className="account-player-block account-player-black">
        <span className="account-player-text">
          <strong>{players?.black?.name || 'Black'}</strong>
          <span>Black</span>
        </span>
        <span className={`account-player-icon ${players?.black?.kind ? 'account-player-avatar' : ''}`}>
          {renderAvatar('black')}
        </span>
      </div>
    </div>
    <div className="account-game-board">
      <ChessBoard
        position={position}
        selectedSquare={null}
        legalMoves={[]}
        lastMove={lastMove}
        onSquareClick={() => undefined}
        canDrag={false}
        orientation={orientation}
        showCoordinates={showCoordinates}
      />
    </div>
    <div className="account-preview-controls">
      <button type="button" onClick={() => goTo(0)} disabled={safeIndex === 0} title="Starting position" aria-label="Starting position">⏮</button>
      <button type="button" onClick={() => goTo(safeIndex - 1)} disabled={safeIndex === 0}>← Previous</button>
      <span className="account-preview-ply">{safeIndex === 0 || !current ? 'Starting position' : `${Math.ceil(current.ply / 2)}${current.ply % 2 === 1 ? '.' : '…'} ${current.san}`} · move {safeIndex} / {lastIndex}</span>
      <button type="button" onClick={() => goTo(safeIndex + 1)} disabled={safeIndex >= lastIndex}>Next →</button>
      <button type="button" onClick={() => goTo(lastIndex)} disabled={safeIndex >= lastIndex} title="Final position" aria-label="Final position">⏭</button>
    </div>
  </>;

}