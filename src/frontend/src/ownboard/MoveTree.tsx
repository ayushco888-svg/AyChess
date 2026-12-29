import { moveLabel, type OwnNode } from './types';
import type { PieceColor } from '../types/chess';

interface TreeLineProps {
  startId: string;
  nodes: Record<string, OwnNode>;
  currentId: string;
  mainlineIds: Set<string>;
  startFullmove: number;
  startTurn: PieceColor;
  onNavigate: (id: string) => void;
  onDelete: (id: string) => void;
  onPromote: (id: string) => void;
  depth?: number;
}

function movePrefix(node: OwnNode, startFullmove: number, startTurn: PieceColor) {
  return moveLabel(node.ply, startFullmove, startTurn).prefix;
}

function MoveChip({ node, active, isMain, startFullmove, startTurn, onNavigate, onDelete }: {
  node: OwnNode;
  active: boolean;
  isMain: boolean;
  startFullmove: number;
  startTurn: PieceColor;
  onNavigate: (id: string) => void;
  onDelete: (id: string) => void;
}) {
  const prefix = movePrefix(node, startFullmove, startTurn);
  return (
    <span className={`ob-chip-wrap ${active ? 'active' : ''}`}>
      <button
        type="button"
        className={`ob-move-chip ${active ? 'active' : ''} ${isMain ? 'mainline' : 'variation'}`}
        onClick={() => onNavigate(node.id)}
        aria-current={active ? 'true' : undefined}
        title={`${prefix} ${node.san}${node.annotation}${node.comment ? ` — ${node.comment}` : ''}`}
      >
        <span className="ob-move-num">{prefix}</span>
        <span className="ob-move-san">{node.san}{node.annotation && <em className="ob-move-nag">{node.annotation}</em>}</span>
        {node.comment && <span className="ob-comment-dot" aria-label="Has comment" />}
      </button>
      <button
        type="button"
        className="ob-chip-del"
        title="Delete this move and everything after it"
        aria-label={`Delete ${node.san}`}
        onClick={(event) => { event.stopPropagation(); onDelete(node.id); }}
      >×</button>
    </span>
  );
}

function TreeLine({ startId, nodes, currentId, mainlineIds, startFullmove, startTurn, onNavigate, onDelete, onPromote, depth = 0 }: TreeLineProps) {
  const chain: OwnNode[] = [];
  const guard = new Set<string>();
  let cursor: string | undefined = startId;
  while (cursor && nodes[cursor] && !guard.has(cursor)) {
    guard.add(cursor);
    chain.push(nodes[cursor]);
    cursor = nodes[cursor].children[0];
  }
  if (!chain.length) return null;

  const variations: { parent: OwnNode; childId: string }[] = [];
  chain.forEach((node) => {
    node.children.slice(1).forEach((childId) => {
      if (nodes[childId]) variations.push({ parent: node, childId });
    });
  });

  return (
    <div className="ob-line-wrap">
      <div className="ob-line">
        {chain.map(node => (
          <MoveChip
            key={node.id}
            node={node}
            active={node.id === currentId}
            isMain={mainlineIds.has(node.id)}
            startFullmove={startFullmove}
            startTurn={startTurn}
            onNavigate={onNavigate}
            onDelete={onDelete}
          />
        ))}
      </div>
      {variations.map(({ parent, childId }) => (
        <div className="ob-variation" key={childId} style={{ marginLeft: `${Math.min(28, 10 + depth * 10)}px` }}>
          <button
            type="button"
            className="ob-promote"
            title="Make this variation the main line"
            aria-label="Make this variation the main line"
            onClick={() => onPromote(childId)}
          >↥</button>
          <span className="ob-variation-label">after {movePrefix(parent, startFullmove, startTurn)} {parent.san}</span>
          <TreeLine
            startId={childId}
            nodes={nodes}
            currentId={currentId}
            mainlineIds={mainlineIds}
            startFullmove={startFullmove}
            startTurn={startTurn}
            onNavigate={onNavigate}
            onDelete={onDelete}
            onPromote={onPromote}
            depth={depth + 1}
          />
        </div>
      ))}
    </div>
  );
}

export interface MoveTreeProps {
  nodes: Record<string, OwnNode>;
  rootChildren: string[];
  currentId: string;
  mainlineIds: Set<string>;
  startFullmove: number;
  startTurn: PieceColor;
  onNavigate: (id: string) => void;
  onDelete: (id: string) => void;
  onPromote: (id: string) => void;
}

export function MoveTree({ nodes, rootChildren, currentId, mainlineIds, startFullmove, startTurn, onNavigate, onDelete, onPromote }: MoveTreeProps) {
  const first = rootChildren.find(id => nodes[id]);
  const alternatives = rootChildren.filter(id => nodes[id] && id !== first);
  if (!first) {
    return (
      <div className="ob-tree-empty">
        <strong>No moves yet</strong>
        <span>Play a move on the board, pick a continuation from the Explorer, or import a PGN below.</span>
      </div>
    );
  }
  return (
    <div className="ob-tree" role="tree" aria-label="Move history and variations">
      <TreeLine
        startId={first}
        nodes={nodes}
        currentId={currentId}
        mainlineIds={mainlineIds}
        startFullmove={startFullmove}
        startTurn={startTurn}
        onNavigate={onNavigate}
        onDelete={onDelete}
        onPromote={onPromote}
      />
      {alternatives.map(childId => (
        <div className="ob-variation ob-variation-root" key={childId}>
          <button
            type="button"
            className="ob-promote"
            title="Make this variation the main line"
            aria-label="Make this variation the main line"
            onClick={() => onPromote(childId)}
          >↥</button>
          <span className="ob-variation-label">alternative first move</span>
          <TreeLine
            startId={childId}
            nodes={nodes}
            currentId={currentId}
            mainlineIds={mainlineIds}
            startFullmove={startFullmove}
            startTurn={startTurn}
            onNavigate={onNavigate}
            onDelete={onDelete}
            onPromote={onPromote}
          />
        </div>
      ))}
    </div>
  );
}

