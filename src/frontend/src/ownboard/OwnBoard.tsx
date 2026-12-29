import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ChessBoard, type BoardArrow } from '../components/ChessBoard';
import { ownboardApi } from './api';
import { EnginePanel } from './EnginePanel';
import { EvalBar } from './EvalBar';
import { ExplorerPanel } from './ExplorerPanel';
import { MoveTree } from './MoveTree';
import { PositionPanel } from './PositionPanel';
import { useOpeningRecognition } from './useOpeningRecognition';
import { useOwnBoard } from './useOwnBoard';
import { useOwnBoardEngine } from './useOwnBoardEngine';
import { PERSPECTIVE_OPTIONS, type Perspective, type PgnNode } from './types';
import { pieceUrl, useAppSettings } from '../utils/appSettings';
import type { PieceColor, PieceType } from '../types/chess';

export interface OwnBoardProps {
  orientation: PieceColor;
  onFlip: () => void;
  showCoordinates: boolean;
}

type RightTab = 'explorer' | 'engine' | 'position';

const RIGHT_TABS: { id: RightTab; label: string }[] = [
  { id: 'explorer', label: 'Explorer' },
  { id: 'engine', label: 'Engine' },
  { id: 'position', label: 'Position' },
];

const PROMOTION_TYPES: PieceType[] = ['queen', 'rook', 'bishop', 'knight'];

function countPgnNodes(children: PgnNode[]): number {
  let total = 0;
  for (const child of children) {
    total += 1 + countPgnNodes(child.children || []);
  }
  return total;
}

export function OwnBoard({ orientation, onFlip, showCoordinates }: OwnBoardProps) {
  const ob = useOwnBoard();
  const { pieceSet } = useAppSettings();
  const enginePausedReason = ob.editMode
    ? 'Edit mode is on — apply or cancel your position to resume Stockfish analysis.'
    : ob.gameStatus.isGameOver
    ? `Game over (${ob.statusLabel}) — there is nothing left for Stockfish to analyse. Step back to keep exploring.`
    : null;
  const engine = useOwnBoardEngine(ob.currentFen, !enginePausedReason);
  const openingQuery = useOpeningRecognition(ob.currentFen, ob.movePathFromStart, ob.rootIsStart);

  const [rightTab, setRightTab] = useState<RightTab>('explorer');
  const [pgnPanel, setPgnPanel] = useState<'import' | 'export' | null>(null);
  const [pgnText, setPgnText] = useState('');
  const [pgnBusy, setPgnBusy] = useState(false);
  const [pgnError, setPgnError] = useState<string | null>(null);
  const [pgnNotice, setPgnNotice] = useState<{ text: string; tone: 'info' | 'warn' } | null>(null);
  const [pgnCopied, setPgnCopied] = useState(false);
  const [resetArmed, setResetArmed] = useState(false);
  const [perspective, setPerspectiveState] = useState<Perspective>('side');
  const [perspMenuOpen, setPerspMenuOpen] = useState(false);
  const perspMenuRef = useRef<HTMLDivElement>(null);
  const [arrowsMenuOpen, setArrowsMenuOpen] = useState(false);
  const [arrowsSectionOpen, setArrowsSectionOpen] = useState(false);
  const arrowsMenuRef = useRef<HTMLDivElement>(null);
  const [boardArrowsOn, setBoardArrowsOn] = useState(true);
  const [arrowLineCount, setArrowLineCount] = useState(1);

  useEffect(() => {
    if (!perspMenuOpen) return;
    const onPointer = (event: MouseEvent) => {
      if (perspMenuRef.current && !perspMenuRef.current.contains(event.target as Node)) setPerspMenuOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setPerspMenuOpen(false);
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [perspMenuOpen]);

  useEffect(() => {
    if (!arrowsMenuOpen) return;
    const onPointer = (event: MouseEvent) => {
      if (arrowsMenuRef.current && !arrowsMenuRef.current.contains(event.target as Node)) setArrowsMenuOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setArrowsMenuOpen(false);
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [arrowsMenuOpen]);

  const handlePerspective = useCallback((next: Perspective) => {
    setPerspectiveState(next);
    // White and To move put White at the bottom; Black puts Black at the bottom. Flip stays a manual view button.
    const wanted: PieceColor = next === 'black' ? 'black' : 'white';
    if (orientation !== wanted) onFlip();
  }, [orientation, onFlip]);

  const { nodes, tree, rootNode } = ob;
  const allMoves = useMemo(
    () => Object.values(nodes).filter(node => node.id !== tree.rootId),
    [nodes, tree.rootId],
  );
  const moveCount = allMoves.length;
  const sidelineCount = useMemo(
    () => allMoves.filter((node) => {
      const parent = node.parentId ? nodes[node.parentId] : null;
      return parent ? parent.children[0] !== node.id : false;
    }).length,
    [allMoves, nodes],
  );

  const closePgnPanel = useCallback(() => {
    setPgnPanel(null);
    setPgnBusy(false);
    setPgnError(null);
    setPgnCopied(false);
  }, []);

  const openImport = () => {
    if (pgnPanel === 'import') { closePgnPanel(); return; }
    setPgnPanel('import');
    setPgnText('');
    setPgnError(null);
    setPgnCopied(false);
    setPgnBusy(false);
  };

  const openExport = async () => {
    if (pgnPanel === 'export') { closePgnPanel(); return; }
    if (moveCount === 0) return;
    setPgnPanel('export');
    setPgnText('');
    setPgnError(null);
    setPgnCopied(false);
    setPgnBusy(true);
    try {
      const payload = ob.buildPgnPayload();
      const response = await ownboardApi.exportPgn(payload.root, payload.headers);
      setPgnText(response.pgn);
    } catch (error: any) {
      setPgnError(error?.message || 'Could not export this study as PGN.');
    } finally {
      setPgnBusy(false);
    }
  };

  const handleImport = async () => {
    if (!pgnText.trim()) {
      setPgnError('Paste a PGN game first, or open a .pgn file.');
      return;
    }
    setPgnBusy(true);
    setPgnError(null);
    try {
      const parsed = await ownboardApi.parsePgn(pgnText);
      const importedMoves = countPgnNodes(parsed.root?.children || []);
      ob.loadPgnTree(parsed);
      setPgnPanel(null);
      setPgnText('');
      setPgnCopied(false);
      const warning = parsed.warnings?.[0];
      setPgnNotice(warning
        ? {
            tone: 'warn',
            text: `Imported ${importedMoves} ${importedMoves === 1 ? 'move' : 'moves'}, then stopped at a problem in the PGN — ${warning}`,
          }
        : {
            tone: 'info',
            text: `Imported PGN · ${importedMoves} ${importedMoves === 1 ? 'move' : 'moves'} with variations, comments and annotations.`,
          });
    } catch (error: any) {
      setPgnError(error?.message || 'That PGN could not be read.');
    } finally {
      setPgnBusy(false);
    }
  };

  const copyPgn = async () => {
    try {
      await navigator.clipboard.writeText(pgnText);
      setPgnCopied(true);
      window.setTimeout(() => setPgnCopied(false), 1600);
    } catch {
      setPgnError('Clipboard is unavailable. Select the PGN text and copy it manually.');
    }
  };

  const downloadPgn = () => {
    if (!pgnText) return;
    const blob = new Blob([pgnText], { type: 'application/x-chess-pgn' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'aychess-ownboard.pgn';
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const handlePgnFile = async (file: File | null | undefined) => {
    if (!file) return;
    try {
      const text = await file.text();
      setPgnText(text);
      setPgnError(null);
    } catch {
      setPgnError('Could not read that file. Check that it is a text PGN file.');
    }
  };

  const resetStudy = () => {
    ob.resetStudy();
    setResetArmed(false);
    setPgnNotice(null);
    setPgnPanel(null);
    setPgnError(null);
    setPgnCopied(false);
  };

  const handlePlayUci = useCallback((uci: string) => {
    if (ob.editMode) return;
    ob.playUci(uci);
  }, [ob.editMode, ob.playUci]);

  const promoColor = ob.turn === 'white' ? 'w' : 'b';
  const shownEngine = engine.result && engine.result.fen === ob.currentFen ? engine.result : null;
  // Best-move (green) and threat (red) arrows, same rules as Game review:
  // arrows belong to the picked side and show only on that side's turn.
  const boardArrows: BoardArrow[] = useMemo(() => {
    if (!boardArrowsOn || !shownEngine || ob.editMode) return [];
    const toArrow = (uci?: string | null) => {
      if (!uci || uci.length < 4) return null;
      return { from: uci.slice(0, 2) as BoardArrow['from'], to: uci.slice(2, 4) as BoardArrow['from'] };
    };
    const sideToMove = ob.turn;
    const arrowSide: PieceColor = perspective === 'side' ? sideToMove : perspective;
    if (sideToMove !== arrowSide) return [];
    const arrowsOut: BoardArrow[] = [];
    const shades: BoardArrow['color'][] = ['green1', 'green2', 'green3'];
    (shownEngine.bestLines || []).slice(0, arrowLineCount).forEach((line, index) => {
      const move = toArrow(line.uci);
      if (move) arrowsOut.push({ ...move, color: shades[index] || 'green3' });
    });
    // At the chess starting position the backend finds no concrete threat,
    // so only the green best-move arrow shows there.
    const threat = toArrow(shownEngine.threat?.uci);
    if (threat) arrowsOut.push({ ...threat, color: 'red' });
    return arrowsOut;
  }, [boardArrowsOn, shownEngine, ob.editMode, ob.turn, perspective, arrowLineCount]);

  return (
    <section className="ownboard-page" aria-label="OwnBoard personal analysis workspace">
      <header className="ownboard-head">
        <div className="ob-head-title">
          <h1>OwnBoard</h1>
          <span className="eyebrow">YOUR OWN ANALYSIS BOARD</span>
        </div>
        {resetArmed ? (
          <div className="ob-reset-confirm" role="alertdialog" aria-label="Confirm reset study">
            <span>Clear this board? All moves and variations will be removed.</span>
            <button type="button" className="ob-danger-btn" onClick={resetStudy}>Clear board</button>
            <button type="button" className="ob-btn small" onClick={() => setResetArmed(false)}>Keep</button>
          </div>
        ) : (
          <div className="ob-head-chips">
            <div className="review-perspective-dropdown ob-persp-dropdown" ref={perspMenuRef}>
              <span>Perspective</span>
              <button
                type="button"
                className="review-perspective-toggle"
                aria-haspopup="listbox"
                aria-expanded={perspMenuOpen}
                onClick={() => setPerspMenuOpen(open => !open)}
              >
                <b>{perspective === 'white' ? '♙ White' : perspective === 'black' ? '♟ Black' : 'Both'}</b>
                <i aria-hidden="true">▾</i>
              </button>
              {perspMenuOpen && (
                <div className="review-perspective-menu" role="listbox" aria-label="Perspective">
                  {PERSPECTIVE_OPTIONS.map(option => (
                    <button
                      key={option.value}
                      type="button"
                      role="option"
                      aria-selected={perspective === option.value}
                      className={perspective === option.value ? 'active' : ''}
                      onClick={() => { handlePerspective(option.value); setPerspMenuOpen(false); }}
                    >
                      {option.value === 'white' ? '♙ White' : option.value === 'black' ? '♟ Black' : 'Both'}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="review-arrows-menu ob-arrows-menu" ref={arrowsMenuRef}>
              <button
                type="button"
                className="review-arrows-button"
                aria-haspopup="menu"
                aria-expanded={arrowsMenuOpen}
                aria-label="Board arrows"
                title="Board arrows"
                onClick={() => { setArrowsMenuOpen(!arrowsMenuOpen); setArrowsSectionOpen(false); }}
              >
                <span aria-hidden="true" /><span aria-hidden="true" /><span aria-hidden="true" />
              </button>
              {arrowsMenuOpen && (
                <div className="review-arrows-panel" role="menu" aria-label="Board arrows">
                  <button
                    type="button"
                    role="menuitem"
                    aria-expanded={arrowsSectionOpen}
                    className={`review-menu-group ${arrowsSectionOpen ? 'active' : ''}`}
                    onClick={() => setArrowsSectionOpen(open => !open)}
                  >
                    <span>Arrows settings</span>
                    <span className="review-menu-caret" aria-hidden="true">{arrowsSectionOpen ? '▾' : '▸'}</span>
                  </button>
                  {arrowsSectionOpen && <>
                  <button
                    type="button"
                    role="menuitemcheckbox"
                    aria-checked={boardArrowsOn}
                    className={boardArrowsOn ? 'active' : ''}
                    onClick={() => setBoardArrowsOn(on => !on)}
                  >
                    <i aria-hidden="true" className={boardArrowsOn ? 'on' : ''} />Arrows on board
                  </button>
                  <div className="review-arrows-lines">
                    <span>Best move lines</span>
                    <div className="review-arrows-choices">
                      {[1, 2, 3].map(n => (
                        <button
                          key={n}
                          type="button"
                          role="menuitemradio"
                          aria-checked={arrowLineCount === n}
                          className={arrowLineCount === n ? 'active' : ''}
                          onClick={() => setArrowLineCount(n)}
                        >{n}</button>
                      ))}
                    </div>
                  </div>
                  <div className="review-arrows-depth">Computed at depth <b>{shownEngine?.depth ?? engine.depth}</b></div>
                  </>}
                </div>
              )}
            </div>
            <button type="button" className="ob-mini-btn reset" onClick={() => setResetArmed(true)} title="Remove all moves and variations and go back to the starting position">Clear board</button>
          </div>
        )}
      </header>

      <div className="ownboard-grid">
        {/* Left column: interactive board, then move tree under it */}
        <div className="ownboard-left-col">
        <section className="ownboard-board-col" aria-label="Board">
          <div className="ob-board-frame">
            <EvalBar
              result={engine.result}
              fen={ob.currentFen}
              orientation={orientation}
              isCheckmate={!!ob.gameStatus.isCheckmate}
              isDraw={!!ob.gameStatus.isDraw}
              turn={ob.turn}
            />
            <div className="ob-board-main">
          {ob.editMode ? (
            <div className="ob-edit-banner" role="status">
              <b>EDIT MODE</b>
              <span>Put pieces on the board. Then press Apply in the Position tab.</span>
            </div>
          ) : (
            <div className="ob-board-bar">
              <span className="ob-board-status"><i className={`ob-turn-dot ${ob.turn}`} aria-hidden="true" />{ob.statusLabel}</span>
              <span className="ob-board-meta">
                {ob.currentPly > 0 && (
                  <span className={`ob-mini-badge ${ob.isOnMainline ? 'mainline' : 'variation'}`}>{ob.isOnMainline ? 'Main line' : 'Variation'}</span>
                )}
                <span className="ob-move-count">
                  {ob.currentMoveLabel ? `Move ${ob.currentMoveLabel.number} · half-move ${ob.currentHalfmove}` : ob.rootIsStart ? 'Starting position' : 'Study root'}
                </span>
              </span>
            </div>
          )}

          <div className={`ob-board-stage ${ob.editMode ? 'editing' : ''}`}>
            <ChessBoard
              position={ob.position}
              selectedSquare={ob.selectedSquare}
              legalMoves={ob.legalMoves}
              lastMove={ob.lastMove}
              onSquareClick={ob.handleSquareClick}
              onMoveDrop={ob.handleDrop}
              canDrag
              orientation={orientation}
              showCoordinates={showCoordinates}
              arrows={boardArrows}
            />
            {ob.pendingPromotion && (
              <div className="ob-promotion" role="dialog" aria-label="Choose promotion piece">
                <span>Promote to</span>
                <div className="ob-promo-row">
                  {PROMOTION_TYPES.map(type => (
                    <button
                      key={type}
                      type="button"
                      onClick={() => ob.completePromotion(type)}
                      title={`Promote to ${type}`}
                      aria-label={`Promote to ${type}`}
                    >
                      <img src={pieceUrl(pieceSet, promoColor === 'w' ? 'white' : 'black', type)} alt="" draggable={false} />
                      <small>{type}</small>
                    </button>
                  ))}
                </div>
                <button type="button" className="ob-promo-cancel" onClick={ob.cancelPromotion}>Cancel</button>
              </div>
            )}
          </div>

          <div className="ob-board-controls" role="group" aria-label="Board navigation">
            <button type="button" onClick={ob.goBack} disabled={ob.editMode || !ob.canBack} title="Go back one move"><i aria-hidden="true">←</i><span>Back</span></button>
            <button type="button" onClick={ob.goForward} disabled={ob.editMode || !ob.canForward} title="Go forward one move"><i aria-hidden="true">→</i><span>Forward</span></button>
            <button type="button" onClick={ob.goToMainline} disabled={ob.editMode || ob.isOnMainline || !ob.mainline.length} title="Return to the main line at this move"><i aria-hidden="true">⇤</i><span>Main line</span></button>
            <button type="button" onClick={onFlip} title="Flip board"><i aria-hidden="true">⇅</i><span>Flip</span></button>
          </div>
            </div>
          </div>
        </section>

        {/* Move history + variation tree, under the board */}
        <section className="ob-panel ob-tree-panel" aria-label="Move history and variations">
          <header className="ob-panel-head">
            <div className="ob-panel-title">
              <h2>Move tree</h2>
              <span>{ob.mainline.length} {ob.mainline.length === 1 ? 'move' : 'moves'} · {sidelineCount} {sidelineCount === 1 ? 'variation' : 'variations'}</span>
            </div>
            <div className="ob-head-actions">
              <button type="button" className={`ob-mini-btn gold ${pgnPanel === 'import' ? 'active' : ''}`} onClick={openImport}>Import PGN</button>
              <button type="button" className={`ob-mini-btn gold ${pgnPanel === 'export' ? 'active' : ''}`} onClick={() => { void openExport(); }} disabled={moveCount === 0} title={moveCount === 0 ? 'Play or import moves first' : 'Export the tree as PGN'}>Export PGN</button>
            </div>
          </header>

          {pgnNotice && !pgnPanel && (
            <div className={`ob-notice ${pgnNotice.tone}`} role="status">
              <span title={pgnNotice.text}>{pgnNotice.text}</span>
              <button type="button" onClick={() => setPgnNotice(null)} aria-label="Dismiss PGN notice">×</button>
            </div>
          )}

          {pgnPanel ? (
            <div className="ob-pgn-panel">
              <div className="ob-pgn-head">
                <div>
                  <strong>{pgnPanel === 'import' ? 'Import PGN' : 'Export PGN'}</strong>
                  <small>
                    {pgnPanel === 'import'
                      ? 'This replaces your current moves. Variations and comments stay in the file.'
                      : 'Your moves and variations as a PGN text.'}
                  </small>
                </div>
                <button type="button" className="ob-icon-x" onClick={closePgnPanel} aria-label="Close PGN panel" title="Close">×</button>
              </div>
              {pgnPanel === 'import' ? (
                <>
                  <textarea
                    className="ob-textarea pgn"
                    value={pgnText}
                    onChange={event => { setPgnText(event.target.value); setPgnError(null); }}
                    placeholder={'[Event "My study"]\n\n1. e4 e5 2. Nf3 (2. Bc4 Nf6) 2... Nc6 *'}
                    rows={9}
                    spellCheck={false}
                    aria-label="PGN to import"
                  />
                  <div className="ob-btn-row">
                    <button type="button" className="ob-btn primary" onClick={() => { void handleImport(); }} disabled={pgnBusy || !pgnText.trim()}>{pgnBusy ? 'Reading PGN…' : 'Load PGN'}</button>
                    <label className="ob-file-btn">Open .pgn file<input type="file" accept=".pgn,.txt" onChange={event => { void handlePgnFile(event.target.files?.[0]); event.target.value = ''; }} /></label>
                    <button type="button" className="ob-btn" onClick={closePgnPanel}>Cancel</button>
                  </div>
                  {pgnError && <p className="ob-error-box single" role="alert">{pgnError}</p>}
                </>
              ) : (
                <>
                  <textarea
                    className="ob-textarea pgn"
                    value={pgnBusy ? 'Building PGN…' : pgnText}
                    readOnly
                    rows={11}
                    spellCheck={false}
                    aria-label="Exported PGN"
                    onFocus={event => event.currentTarget.select()}
                  />
                  <div className="ob-btn-row">
                    <button type="button" className="ob-btn primary" onClick={() => { void copyPgn(); }} disabled={pgnBusy || !pgnText}>{pgnCopied ? 'Copied ✓' : 'Copy PGN'}</button>
                    <button type="button" className="ob-btn" onClick={downloadPgn} disabled={pgnBusy || !pgnText}>Download .pgn</button>
                    <button type="button" className="ob-btn" onClick={closePgnPanel}>Close</button>
                  </div>
                  {pgnError && <p className="ob-error-box single" role="alert">{pgnError}</p>}
                </>
              )}
            </div>
          ) : (
            <>
              <div className="ob-tree-scroll">
                <MoveTree
                  nodes={nodes}
                  rootChildren={rootNode.children}
                  currentId={ob.currentId}
                  mainlineIds={ob.mainlineIds}
                  startFullmove={ob.rootFullmove}
                  startTurn={ob.rootTurn}
                  onNavigate={ob.navigate}
                  onDelete={ob.deleteNode}
                  onPromote={ob.promoteNode}
                />
              </div>
            </>
          )}
        </section>
        </div>

        {/* Right: Explorer / Engine / Position */}
        <aside className="ob-panel ob-right-panel" aria-label="Tools">
          <div className="ob-tabs" role="tablist" aria-label="OwnBoard tools">
            {RIGHT_TABS.map(item => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={rightTab === item.id}
                className={rightTab === item.id ? 'active' : ''}
                onClick={() => setRightTab(item.id)}
              >{item.label}</button>
            ))}
          </div>
          <div className="ob-tab-body" role="tabpanel" aria-label={RIGHT_TABS.find(item => item.id === rightTab)?.label}>
            {rightTab === 'explorer' && (
              <ExplorerPanel
                fen={ob.currentFen}
                opening={openingQuery.opening}
                openingLoading={openingQuery.loading}
                openingError={openingQuery.error}
                onPlayUci={handlePlayUci}
                perspective={perspective}
                playDisabled={ob.editMode}
              />
            )}
            {rightTab === 'engine' && (
              <EnginePanel
                fen={ob.currentFen}
                disabledReason={enginePausedReason}
                enabled={engine.enabled}
                setEnabled={engine.setEnabled}
                auto={engine.auto}
                setAuto={engine.setAuto}
                depth={engine.depth}
                setDepth={engine.setDepth}
                multipv={engine.multipv}
                setMultipv={engine.setMultipv}
                isAnalyzing={engine.isAnalyzing}
                result={engine.result}
                error={engine.error}
                statusNote={engine.statusNote}
                runAnalysis={engine.runAnalysis}
                stopAnalysis={engine.stopAnalysis}
                onPlayUci={handlePlayUci}
                perspective={perspective}
                setPerspective={handlePerspective}
              />
            )}
            {rightTab === 'position' && (
              <PositionPanel
                editMode={ob.editMode}
                currentFen={ob.currentFen}
                editFen={ob.editFen}
                editBoard={ob.editBoard}
                position={ob.position}
                editTurn={ob.editTurn}
                setEditTurn={ob.setEditTurn}
                editCastling={ob.editCastling}
                setEditCastling={ob.setEditCastling}
                editEp={ob.editEp}
                setEditEp={ob.setEditEp}
                editHalf={ob.editHalf}
                setEditHalf={ob.setEditHalf}
                editFull={ob.editFull}
                setEditFull={ob.setEditFull}
                palette={ob.palette}
                setPalette={ob.setPalette}
                editErrors={ob.editErrors}
                editWarnings={ob.editWarnings}
                editValidated={ob.editValidated}
                editBusy={ob.editBusy}
                enterEditMode={ob.enterEditMode}
                cancelEdit={ob.cancelEdit}
                applyEditPosition={ob.applyEditPosition}
                clearEditBoard={ob.clearEditBoard}
                editSetStarting={ob.editSetStarting}
                loadFen={ob.loadFen}
              />
            )}
          </div>
        </aside>
      </div>
    </section>
  );
}
