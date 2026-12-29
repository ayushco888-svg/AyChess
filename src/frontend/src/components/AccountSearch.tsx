import { useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Chess } from 'chess.js';
import { ChessBoard } from './ChessBoard';
import type { PieceType, Position, Square } from '../types/chess';
import { playPreviewSanIfAny, prepareGameAudio } from '../utils/gameAudio';
import { useAppSettings } from '../utils/appSettings';
import { onArrowKey } from '../utils/boardKeys';

type Platform = 'chess.com' | 'lichess';

export type AccountProfile = {
  platform: Platform;
  username: string;
  displayName: string;
  avatar: string | null;
  url: string;
  title: string | null;
  joined: number | null;
  totalGames: number | null;
};

export type AccountGame = {
  id: string;
  platform: Platform;
  url: string;
  pgn: string;
  endTime: number;
  timeClass: string;
  timeControl: string;
  rated: boolean;
  result: string;
  white: { name: string; rating: number | null; result: string | null };
  black: { name: string; rating: number | null; result: string | null };
  opening: string | null;
};

type GamesPage = {
  platform: Platform;
  username: string;
  games: AccountGame[];
  nextBefore: number | null;
  hasMore: boolean;
};

type AccountSearchProps = {
  depth: number;
  onDepthChange: (depth: number) => void;
  onAnalyseGame: (game: AccountGame, depth: number, avatars?: { white: string | null; black: string | null } | null, platform?: Platform | null) => void;
  onStopAnalysis: () => void;
  analysisGameId: string | null;
  analysisSlot?: ReactNode;
  analysisStatus?: ReactNode;
  hasPreviousAnalysis?: boolean;
  onOpenPreviousAnalysis?: () => void;
  analysing?: boolean;
  page: 'search' | 'game';
  onPageChange: (page: 'search' | 'game') => void;
  /** True only when the analysis page is on screen, so hidden previews do not react to arrow keys. */
  keyboardActive?: boolean;
};

const PAGE_SIZE = 30;
const typeMap: Record<string, PieceType> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' };
const platformLabel = (platform: Platform) => (platform === 'chess.com' ? 'Chess.com' : 'Lichess');
const platformLogo = (platform: Platform) => (platform === 'chess.com' ? '/branding/chesscom.png' : '/branding/lichess.svg');

function PlatformLogo({ platform }: { platform: Platform }) {
  return <span className={`platform-logo platform-logo-${platform === 'chess.com' ? 'chesscom' : 'lichess'}`} aria-hidden="true"><img src={platformLogo(platform)} alt="" /></span>;
}

function fenToPosition(fen: string): Position {
  const position: Position = {};
  try {
    const chess = new Chess();
    chess.load(fen);
    chess.board().forEach((rank, row) => rank.forEach((piece, col) => {
      if (piece) position[`${String.fromCharCode(97 + col)}${8 - row}`] = {
        type: typeMap[piece.type],
        color: piece.color === 'w' ? 'white' : 'black',
      };
    }));
  } catch { /* an unreadable FEN shows an empty board */ }
  return position;
}

function buildPreview(pgn: string) {
  const positions: Position[] = [fenToPosition(new Chess().fen())];
  const sans: string[] = ['Starting position'];
  const lastMoves: ({ from: Square; to: Square } | null)[] = [null];
  const replay = new Chess();
  const text = pgn
    .replace(/\[[^\]]*\]/g, ' ')
    .replace(/\{[^}]*\}/g, ' ')
    .replace(/\([^)]*\)/g, ' ')
    .replace(/\$\d+/g, ' ');
  for (const rawToken of text.split(/\s+/)) {
    if (!rawToken) continue;
    if (/^(?:\d+\.+|\.\.\.|\*|1-0|0-1|1\/2-1\/2)$/.test(rawToken)) continue;
    const san = rawToken.replace(/^\d+\.+/, '').replace(/[!?]+$/, '');
    if (!san || san === '...') continue;
    try {
      const move = replay.move(san);
      if (!move) break;
      positions.push(fenToPosition(replay.fen()));
      sans.push(move.san);
      lastMoves.push({ from: move.from, to: move.to });
    } catch {
      break;
    }
  }
  return { positions, sans, lastMoves };
}

function formatGameDate(seconds: number) {
  if (!seconds) return 'Unknown date';
  const date = new Date(seconds * 1000);
  if (Number.isNaN(date.getTime())) return 'Unknown date';
  return date.toLocaleString(undefined, {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

function prettyTimeClass(value: string) {
  if (!value) return 'Chess';
  const lower = value.toLowerCase();
  return lower.charAt(0).toUpperCase() + lower.slice(1);
}

async function readError(response: Response, fallback: string) {
  try {
    const data = await response.json();
    return typeof data?.detail === 'string' ? data.detail : fallback;
  } catch {
    return fallback;
  }
}

const sortNewestFirst = (games: AccountGame[]) => [...games].sort((a, b) => b.endTime - a.endTime);

// Outcome of one game from the searched account's point of view.
function outcomeForAccount(game: AccountGame, account: string): 'win' | 'lose' | 'draw' | null {
  const name = account.trim().toLowerCase();
  if (!name) return null;
  const isWhite = game.white.name.trim().toLowerCase() === name;
  const isBlack = game.black.name.trim().toLowerCase() === name;
  if (game.result === '1/2-1/2') return isWhite || isBlack ? 'draw' : null;
  if (game.result === '1-0') return isWhite ? 'win' : isBlack ? 'lose' : null;
  if (game.result === '0-1') return isBlack ? 'win' : isWhite ? 'lose' : null;
  return null;
}

const outcomeLabel = (outcome: 'win' | 'lose' | 'draw') => (outcome === 'win' ? 'Win' : outcome === 'lose' ? 'Lose' : 'Draw');

export function AccountSearch({ depth, onDepthChange, onAnalyseGame, onStopAnalysis, analysisGameId, analysisSlot, analysisStatus, hasPreviousAnalysis = false, onOpenPreviousAnalysis, analysing = false, page, onPageChange, keyboardActive = true }: AccountSearchProps) {
  const { showCoordinates } = useAppSettings();
  const [platform, setPlatform] = useState<Platform>('chess.com');
  const [platformMenuOpen, setPlatformMenuOpen] = useState(false);
  const platformRef = useRef<HTMLDivElement | null>(null);
  const [query, setQuery] = useState('');
  const [profile, setProfile] = useState<AccountProfile | null>(null);
  const [profileOpen, setProfileOpen] = useState(false);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState('');
  const [games, setGames] = useState<AccountGame[]>([]);
  const [loadingGames, setLoadingGames] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [gamesError, setGamesError] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState('');
  const [refreshNote, setRefreshNote] = useState('');
  const [nextBefore, setNextBefore] = useState<number | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [selected, setSelected] = useState<AccountGame | null>(null);
  const [playerAvatars, setPlayerAvatars] = useState<{ white: string | null; black: string | null }>({ white: null, black: null });
  const [ply, setPly] = useState(0);
  const [copied, setCopied] = useState(false);
  const runRef = useRef(0);
  const copyTimerRef = useRef<number | null>(null);

  // The game page needs a selected game. After the menu unmounts this
  // component (for example after Play Game), no game is selected, so go back
  // to the search page and show the heading and the two submenu tabs again.
  useEffect(() => {
    if (page === 'game' && !selected) onPageChange('search');
  }, [page, selected, onPageChange]);

  const preview = useMemo(() => buildPreview(selected?.pgn || ''), [selected]);
  useEffect(() => {
    setPly(Math.max(0, preview.positions.length - 1));
  }, [preview]);
  useEffect(() => () => { if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current); }, []);
  useEffect(() => {
    if (!platformMenuOpen) return;
    const close = (event: MouseEvent) => {
      if (platformRef.current && !platformRef.current.contains(event.target as Node)) setPlatformMenuOpen(false);
    };
    const closeKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setPlatformMenuOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', closeKey);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', closeKey); };
  }, [platformMenuOpen]);

  const resetSearch = () => {
    runRef.current += 1;
    setProfile(null);
    setProfileOpen(false);
    setGames([]);
    setSelected(null);
    onPageChange('search');
    setNextBefore(null);
    setHasMore(false);
    setError('');
    setGamesError('');
    setRefreshing(false);
    setRefreshError('');
    setRefreshNote('');
    setLoadingGames(false);
    setLoadingMore(false);
    setSearching(false);
  };

  const loadGames = async (account: AccountProfile, before: number | null, append: boolean, run: number) => {
    if (append) setLoadingMore(true); else { setLoadingGames(true); setGames([]); }
    setGamesError('');
    try {
      const params = new URLSearchParams({ platform: account.platform, username: account.username, limit: String(PAGE_SIZE) });
      if (before !== null) params.set('before', String(before));
      const response = await fetch(`/api/accounts/games?${params.toString()}`, { cache: 'no-store' });
      if (!response.ok) throw new Error(await readError(response, `Could not load games from ${platformLabel(account.platform)}.`));
      const data = await response.json() as GamesPage;
      if (run !== runRef.current) return;
      const incoming = Array.isArray(data.games) ? data.games : [];
      setGames(previous => {
        if (!append) return sortNewestFirst(incoming);
        const known = new Set(previous.map(game => game.id));
        return sortNewestFirst([...previous, ...incoming.filter(game => !known.has(game.id))]);
      });
      setNextBefore(data.nextBefore ?? null);
      setHasMore(Boolean(data.hasMore) && incoming.length > 0);
    } catch (err) {
      if (run !== runRef.current) return;
      setGamesError(err instanceof Error ? err.message : 'Could not load the game history.');
    } finally {
      if (run === runRef.current) { setLoadingGames(false); setLoadingMore(false); }
    }
  };

  const search = async (event?: { preventDefault: () => void }) => {
    event?.preventDefault();
    const name = query.trim();
    if (!name) { setError('Type a Chess.com or Lichess account name first.'); return; }
    resetSearch();
    const run = ++runRef.current;
    setSearching(true);
    try {
      const params = new URLSearchParams({ platform, username: name });
      const response = await fetch(`/api/accounts/profile?${params.toString()}`);
      if (!response.ok) throw new Error(await readError(response, 'Could not find this account.'));
      const found = await response.json() as AccountProfile;
      if (run !== runRef.current) return;
      setProfile(found);
      setSearching(false);
    } catch (err) {
      if (run !== runRef.current) return;
      setSearching(false);
      setError(err instanceof Error ? err.message : 'Could not search this account.');
    }
  };

  const openProfile = () => {
    if (!profile) return;
    // Allow a click again to retry after a failed load or when nothing loaded.
    if (profileOpen && (loadingGames || games.length > 0)) return;
    setProfileOpen(true);
    setRefreshError('');
    setRefreshNote('');
    onPageChange('search');
    setSelected(null);
    void loadGames(profile, null, false, runRef.current);
  };

  const refreshGames = async () => {
    if (!profile || refreshing || loadingGames) return;
    const run = runRef.current;
    const previousNewest = games[0]?.id || null;
    setRefreshing(true);
    setRefreshError('');
    setRefreshNote('');
    setGamesError('');
    try {
      const params = new URLSearchParams({ platform: profile.platform, username: profile.username, limit: String(PAGE_SIZE), refresh: 'true', t: String(Date.now()) });
      const response = await fetch(`/api/accounts/games?${params.toString()}`, { cache: 'no-store' });
      if (!response.ok) throw new Error(await readError(response, `Could not refresh games from ${platformLabel(profile.platform)}.`));
      const data = await response.json() as GamesPage;
      if (run !== runRef.current) return;
      const incoming = sortNewestFirst(Array.isArray(data.games) ? data.games : []);
      setGames(incoming);
      setNextBefore(data.nextBefore ?? null);
      setHasMore(Boolean(data.hasMore) && incoming.length > 0);
      if (profile.platform === 'chess.com' && previousNewest && incoming[0]?.id === previousNewest) {
        setRefreshNote('No new game yet. Chess.com can take a few minutes to publish a finished game.');
      }
    } catch (err) {
      if (run !== runRef.current) return;
      setRefreshError(err instanceof Error ? err.message : 'Could not refresh the game history.');
    } finally {
      if (run === runRef.current) setRefreshing(false);
    }
  };

  // Chess.com profile pictures for both players of the selected game.
  useEffect(() => {
    setPlayerAvatars({ white: null, black: null });
    if (!selected) return;
    let active = true;
    const loadAvatar = async (username: string) => {
      try {
        const params = new URLSearchParams({ platform: selected.platform, username });
        const response = await fetch(`/api/accounts/profile?${params.toString()}`);
        if (!response.ok) return null;
        const data = await response.json() as AccountProfile;
        return data.avatar || null;
      } catch {
        return null;
      }
    };
    void Promise.all([loadAvatar(selected.white.name), loadAvatar(selected.black.name)]).then(([white, black]) => {
      if (active) setPlayerAvatars({ white, black });
    });
    return () => { active = false; };
  }, [selected]);

  const openGame = (game: AccountGame) => {
    setSelected(game);
    onPageChange('game');
    setCopied(false);
  };

  const changePlatform = (value: Platform) => {
    if (value === platform) return;
    resetSearch();
    setPlatform(value);
  };

  const copyPgn = async () => {
    if (!selected) return;
    let ok = false;
    try {
      await navigator.clipboard.writeText(selected.pgn);
      ok = true;
    } catch {
      try {
        const area = document.createElement('textarea');
        area.value = selected.pgn;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        ok = document.execCommand('copy');
        area.remove();
      } catch {
        ok = false;
      }
    }
    setCopied(ok);
    if (ok) {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1800);
    }
  };

  // Move through the game preview. A move that gives check plays the check
  // sound; every other step plays the normal move (tak) sound.
  const goToPly = (target: number) => {
    const next = Math.max(0, Math.min(preview.positions.length - 1, target));
    if (next === ply) return;
    prepareGameAudio();
    const san = next > 0 ? preview.sans[next] || '' : '';
    playPreviewSanIfAny(san);
    setPly(next);
  };

  // Arrow keys step through the selected game while its preview page is open.
  useEffect(() => {
    if (!keyboardActive || page !== 'game' || !selected) return;
    return onArrowKey(direction => goToPly(ply + direction));
  }, [keyboardActive, page, selected, ply, preview.positions.length]);

  const showSearchPage = page === 'search' || !selected;

  return <>
    {showSearchPage ? <>
      <form className="analysis-import-card account-search-card" onSubmit={search}>
        <div className="account-search-controls">
          <div className="account-platform-field">
            <span className="account-platform-label" id="account-platform-label">Platform</span>
            <div className="account-platform-select" ref={platformRef}>
              <button
                type="button"
                className="account-platform-button"
                aria-haspopup="listbox"
                aria-expanded={platformMenuOpen}
                aria-labelledby="account-platform-label"
                onClick={() => setPlatformMenuOpen(open => !open)}
              >
                <PlatformLogo platform={platform} />
                <span>{platformLabel(platform)}</span>
                <span className="account-platform-caret" aria-hidden="true">▾</span>
              </button>
              {platformMenuOpen && <div className="account-platform-menu" role="listbox" aria-labelledby="account-platform-label">
                {(['chess.com', 'lichess'] as Platform[]).map(value => <button
                  type="button"
                  key={value}
                  role="option"
                  aria-selected={platform === value}
                  className={platform === value ? 'active' : ''}
                  onClick={() => { changePlatform(value); setPlatformMenuOpen(false); }}
                >
                  <PlatformLogo platform={value} />
                  <span>{platformLabel(value)}</span>
                </button>)}
              </div>}
            </div>
          </div>
          <label htmlFor="account-username">Account name
            <input
              id="account-username"
              value={query}
              onChange={event => setQuery(event.target.value)}
              placeholder={platform === 'chess.com' ? 'Chess.com username' : 'Lichess username'}
              autoComplete="off"
              spellCheck={false}
            />
          </label>
          <button className="primary-action" type="submit" disabled={searching}>{searching ? 'Searching…' : 'Search account'}</button>
        </div>
        <p className="account-search-hint">Reads public games from the {platformLabel(platform)} account. No login is needed.</p>
        {error && <p className="error-message">{error}</p>}
        {profile && <button
          type="button"
          className={`account-result account-profile-button ${profileOpen ? 'selected' : ''}`}
          onClick={openProfile}
          aria-label={`Open profile ${profile.username} and show games`}
          aria-pressed={profileOpen}
        >
          {profile.avatar
            ? <img src={profile.avatar} alt="" referrerPolicy="no-referrer" />
            : <span className="account-avatar-fallback" aria-hidden="true">{profile.username.slice(0, 1).toUpperCase()}</span>}
          <span className="account-profile-text">
            <strong>{profile.title ? `${profile.title} ` : ''}{profile.username}{profile.displayName && profile.displayName !== profile.username ? ` · ${profile.displayName}` : ''}</strong>
            <span className="account-profile-platform"><PlatformLogo platform={profile.platform} /><span>{platformLabel(profile.platform)} account{profile.totalGames !== null ? ` · ${profile.totalGames} games played` : ''}{profile.joined ? ` · joined ${new Date(profile.joined * 1000).getFullYear()}` : ''}</span></span>
          </span>
          <span className="account-selected-tag">{profileOpen ? 'Profile open' : 'Click profile to view games'}</span>
        </button>}
      </form>

      {profile && profileOpen && <section className="account-games-panel analysis-import-card">
        <div className="section-heading">
          <div className="account-games-heading">
            <h2>{profile.username} · Games</h2>
            <button
              type="button"
              className="account-refresh-button"
              onClick={() => void refreshGames()}
              disabled={refreshing || loadingGames}
            >{refreshing ? 'Refreshing…' : 'Refresh'}</button>
          </div>
          <span>{loadingGames ? 'Loading…' : refreshing ? 'Refresh…' : `${games.length} loaded${hasMore ? ' · newest first' : games.length ? ' · all games from the cloud' : ''}`}</span>
        </div>
        {refreshError && <p className="error-message">{refreshError}</p>}
        {refreshNote && !refreshError && <p className="account-refresh-note">{refreshNote}</p>}
        {loadingGames && <p className="progress-message">Loading games from {platformLabel(profile.platform)}…</p>}
        {gamesError && <div className="account-games-error"><p className="error-message">{gamesError}</p><button type="button" className="review-back-summary" onClick={openProfile} disabled={loadingGames}>{loadingGames ? 'Trying again…' : 'Try again'}</button></div>}
        {!loadingGames && !gamesError && (games.length === 0
          ? <p className="account-empty">No finished games were found for this account.</p>
          : <div className="account-games-list account-games-list-full">{games.map(game => {
            const outcome = outcomeForAccount(game, profile.username);
            return <button
              type="button"
              key={`${game.id}-${game.endTime}`}
              className="account-game-row"
              onClick={() => openGame(game)}
            >
              <span className="account-game-date">{formatGameDate(game.endTime)}</span>
              <span className="account-game-players"><b>{game.white.name}</b>{game.white.rating ? ` (${game.white.rating})` : ''} vs <b>{game.black.name}</b>{game.black.rating ? ` (${game.black.rating})` : ''}</span>
              {outcome
                ? <span className={`account-game-result account-game-outcome outcome-${outcome}`}><span className="account-game-outcome-box" aria-hidden="true" />{outcomeLabel(outcome)}</span>
                : <span className="account-game-result">{game.result}</span>}
              <span className="account-game-meta">{prettyTimeClass(game.timeClass)}{game.rated ? ' · Rated' : ' · Casual'}{game.opening ? ` · ${game.opening}` : ''}</span>
            </button>;
          })}</div>)}
        {!loadingGames && !gamesError && hasMore && <button type="button" className="review-back-summary account-load-more" onClick={() => void loadGames(profile, nextBefore, true, runRef.current)} disabled={loadingMore}>{loadingMore ? 'Loading older games…' : 'Load older games'}</button>}
      </section>}
      {profile && !profileOpen && <p className="account-empty account-open-hint">Click the account profile above to show its games.</p>}
    </> : <section className="account-game-page">
      <div className="account-game-board-column">
        <div className="account-player-strip">
          {playerAvatars.black
            ? <span className="account-player-icon account-player-avatar"><img src={playerAvatars.black} alt="" referrerPolicy="no-referrer" /></span>
            : <span className="account-player-icon" aria-hidden="true">♚</span>}
          <span className="account-player-text">
            <strong>{selected.black.name}{selected.black.rating ? ` (${selected.black.rating})` : ''}</strong>
            <span>Black{selected.black.result ? ` · ${selected.black.result}` : ''}</span>
          </span>
          <span className="account-player-result">{selected.black.result || '—'}</span>
        </div>
        <div className="account-game-board">
          <ChessBoard
            position={preview.positions[ply] || preview.positions[0]}
            selectedSquare={null}
            legalMoves={[]}
            lastMove={preview.lastMoves[ply] || null}
            onSquareClick={() => undefined}
            orientation="white"
            showCoordinates={showCoordinates}
          />
        </div>
        <div className="account-preview-controls">
          <button type="button" onClick={() => goToPly(0)} disabled={ply === 0} title="Starting position" aria-label="Starting position">⏮</button>
          <button type="button" onClick={() => goToPly(ply - 1)} disabled={ply === 0}>← Previous</button>
          <span className="account-preview-ply">{ply === 0 ? 'Starting position' : `${Math.ceil(ply / 2)}${ply % 2 === 1 ? '.' : '…'} ${preview.sans[ply]}`} · move {ply} / {preview.positions.length - 1}</span>
          <button type="button" onClick={() => goToPly(ply + 1)} disabled={ply >= preview.positions.length - 1}>Next →</button>
          <button type="button" onClick={() => goToPly(preview.positions.length - 1)} disabled={ply >= preview.positions.length - 1} title="Final position" aria-label="Final position">⏭</button>
        </div>
        <div className="account-player-strip">
          {playerAvatars.white
            ? <span className="account-player-icon account-player-avatar"><img src={playerAvatars.white} alt="" referrerPolicy="no-referrer" /></span>
            : <span className="account-player-icon" aria-hidden="true">♔</span>}
          <span className="account-player-text">
            <strong>{selected.white.name}{selected.white.rating ? ` (${selected.white.rating})` : ''}</strong>
            <span>White{selected.white.result ? ` · ${selected.white.result}` : ''}</span>
          </span>
          <span className="account-player-result">{selected.white.result || '—'}</span>
        </div>
      </div>
      <aside className="account-game-side">
        <div className="account-game-info">
          <span className="eyebrow account-game-platform"><PlatformLogo platform={selected.platform} /> {platformLabel(selected.platform).toUpperCase()} GAME</span>
          <h2>{selected.white.name} vs {selected.black.name}</h2>
          <p>{selected.result} · {formatGameDate(selected.endTime)} · {prettyTimeClass(selected.timeClass)}{selected.rated ? ' · Rated' : ' · Casual'}{selected.opening ? ` · ${selected.opening}` : ''}</p>
        </div>
        <section className="analysis-engine-settings account-game-settings" aria-label="Analysis engine and depth">
          <div className="analysis-engine-heading">
            <div><span className="eyebrow">ENGINE SETTINGS</span><strong>Stockfish 19</strong></div>
            <div className="analysis-depth-value">Depth <b>{depth}</b></div>
          </div>
          <label className="analysis-depth-control" htmlFor="account-analysis-depth">
            <span>Search depth</span>
            <input id="account-analysis-depth" type="range" min="1" max="99" step="1" value={depth} onChange={event => onDepthChange(Number(event.target.value))} />
            <span className="analysis-depth-range"><span>1 · lowest</span><span>99 · highest in AyChess</span></span>
          </label>
        </section>
        <div className="account-game-actions">
          <div className="account-game-buttons">
            <button type="button" className="primary-action account-analyse-button" onClick={() => onAnalyseGame(selected, depth, playerAvatars, selected.platform)} disabled={analysing && analysisGameId === selected.id}>{analysing && analysisGameId === selected.id ? 'Analysing…' : 'Game Analysis'}</button>
            <button type="button" className="stop-analysis-button" onClick={onStopAnalysis} disabled={!analysing || analysisGameId !== selected.id}>Stop Analysis</button>
          </div>
          {analysisGameId === selected.id && analysisStatus}
          <button type="button" className="review-back-summary account-copy-pgn" onClick={() => void copyPgn()} aria-live="polite">{copied ? '✓ PGN copied' : 'Copy PGN'}</button>
          {hasPreviousAnalysis && onOpenPreviousAnalysis && analysisGameId === selected.id && <button type="button" className="review-back-summary account-previous-analysis" onClick={onOpenPreviousAnalysis}>See Previous Analysis</button>}
        </div>
      </aside>
      {analysisGameId === selected.id && analysisSlot && <div className="account-game-analysis">{analysisSlot}</div>}
    </section>}
  </>;
}

export default AccountSearch;
