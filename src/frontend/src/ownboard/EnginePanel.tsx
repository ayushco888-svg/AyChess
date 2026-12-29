import { PERSPECTIVE_LABELS, PERSPECTIVE_OPTIONS, type OwnEngineLine, type OwnEngineResponse, type Perspective } from './types';

export interface EnginePanelProps {
  fen: string;
  disabledReason: string | null;
  enabled: boolean;
  setEnabled: (value: boolean) => void;
  auto: boolean;
  setAuto: (value: boolean) => void;
  depth: number;
  setDepth: (value: number) => void;
  multipv: number;
  setMultipv: (value: number) => void;
  isAnalyzing: boolean;
  result: OwnEngineResponse | null;
  error: string | null;
  statusNote: string;
  runAnalysis: () => void;
  stopAnalysis: () => void;
  onPlayUci: (uci: string) => void;
  perspective: Perspective;
  setPerspective: (value: Perspective) => void;
}

function sideToMove(fen: string): 'white' | 'black' {
  return fen.split(' ')[1] === 'b' ? 'black' : 'white';
}

function formatScore(cp: number | null, mate: number | null, fen: string, perspective: Perspective): string {
  const side = sideToMove(fen);
  const flip = (perspective === 'white' && side === 'black') || (perspective === 'black' && side === 'white');
  if (mate !== null && mate !== undefined) {
    const value = flip ? -mate : mate;
    return `${value > 0 ? '+' : '-'}M${Math.abs(value)}`;
  }
  if (cp === null || cp === undefined) return '—';
  const value = flip ? -cp : cp;
  return `${value > 0 ? '+' : ''}${(value / 100).toFixed(2)}`;
}

function pvTokens(fen: string, sanMoves: string[], limit = 12): string[] {
  const parts = fen.split(' ');
  let fullmove = Number.parseInt(parts[5] ?? '1', 10);
  if (!Number.isFinite(fullmove) || fullmove < 1) fullmove = 1;
  let whiteToMove = parts[1] !== 'b';
  const tokens: string[] = [];
  sanMoves.slice(0, limit).forEach((san) => {
    tokens.push(`${whiteToMove ? `${fullmove}.` : `${fullmove}…`} ${san}`);
    if (!whiteToMove) fullmove += 1;
    whiteToMove = !whiteToMove;
  });
  return tokens;
}

function formatNodes(nodes: number | null | undefined): string {
  if (!nodes) return '—';
  if (nodes >= 1_000_000) return `${(nodes / 1_000_000).toFixed(2)}M`;
  if (nodes >= 1_000) return `${(nodes / 1_000).toFixed(1)}k`;
  return String(nodes);
}

function formatTime(ms: number | null | undefined): string {
  if (!ms) return '—';
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)}s`;
  return `${ms}ms`;
}

function Toggle({ label, caption, checked, onChange, disabled, title }: {
  label: string;
  caption: string;
  checked: boolean;
  onChange: (value: boolean) => void;
  disabled?: boolean;
  title?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      className={`ob-switch ${checked ? 'on' : ''}`}
      onClick={() => onChange(!checked)}
      disabled={disabled}
      title={title}
    >
      <span className="ob-switch-text">
        <b>{label}</b>
        <small>{caption}</small>
      </span>
      <span className="ob-toggle" aria-hidden="true"><i /></span>
    </button>
  );
}

export function EnginePanel({
  fen, disabledReason, enabled, setEnabled, auto, setAuto, depth, setDepth, multipv, setMultipv,
  isAnalyzing, result, error, statusNote, runAnalysis, stopAnalysis, onPlayUci,
  perspective, setPerspective,
}: EnginePanelProps) {

  // Only ever show a result that belongs to the position currently on the board.
  const shown: OwnEngineResponse | null = result && result.fen === fen ? result : null;

  const renderLine = (line: OwnEngineLine) => {
    const tokens = pvTokens(fen, line.pv_san && line.pv_san.length ? line.pv_san : line.pv, 12);
    const firstUci = line.pv[0];
    const firstSan = line.pv_san[0] || firstUci || '';
    const truncated = (line.pv_san.length || line.pv.length) > 12;
    return (
      <button
        key={`${line.multipv}-${firstUci || 'line'}`}
        type="button"
        className="ob-line-row"
        onClick={() => firstUci && onPlayUci(firstUci)}
        disabled={!firstUci || Boolean(disabledReason)}
        title={firstUci ? `Click to play ${firstSan}` : undefined}
      >
        <span className="ob-line-rank">{line.multipv}</span>
        <span className="ob-line-score">{formatScore(line.score_cp, line.score_mate, fen, perspective)}</span>
        <span className="ob-line-pv">
          {tokens.join(' ')}
          {truncated && <i> …</i>}
        </span>
      </button>
    );
  };

  return (
    <div className="ob-engine">
      {disabledReason && <p className="ob-inline-note">{disabledReason}</p>}

      <div className="ob-switch-row">
        <Toggle
          label="Engine"
          caption="Stockfish 19"
          checked={enabled}
          onChange={setEnabled}
          disabled={Boolean(disabledReason)}
          title="Turn Stockfish analysis in OwnBoard on or off"
        />
        <Toggle
          label="Auto analyse"
          caption="After each move"
          checked={auto}
          onChange={setAuto}
          disabled={Boolean(disabledReason) || !enabled}
          title="Analyse the board again by itself after each move"
        />
      </div>

      <label className="ob-persp">
        <span className="ob-persp-label">Perspective</span>
        <select
          className="ob-persp-select"
          value={perspective}
          onChange={event => setPerspective(event.target.value as Perspective)}
          aria-label="Perspective"
        >
          {PERSPECTIVE_OPTIONS.map(option => (
            <option key={option.value} value={option.value}>{option.label}</option>
          ))}
        </select>
        <small className="ob-persp-hint">Score for {PERSPECTIVE_LABELS[perspective]}</small>
      </label>

      <div className="ob-engine-grid">
        <label className="ob-field ob-depth-field">
          <span>Search depth <b>{depth}</b></span>
          <input
            type="range"
            min={1}
            max={99}
            step={1}
            value={depth}
            onChange={event => setDepth(Number(event.target.value))}
            disabled={Boolean(disabledReason)}
            aria-label="Search depth"
          />
          <small className="ob-field-hint">1 = fastest · 99 = strongest</small>
        </label>
        <label className="ob-field">
          <span>Lines to show</span>
          <select
            value={multipv}
            onChange={event => setMultipv(Number(event.target.value))}
            disabled={Boolean(disabledReason)}
          >
            {[1, 2, 3, 4, 5].map(value => (
              <option key={value} value={value}>{value} {value === 1 ? 'line' : 'lines'}</option>
            ))}
          </select>
          <small className="ob-field-hint">Best moves the engine found</small>
        </label>
      </div>

      <div className="ob-engine-actions">
        <button
          type="button"
          className="ob-btn primary"
          onClick={runAnalysis}
          disabled={Boolean(disabledReason) || !enabled || isAnalyzing}
        >
          {isAnalyzing ? 'Analysing…' : 'Analyse now'}
        </button>
        <button
          type="button"
          className="ob-btn"
          onClick={stopAnalysis}
          disabled={!isAnalyzing}
        >
          Stop
        </button>
      </div>

      {error && (
        <div className="ob-state-card error" role="alert">
          <strong>Stockfish could not analyse this position</strong>
          <p>{error}</p>
          <button type="button" className="ob-btn secondary small" onClick={runAnalysis} disabled={Boolean(disabledReason) || !enabled}>Retry analysis</button>
        </div>
      )}

      {!error && !shown && enabled && !disabledReason && (
        <div className={`ob-state-card ${isAnalyzing ? 'loading compact' : ''}`} role="status">
          {isAnalyzing ? <span className="ob-spinner" aria-hidden="true" /> : null}
          <strong>{isAnalyzing ? `Stockfish is thinking at depth ${depth}…` : statusNote ? 'Analysis stopped' : 'Not analysed yet'}</strong>
          <p>
            {isAnalyzing
              ? 'You can keep moving on the board. A new position cancels this result by itself.'
              : auto
              ? 'Analysis starts by itself as soon as the position is ready.'
              : 'Auto analyse is off. Press “Analyse now” to check this position.'}
          </p>
        </div>
      )}

      {shown && (
        <>
          <div className="ob-eval-card">
            <div className="ob-eval-top">
              <div className="ob-eval-main">
                <span className="ob-eval-label">EVALUATION</span>
                <strong className="ob-eval-score">{formatScore(shown.evaluation_cp, shown.evaluation_mate, fen, perspective)}</strong>
              </div>
            </div>
            <div className="ob-eval-view-note">Score for {PERSPECTIVE_LABELS[perspective]} · plus is good for {PERSPECTIVE_LABELS[perspective]}</div>
            <div className="ob-eval-meta">
              <div>
                <small>Best move</small>
                {shown.best_move ? (
                  <button
                    type="button"
                    className="ob-best-move"
                    onClick={() => onPlayUci(shown.best_move as string)}
                    disabled={Boolean(disabledReason)}
                    title="Click to play the best move on the board"
                  >{shown.best_move_san || shown.best_move} <i>▸</i></button>
                ) : (
                  <strong>—</strong>
                )}
              </div>
              <div><small>Depth</small><strong>{shown.depth}</strong></div>
              <div><small>Positions checked</small><strong>{formatNodes(shown.nodes)}</strong></div>
              <div><small>Time</small><strong>{formatTime(shown.time_ms)}</strong></div>
            </div>
          </div>

          <div className="ob-lines-head">
            <span>Best lines</span>
            <small>Click a line to play its first move</small>
          </div>
          <div className="ob-lines" role="group" aria-label="Engine best lines">
            {shown.lines.map(renderLine)}
          </div>
          <p className="ob-engine-footnote">
            Each line is one possible way the game can go. Scores show who is better from the chosen view: plus is good for {PERSPECTIVE_LABELS[perspective]} · depth {shown.depth} · {shown.multipv} {shown.multipv === 1 ? 'line' : 'lines'}.
          </p>
        </>
      )}

      {statusNote && !isAnalyzing && !error && (
        <p className="ob-inline-note soft" role="status">{statusNote}</p>
      )}
    </div>
  );
}
