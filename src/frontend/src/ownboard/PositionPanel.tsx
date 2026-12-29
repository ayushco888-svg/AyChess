import { useMemo, useState } from 'react';
import { PIECE_ORDER, type PaletteSelection } from './types';
import type { CastlingRights } from './useOwnBoard';
import type { PieceColor, PieceType, Position } from '../types/chess';
import { pieceUrl, useAppSettings } from '../utils/appSettings';

export interface PositionPanelProps {
  editMode: boolean;
  currentFen: string;
  editFen: string;
  editBoard: Position;
  position: Position;
  editTurn: PieceColor;
  setEditTurn: (color: PieceColor) => void;
  editCastling: CastlingRights;
  setEditCastling: (castling: CastlingRights) => void;
  editEp: string;
  setEditEp: (square: string) => void;
  editHalf: number;
  setEditHalf: (value: number) => void;
  editFull: number;
  setEditFull: (value: number) => void;
  palette: PaletteSelection;
  setPalette: (palette: PaletteSelection) => void;
  editErrors: string[];
  editWarnings: string[];
  editValidated: boolean;
  editBusy: boolean;
  enterEditMode: () => void;
  cancelEdit: () => void;
  applyEditPosition: () => Promise<boolean>;
  clearEditBoard: () => void;
  editSetStarting: () => void;
  loadFen: (fen: string) => Promise<{ ok: boolean; errors: string[] }>;
}

const PIECE_VALUES: Record<PieceType, number> = {
  pawn: 1, knight: 3, bishop: 3, rook: 5, queen: 9, king: 0,
};

const CASTLING_OPTIONS: { key: keyof CastlingRights; label: string; hint: string }[] = [
  { key: 'K', label: 'White O-O', hint: 'White can still castle on the king side' },
  { key: 'Q', label: 'White O-O-O', hint: 'White can still castle on the queen side' },
  { key: 'k', label: 'Black O-O', hint: 'Black can still castle on the king side' },
  { key: 'q', label: 'Black O-O-O', hint: 'Black can still castle on the queen side' },
];

const EP_SQUARES = [
  '-',
  ...['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'].flatMap(file => [`${file}3`, `${file}6`]),
];

function pieceImage(set: Parameters<typeof pieceUrl>[0], color: PieceColor, type: PieceType) {
  return pieceUrl(set, color, type);
}

function materialFor(board: Position) {
  const counts: Record<PieceColor, Record<PieceType, number>> = {
    white: { king: 0, queen: 0, rook: 0, bishop: 0, knight: 0, pawn: 0 },
    black: { king: 0, queen: 0, rook: 0, bishop: 0, knight: 0, pawn: 0 },
  };
  Object.values(board).forEach((piece) => {
    if (piece) counts[piece.color][piece.type] += 1;
  });
  const points = (color: PieceColor) => PIECE_ORDER.reduce((sum, type) => sum + counts[color][type] * PIECE_VALUES[type], 0);
  return { counts, white: points('white'), black: points('black') };
}

export function PositionPanel({
  editMode, currentFen, editFen, editBoard, position,
  editTurn, setEditTurn, editCastling, setEditCastling, editEp, setEditEp,
  editHalf, setEditHalf, editFull, setEditFull, palette, setPalette,
  editErrors, editWarnings, editValidated, editBusy,
  enterEditMode, cancelEdit, applyEditPosition, clearEditBoard, editSetStarting, loadFen,
}: PositionPanelProps) {
  const { pieceSet } = useAppSettings();
  const [fenInput, setFenInput] = useState('');
  const [fenErrors, setFenErrors] = useState<string[]>([]);
  const [fenBusy, setFenBusy] = useState(false);
  const [fenNotice, setFenNotice] = useState<string | null>(null);
  const [copyLabel, setCopyLabel] = useState('Copy code');

  const displayedFen = editMode ? editFen : currentFen;
  const materialBoard = editMode ? editBoard : position;
  const material = useMemo(() => materialFor(materialBoard), [materialBoard]);

  const copyFen = async () => {
    try {
      await navigator.clipboard.writeText(displayedFen);
      setCopyLabel('Copied');
    } catch {
      setCopyLabel('Copy failed');
    }
    window.setTimeout(() => setCopyLabel('Copy code'), 1500);
  };

  const handleLoadFen = async () => {
    if (!fenInput.trim()) {
      setFenErrors(['Paste a position code first.']);
      setFenNotice(null);
      return;
    }
    setFenBusy(true);
    setFenNotice(null);
    const result = await loadFen(fenInput);
    setFenBusy(false);
    if (result.ok) {
      setFenErrors([]);
      setFenInput('');
      setFenNotice('Position loaded. Your old moves were cleared.');
    } else {
      setFenErrors(result.errors);
    }
  };

  const toggleCastling = (key: keyof CastlingRights) => {
    setEditCastling({ ...editCastling, [key]: !editCastling[key] });
  };

  const paletteActive = (color: PieceColor, type: PieceType) =>
    palette !== 'erase' && palette.color === color && palette.type === type;

  return (
    <div className="ob-position">
      <div className="ob-seg" role="group" aria-label="Board mode">
        <button
          type="button"
          className={!editMode ? 'active' : ''}
          aria-pressed={!editMode}
          onClick={() => { if (editMode) cancelEdit(); }}
        >Play</button>
        <button
          type="button"
          className={editMode ? 'active' : ''}
          aria-pressed={editMode}
          onClick={() => { if (!editMode) enterEditMode(); }}
        >Edit position</button>
      </div>

      {editMode && (
        <div className="ob-edit-note" role="status">
          <strong>Edit mode</strong>
          <span>Pick a piece under Pieces to place, then click a square to put it there. Drag a piece to move it. Use Remove piece to take a piece off the board. Playing is paused until you press Apply or Cancel.</span>
        </div>
      )}

      <section className="ob-section">
        <div className="ob-section-title">
          <span title="FEN is a short text that describes the board.">{editMode ? 'YOUR POSITION CODE (FEN)' : 'CURRENT POSITION CODE (FEN)'}</span>
          <button type="button" className="ob-mini-btn" onClick={copyFen}>{copyLabel}</button>
        </div>
        <code className="ob-fen-box">{displayedFen}</code>
        {!editMode && (
          <>
            <textarea
              className="ob-textarea"
              value={fenInput}
              onChange={event => { setFenInput(event.target.value); setFenErrors([]); setFenNotice(null); }}
              placeholder="Paste a position code (FEN) to load it as a new start…"
              rows={2}
              spellCheck={false}
              aria-label="FEN to load"
            />
            <div className="ob-btn-row">
              <button type="button" className="ob-btn secondary" onClick={handleLoadFen} disabled={fenBusy || !fenInput.trim()}>
                {fenBusy ? 'Checking…' : 'Load position'}
              </button>
            </div>
            {fenErrors.length > 0 && (
              <ul className="ob-error-box" role="alert">
                {fenErrors.map(error => <li key={error}>{error}</li>)}
              </ul>
            )}
            {fenNotice && <p className="ob-success-note" role="status">{fenNotice}</p>}
          </>
        )}
      </section>

      {editMode && (
        <section className="ob-section">
          <div className="ob-section-title"><span>PIECES TO PLACE</span><small>Pick one, then click the board</small></div>
          {(['white', 'black'] as PieceColor[]).map(color => (
            <div className="ob-palette-group" key={color}>
              <span className="ob-palette-label">{color === 'white' ? 'White pieces' : 'Black pieces'}</span>
              <div className="ob-palette-grid">
                {PIECE_ORDER.map(type => (
                  <button
                    key={type}
                    type="button"
                    className={`ob-pal-btn ${paletteActive(color, type) ? 'active' : ''}`}
                    aria-pressed={paletteActive(color, type)}
                    aria-label={`Place ${color} ${type}`}
                    title={`Place ${color} ${type}`}
                    onClick={() => setPalette({ color, type })}
                  >
                    <img src={pieceImage(pieceSet, color, type)} alt="" draggable={false} />
                  </button>
                ))}
              </div>
            </div>
          ))}
          <button
            type="button"
            className={`ob-erase-btn ${palette === 'erase' ? 'active' : ''}`}
            aria-pressed={palette === 'erase'}
            onClick={() => setPalette('erase')}
            title="Click squares on the board to remove pieces"
          >
            <span aria-hidden="true">⌫</span> Remove piece
          </button>
        </section>
      )}

      <section className="ob-section">
        <div className="ob-section-title"><span>PIECES ON THE BOARD</span><small>{material.white === material.black ? 'Even' : `${material.white > material.black ? 'White' : 'Black'} leads by ${Math.abs(material.white - material.black)} ${Math.abs(material.white - material.black) === 1 ? 'point' : 'points'}`}</small></div>
        {(['white', 'black'] as PieceColor[]).map(color => (
          <div className="ob-material-row" key={color}>
            <span className="ob-mat-side"><i className={`ob-turn-dot ${color}`} aria-hidden="true" />{color === 'white' ? 'White' : 'Black'}<b>{material[color]}</b></span>
            <span className="ob-mat-pieces">
              {PIECE_ORDER.filter(type => material.counts[color][type] > 0).map(type => (
                <span className="ob-mat-piece" key={type} title={`${material.counts[color][type]} ${type}${material.counts[color][type] > 1 ? 's' : ''}`}>
                  <img src={pieceImage(pieceSet, color, type)} alt="" draggable={false} />
                  <b>{material.counts[color][type]}</b>
                </span>
              ))}
            </span>
          </div>
        ))}
      </section>

      {editMode && (
        <>
          <section className="ob-section">
            <div className="ob-section-title"><span>POSITION SETTINGS</span></div>
            <div className="ob-edit-field">
              <span className="ob-edit-label">Whose turn is it?</span>
              <div className="ob-seg two" role="group" aria-label="Whose turn is it?">
                <button type="button" className={editTurn === 'white' ? 'active' : ''} aria-pressed={editTurn === 'white'} onClick={() => setEditTurn('white')}>White</button>
                <button type="button" className={editTurn === 'black' ? 'active' : ''} aria-pressed={editTurn === 'black'} onClick={() => setEditTurn('black')}>Black</button>
              </div>
            </div>

            <div className="ob-edit-field">
              <span className="ob-edit-label" title="Tick a box if that side can still castle.">Who can still castle?</span>
              <div className="ob-castle-grid">
                {CASTLING_OPTIONS.map(option => (
                  <label className="ob-check" key={option.key} title={option.hint}>
                    <input
                      type="checkbox"
                      checked={editCastling[option.key]}
                      onChange={() => toggleCastling(option.key)}
                    />
                    <span>{option.label}</span>
                  </label>
                ))}
              </div>
            </div>

            <div className="ob-edit-grid">
              <label className="ob-field">
                <span title="The square a pawn can capture on in passing, or '-' if none.">En passant square</span>
                <select value={editEp} onChange={event => setEditEp(event.target.value)}>
                  {EP_SQUARES.map(square => <option key={square} value={square}>{square}</option>)}
                </select>
              </label>
              <label className="ob-field">
                <span title="How many moves have passed since the last capture or pawn move. Used for the 50-move rule.">Moves since capture</span>
                <input
                  type="number" min={0} max={999} step={1} value={editHalf}
                  onChange={event => setEditHalf(Math.max(0, Math.min(999, Math.floor(Number(event.target.value) || 0))))}
                />
              </label>
              <label className="ob-field">
                <span title="The move number shown in the move list.">Move number</span>
                <input
                  type="number" min={1} max={999} step={1} value={editFull}
                  onChange={event => setEditFull(Math.max(1, Math.min(999, Math.floor(Number(event.target.value) || 1))))}
                />
              </label>
            </div>
          </section>

          {editValidated && editErrors.length > 0 && (
            <ul className="ob-error-box" role="alert">
              {editErrors.map(error => <li key={error}>{error}</li>)}
            </ul>
          )}
          {editValidated && editWarnings.length > 0 && (
            <ul className="ob-warn-box">
              {editWarnings.map(warning => <li key={warning}>{warning}</li>)}
            </ul>
          )}

          <div className="ob-edit-actions">
            <button
              type="button"
              className="ob-btn primary"
              onClick={() => { void applyEditPosition(); }}
              disabled={editBusy}
            >{editBusy ? 'Checking…' : 'Apply and analyse'}</button>
            <div className="ob-btn-row three">
              <button type="button" className="ob-btn" onClick={clearEditBoard}>Clear board</button>
              <button type="button" className="ob-btn" onClick={editSetStarting}>Starting position</button>
              <button type="button" className="ob-btn" onClick={cancelEdit}>Cancel</button>
            </div>
          </div>
          <p className="ob-engine-footnote">Apply starts a new board from this position. AyChess checks the position before it loads it.</p>
        </>
      )}

      {!editMode && (
        <p className="ob-engine-footnote">
          Use Edit position to move pieces by hand. In Play mode you can move both sides. The computer will not reply by itself.
        </p>
      )}
    </div>
  );
}
