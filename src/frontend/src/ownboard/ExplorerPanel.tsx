import { useCallback, useEffect, useMemo, useState } from 'react';
import { ownboardApi } from './api';
import { OWN_START_FEN, type ExplorerFilters, type ExplorerResponse, type OpeningRecognition, type Perspective } from './types';

type ExplorerTab = 'openings' | 'masters' | 'lichess';

const TABS: { id: ExplorerTab; label: string }[] = [
  { id: 'openings', label: 'Openings' },
  { id: 'masters', label: 'Masters' },
  { id: 'lichess', label: 'Lichess Games' },
];

const RATINGS = [800, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2500];
const SPEEDS: { id: string; label: string }[] = [
  { id: 'bullet', label: 'Bullet' },
  { id: 'blitz', label: 'Blitz' },
  { id: 'rapid', label: 'Rapid' },
  { id: 'classical', label: 'Classical' },
  { id: 'correspondence', label: 'Daily' },
];

function parseYear(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number.parseInt(value, 10);
  if (!Number.isFinite(parsed)) return null;
  return Math.max(1000, Math.min(3000, parsed));
}

function pct(value: number, total: number): string {
  if (!total) return '—';
  return `${((value / total) * 100).toFixed(1)}%`;
}

function compactCount(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 100_000) return `${(value / 1_000).toFixed(0)}k`;
  return value.toLocaleString('en-US');
}

function LoadingState({ label }: { label: string }) {
  return (
    <div className="ob-state-card loading" role="status">
      <span className="ob-spinner" aria-hidden="true" />
      <strong>{label}</strong>
      <p>Lichess requests are cached, so revisiting a position is instant.</p>
    </div>
  );
}

function StateCard({ tone = 'neutral', title, message, onRetry }: {
  tone?: 'neutral' | 'error';
  title: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className={`ob-state-card ${tone}`} role={tone === 'error' ? 'alert' : undefined}>
      <strong>{title}</strong>
      <p>{message}</p>
      {onRetry && <button type="button" className="ob-btn secondary small" onClick={onRetry}>Retry request</button>}
    </div>
  );
}

function WdlSummary({ data, bottom }: { data: ExplorerResponse; bottom: 'white' | 'black' }) {
  const total = data.total || 0;
  const whitePct = total ? (data.white / total) * 100 : 0;
  const drawPct = total ? (data.draws / total) * 100 : 0;
  const blackPct = total ? (data.black / total) * 100 : 0;
  const whiteStat = (
    <div className="ob-stat white">
      <small>White wins</small>
      <strong>{pct(data.white, total)}</strong>
      <span>{data.white.toLocaleString('en-US')}</span>
    </div>
  );
  const drawStat = (
    <div className="ob-stat draw">
      <small>Draws</small>
      <strong>{pct(data.draws, total)}</strong>
      <span>{data.draws.toLocaleString('en-US')}</span>
    </div>
  );
  const blackStat = (
    <div className="ob-stat black">
      <small>Black wins</small>
      <strong>{pct(data.black, total)}</strong>
      <span>{data.black.toLocaleString('en-US')}</span>
    </div>
  );
  return (
    <div className="ob-summary">
      <div className="ob-stat-grid">
        <div className="ob-stat">
          <small>Games</small>
          <strong title={total.toLocaleString('en-US')}>{compactCount(total)}</strong>
          <span>{data.cached ? 'cached' : data.source === 'masters' ? 'master games' : 'rated Lichess games'}</span>
        </div>
        {bottom === 'white' ? [whiteStat, drawStat, blackStat] : [blackStat, drawStat, whiteStat]}
      </div>
      <div className="ob-wdl-bar" aria-hidden="true">
        {bottom === 'white' ? (
          <>
            <span className="white" style={{ width: `${whitePct}%` }} />
            <span className="draw" style={{ width: `${drawPct}%` }} />
            <span className="black" style={{ width: `${blackPct}%` }} />
          </>
        ) : (
          <>
            <span className="black" style={{ width: `${blackPct}%` }} />
            <span className="draw" style={{ width: `${drawPct}%` }} />
            <span className="white" style={{ width: `${whitePct}%` }} />
          </>
        )}
      </div>
      <div className="ob-summary-meta">
        <span>Avg rating <strong>{data.averageRating ?? '—'}</strong></span>
        {data.opening?.name && <span>Opening <strong>{data.opening.eco ? `${data.opening.eco} · ` : ''}{data.opening.name}</strong></span>}
      </div>
    </div>
  );
}

function ExplorerTable({ data, onPlayUci, bottom, playDisabled }: { data: ExplorerResponse; onPlayUci: (uci: string) => void; bottom: 'white' | 'black'; playDisabled: boolean }) {
  if (!data.moves.length) {
    return (
      <StateCard
        title="No games found for these filters"
        message="Try widening the year range, selecting more rating groups or speed controls, or explore a different move."
      />
    );
  }
  const whiteFirst = bottom === 'white';
  return (
    <div className="ob-table" role="table" aria-label={`${data.source} opening statistics`}>
      <div className="ob-table-head ob-explorer-cols" role="row">
        <span>Move</span>
        <span>Games</span>
        <span>{whiteFirst ? 'White' : 'Black'}</span>
        <span>Draws</span>
        <span>{whiteFirst ? 'Black' : 'White'}</span>
        <span>Avg</span>
      </div>
      {data.moves.map(move => (
        <button
          key={move.uci}
          type="button"
          role="row"
          className="ob-table-row ob-explorer-cols"
          onClick={() => onPlayUci(move.uci)}
          disabled={playDisabled}
          title={playDisabled ? 'Apply or cancel the edited position first' : `Play ${move.san}${move.opening?.name ? ` — ${move.opening.name}` : ''}`}
        >
          <span className="ob-move-cell"><b>{move.san}</b></span>
          <span className="ob-num-cell">{move.total.toLocaleString('en-US')}</span>
          {whiteFirst ? (
            <>
              <span className="ob-pct-cell white">{pct(move.white, move.total)}</span>
              <span className="ob-pct-cell draw">{pct(move.draws, move.total)}</span>
              <span className="ob-pct-cell black">{pct(move.black, move.total)}</span>
            </>
          ) : (
            <>
              <span className="ob-pct-cell black">{pct(move.black, move.total)}</span>
              <span className="ob-pct-cell draw">{pct(move.draws, move.total)}</span>
              <span className="ob-pct-cell white">{pct(move.white, move.total)}</span>
            </>
          )}
          <span className="ob-num-cell muted">{move.averageRating ?? '—'}</span>
        </button>
      ))}
    </div>
  );
}

export interface ExplorerPanelProps {
  fen: string;
  opening: OpeningRecognition | null;
  openingLoading: boolean;
  openingError: string | null;
  onPlayUci: (uci: string) => void;
  perspective: Perspective;
  playDisabled?: boolean;
}

export function ExplorerPanel({
  fen, opening, openingLoading, openingError, onPlayUci, perspective, playDisabled = false,
}: ExplorerPanelProps) {
  const [tab, setTab] = useState<ExplorerTab>('openings');
  const bottom: 'white' | 'black' = perspective === 'black' ? 'black' : 'white';

  const [movesCount, setMovesCount] = useState(12);
  const [mSince, setMSince] = useState('');
  const [mUntil, setMUntil] = useState('');
  const [lSince, setLSince] = useState('');
  const [lUntil, setLUntil] = useState('');
  const [ratings, setRatings] = useState<number[]>([]);
  const [speeds, setSpeeds] = useState<string[]>([]);

  const [masters, setMasters] = useState<ExplorerResponse | null>(null);
  const [mastersLoading, setMastersLoading] = useState(false);
  const [mastersError, setMastersError] = useState<string | null>(null);
  const [mastersRetry, setMastersRetry] = useState(0);

  const [lichess, setLichess] = useState<ExplorerResponse | null>(null);
  const [lichessLoading, setLichessLoading] = useState(false);
  const [lichessError, setLichessError] = useState<string | null>(null);
  const [lichessRetry, setLichessRetry] = useState(0);

  const mastersFilters: ExplorerFilters = useMemo(() => ({
    moves: movesCount,
    since: parseYear(mSince),
    until: parseYear(mUntil),
    ratings: [],
    speeds: [],
  }), [movesCount, mSince, mUntil]);

  const lichessFilters: ExplorerFilters = useMemo(() => ({
    moves: movesCount,
    since: parseYear(lSince),
    until: parseYear(lUntil),
    ratings,
    speeds,
  }), [movesCount, lSince, lUntil, ratings, speeds]);

  // Masters: fetched only while its tab is visible, debounced, aborted on change.
  useEffect(() => {
    if (tab !== 'masters') return undefined;
    const controller = new AbortController();
    // Drop the old position's statistics so a failed request can never show them for the new position.
    setMasters(null);
    setMastersLoading(true);
    setMastersError(null);
    const timer = window.setTimeout(async () => {
      try {
        const result = await ownboardApi.masters(fen, mastersFilters, controller.signal);
        if (controller.signal.aborted) return;
        setMasters(result);
        if (!result.available) setMastersError(result.error || 'Masters explorer is unavailable.');
        setMastersLoading(false);
      } catch (err: any) {
        if (err?.name === 'AbortError' || controller.signal.aborted) return;
        setMastersError(err?.message || 'Could not load Masters statistics.');
        setMastersLoading(false);
      }
    }, 320);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [tab, fen, mastersFilters, mastersRetry]);

  // Lichess games: same lifecycle, with rating/speed/period filters.
  useEffect(() => {
    if (tab !== 'lichess') return undefined;
    const controller = new AbortController();
    setLichess(null);
    setLichessLoading(true);
    setLichessError(null);
    const timer = window.setTimeout(async () => {
      try {
        const result = await ownboardApi.lichess(fen, lichessFilters, controller.signal);
        if (controller.signal.aborted) return;
        setLichess(result);
        if (!result.available) setLichessError(result.error || 'Lichess Games explorer is unavailable.');
        setLichessLoading(false);
      } catch (err: any) {
        if (err?.name === 'AbortError' || controller.signal.aborted) return;
        setLichessError(err?.message || 'Could not load Lichess Games statistics.');
        setLichessLoading(false);
      }
    }, 320);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [tab, fen, lichessFilters, lichessRetry]);

  const toggleRating = useCallback((rating: number) => {
    setRatings(prev => prev.includes(rating) ? prev.filter(item => item !== rating) : [...prev, rating].sort((a, b) => a - b));
  }, []);
  const toggleSpeed = useCallback((speed: string) => {
    setSpeeds(prev => prev.includes(speed) ? prev.filter(item => item !== speed) : [...prev, speed]);
  }, []);

  const openingName = opening?.recognised ? opening.name : null;
  const bookMoves = opening?.bookMoves ?? [];
  const atStart = fen === OWN_START_FEN;

  return (
    <div className="ob-explorer">
      <section className="ob-opening-card" aria-label="Opening recognition">
        <div className="ob-opening-main">
          <span className="ob-mini-label">RECOGNISED OPENING</span>
          {openingLoading && !opening ? (
            <strong>Matching local opening book…</strong>
          ) : openingName ? (
            <strong>{openingName}</strong>
          ) : atStart ? (
            <strong>Starting position</strong>
          ) : (
            <strong className="muted">No recognised opening at this position</strong>
          )}
          <small>
            {openingLoading && !opening
              ? 'Looking up this position in the local opening book…'
              : opening?.recognised && opening.matchedPly !== null
              ? `Deepest match at ply ${opening.matchedPly} · opening names and book moves are separate`
              : atStart
              ? 'No opening is named yet — play a first move or pick a book continuation below.'
              : 'The position is outside the named openings dataset or came from a non-book move order.'}
          </small>
        </div>
        {opening?.recognised && opening.eco && <span className="ob-eco-badge">{opening.eco}</span>}
      </section>
      {openingError && <p className="ob-inline-note error">{openingError}</p>}

      <div className="ob-subtabs" role="tablist" aria-label="Opening explorer source">
        {TABS.map(item => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            className={tab === item.id ? 'active' : ''}
            onClick={() => setTab(item.id)}
          >{item.label}</button>
        ))}
      </div>

      {tab === 'openings' && (
        <div className="ob-tab-panel" role="tabpanel" aria-label="Openings">
          <p className="ob-hint">
            Continuations found in the local Lichess opening-name dataset. A recognised opening name never makes every later move a book move.
          </p>
          {openingLoading && !opening ? (
            <LoadingState label="Loading local opening book…" />
          ) : bookMoves.length ? (
            <div className="ob-table" role="table" aria-label="Local book continuations">
              <div className="ob-table-head ob-openings-cols" role="row">
                <span>Move</span>
                <span>Lines</span>
                <span>Opening</span>
              </div>
              {bookMoves.map(move => (
                <button
                  key={move.uci}
                  type="button"
                  role="row"
                  className="ob-table-row ob-openings-cols"
                  onClick={() => onPlayUci(move.uci)}
                  disabled={playDisabled}
                  title={playDisabled ? 'Apply or cancel the edited position first' : `Play ${move.san} — ${move.name}`}
                >
                  <span className="ob-move-cell"><b>{move.san}</b></span>
                  <span className="ob-num-cell">{move.count.toLocaleString('en-US')}</span>
                  <span className="ob-opening-cell">
                    <span className="ob-eco-chip">{move.eco}</span>
                    <span>{move.name}</span>
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <StateCard
              title="No book continuations here"
              message="This position is not followed by any named opening line in the local dataset. You can keep exploring manually with Stockfish."
            />
          )}
        </div>
      )}

      {tab === 'masters' && (
        <div className="ob-tab-panel" role="tabpanel" aria-label="Masters">
          <div className="ob-filter-grid">
            <label className="ob-field">
              <span>Continuations</span>
              <select value={movesCount} onChange={event => setMovesCount(Number(event.target.value))}>
                <option value={8}>8 moves</option>
                <option value={12}>12 moves</option>
                <option value={20}>20 moves</option>
              </select>
            </label>
            <label className="ob-field">
              <span>From year</span>
              <input type="number" inputMode="numeric" placeholder="Any" min={1000} max={3000} value={mSince} onChange={event => setMSince(event.target.value)} />
            </label>
            <label className="ob-field">
              <span>To year</span>
              <input type="number" inputMode="numeric" placeholder="Any" min={1000} max={3000} value={mUntil} onChange={event => setMUntil(event.target.value)} />
            </label>
          </div>
          {mastersLoading ? (
            <LoadingState label="Fetching master games…" />
          ) : mastersError && (!masters || !masters.available) ? (
            <StateCard tone="error" title="Masters explorer unavailable" message={mastersError} onRetry={() => setMastersRetry(value => value + 1)} />
          ) : masters ? (
            <>
              <WdlSummary data={masters} bottom={bottom} />
              <ExplorerTable data={masters} onPlayUci={onPlayUci} bottom={bottom} playDisabled={playDisabled} />
            </>
          ) : (
            <StateCard title="No statistics yet" message="Select the Masters tab again to request statistics for this position." />
          )}
        </div>
      )}

      {tab === 'lichess' && (
        <div className="ob-tab-panel" role="tabpanel" aria-label="Lichess Games">
          <div className="ob-filter-grid">
            <label className="ob-field">
              <span>Continuations</span>
              <select value={movesCount} onChange={event => setMovesCount(Number(event.target.value))}>
                <option value={8}>8 moves</option>
                <option value={12}>12 moves</option>
                <option value={20}>20 moves</option>
              </select>
            </label>
            <label className="ob-field">
              <span>From year</span>
              <input type="number" inputMode="numeric" placeholder="Any" min={1000} max={3000} value={lSince} onChange={event => setLSince(event.target.value)} />
            </label>
            <label className="ob-field">
              <span>To year</span>
              <input type="number" inputMode="numeric" placeholder="Any" min={1000} max={3000} value={lUntil} onChange={event => setLUntil(event.target.value)} />
            </label>
          </div>
          <div className="ob-chip-group">
            <span className="ob-chip-label">Player rating</span>
            <div className="ob-chip-row">
              <button type="button" className={`ob-filter-chip ${ratings.length === 0 ? 'active' : ''}`} onClick={() => setRatings([])}>All</button>
              {RATINGS.map(rating => (
                <button
                  key={rating}
                  type="button"
                  className={`ob-filter-chip ${ratings.includes(rating) ? 'active' : ''}`}
                  aria-pressed={ratings.includes(rating)}
                  onClick={() => toggleRating(rating)}
                >{rating}</button>
              ))}
            </div>
          </div>
          <div className="ob-chip-group">
            <span className="ob-chip-label">Time control</span>
            <div className="ob-chip-row">
              <button type="button" className={`ob-filter-chip ${speeds.length === 0 ? 'active' : ''}`} onClick={() => setSpeeds([])}>All</button>
              {SPEEDS.map(speed => (
                <button
                  key={speed.id}
                  type="button"
                  className={`ob-filter-chip ${speeds.includes(speed.id) ? 'active' : ''}`}
                  aria-pressed={speeds.includes(speed.id)}
                  onClick={() => toggleSpeed(speed.id)}
                >{speed.label}</button>
              ))}
            </div>
          </div>
          {lichessLoading ? (
            <LoadingState label="Fetching Lichess games…" />
          ) : lichessError && (!lichess || !lichess.available) ? (
            <StateCard
              tone="error"
              title="Lichess Games explorer unavailable"
              message={`${lichessError} The chessboard, local opening book, Masters explorer and Stockfish analysis keep working normally.`}
              onRetry={() => setLichessRetry(value => value + 1)}
            />
          ) : lichess ? (
            <>
              <WdlSummary data={lichess} bottom={bottom} />
              <ExplorerTable data={lichess} onPlayUci={onPlayUci} bottom={bottom} playDisabled={playDisabled} />
            </>
          ) : (
            <StateCard title="No statistics yet" message="Select the Lichess Games tab again to request statistics for this position." />
          )}
        </div>
      )}
      <p className="ob-source-note">Statistics via the official Lichess Opening Explorer API (explorer.lichess.ovh). Requests are cached.</p>
    </div>
  );
}
