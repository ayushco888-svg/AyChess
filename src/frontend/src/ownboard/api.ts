import type {
  ExplorerFilters,
  ExplorerResponse,
  OpeningRecognition,
  OwnEngineResponse,
  PgnParseResponse,
  ValidateFenResponse,
} from './types';

async function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    });
  } catch (error: any) {
    if (error?.name === 'AbortError') throw error;
    throw new Error('The AyChess service could not be reached. Make sure the app is running.');
  }
  if (!response.ok) {
    let detail = `Request failed (HTTP ${response.status}).`;
    try {
      const data = await response.json();
      if (data?.detail) detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    } catch {
      /* response was not JSON */
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const ownboardApi = {
  openingStats: () => fetch('/api/ownboard/opening/stats').then(r => r.json()).catch(() => null),
  opening: (moves: string[], fen: string) =>
    postJson<OpeningRecognition>('/api/ownboard/opening', { moves, fen }),
  validateFen: (fen: string) => postJson<ValidateFenResponse>('/api/ownboard/validate', { fen }),
  masters: (fen: string, filters: ExplorerFilters, signal?: AbortSignal) =>
    postJson<ExplorerResponse>('/api/ownboard/explorer/masters', {
      fen,
      moves: filters.moves,
      since: filters.since,
      until: filters.until,
    }, signal),
  lichess: (fen: string, filters: ExplorerFilters, signal?: AbortSignal) =>
    postJson<ExplorerResponse>('/api/ownboard/explorer/lichess', {
      fen,
      moves: filters.moves,
      since: filters.since,
      until: filters.until,
      ratings: filters.ratings,
      speeds: filters.speeds,
    }, signal),
  analyze: (fen: string, depth: number, multipv: number, signal?: AbortSignal) =>
    postJson<OwnEngineResponse>('/api/ownboard/analyze', { fen, depth, multipv }, signal),
  stop: () => postJson<{ stopped: boolean }>('/api/ownboard/stop', {}).catch(() => ({ stopped: false })),
  parsePgn: (pgn: string) => postJson<PgnParseResponse>('/api/ownboard/pgn/parse', { pgn }),
  exportPgn: (root: { fen: string; children: unknown[] }, headers: Record<string, string>) =>
    postJson<{ pgn: string }>('/api/ownboard/pgn/export', { root, headers }),
};
