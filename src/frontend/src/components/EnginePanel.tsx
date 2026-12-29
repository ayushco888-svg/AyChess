import type { AnalysisResult } from '../types/chess';

interface EnginePanelProps {
  analysis: AnalysisResult | null;
  isAnalyzing: boolean;
  onAnalyse: (fen: string) => void;
  currentFEN: string;
}

export function EnginePanel({ analysis, isAnalyzing, onAnalyse, currentFEN }: EnginePanelProps) {
  if (!analysis) {
    return (
      <div className="panel engine-panel">
        <h2>Engine Analysis</h2>
        <button className="btn btn-primary" onClick={() => onAnalyse(currentFEN)} disabled={isAnalyzing}>
          {isAnalyzing ? 'Analyzing...' : 'Analyze Position'}
        </button>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginTop: '0.5rem' }}>
          Click to analyze the current position with Stockfish
        </p>
      </div>
    );
  }

  const evalPercent = analysis.evaluationForSide !== null
    ? Math.max(0, Math.min(100, 50 - analysis.evaluationForSide / 200))
    : 50;

  const formatEval = (cp: number | null, mate: number | null) => {
    if (mate !== null) {
      return mate > 0 ? `Mate in ${mate}` : `Mated in ${-mate}`;
    }
    if (cp !== null) {
      const sign = cp >= 0 ? '+' : '';
      return `${sign}${cp / 100}`.replace(/\.0$/, '');
    }
    return '0.00';
  };

  return (
    <div className="panel engine-panel">
      <h2>Engine Analysis</h2>
      
      <div className="eval-bar-container">
        <div className="eval-bar" style={{ background: `linear-gradient(to top, #222 ${evalPercent}%, #ddd ${evalPercent}%)` }}>
          <div 
            className="eval-marker" 
            style={{ top: `${evalPercent}%` }}
          />
        </div>
      </div>

      <div className="eval-summary">
        <span>Depth: {analysis.depth}</span>
        <span className="eval-value">{formatEval(analysis.evaluationCp, analysis.evaluationMate)}</span>
        <span className="best-move">Best: {analysis.bestMoveSan || analysis.bestMove || '—'}</span>
      </div>

      <div className="engine-lines">
        {analysis.allLines.map((line, idx) => (
          <div key={idx} className={`engine-line ${idx === 0 ? 'primary' : ''}`}>
            <span>Line {line.multipv}: </span>
            <span>{line.pv.slice(0, 8).join(' ')}</span>
            {line.scoreCp !== null && <span> ({line.scoreCp > 0 ? '+' : ''}{line.scoreCp / 100})</span>}
            {line.scoreMate !== null && <span> (Mate {line.scoreMate > 0 ? 'in' : 'in'} {Math.abs(line.scoreMate)})</span>}
          </div>
        ))}
      </div>

      <button 
        className="btn btn-secondary" 
        onClick={() => onAnalyse(currentFEN)} 
        disabled={isAnalyzing}
        style={{ marginTop: '0.5rem', width: '100%' }}
      >
        {isAnalyzing ? 'Analyzing...' : 'Re-analyze'}
      </button>
    </div>
  );
}